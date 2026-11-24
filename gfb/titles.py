"""Korean title universe: ids, panel, wiki pre-labels, label template/validation, sample selection."""
import glob
import os
import re
from pathlib import Path

import pandas as pd

from gfb.params import AS_OF_PERIOD, CURVE_MIN_RELEASE, PERIOD_ORDER, PERIODS, STRATUM_MIN_TITLES

HANGUL = re.compile(r"[가-힣]")
_SUFFIX = re.compile(r":\s*(season \d+|limited series)(:.*)?$", re.I)
LABEL_ENUMS: dict[str, set[str]] = {
    "stratum": {"scripted_series", "film", "unscripted", "docu", "companion"},
    "contract_type": {"1", "2", "3", "X"},
    "contract_grade": {"A", "B", "C"},
    "release_pattern": {"binge", "batch", "weekly", "split"},
}
AUTO_COLS = ["title_id", "title_en", "title_ko", "kind", "release_date", "hours_total", "wiki_section", "contract_guess"]
HUMAN_COLS = ["stratum", "contract_type", "contract_grade", "contract_source", "franchise_id", "season_no",
              "release_pattern", "producer", "producer_corp_code", "notes"]


def base_title(title_en: str) -> str:
    s = _SUFFIX.sub("", str(title_en).replace("’", "'").strip())
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _key(release: pd.Timestamp, title_en: str) -> str:
    return f"{release:%Y%m%d}_{base_title(title_en)[:16]}"


def _resolve_kind(g: pd.DataFrame) -> str:
    known = g.kind[g.kind.isin(["tv", "film"])]
    if not known.empty:
        return known.mode().iloc[0]
    return "tv" if _SUFFIX.search(str(g.title_en.iloc[0])) else "film"


def assign_title_ids(rows: pd.DataFrame, crosswalk: pd.DataFrame | None) -> pd.DataFrame:
    ids = [_key(r, t) for r, t in zip(rows.release_date, rows.title_en)]
    out = rows.assign(title_id=ids)
    if crosswalk is not None and not crosswalk.empty:
        cw = dict(zip(crosswalk.title, crosswalk.title_id))
        out = out.assign(title_id=[cw.get(t, i) for t, i in zip(out.title, out.title_id)])
    kinds = out.groupby("title_id").apply(_resolve_kind, include_groups=False)
    return out.assign(kind_resolved=out.title_id.map(kinds))


def korean_rows(eng: pd.DataFrame, include: pd.DataFrame | None = None) -> pd.DataFrame:
    base = eng[~eng.is_other & eng.release_date.notna()]
    hangul = base.title.str.contains(HANGUL)
    if include is None or include.empty:
        return base[hangul]
    inc = set(zip(include.title, pd.to_datetime(include.release_date)))
    return base[hangul | pd.Series([(t, r) in inc for t, r in zip(base.title_en, base.release_date)], index=base.index)]


def suspect_splits(ided: pd.DataFrame) -> pd.DataFrame:
    g = ided.groupby("release_date").title_id.nunique()
    multi = g[g > 1].index
    return ided[ided.release_date.isin(multi)].drop_duplicates("title_id")[["release_date", "title_id", "title"]]


def exposure(release: pd.Timestamp, period: str) -> tuple[float, float]:
    p0, p1 = map(pd.Timestamp, PERIODS[period])
    if p1 < release:
        raise ValueError(f"release {release.date()} after {period}")
    return float(max(0, (p0 - release).days)), float((p1 - release).days + 1)


def build_panel(ided: pd.DataFrame, as_of_period: str = AS_OF_PERIOD) -> pd.DataFrame:
    """One row per (title_id, period) from release through as_of; periods absent from reports get 0 hours."""
    dup = ided.groupby(["title_id", "period"]).size()
    if (dup > 1).any():
        raise ValueError(f"duplicate (title_id, period) rows: {list(dup[dup > 1].index)[:10]}")
    late = ided[ided.release_date > pd.to_datetime(ided.period.map(lambda p: PERIODS[p][1]))]
    if not late.empty:
        raise ValueError(f"release after period end: {late.title.tolist()[:10]}")
    hours = ided.set_index(["title_id", "period"]).hours
    periods = PERIOD_ORDER[: PERIOD_ORDER.index(as_of_period) + 1]
    rows = []
    for tid, rel in ided.groupby("title_id").release_date.first().items():
        for p in periods:
            if pd.Timestamp(PERIODS[p][1]) < rel:
                continue
            a, b = exposure(rel, p)
            rows.append((tid, p, rel, a, b, float(hours.get((tid, p), 0.0))))
    return pd.DataFrame(rows, columns=["title_id", "period", "release_date", "t_start", "t_end", "hours"])


def gaps(panel: pd.DataFrame) -> pd.DataFrame:
    out = []
    for tid, g in panel.groupby("title_id", sort=False):
        pos = g.hours.to_numpy() > 0
        if pos.any():
            first, last = pos.argmax(), len(pos) - 1 - pos[::-1].argmax()
            miss = g.period.to_numpy()[first:last + 1][~pos[first:last + 1]]
            if len(miss):
                out.append((tid, ",".join(miss)))
    return pd.DataFrame(out, columns=["title_id", "missing_periods"])


def runtime_by_title(ided: pd.DataFrame) -> pd.Series:
    return ided.groupby("title_id").runtime_h.max()


def universe(ided: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    first = ided.sort_values("period").groupby("title_id").agg(
        title_en=("title_en", "last"), title_ko=("title_orig", "last"), kind=("kind_resolved", "first"),
        release_date=("release_date", "first"))
    agg = panel.groupby("title_id").agg(n_periods=("hours", lambda h: int((h > 0).sum())), hours_total=("hours", "sum"))
    return first.join(agg).reset_index()


def _wiki_rows(path: str) -> list[dict]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(open(path, encoding="utf-8").read(), "lxml")
    rows = []
    for tbl in soup.select("table.wikitable"):
        near = tbl.find_previous(["h2", "h3", "h4"])
        near = near.get_text(" ", strip=True) if near else ""
        h2 = tbl.find_previous("h2")
        h2 = h2.get_text(" ", strip=True) if h2 else ""
        trs = tbl.select("tr")
        hdr = [c.get_text(" ", strip=True).lower() for c in trs[0].find_all(["th", "td"])] if trs else []
        li = next((i for i, h in enumerate(hdr) if h.startswith("language")), None)
        for tr in trs[1:]:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if not cells:
                continue
            lang = li is not None and li < len(cells) and "Korean" in cells[li]
            if near.startswith("Korean") or lang:
                rows.append({"key": base_title(cells[0])[:16], "wiki_section": h2, "wiki_title": cells[0]})
    return rows


def wiki_sections(wiki_dir: Path) -> pd.DataFrame:
    """Korean rows: nearest heading is Korean, or the row's Language cell says Korean (not 'two nearest')."""
    rows = [r for p in sorted(glob.glob(os.path.join(wiki_dir, "*.html"))) for r in _wiki_rows(p)]
    df = pd.DataFrame(rows, columns=["key", "wiki_section", "wiki_title"])
    return df.groupby("key", as_index=False).agg(wiki_section=("wiki_section", lambda s: "; ".join(sorted(set(s)))),
                                                 wiki_title=("wiki_title", "first"))


def latin_korean_candidates(eng: pd.DataFrame, wiki: pd.DataFrame, include: pd.DataFrame | None) -> pd.DataFrame:
    base = eng[~eng.is_other & eng.release_date.notna() & ~eng.title.str.contains(HANGUL)]
    hit = base[base.title_en.map(lambda t: base_title(t)[:16]).isin(set(wiki.key))]
    if include is not None and not include.empty:
        inc = set(zip(include.title, pd.to_datetime(include.release_date)))
        hit = hit[[(t, r) not in inc for t, r in zip(hit.title_en, hit.release_date)]]
    return hit.groupby(["title_en", "release_date"], as_index=False).agg(periods=("period", "nunique"), hours=("hours", "sum"))


def label_template(uni: pd.DataFrame, wiki: pd.DataFrame, existing: pd.DataFrame | None) -> pd.DataFrame:
    sec = dict(zip(wiki.key, wiki.wiki_section))
    auto = uni.assign(wiki_section=uni.title_en.map(lambda t: sec.get(base_title(t)[:16])))
    auto = auto.assign(contract_guess=auto.wiki_section.notna().map({True: "1?", False: "2/3?"}))[AUTO_COLS]
    human = pd.DataFrame(columns=["title_id", *HUMAN_COLS])
    if existing is not None and not existing.empty:
        human = existing[["title_id", *[c for c in HUMAN_COLS if c in existing.columns]]]
    out = auto.merge(human, on="title_id", how="left")
    return out.reindex(columns=AUTO_COLS + HUMAN_COLS)


def load_labels(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False).replace({"": None})
    errors = []
    for i, r in df.iterrows():
        for col, allowed in LABEL_ENUMS.items():
            v = r.get(col)
            if v is not None and v not in allowed:
                errors.append(f"row {i + 2}: {col} '{v}' not in {sorted(allowed)}")
        if r.get("contract_type") is not None and r.get("contract_source") is None:
            errors.append(f"row {i + 2}: contract_source required when contract_type is set")
    if errors:
        raise ValueError("; ".join(errors[:20]))
    out = df.assign(release_date=pd.to_datetime(df.release_date))
    if "season_no" in out:
        out = out.assign(season_no=pd.to_numeric(out.season_no).astype("Int64"))
    return out


def decision_units(labels: pd.DataFrame, cfg) -> pd.DataFrame:
    """Seasons in the window under contract ①; franchise unit starts at its first ① season (any year)."""
    lab = labels.assign(franchise_id=labels.franchise_id.fillna(labels.title_id))
    orig = lab[lab.contract_type == "1"]
    first = orig.groupby("franchise_id").release_date.min()
    lo, hi = map(pd.Timestamp, cfg.release_window)
    s = orig[(orig.stratum == cfg.stratum) & (orig.release_date >= lo) & (orig.release_date <= hi)]
    if cfg.first_original_in_window:
        s = s[s.franchise_id.map(first) >= lo]
    unit = s.franchise_id if cfg.unit == "franchise" else s.title_id
    return pd.DataFrame({"title_id": s.title_id.to_numpy(), "unit_id": unit.to_numpy()})


def _drop_trailing_zeros(panel: pd.DataFrame, ids: set[str]) -> pd.DataFrame:
    keep = []
    for tid, g in panel.groupby("title_id", sort=False):
        if tid in ids and (g.hours > 0).any():
            last = g.index[(g.hours > 0).to_numpy()][-1]
            g = g.loc[:last]
        keep.append(g)
    return pd.concat(keep) if keep else panel


def curve_panel(panel: pd.DataFrame, labels: pd.DataFrame, cfg) -> tuple[pd.DataFrame, bool]:
    from dataclasses import replace
    types = {"1"} if cfg.curve_sample == "original" else {"1", "2", "3"}
    ok = labels[(labels.stratum == cfg.stratum) & (labels.release_date >= CURVE_MIN_RELEASE)
                & (labels.release_pattern != "split") & labels.contract_type.isin(types)]
    cp = panel[panel.title_id.isin(ok.title_id)]
    if cfg.curve_sample != "original":
        cp = _drop_trailing_zeros(cp, set(ok.title_id[ok.contract_type != "1"]))
    n_ok = int((cp[cp.hours > 0].groupby("title_id").size() >= 2).sum())
    if n_ok < STRATUM_MIN_TITLES and cfg.stratum != "scripted_series":
        return curve_panel(panel, labels, replace(cfg, stratum="scripted_series"))[0], True
    return cp, False


def netflix_tv_panel(eng: pd.DataFrame, crosswalk: pd.DataFrame | None) -> pd.DataFrame:
    rows = eng[~eng.is_other & (eng.release_date >= CURVE_MIN_RELEASE)]
    ided = assign_title_ids(rows, crosswalk)
    ided = ided[ided.kind_resolved == "tv"]
    # ponytail: same-name titles collapsing onto one id within a period are summed (Netflix-wide shape only)
    agg = ided.groupby(["title_id", "period"], as_index=False).agg(hours=("hours", "sum"), release_date=("release_date", "first"),
                                                                   title=("title", "first"))
    panel = build_panel(agg)
    return _drop_trailing_zeros(panel, set(panel.title_id))  # delisted titles are right-censored, not zero viewing
