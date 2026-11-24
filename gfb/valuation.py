"""Benchmarks, payments, units, relative efficiency r, breakeven d*, 45-cell verdict, producer risk."""
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Bench:
    eta_N: float
    h: dict[str, float]
    m: dict[str, float]


def netflix_benchmarks(fin_row: Mapping[str, float], total_hours: float) -> Bench:
    a, oi, rev = fin_row["content_amortization"], fin_row["operating_income"], fin_row["revenue"]
    h = {"low": a / total_hours, "mid": (a + oi) / total_hours, "high": rev / total_hours}
    return Bench(eta_N=total_hours / a, h=h, m={k: v / h["low"] for k, v in h.items()})
