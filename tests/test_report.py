from dataclasses import replace
from gfb.params import PRIMARY, VARIANTS
from gfb.report import robustness_table, jackknife_r, coverage_diagnostic
from gfb.run import analyze


def test_robustness_table_rows_and_flags(sim_inputs):
    v = {k: VARIANTS[k] for k in ("R1_top1", "R5a_tf100", "R17_no_sequel")}
    t = robustness_table(sim_inputs, v, analyze(sim_inputs, PRIMARY))
    assert t.variant.tolist() == ["primary", "R1_top1", "R5a_tf100", "R17_no_sequel"]
    assert t.loc[t.variant == "R1_top1", "n_units"].item() == t.loc[t.variant == "primary", "n_units"].item() - 1
    assert t.same_verdict.dtype == bool


def test_ill_defined_variant_has_blank_numbers(sim_inputs, monkeypatch):
    monkeypatch.setattr("gfb.report.variant_note", lambda res: "ill-defined: test")
    t = robustness_table(sim_inputs, {"R1_top1": VARIANTS["R1_top1"]}, analyze(sim_inputs, PRIMARY))
    assert t[["r", "d_star_mid", "count45"]].isna().all().all()
    assert (t.verdict == "ill_defined").all() and not t.same_verdict.any()


def test_variant_failure_is_recorded_not_raised(sim_inputs):
    t = robustness_table(sim_inputs, {"bad": replace(PRIMARY, bench_year=1999)}, analyze(sim_inputs, PRIMARY))
    assert t.loc[t.variant == "bad", "verdict"].item().startswith("error:")


def test_jackknife_length(sim_inputs):
    assert len(jackknife_r(sim_inputs, PRIMARY)) == len(analyze(sim_inputs, PRIMARY).units)


def test_coverage_diagnostic_keys(sim_inputs):
    assert {"median_ratio", "p_value", "n_with", "n_without"} <= set(coverage_diagnostic(sim_inputs, PRIMARY))


import pytest
from gfb.valuation import Bench
from gfb.report import case_table


def test_case_table_squid_game():
    b = Bench(eta_N=11.694979821784775, h={"low": 0.08550677429449294, "mid": 0.15489560125150412, "high": 0.23525859263582824},
              m={"low": 1.0, "mid": 1.8115009311195611, "high": 2.751344493777496})
    t = case_table(1.65e9, 21.4e6, b).set_index("h")
    assert t.d_star.tolist() == pytest.approx([0.15168, 0.08373, 0.05513], rel=1e-3)
    assert (t.positive_cells_of_15 == 15).all()


def test_early_shape_check_exact():
    import numpy as np, pandas as pd
    from gfb.curve import CurveFit
    from gfb.report import early_shape_check
    fit = CurveFit("weibull", 120.0, 0.6, 0.0, 0.0, 1)
    rel, ends = pd.Timestamp("2024-01-03"), pd.date_range("2024-01-07", periods=4, freq="7D")
    F = lambda t: fit.cdf(np.array([float(t)]))[0]
    t_end = [(e - rel).days + 1 for e in ends]; t_start = [0] + t_end[:-1]
    top10 = pd.DataFrame({"week": ends.strftime("%Y-%m-%d"), "season_title": "X: Season 1",
                          "weekly_hours_viewed": [1e9 * (F(b) - F(a)) for a, b in zip(t_start, t_end)],
                          "cumulative_weeks_in_top_10": [1, 2, 3, 4]})
    out = early_shape_check(top10, fit, {"X: Season 1": rel})
    assert out.obs_share.item() == pytest.approx(out.fit_share.item())


from gfb.report import field_update, switching_margin


def test_field_update_counts(sim_inputs):
    res = analyze(sim_inputs, PRIMARY)
    out = field_update(res, 0.4, 0.6)
    assert out["cells_in_range"] == 2 * 3 * 3                       # d ∈ {0.4, 0.6} × 3 h × 3 φ
    assert set(out["d_star_position"].values()) <= {"below", "inside", "above"}


def test_switching_margin(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("respondent_id,margin,choice\n1,0.05,keep\n1,0.10,transfer\n1,0.20,transfer\n"
                 "2,0.05,keep\n2,0.20,transfer\n3,0.05,transfer\n3,0.10,keep\n", encoding="utf-8")
    s = switching_margin(p)
    assert s == {"median": pytest.approx(0.15), "share_le_10pct": 0.5, "n": 2, "non_monotone": 1, "n_never": 0}


def test_variant_note_flags_infinite_horizon_under_power_law():
    from types import SimpleNamespace
    import numpy as np
    from gfb.report import variant_note
    pl = SimpleNamespace(cfg=SimpleNamespace(horizon_days=None), fit=SimpleNamespace(scale=np.inf))
    ok = SimpleNamespace(cfg=SimpleNamespace(horizon_days=1461), fit=SimpleNamespace(scale=np.inf))
    assert variant_note(pl).startswith("ill-defined") and variant_note(ok) == ""


def test_switching_margin_counts_never_switchers_as_censored(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("respondent_id,margin,choice\n1,0.05,keep\n1,0.10,transfer\n2,0.05,keep\n2,0.20,transfer\n"
                 "4,0.05,keep\n4,0.30,keep\n", encoding="utf-8")
    s = switching_margin(p)
    assert s["n_never"] == 1 and s["median"] == pytest.approx(0.20) and s["share_le_10pct"] == pytest.approx(1 / 3)
