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


def build_units(seasons: pd.DataFrame, hours: pd.Series, pay: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Aggregate seasons to decision units; a unit with any season lacking cost (or hours) is excluded whole."""
    s = seasons.assign(hours=seasons.title_id.map(hours), pay=seasons.title_id.map(pay))
    units, excl = [], []
    for uid, g in s.groupby("unit_id", sort=True):
        if g.pay.isna().any():
            excl.append((uid, "missing_cost"))
        elif g.hours.isna().any():
            excl.append((uid, "missing_hours"))
        else:
            units.append((uid, float(g.hours.sum()), float(g.pay.sum()), len(g)))
    return (pd.DataFrame(units, columns=["unit_id", "hours", "pay", "n_seasons"]),
            pd.DataFrame(excl, columns=["unit_id", "reason"]))


def relative_efficiency(units: pd.DataFrame, eta_ref: float, aggregation: str = "ratio_of_sums") -> float:
    if aggregation == "mean_of_ratios":
        return float((units.hours / units.pay).mean() / eta_ref)
    return float(units.hours.sum() / units.pay.sum() / eta_ref)


def breakeven_d(r: float, m: float, discount: float = 1.0) -> float:
    return 1.0 / (m * r * discount)


def grid_45(r_by_phi: dict[float, float], m: dict[str, float], discount: float = 1.0) -> pd.DataFrame:
    from gfb.params import D_GRID, H_KEYS
    rows = [(h, d, phi, d * m[h] * r_by_phi[phi] * discount - 1.0) for h in H_KEYS for d in D_GRID for phi in r_by_phi]
    g = pd.DataFrame(rows, columns=["h", "d", "phi", "value"])
    return g.assign(positive=g.value > 1e-12)


def verdict(n_positive: int, n_units: int) -> str:
    from gfb.params import MIN_UNITS_FOR_VERDICT, REJECT_MAX, SUPPORT_MIN
    if n_units < MIN_UNITS_FOR_VERDICT:
        return "underpowered"
    return "support" if n_positive >= SUPPORT_MIN else "reject" if n_positive <= REJECT_MAX else "depends"


def producer_risk(v: np.ndarray, d: float, phi: float, weights: np.ndarray | None = None) -> dict:
    """Keep-IP outcome per unit of producer cost x = d·φ·v; loss probability and expected shortfall (plain and weighted)."""
    x = d * phi * np.asarray(v, float)
    w = np.ones_like(x) if weights is None else np.asarray(weights, float)
    loss, short = (x < 1).astype(float), np.maximum(0.0, 1 - x)
    return {"p_loss": float(loss.mean()), "p_loss_w": float((w * loss).sum() / w.sum()),
            "es": float(short.mean()), "es_w": float((w * short).sum() / w.sum())}


def _crra(c: np.ndarray, g: float) -> np.ndarray:
    return np.log(c) if abs(g - 1) < 1e-9 else c ** (1 - g) / (1 - g)


def breakeven_crra(x: np.ndarray, sure: float, w: float, weights: np.ndarray | None = None, gamma_max: float = 50.0) -> float:
    """γ* at which a CRRA producer with wealth K/w is indifferent between keeping IP (x) and the sure payment."""
    from scipy.optimize import brentq
    x = np.asarray(x, float)
    p = np.full(len(x), 1 / len(x)) if weights is None else np.asarray(weights, float) / np.sum(weights)
    if (p * x).sum() <= sure:
        return 0.0
    w0 = 1 / w
    keep, safe = w0 - 1 + x, w0 - 1 + sure
    if keep.min() <= 0:
        raise ValueError("final wealth ≤ 0 under keep-IP; w too large")
    scale = safe  # normalise wealth so utilities stay finite for large γ

    def diff(g: float) -> float:
        return float((p * _crra(keep / scale, g)).sum() - _crra(np.array([1.0]), g)[0])

    lo, hi = 1e-6, gamma_max
    if diff(lo) * diff(hi) > 0:
        return float("inf")
    return float(brentq(diff, lo, hi))
