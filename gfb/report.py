"""Report outputs: boundary figure, robustness table, diagnostics, producer-risk table, cases, field update."""
from pathlib import Path

import numpy as np
import pandas as pd


def plot_boundary(result, bench, path: Path, r_band: tuple[float, float] | None = None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from gfb.params import D_GRID, PHI_PRIMARY
    eta_pay = result.r[PHI_PRIMARY] * result.eta_ref
    h = np.linspace(0.05, 0.30, 200)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(h, np.clip(1 / (h * eta_pay * result.discount), 0, 1.2), color="#1f4e79", lw=2, label="break-even d* = 1/(h·η_K)")
    if r_band:
        lo, hi = (r / result.r[PHI_PRIMARY] * eta_pay for r in r_band)
        ax.fill_between(h, np.clip(1 / (h * hi * result.discount), 0, 1.2), np.clip(1 / (h * lo * result.discount), 0, 1.2),
                        color="#1f4e79", alpha=0.15, label="95% bootstrap band")
    for k, v in bench.h.items():
        ax.axvline(v, color="grey", ls=":", lw=1)
        ax.text(v, 1.02, f"h {k}", ha="center", fontsize=8)
    for d in D_GRID:
        ax.axhline(d, color="lightgrey", lw=0.6)
    ax.set(xlim=(0.05, 0.30), ylim=(0, 1.1), xlabel="h ($ value per viewing hour)", ylabel="d (recovery share if producer kept IP)")
    ax.text(0.27, 0.95, "above: keeping IP better\n(hypothesis direction)", ha="right", va="top", fontsize=8)
    ax.text(0.27, 0.05, "below: transfer better", ha="right", va="bottom", fontsize=8)
    ax.legend(loc="center right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def variant_note(res) -> str:
    """Flag rows whose number is not meaningful: infinite horizon under a power-law (no-saturation) fit."""
    if res.cfg.horizon_days is None and not np.isfinite(res.fit.scale):
        return "ill-defined: power-law fit has no finite lifetime (F(∞) mass diverges)"
    return ""


def robustness_table(inputs, variants: dict, primary) -> pd.DataFrame:
    """One row per variant; a failing variant is recorded as 'error: …' instead of stopping the table."""
    from gfb.params import PHI_PRIMARY
    from gfb.run import analyze

    def row(name: str, res) -> dict:
        note = variant_note(res)
        if note:  # number not meaningful: leave the cells blank rather than print a misleading value
            return {"variant": name, "n_units": len(res.units), "r": np.nan, "d_star_mid": np.nan, "count45": np.nan,
                    "verdict": "ill_defined", "same_verdict": False, "note": note}
        return {"variant": name, "n_units": len(res.units), "r": res.r[PHI_PRIMARY], "d_star_mid": res.d_star.loc["mid", PHI_PRIMARY],
                "count45": res.count45, "verdict": res.verdict, "same_verdict": res.verdict == primary.verdict, "note": note}

    rows = [row("primary", primary)]
    for name, cfg in variants.items():
        try:
            rows.append(row(name, analyze(inputs, cfg)))
        except Exception as ex:  # record and continue: one bad variant must not hide the others
            rows.append({"variant": name, "n_units": 0, "r": np.nan, "d_star_mid": np.nan, "count45": 0,
                         "verdict": f"error: {type(ex).__name__}: {ex}"[:200], "same_verdict": False, "note": ""})
    t = pd.DataFrame(rows)
    return t.astype({"same_verdict": bool})


def jackknife_r(inputs, cfg) -> pd.Series:
    """Leave-one-unit-out r (curve held fixed)."""
    from gfb.params import PHI_PRIMARY
    from gfb.run import analyze
    res = analyze(inputs, cfg)
    u = res.units.set_index("unit_id")
    if cfg.aggregation == "mean_of_ratios":
        ratios = u.hours / u.pay
        return pd.Series({k: ratios.drop(k).mean() / res.eta_ref for k in u.index})
    H, P = u.hours.sum(), u.pay.sum()
    return pd.Series({k: (H - u.hours[k]) / (P - u.pay[k]) / res.eta_ref for k in u.index}, name=f"r_phi{PHI_PRIMARY}")


def coverage_diagnostic(inputs, cfg) -> dict:
    """Do units with a reported cost differ in lifetime hours from units without one? (cost-reporting selection)"""
    from scipy.stats import mannwhitneyu
    from gfb import titles
    from gfb.run import _hours, analyze
    res = analyze(inputs, cfg)
    du = titles.decision_units(inputs.labels, cfg)
    hours, _ = _hours(inputs, cfg, du, res.fit)
    unit_h = du.assign(h=du.title_id.map(hours)).groupby("unit_id").h.sum()
    with_c = unit_h[unit_h.index.isin(res.units.unit_id)]
    without = unit_h[~unit_h.index.isin(res.units.unit_id)]
    p = float(mannwhitneyu(with_c, without).pvalue) if len(with_c) and len(without) else float("nan")
    ratio = float(with_c.median() / without.median()) if len(with_c) and len(without) else float("nan")
    return {"median_ratio": ratio, "p_value": p, "n_with": int(len(with_c)), "n_without": int(len(without)),
            "median_hours_with": float(with_c.median()) if len(with_c) else float("nan"),
            "median_hours_without": float(without.median()) if len(without) else float("nan")}


def layer2_table(result, bench) -> pd.DataFrame:
    """Producer-side risk at h=mid, φ=PHI_PRIMARY over the d grid; cost-weighted (primary) and equal-weighted."""
    from gfb.params import CRRA_W, D_GRID, PHI_PRIMARY
    from gfb.valuation import breakeven_crra, producer_risk
    u = result.units
    v = (bench.h["mid"] * u.hours / u.pay).to_numpy()
    pay = u.pay.to_numpy()
    rows = []
    for d in D_GRID:
        risk = producer_risk(v, d, PHI_PRIMARY, weights=pay)
        x = d * PHI_PRIMARY * v
        gam = {f"gamma_star_w{w}": breakeven_crra(x, PHI_PRIMARY, w, weights=pay) for w in CRRA_W}
        rows.append({"d": d, **risk, **gam})
    return pd.DataFrame(rows)


def case_table(hours: float, pay_usd: float, bench) -> pd.DataFrame:
    """Single-title check: d* = 1/(h·η_pay) per h and how many of the 15 (d, φ) cells are positive (payment basis)."""
    from gfb.params import D_GRID, H_KEYS, PHI_GRID
    eta = hours / pay_usd
    rows = []
    for k in H_KEYS:
        he = bench.h[k] * eta
        rows.append({"h": k, "h_eta": he, "d_star": 1 / he,
                     "positive_cells_of_15": sum(d * he > 1 + 1e-12 for d in D_GRID for _ in PHI_GRID)})
    return pd.DataFrame(rows)


def early_shape_check(top10: pd.DataFrame, fit, releases: dict) -> pd.DataFrame:
    """Shape check only: share of week 1 in the first 4 Top-10 weeks, observed vs. fitted curve."""
    rows = []
    for title, rel in releases.items():
        g = top10[top10.season_title == title].sort_values("week")
        g = g[g.cumulative_weeks_in_top_10.isin([1, 2, 3, 4])]
        if g.cumulative_weeks_in_top_10.tolist() != [1, 2, 3, 4]:
            continue
        d1 = (pd.Timestamp(g.week.iloc[0]) - pd.Timestamp(rel)).days + 1
        F = fit.cdf(np.array([float(d1), float(d1 + 21)]))
        rows.append({"season_title": title, "d1": d1, "obs_share": g.weekly_hours_viewed.iloc[0] / g.weekly_hours_viewed.sum(),
                     "fit_share": F[0] / F[1]})
    return pd.DataFrame(rows, columns=["season_title", "d1", "obs_share", "fit_share"])


def field_update(result, d_lo: float, d_hi: float) -> dict:
    """Field-conditioned view (verdict unchanged): positive cells among grid d inside [d_lo, d_hi]; d* vs the range."""
    from gfb.params import PHI_PRIMARY
    g = result.grid[(result.grid.d >= d_lo - 1e-12) & (result.grid.d <= d_hi + 1e-12)]
    pos = {}
    for h, ds in result.d_star[PHI_PRIMARY].items():
        pos[h] = "below" if ds < d_lo else "above" if ds > d_hi else "inside"
    return {"cells_in_range": int(len(g)), "positive_in_range": int(g.positive.sum()),
            "share_positive": float(g.positive.mean()) if len(g) else float("nan"), "d_star_position": pos}


def d_range(field_csv: Path) -> tuple[float, float]:
    df = pd.read_csv(field_csv)
    lo, hi = float(df.d_min.median()), float(df.d_max.median())
    if not (0 <= lo <= hi <= 1):
        raise ValueError(f"d range out of [0,1] or inverted: {lo}, {hi}")
    return lo, hi


def switching_margin(choice_csv: Path) -> dict:
    """Per respondent: first margin choosing 'transfer'; respondents who switch back to 'keep' are non-monotone."""
    df = pd.read_csv(choice_csv).sort_values(["respondent_id", "margin"])
    sw, bad, never = [], 0, 0
    for _, g in df.groupby("respondent_id"):
        t = (g.choice == "transfer").to_numpy()
        if not t.any():
            never += 1  # right-censored above the largest margin offered
            sw.append(float("inf"))
            continue
        first = int(t.argmax())
        if not t[first:].all():
            bad += 1
            continue
        sw.append(float(g.margin.iloc[first]))
    s = pd.Series(sw, dtype=float)
    return {"median": float(s.median()) if len(s) else float("nan"),
            "share_le_10pct": float((s <= 0.10 + 1e-12).mean()) if len(s) else float("nan"),
            "n": int(np.isfinite(s).sum()), "non_monotone": bad, "n_never": never}
