"""EXPLORATORY E1 (not pre-registered; design §13): impute missing costs to use all ① decision units.

Imputed payment = unit runtime hours × (USD paid per runtime hour among the 9 costed units), at its Q1 / median / Q3.
The primary result is unchanged; this only shows what the full 2023–2025 sample would say under that assumption.
Run: python -X utf8 scripts/explore_e1_imputed_costs.py
"""
import json

import pandas as pd

from gfb import titles
from gfb.params import D_GRID, PHI_GRID, PHI_PRIMARY, PRIMARY, REJECT_MAX, SUPPORT_MIN
from gfb.run import OUT, _eta_ref, _hours, _payments, analyze, load_inputs
from gfb.valuation import breakeven_d, grid_45, verdict


def r_needed(m: dict[str, float], cells: int, discount: float = 1.0) -> float:
    """r a (φ-invariant) sample must exceed to get at least `cells` positive cells of 45."""
    t = sorted(1 / (d * m[h] * discount) for h in m for d in D_GRID)
    return t[-(-cells // len(PHI_GRID)) - 1]


def tipping(unit: pd.DataFrame, eta: float, m: dict[str, float], median_rate: float) -> dict:
    """Total payment X of the cost-missing units at which the 36-unit r crosses each threshold (reviewer framing)."""
    known, miss = unit[unit.pay.notna()], unit[unit.pay.isna()]
    x_med = float((miss.runtime * median_rate).sum())
    targets = {"cell_mid_d0.6": 1 / (0.6 * m["mid"]), "leave_reject": r_needed(m, REJECT_MAX + 1),
               "support": r_needed(m, SUPPORT_MIN)}
    out = {"n_missing": int(len(miss)), "missing_runtime_h": float(miss.runtime.sum()), "x_at_median_usd": x_med}
    for k, r in targets.items():
        x = float(unit.hours.sum() / (r * eta) - known.pay.sum())
        out[k] = {"r": r, "x_usd": x, "vs_median": x / x_med - 1, "usd_per_runtime_hour": x / float(miss.runtime.sum())}
    return out


def main() -> None:
    inputs = load_inputs()
    res = analyze(inputs, PRIMARY)
    du = titles.decision_units(inputs.labels, PRIMARY)
    hours, _ = _hours(inputs, PRIMARY, du, res.fit)
    pay, _ = _payments(inputs, PRIMARY, PHI_PRIMARY)
    eta, m = _eta_ref(inputs, PRIMARY)
    rt = inputs.runtime_h
    unit = du.assign(h=du.title_id.map(hours), p=du.title_id.map(pay), rt=du.title_id.map(rt)).groupby("unit_id").agg(
        hours=("h", "sum"), pay=("p", lambda s: s.sum(min_count=len(s))), runtime=("rt", "sum"))
    known = unit.dropna(subset=["pay"])
    per_hour = known.pay / known.runtime
    out = {"n_costed": int(len(known)), "n_total": int(len(unit)),
           "usd_per_runtime_hour": {q: float(per_hour.quantile(x)) for q, x in (("q1", .25), ("median", .5), ("q3", .75))},
           "scenarios": {}}
    for q, rate in out["usd_per_runtime_hour"].items():
        p = unit.pay.fillna(unit.runtime * rate)
        r = float(unit.hours.sum() / p.sum() / eta)
        r_imp = float(unit.hours[unit.pay.isna()].sum() / p[unit.pay.isna()].sum() / eta)
        g = grid_45({phi: r for phi in PHI_GRID}, m)
        out["scenarios"][q] = {"r_all36": r, "r_imputed_only": r_imp, "count45": int(g.positive.sum()),
                               "verdict_if_this_were_primary": verdict(int(g.positive.sum()), len(unit)),
                               "d_star": {h: breakeven_d(r, m[h]) for h in m}}
    for cells in (REJECT_MAX + 1, SUPPORT_MIN):  # self-check: the threshold is exactly where the 45-cell count steps up
        r0, count = r_needed(m, cells), lambda r: int(grid_45({phi: r for phi in PHI_GRID}, m).positive.sum())
        assert count(r0 * (1 - 1e-9)) < cells <= count(r0 * (1 + 1e-9)), cells
    out["tipping"] = tipping(unit, eta, m, out["usd_per_runtime_hour"]["median"])
    OUT.mkdir(exist_ok=True)
    (OUT / "e1_imputed_costs.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
