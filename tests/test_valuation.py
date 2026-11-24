import pytest
from gfb.valuation import netflix_benchmarks


def test_benchmarks_identity():
    b = netflix_benchmarks({"revenue": 45.0, "content_amortization": 15.0, "operating_income": 12.0}, total_hours=180.0)
    assert b.eta_N == pytest.approx(12.0)
    assert b.h["low"] * b.eta_N == pytest.approx(1.0)
    assert b.m == pytest.approx({"low": 1.0, "mid": 1.8, "high": 3.0})
