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
