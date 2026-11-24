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


def test_variant_failure_is_recorded_not_raised(sim_inputs):
    t = robustness_table(sim_inputs, {"bad": replace(PRIMARY, bench_year=1999)}, analyze(sim_inputs, PRIMARY))
    assert t.loc[t.variant == "bad", "verdict"].item().startswith("error:")


def test_jackknife_length(sim_inputs):
    assert len(jackknife_r(sim_inputs, PRIMARY)) == len(analyze(sim_inputs, PRIMARY).units)


def test_coverage_diagnostic_keys(sim_inputs):
    assert {"median_ratio", "p_value", "n_with", "n_without"} <= set(coverage_diagnostic(sim_inputs, PRIMARY))
