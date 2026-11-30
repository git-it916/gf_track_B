"""CLI entry point: python -X utf8 -m gfb.run <command>."""
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from gfb import ingest, titles
from gfb.curve import CurveFit, add_sequel_flags, discount_factor, first_n_days_hours, fit_curve, lifetime_share, ultimate_hours
from gfb.params import BOOT_B, BOOT_SEED, H_KEYS, PHI_GRID, PHI_PRIMARY, PRIMARY, Config
from gfb.valuation import (breakeven_d, build_units, flag_lower_bounds, grid_45, load_costs, netflix_benchmarks,
                           payments_usd, relative_efficiency, select_costs, verdict)

ROOT = Path(__file__).resolve().parents[1]
RAW, MANUAL, INTERIM, OUT = ROOT / "data/raw", ROOT / "data/manual", ROOT / "data/interim", ROOT / "outputs"


@dataclass(frozen=True)
class Inputs:
    panel: pd.DataFrame
    labels: pd.DataFrame
    costs: pd.DataFrame
    runtime_h: pd.Series
    fin: pd.DataFrame
    total_hours: dict[tuple[int, bool], float]
    fx: dict[int, float]
    nflx_tv_panel: pd.DataFrame | None
    cpi: dict[int, float] | None = None
    dart_bounds: pd.Series | None = None


@dataclass(frozen=True)
class Result:
    cfg: Config
    r: dict[float, float]
    d_star: pd.DataFrame
    grid: pd.DataFrame
    count45: int
    verdict: str
    units: pd.DataFrame
    excluded: pd.DataFrame
    fit: CurveFit
    discount: float
    curve_fallback: bool
    eta_ref: float


def _hours(inputs: Inputs, cfg: Config, du: pd.DataFrame, fit: CurveFit) -> tuple[pd.Series, list[tuple[str, str]]]:
    sp = inputs.panel[inputs.panel.title_id.isin(du.title_id)]
    if cfg.method == "first365":
        h = first_n_days_hours(sp, fit, 365)
        short = h[h.isna()].index
        return h.dropna(), [(du.set_index("title_id").unit_id[t], "under_365d") for t in short]
    return ultimate_hours(sp, fit, cfg.horizon_days, cfg.tail_factor), []


def _eta_ref(inputs: Inputs, cfg: Config) -> tuple[float, dict[str, float]]:
    y = cfg.bench_year
    bench = netflix_benchmarks(inputs.fin.loc[y], inputs.total_hours[(y, cfg.include_other)])
    eta = bench.eta_N
    if cfg.method == "first365":
        fit_n = fit_curve(inputs.nflx_tv_panel, cfg.curve_family, sequel_dummy=False)
        eta *= lifetime_share(fit_n, 365, 1461, cfg.tail_factor)
    return eta, bench.m


def _payments(inputs: Inputs, cfg: Config, phi: float) -> tuple[pd.Series, list[str]]:
    sel = select_costs(inputs.costs, cfg.cost_grades)
    if cfg.budget_cost_ids:
        sel = sel.assign(basis=sel.basis.mask(sel.cost_id.isin(cfg.budget_cost_ids), "budget"))
    dropped: list[str] = []
    if cfg.exclude_lb_violations and not sel.empty:
        fl = flag_lower_bounds(sel, inputs.dart_bounds)
        bad = fl.lb_violation & (fl.grade == "C")
        dropped = [t for ids in fl[bad].title_ids for t in ids]
        sel = fl[~bad]
    year = inputs.labels.set_index("title_id").release_date.dt.year
    cpi = inputs.cpi if cfg.price_basis == "cpi_2025" else None
    return payments_usd(sel, inputs.runtime_h, year, inputs.fx, phi, cfg.cost_bound, cfg.fx_mode, cpi), dropped


def _analyze_with_fit(inputs: Inputs, cfg: Config, fit: CurveFit, fallback: bool) -> Result:
    du = titles.decision_units(inputs.labels, cfg)
    hours, short = _hours(inputs, cfg, du, fit)
    eta_ref, m = _eta_ref(inputs, cfg)
    r, keep = {}, None
    for phi in PHI_GRID:
        pay, dropped = _payments(inputs, cfg, phi)
        units, excl = build_units(du, hours, pay)
        excl = pd.concat([excl, pd.DataFrame(short, columns=["unit_id", "reason"])], ignore_index=True)
        if dropped:
            excl = pd.concat([excl, pd.DataFrame({"unit_id": dropped, "reason": "lb_violation"})], ignore_index=True)
        if cfg.exclude_top:
            top = units.nlargest(cfg.exclude_top, "hours")
            excl = pd.concat([excl, top[["unit_id"]].assign(reason="top_excluded")], ignore_index=True)
            units = units.drop(top.index)
        r[phi] = relative_efficiency(units, eta_ref, cfg.aggregation) if len(units) else float("nan")
        if phi == PHI_PRIMARY:
            keep = (units.reset_index(drop=True), excl.drop_duplicates())
    D = discount_factor(fit, cfg.discount_rate, cfg.horizon_days, cfg.tail_factor)
    grid = grid_45(r, m, D)
    count = int(grid.positive.sum())
    d_star = pd.DataFrame({phi: [breakeven_d(r[phi], m[h], D) for h in H_KEYS] for phi in PHI_GRID}, index=list(H_KEYS))
    return Result(cfg, r, d_star, grid, count, verdict(count, len(keep[0])), keep[0], keep[1], fit, D, fallback, eta_ref)


def analyze(inputs: Inputs, cfg: Config) -> Result:
    panel = inputs.panel if "sequel" in inputs.panel else add_sequel_flags(inputs.panel, inputs.labels)
    inputs = replace(inputs, panel=panel)
    cp, fallback = titles.curve_panel(panel, inputs.labels, cfg)
    return _analyze_with_fit(inputs, cfg, fit_curve(cp, cfg.curve_family, cfg.sequel_dummy), fallback)


def bootstrap_r(inputs: Inputs, cfg: Config, B: int, seed: int) -> np.ndarray:
    """Cluster bootstrap over franchises of the curve sample: refit the curve, reweight units by draw counts."""
    panel = inputs.panel if "sequel" in inputs.panel else add_sequel_flags(inputs.panel, inputs.labels)
    inputs = replace(inputs, panel=panel)
    cp, fb = titles.curve_panel(panel, inputs.labels, cfg)
    fr = inputs.labels.set_index("title_id").franchise_id.fillna(pd.Series(inputs.labels.title_id.values, index=inputs.labels.title_id))
    cluster = cp.title_id.map(fr)
    clusters = cluster.unique()
    unit_cluster = titles.decision_units(inputs.labels, cfg).assign(c=lambda d: d.title_id.map(fr)).groupby("unit_id").c.first()
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(B):
        draw = rng.choice(clusters, size=len(clusters), replace=True)
        counts = pd.Series(draw).value_counts()
        parts = [cp[cluster == c].assign(title_id=lambda d, k=k: d.title_id + f"#{k}") for k, c in enumerate(draw)]
        fit = fit_curve(pd.concat(parts, ignore_index=True), cfg.curve_family, cfg.sequel_dummy)
        res = _analyze_with_fit(inputs, cfg, fit, fb)
        w = res.units.unit_id.map(unit_cluster).map(counts).fillna(0).to_numpy()
        out.append((w * res.units.hours).sum() / (w * res.units.pay).sum() / res.eta_ref if w.sum() else np.nan)
    return np.array(out)


def _git_tags() -> list[str]:
    return subprocess.run(["git", "tag", "--list"], capture_output=True, text=True, cwd=ROOT).stdout.split()


def require_prereg() -> None:
    if "prereg-v1" not in _git_tags():
        raise SystemExit("prereg-v1 태그가 없음: docs/research_design.md 잠금 후 실행")


def _read_csv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() and path.stat().st_size > 0 else None


def korean_ided(eng: pd.DataFrame) -> pd.DataFrame:
    inc, cw = _read_csv(MANUAL / "korean_include.csv"), _read_csv(MANUAL / "crosswalk.csv")
    return titles.assign_title_ids(titles.korean_rows(eng, inc), cw)


def korean_panel(eng: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    from gfb.curve import add_sequel_flags
    ided = korean_ided(eng)
    return add_sequel_flags(titles.build_panel(ided[ided.release_date >= "2016-01-01"]), labels)


def load_labels() -> pd.DataFrame:
    return titles.load_labels(MANUAL / "title_labels.csv")


def cmd_backtest() -> None:
    import json
    from gfb import curve
    from gfb.params import BACKTEST_COHORTS, PERIOD_ORDER, PERIODS, PRIMARY
    labels = load_labels()
    panel = korean_panel(ingest.load_all(RAW), labels)
    cp, _ = titles.curve_panel(panel, labels, PRIMARY)
    du = titles.decision_units(labels, PRIMARY).merge(labels[["title_id", "release_date", "franchise_id", "season_no"]])
    cohorts = {}
    for c in BACKTEST_COHORTS:
        p0, p1 = map(pd.Timestamp, PERIODS[c])
        asof_end = pd.Timestamp(PERIODS[PERIOD_ORDER[PERIOD_ORDER.index(c) + 1]][1])
        ids = []
        for r in du[(du.release_date >= p0) & (du.release_date <= p1)].itertuples():
            later = labels[(labels.franchise_id == r.franchise_id) & (labels.season_no > r.season_no)]
            if not (later.release_date > asof_end).any():
                ids.append(r.title_id)
        cohorts[c] = ids
    bt = curve.backtest(cp, cohorts, PRIMARY.curve_family, PRIMARY.sequel_dummy)
    s = curve.backtest_summary(bt)
    s["primary_method"] = "lifetime" if s["pass"] else "first365"
    OUT.mkdir(exist_ok=True)
    bt.to_csv(OUT / "backtest.csv", index=False, encoding="utf-8-sig")
    (OUT / "backtest_decision.json").write_text(json.dumps(s, indent=2))
    print(bt.to_string()); print(s)


def cmd_totals() -> None:
    eng = ingest.load_all(RAW)
    print(eng.groupby(["period", "is_other"]).hours.agg(["size", "sum"]))
    print("release_date counts:", eng.groupby("period").release_date.count().tolist())


def cmd_universe() -> None:
    eng = ingest.load_all(RAW)
    ided = korean_ided(eng)
    ided = ided[ided.release_date >= "2016-01-01"]
    panel = titles.build_panel(ided)
    uni = titles.universe(ided, panel)
    wiki = titles.wiki_sections(RAW / "wiki")
    INTERIM.mkdir(parents=True, exist_ok=True)
    uni.to_csv(INTERIM / "kr_universe.csv", index=False, encoding="utf-8-sig")
    titles.suspect_splits(ided).to_csv(INTERIM / "suspect_splits.csv", index=False, encoding="utf-8-sig")
    titles.gaps(panel).to_csv(INTERIM / "gaps.csv", index=False, encoding="utf-8-sig")
    titles.latin_korean_candidates(eng, wiki, _read_csv(MANUAL / "korean_include.csv")).to_csv(
        INTERIM / "latin_korean_candidates.csv", index=False, encoding="utf-8-sig")
    keep = uni[(uni.release_date >= "2023-01-01") | (uni.kind == "tv")]
    lab_path = MANUAL / "title_labels.csv"
    existing = pd.read_csv(lab_path, dtype=str) if lab_path.exists() else None
    titles.label_template(keep, wiki, existing).to_csv(lab_path, index=False, encoding="utf-8-sig")
    win = uni[(uni.release_date >= "2023-01-01") & (uni.release_date <= "2026-06-30")]
    print(f"Korean ids 2023-01..2026-06: {len(win)} | all (>=2016): {len(uni)} | template rows: {len(keep)}")


def _env(name: str) -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit(f"{name} missing in .env")


def cmd_dart(start: str = "2020-01-01", end: str | None = None) -> None:
    from gfb import dart
    end = end or f"{pd.Timestamp.today():%Y-%m-%d}"
    df = dart.sweep(_env("DART_API_KEY"), start, end, RAW / "dart" / "supply_docs")
    INTERIM.mkdir(parents=True, exist_ok=True)
    df.to_csv(INTERIM / "dart_filings.csv", index=False, encoding="utf-8-sig")
    print(f"Netflix supply-contract filings: {len(df)}")


def load_inputs(need_nflx_panel: bool = False) -> Inputs:
    eng = ingest.load_all(RAW)
    labels = load_labels()
    ided = korean_ided(eng)
    costs = load_costs(MANUAL / "costs.csv", set(labels.title_id))
    th = {}
    for y in (2023, 2024, 2025):
        for io in (True, False):
            try:
                th[(y, io)] = ingest.netflix_total_hours(eng, y, io)
            except ValueError:
                pass
    dc = _read_csv(MANUAL / "dart_contracts.csv")
    bounds = dc.dropna(subset=["lower_bound_krw"]).groupby("title_id").lower_bound_krw.max() if dc is not None else None
    nflx = titles.netflix_tv_panel(eng, _read_csv(MANUAL / "crosswalk.csv")) if need_nflx_panel else None
    return Inputs(panel=korean_panel(eng, labels), labels=labels, costs=costs, runtime_h=titles.runtime_by_title(ided),
                  fin=ingest.load_financials(MANUAL / "netflix_financials.csv"), total_hours=th,
                  fx=ingest.fx_annual(RAW / "fx/usdkrw_ecb_2020_2026.json"), nflx_tv_panel=nflx,
                  cpi=ingest.load_cpi(MANUAL / "us_cpi.csv"), dart_bounds=bounds)


def primary_config() -> Config:
    f = OUT / "backtest_decision.json"
    if not f.exists():
        raise SystemExit("outputs/backtest_decision.json missing: run `python -m gfb.run backtest` first")
    ok = json.loads(f.read_text())["pass"]
    return PRIMARY if ok else replace(PRIMARY, method="first365", unit="season")


def _provenance() -> dict:
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    sha = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(MANUAL.glob("*.csv"))}
    return {"git_head": head, "tags": _git_tags(), "manual_csv_sha256": sha}


def cmd_analyze(*args: str) -> None:
    from gfb import report
    dry = "--dry-run" in args
    B = int(args[args.index("--boot") + 1]) if "--boot" in args else BOOT_B
    if not dry:
        require_prereg()
    cfg = primary_config()
    inputs = load_inputs(need_nflx_panel=cfg.method == "first365")
    res = analyze(inputs, cfg)
    draws = bootstrap_r(inputs, cfg, B, BOOT_SEED) if B else np.array([])
    lo, hi = (float(np.nanpercentile(draws, q)) for q in (2.5, 97.5)) if len(draws) else (np.nan, np.nan)
    scale = {phi: res.r[phi] / res.r[PHI_PRIMARY] for phi in PHI_GRID}
    robust_pos = int(grid_45({p: lo * scale[p] for p in PHI_GRID}, _eta_ref(inputs, cfg)[1], res.discount).positive.sum())
    robust_neg = int((~grid_45({p: hi * scale[p] for p in PHI_GRID}, _eta_ref(inputs, cfg)[1], res.discount).positive).sum())
    pre = "DRYRUN_" if dry else ""
    OUT.mkdir(exist_ok=True)
    summary = {"method": cfg.method, "n_units": len(res.units), "r": {str(k): v for k, v in res.r.items()},
               "r_ci95_phi110": [lo, hi], "count45": res.count45, "verdict": res.verdict, "robust_pos": robust_pos,
               "robust_neg": robust_neg, "eta_ref": res.eta_ref, "discount": res.discount, "curve_fallback": res.curve_fallback,
               "fit": {"family": res.fit.family, "scale": res.fit.scale, "shape": res.fit.shape, "beta": res.fit.beta,
                       "n_titles": res.fit.n_titles}, "boot_B": B}
    (OUT / f"{pre}primary_result.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    res.d_star.to_csv(OUT / f"{pre}d_star.csv", encoding="utf-8-sig")
    res.grid.to_csv(OUT / f"{pre}grid45.csv", index=False, encoding="utf-8-sig")
    res.units.to_csv(OUT / f"{pre}units.csv", index=False, encoding="utf-8-sig")
    res.excluded.to_csv(OUT / f"{pre}excluded.csv", index=False, encoding="utf-8-sig")
    (OUT / f"{pre}provenance.json").write_text(json.dumps(_provenance(), indent=2))
    y = cfg.bench_year
    bench = netflix_benchmarks(inputs.fin.loc[y], inputs.total_hours[(y, cfg.include_other)])
    report.plot_boundary(res, bench, OUT / f"{pre}boundary.png", (lo, hi) if len(draws) else None)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


def cmd_robustness(*args: str) -> None:
    from gfb import report
    from gfb.params import VARIANTS
    if "--dry-run" not in args:
        require_prereg()
    cfg = primary_config()
    inputs = load_inputs(need_nflx_panel=True)
    primary = analyze(inputs, cfg)
    t = report.robustness_table(inputs, VARIANTS, primary)
    OUT.mkdir(exist_ok=True)
    t.to_csv(OUT / "robustness.csv", index=False, encoding="utf-8-sig")
    report.jackknife_r(inputs, cfg).to_csv(OUT / "jackknife.csv", encoding="utf-8-sig")
    cov = report.coverage_diagnostic(inputs, cfg)
    (OUT / "coverage.json").write_text(json.dumps(cov, indent=2))
    print(t.to_string()); print(cov)


def cmd_layer2(*args: str) -> None:
    from gfb import report
    if "--dry-run" not in args:
        require_prereg()
    cfg = primary_config()
    inputs = load_inputs()
    res = analyze(inputs, cfg)
    bench = netflix_benchmarks(inputs.fin.loc[cfg.bench_year], inputs.total_hours[(cfg.bench_year, cfg.include_other)])
    t = report.layer2_table(res, bench)
    OUT.mkdir(exist_ok=True)
    t.to_csv(OUT / "layer2.csv", index=False, encoding="utf-8-sig")
    print(t.to_string())


def cmd_strata(*args: str) -> None:
    if "--dry-run" not in args:
        require_prereg()
    cfg = primary_config()
    inputs = load_inputs()
    rows = []
    for st in ("film", "unscripted"):
        res = analyze(inputs, replace(cfg, stratum=st))
        rows.append({"stratum": st, "n_units": len(res.units), "r": res.r[PHI_PRIMARY],
                     "d_star_mid": res.d_star.loc["mid", PHI_PRIMARY], "curve_fallback": res.curve_fallback})
    OUT.mkdir(exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT / "strata.csv", index=False, encoding="utf-8-sig")
    print(pd.DataFrame(rows).to_string())


def cmd_cases() -> None:
    from gfb import report
    from gfb.params import KPDH_PAY_USD, SG_S1_HOURS_28D, SG_S1_PAY_USD
    eng = ingest.load_all(RAW)
    fin = ingest.load_financials(MANUAL / "netflix_financials.csv")
    bench = netflix_benchmarks(fin.loc[2025], ingest.netflix_total_hours(eng, 2025, True))
    top = pd.read_csv(RAW / "top10/all-weeks-global.tsv", sep="	")
    sg4 = top[(top.season_title == "Squid Game: Season 1") & top.cumulative_weeks_in_top_10.between(1, 4)].weekly_hours_viewed.sum()
    kpdh = float(eng[eng.title_en == "KPop Demon Hunters"].hours.sum())
    t = pd.concat([report.case_table(SG_S1_HOURS_28D, SG_S1_PAY_USD, bench).assign(case="Squid Game S1 (28 days)", top10_first4w=sg4)]
                  + [report.case_table(kpdh, p, bench).assign(case=f"KPop Demon Hunters (obs to 2026H1, pay ${p/1e6:.0f}M)")
                     for p in KPDH_PAY_USD], ignore_index=True)
    labels = load_labels()
    panel = korean_panel(eng, labels)
    cp, _ = titles.curve_panel(panel, labels, PRIMARY)
    fit = fit_curve(cp, PRIMARY.curve_family, PRIMARY.sequel_dummy)
    du = titles.decision_units(labels, PRIMARY).merge(labels[["title_id", "release_date"]])
    names = eng[eng.title_id.isin(du.title_id)] if "title_id" in eng else korean_ided(eng)
    rel = dict(zip(names[names.title_id.isin(du.title_id)].title_en, names[names.title_id.isin(du.title_id)].release_date))
    shape = report.early_shape_check(top, fit, rel)
    OUT.mkdir(exist_ok=True)
    t.to_csv(OUT / "cases.csv", index=False, encoding="utf-8-sig")
    shape.to_csv(OUT / "early_shape.csv", index=False, encoding="utf-8-sig")
    print(t.to_string()); print(shape.to_string())


def cmd_field() -> None:
    from gfb import report
    cfg = primary_config()
    res = analyze(load_inputs(), cfg)
    out = {}
    if (MANUAL / "field_d.csv").exists():
        lo, hi = report.d_range(MANUAL / "field_d.csv")
        out["d_range"] = [lo, hi]
        out["field_update"] = report.field_update(res, lo, hi)
    if (MANUAL / "choice.csv").exists():
        out["switching_margin"] = report.switching_margin(MANUAL / "choice.csv")
    OUT.mkdir(exist_ok=True)
    (OUT / "field_update.json").write_text(json.dumps(out, indent=2))
    print(out)


COMMANDS = {"totals": cmd_totals, "universe": cmd_universe, "dart": cmd_dart, "backtest": cmd_backtest, "analyze": cmd_analyze, "robustness": cmd_robustness, "layer2": cmd_layer2, "strata": cmd_strata, "cases": cmd_cases, "field": cmd_field}


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in COMMANDS:
        raise SystemExit(f"usage: python -m gfb.run [{'|'.join(COMMANDS)}]")
    COMMANDS[argv[0]](*argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
