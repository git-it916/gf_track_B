import pytest
from gfb.valuation import netflix_benchmarks


def test_benchmarks_identity():
    b = netflix_benchmarks({"revenue": 45.0, "content_amortization": 15.0, "operating_income": 12.0}, total_hours=180.0)
    assert b.eta_N == pytest.approx(12.0)
    assert b.h["low"] * b.eta_N == pytest.approx(1.0)
    assert b.m == pytest.approx({"low": 1.0, "mid": 1.8, "high": 3.0})


import pandas as pd
from gfb.valuation import load_costs, select_costs, payments_usd

HDR = "cost_id,title_ids,amount,currency,basis,amount_low,amount_high,grade,source_url,source_date,quote,entered_by\n"


def _costs(tmp_path, body, ids=("A", "B", "C")):
    p = tmp_path / "c.csv"; p.write_text(HDR + body, encoding="utf-8")
    return load_costs(p, set(ids))


def test_load_costs_rejects_unit_suffix_and_commas(tmp_path):
    for bad in ("253억", '"25,300,000,000"'):
        with pytest.raises(ValueError, match=r"row 2.*amount"):
            _costs(tmp_path, f"c1,A,{bad},KRW,payment,,,C,http://x,2024-01-01,q,me\n")


def test_load_costs_requires_source_basis_and_known_title(tmp_path):
    with pytest.raises(ValueError, match="source_url"):
        _costs(tmp_path, "c1,A,100,KRW,payment,,,C,,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="basis"):
        _costs(tmp_path, "c1,A,100,KRW,,,,C,http://x,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="Z"):
        _costs(tmp_path, "c1,Z,100,KRW,payment,,,C,http://x,2024-01-01,q,me\n")


def test_load_costs_range_must_bracket_amount(tmp_path):
    with pytest.raises(ValueError, match="amount_low"):
        _costs(tmp_path, "c1,A,100,KRW,payment,150,200,C,http://x,2024-01-01,q,me\n")


def test_select_costs_prefers_grade_then_date(tmp_path):
    c = _costs(tmp_path, "c1,A,100,KRW,payment,,,C,http://x,2024-05-01,q,me\n"
                         "c2,A,200,KRW,payment,,,B,http://y,2023-01-01,q,me\n"
                         "c3,A,300,KRW,payment,,,B,http://z,2024-01-01,q,me\n")
    assert select_costs(c, ("A", "B", "C")).cost_id.tolist() == ["c3"]
    assert select_costs(c, ("C",)).cost_id.tolist() == ["c1"]


def test_select_costs_rejects_title_in_two_groups(tmp_path):
    c = _costs(tmp_path, "c1,A;B,100,KRW,payment,,,C,http://x,2024-01-01,q,me\nc2,A,50,KRW,payment,,,C,http://y,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="A"):
        select_costs(c, ("A", "B", "C"))


def test_payments_usd_fx_basis_allocation_and_bounds(tmp_path):
    c = select_costs(_costs(tmp_path, "c1,A,13000000000,KRW,payment,12000000000,14000000000,C,http://x,2024-01-01,q,me\n"
                                      "c2,B;C,26000000000,KRW,budget,,,C,http://y,2024-01-01,q,me\n"), ("C",))
    rt, yr, fx = pd.Series({"A": 1.0, "B": 6.0, "C": 2.0}), pd.Series({"A": 2023, "B": 2023, "C": 2023}), {2023: 1300.0, 2025: 1400.0}
    p = payments_usd(c, rt, yr, fx, phi=1.1)
    assert p.to_dict() == pytest.approx({"A": 10_000_000, "B": 16_500_000, "C": 5_500_000})
    assert payments_usd(c, rt, yr, fx, 1.1, bound="low")["A"] == pytest.approx(12e9 / 1300)
    assert payments_usd(c, rt, yr, fx, 1.1, fx_mode="fixed_2025")["A"] == pytest.approx(13e9 / 1400)
    assert payments_usd(c, rt, yr, fx, 1.1, cpi={2023: 300.0, 2025: 330.0})["A"] == pytest.approx(13e9 / 1300 * 1.1)


def test_flag_lower_bounds(tmp_path):
    from gfb.valuation import flag_lower_bounds
    c = _costs(tmp_path, "c1,A,5000000000,KRW,payment,,,C,http://x,2024-01-01,q,me\n"
                         "c2,B,90000000000,KRW,payment,,,C,http://y,2024-01-01,q,me\n")
    f = flag_lower_bounds(c, pd.Series({"A": 7_500_000_000.0})).set_index("cost_id")
    assert f.loc["c1", "lb_violation"] and not f.loc["c2", "lb_violation"]


import numpy as np
from gfb.params import PHI_GRID
from gfb.valuation import build_units, relative_efficiency, breakeven_d, grid_45, verdict

M = {"low": 1.0, "mid": 1.8115009311195611, "high": 2.751344493777496}


def test_build_units_bundles_franchise_and_drops_partial_cost():
    seasons = pd.DataFrame({"title_id": ["gc1", "gc2", "bk1", "x1", "x2"], "unit_id": ["gc", "gc", "bk", "x", "x"]})
    hours = pd.Series({"gc1": 300.0, "gc2": 100.0, "bk1": 50.0, "x1": 10.0, "x2": 5.0})
    units, excl = build_units(seasons, hours, pd.Series({"gc1": 10.0, "gc2": 5.0, "bk1": 2.0, "x1": 1.0}))
    assert units.set_index("unit_id").loc["gc", ["hours", "pay", "n_seasons"]].tolist() == [400.0, 15.0, 2]
    assert excl.set_index("unit_id").loc["x", "reason"] == "missing_cost" and "x" not in units.unit_id.values


def test_relative_efficiency_aggregations():
    u = pd.DataFrame({"hours": [100.0, 300.0], "pay": [10.0, 60.0]})
    assert relative_efficiency(u, 5.0) == pytest.approx(400 / 70 / 5)
    assert relative_efficiency(u, 5.0, "mean_of_ratios") == pytest.approx(1.5)


def test_grid_45_counts_and_verdict():
    g = grid_45({p: 2.0 for p in PHI_GRID}, M)       # low d>0.5 →3, mid d>0.276 →4, high d>0.182 →5; ×3 φ
    assert len(g) == 45 and g.positive.sum() == 36 and verdict(36, 20) == "support"


def test_grid_boundary_is_not_positive():
    g = grid_45({p: 2.5 for p in PHI_GRID}, M)       # low h, d=0.4 → exactly 1.0
    assert not g[(g.h == "low") & (g.d == 0.4)].positive.any()


@pytest.mark.parametrize("n,expected", [(30, "support"), (29, "depends"), (16, "depends"), (15, "reject")])
def test_verdict_thresholds(n, expected):
    assert verdict(n, 20) == expected


def test_verdict_underpowered():
    assert verdict(45, 9) == "underpowered"


def test_put_call_parity_identity():
    x = np.random.default_rng(1).lognormal(0, 1.5, 100_000); d, phi = 0.6, 1.1
    C, P = np.maximum(d * x - phi, 0).mean(), np.maximum(phi - d * x, 0).mean()
    assert C - P == pytest.approx((d * x).mean() - phi, abs=1e-12)


def test_squid_game_s1_sanity():
    r = 0.08550677429449294 * (1.65e9 / 21.4e6)       # h_low(FY2025) × η_pay
    assert breakeven_d(r, 1.0) == pytest.approx(0.15168, rel=1e-3)
    assert breakeven_d(r, M["mid"]) == pytest.approx(0.08373, rel=1e-3)
    assert grid_45({p: r for p in PHI_GRID}, M).positive.sum() == 45


from gfb.valuation import producer_risk, breakeven_crra


def test_producer_risk_simple():
    r = producer_risk(np.array([0.5, 2.0]), d=1.0, phi=1.0, weights=np.array([3.0, 1.0]))
    assert r == pytest.approx({"p_loss": 0.5, "p_loss_w": 0.75, "es": 0.25, "es_w": 0.375})


def test_breakeven_crra_uses_cost_weights():
    x, w8 = np.array([0.5, 2.0]), np.array([3.0, 1.0])     # equal-weight mean 1.25 > 1.1, cost-weighted mean 0.875 < 1.1
    assert breakeven_crra(x, 1.1, 0.25) > 0
    assert breakeven_crra(x, 1.1, 0.25, weights=w8) == 0.0


def test_breakeven_crra_edges_and_monotonicity():
    assert breakeven_crra(np.array([1.0, 1.1]), sure=1.1, w=0.25) == 0.0          # mean ≤ sure → no premium needed
    assert breakeven_crra(np.full(10, 1.3), sure=1.1, w=0.25) == np.inf            # riskless and better → never indifferent
    x = np.array([0.1, 0.2, 3.3])                                                  # mean 1.2 > sure 1.1
    g_small, g_big = breakeven_crra(x, 1.1, w=0.1), breakeven_crra(x, 1.1, w=0.5)
    assert 0 < g_big < g_small                                                     # bigger bet relative to wealth → lower γ*
