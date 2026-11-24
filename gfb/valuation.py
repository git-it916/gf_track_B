"""Benchmarks, payments, units, relative efficiency r, breakeven d*, 45-cell verdict, producer risk."""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Bench:
    eta_N: float
    h: dict[str, float]
    m: dict[str, float]


def netflix_benchmarks(fin_row: Mapping[str, float], total_hours: float) -> Bench:
    a, oi, rev = fin_row["content_amortization"], fin_row["operating_income"], fin_row["revenue"]
    h = {"low": a / total_hours, "mid": (a + oi) / total_hours, "high": rev / total_hours}
    return Bench(eta_N=total_hours / a, h=h, m={k: v / h["low"] for k, v in h.items()})


COST_COLUMNS = ["cost_id", "title_ids", "amount", "currency", "basis", "amount_low", "amount_high", "grade",
                "source_url", "source_date", "quote", "entered_by"]
_ENUMS = {"currency": {"KRW", "USD"}, "basis": {"payment", "budget"}, "grade": {"A", "B", "C"}}
_GRADE_RANK = {"A": 0, "B": 1, "C": 2}


def _int_or_none(v: str | None, col: str, row: int, errors: list[str]) -> int | None:
    if v is None:
        return None
    if not v.isdigit():
        errors.append(f"row {row}: {col} must be a plain integer, got '{v}'")
        return None
    return int(v)


def _check_row(i: int, r: pd.Series, valid: set[str], errors: list[str]) -> dict:
    row = i + 2
    amt = _int_or_none(r.amount, "amount", row, errors)
    if amt is None and r.amount is None:
        errors.append(f"row {row}: amount missing")
    lo, hi = (_int_or_none(r[c], c, row, errors) for c in ("amount_low", "amount_high"))
    for col, allowed in _ENUMS.items():
        if r[col] not in allowed:
            errors.append(f"row {row}: {col} '{r[col]}' not in {sorted(allowed)}")
    if not r.source_url:
        errors.append(f"row {row}: source_url required")
    ids = [t.strip() for t in str(r.title_ids or "").split(";") if t.strip()]
    unknown = [t for t in ids if t not in valid]
    if not ids or unknown:
        errors.append(f"row {row}: unknown title_ids {unknown or ids}")
    if amt is not None and ((lo is not None and lo > amt) or (hi is not None and hi < amt)):
        errors.append(f"row {row}: amount_low ≤ amount ≤ amount_high violated")
    return {**r.to_dict(), "title_ids": ids, "amount": amt, "amount_low": lo, "amount_high": hi}


def load_costs(path: Path, valid_title_ids: set[str]) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False).replace({"": None})
    if df.empty:
        return pd.DataFrame(columns=COST_COLUMNS)
    errors: list[str] = []
    rows = [_check_row(i, r, valid_title_ids, errors) for i, r in df.iterrows()]
    if errors:
        raise ValueError("; ".join(errors[:20]))
    return pd.DataFrame(rows).reindex(columns=COST_COLUMNS)


def select_costs(costs: pd.DataFrame, grades: tuple[str, ...]) -> pd.DataFrame:
    """Best row per title group: grade A>B>C, then latest source_date; a title may sit in only one group."""
    c = costs[costs.grade.isin(grades)]
    if c.empty:
        return c
    c = c.assign(_grp=c.title_ids.map(lambda t: tuple(sorted(t))), _rank=c.grade.map(_GRADE_RANK),
                 _date=pd.to_datetime(c.source_date))
    best = c.sort_values(["_rank", "_date"], ascending=[True, False]).drop_duplicates("_grp")
    seen: dict[str, tuple] = {}
    for grp in best._grp:
        for t in grp:
            if t in seen and seen[t] != grp:
                raise ValueError(f"title {t} appears in two cost groups: {seen[t]} and {grp}")
            seen[t] = grp
    return best.drop(columns=["_grp", "_rank", "_date"]).sort_values("cost_id").reset_index(drop=True)


def payments_usd(costs: pd.DataFrame, runtime_h: pd.Series, release_year: pd.Series, fx: dict[int, float], phi: float,
                 bound: str = "mid", fx_mode: str = "release_year", cpi: dict[int, float] | None = None) -> pd.Series:
    """Netflix payment P_i in USD per title: amount (or range bound) → USD, ×φ for budget basis, split by runtime."""
    out: dict[str, float] = {}
    for r in costs.itertuples():
        amt = {"low": r.amount_low, "high": r.amount_high}.get(bound)
        amt = float(r.amount if amt is None or pd.isna(amt) else amt)
        rt = runtime_h.reindex(r.title_ids)
        share = rt / rt.sum() if rt.notna().all() and rt.sum() > 0 else pd.Series(1 / len(r.title_ids), index=r.title_ids)
        for t in r.title_ids:
            yr = int(release_year[t])
            usd = amt if r.currency == "USD" else amt / fx[2025 if fx_mode == "fixed_2025" else yr]
            if r.basis == "budget":
                usd *= phi
            if cpi is not None:
                usd *= cpi[2025] / cpi[yr]
            out[t] = out.get(t, 0.0) + usd * float(share[t])
    return pd.Series(out, dtype=float)


def flag_lower_bounds(costs: pd.DataFrame, bounds: pd.Series | None) -> pd.DataFrame:
    """lb_violation: a KRW cost group's amount is below the sum of its titles' DART lower bounds."""
    def viol(r) -> bool:
        if bounds is None or r.currency != "KRW":
            return False
        b = bounds.reindex(r.title_ids).dropna()
        return bool(len(b) and r.amount < b.sum())
    return costs.assign(lb_violation=[viol(r) for r in costs.itertuples()])
