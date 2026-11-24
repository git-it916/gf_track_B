"""Raw-data loaders: Netflix engagement reports, totals, financials, FX, CPI."""
import datetime as dt
import hashlib
import json
from pathlib import Path

import openpyxl
import pandas as pd

from gfb.params import OTHER_FOOTNOTE_HOURS, PERIOD_ORDER

REPORT_COLUMNS = ["period", "kind", "title", "title_en", "title_orig", "available_globally",
                  "release_date", "hours", "runtime_h", "views", "is_other"]
SHEET_KIND = {"Engagement": "mixed", "TV": "tv", "Shows": "tv", "Film": "film", "Movies": "film"}
OTHER_TITLES = {"Other Shows", "Other Movies"}


def _date(v) -> pd.Timestamp:
    if isinstance(v, (dt.datetime, dt.date)):
        return pd.Timestamp(v)
    if isinstance(v, str) and len(v.strip()) == 10 and v.strip()[4] == "-":
        return pd.Timestamp(v.strip())
    return pd.NaT


def _runtime(v) -> float:
    if not isinstance(v, str) or ":" not in v:
        return float("nan")
    h, m = v.rstrip("*").split(":")[:2]
    return int(h) + int(m) / 60


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else float("nan")


def _globally(v) -> bool | None:
    return {"Yes": True, "No": False}.get(v)


def _sheet_rows(ws) -> list[dict]:
    rows = list(ws.iter_rows(values_only=True))
    h_idx = next(i for i, r in enumerate(rows) if r and next((c for c in r if c is not None), None) == "Title")
    c0 = next(i for i, c in enumerate(rows[h_idx]) if c is not None)
    hdr = [c for c in rows[h_idx][c0:] if c is not None]
    out = []
    for r in rows[h_idx + 1:]:
        rec = dict(zip(hdr, (r or ())[c0:c0 + len(hdr)]))
        if isinstance(rec.get("Hours Viewed"), (int, float)) and rec.get("Title") is not None:
            out.append(rec)
    return out


def load_report(path: Path, period: str) -> pd.DataFrame:
    """One engagement report → long table; dates are parsed per file (mixed types across files)."""
    wb = openpyxl.load_workbook(path, read_only=True)
    recs = []
    for ws in wb.worksheets:
        if ws.title not in SHEET_KIND:
            raise ValueError(f"unknown sheet {ws.title} in {Path(path).name}")
        for r in _sheet_rows(ws):
            title = str(r["Title"])
            en, _, orig = title.partition(" // ")
            recs.append({"period": period, "kind": SHEET_KIND[ws.title], "title": title, "title_en": en,
                         "title_orig": orig if orig else None, "available_globally": _globally(r.get("Available Globally?")),
                         "release_date": _date(r.get("Release Date")), "hours": int(r["Hours Viewed"]),
                         "runtime_h": _runtime(r.get("Runtime")), "views": _num(r.get("Views")),
                         "is_other": title in OTHER_TITLES})
    wb.close()
    df = pd.DataFrame(recs, columns=REPORT_COLUMNS)
    return df.assign(release_date=pd.to_datetime(df.release_date))


def load_all(raw_dir: Path) -> pd.DataFrame:
    paths = [Path(raw_dir) / "engagement" / f"engagement_{p}.xlsx" for p in PERIOD_ORDER]
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError(f"missing engagement reports: {missing}")
    return pd.concat([load_report(p, per) for p, per in zip(paths, PERIOD_ORDER)], ignore_index=True)


def netflix_total_hours(eng: pd.DataFrame, year: int, include_other: bool) -> float:
    """H_N for a fiscal year: both halves; Other rows from file, else from footnote, else error."""
    total = 0.0
    for period in (f"{year}H1", f"{year}H2"):
        rows = eng[eng.period == period]
        if rows.empty:
            raise ValueError(f"no rows for {period}")
        total += rows.loc[~rows.is_other, "hours"].sum()
        if not include_other:
            continue
        if rows.is_other.any():
            total += rows.loc[rows.is_other, "hours"].sum()
        elif period in OTHER_FOOTNOTE_HOURS:
            total += OTHER_FOOTNOTE_HOURS[period]
        else:
            raise ValueError(f"Other hours unknown for {period}")
    return float(total)


def load_financials(path: Path) -> pd.DataFrame:
    return pd.read_csv(path).set_index("year")[["revenue", "content_amortization", "operating_income"]]


def fx_annual(path: Path) -> dict[int, float]:
    rates = json.loads(Path(path).read_text(encoding="utf-8"))["rates"]
    s = pd.Series({pd.Timestamp(d): v["KRW"] for d, v in rates.items()})
    return {int(y): float(v) for y, v in s.groupby(s.index.year).mean().items()}


def load_cpi(path: Path) -> dict[int, float]:
    df = pd.read_csv(path)
    return {int(y): float(c) for y, c in zip(df.year, df.cpi)}


def fetch_missing(manifest: Path, raw_dir: Path) -> list[str]:
    """Download manifest files that are absent; warn on hash mismatch for stable sources only."""
    import requests
    got = []
    for row in pd.read_csv(manifest).itertuples():
        dest = Path(raw_dir) / row.path
        if not dest.exists():
            r = requests.get(row.url, timeout=60, headers={"User-Agent": "gf-track-b-research/0.1"})
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(r.content)
            got.append(row.path)
        if row.path.startswith(("engagement/", "wiki/")) and hashlib.sha256(dest.read_bytes()).hexdigest() != row.sha256:
            print(f"warning: hash mismatch {row.path}")
    return got
