import numpy as np, pytest
from dataclasses import replace
from gfb.params import PRIMARY, PHI_GRID
from gfb.run import analyze, bootstrap_r, require_prereg


def test_analyze_end_to_end_on_simulation(sim_inputs):
    cfg = replace(PRIMARY, tail_factor=1.0)
    res = analyze(sim_inputs, cfg)
    assert set(res.r) == set(PHI_GRID) and len(res.grid) == 45
    assert res.r[1.10] == pytest.approx(res.units.hours.sum() / res.units.pay.sum() / 12.0)
    assert res.d_star.loc["low", 1.10] == pytest.approx(1 / res.r[1.10])


def test_exclude_top_drops_largest_unit(sim_inputs):
    base, top1 = analyze(sim_inputs, PRIMARY), analyze(sim_inputs, replace(PRIMARY, exclude_top=1))
    assert len(top1.units) == len(base.units) - 1
    assert base.units.sort_values("hours").unit_id.iloc[-1] in top1.excluded.unit_id.values


def test_bootstrap_ci_brackets_point(sim_inputs):
    draws = bootstrap_r(sim_inputs, PRIMARY, B=30, seed=1)
    point = analyze(sim_inputs, PRIMARY).r[1.10]
    assert np.percentile(draws, 2.5) <= point <= np.percentile(draws, 97.5)


def test_budget_cost_ids_scale_payments_by_phi(sim_inputs):
    base = analyze(sim_inputs, PRIMARY)
    every = tuple(sim_inputs.costs.cost_id)
    res = analyze(sim_inputs, replace(PRIMARY, budget_cost_ids=every))
    for phi in PHI_GRID:
        assert res.r[phi] == pytest.approx(base.r[phi] / phi)
    one = analyze(sim_inputs, replace(PRIMARY, budget_cost_ids=(every[0],)))
    assert base.r[1.10] / 1.10 < one.r[1.10] < base.r[1.10]


def test_prereg_guard_blocks_without_tag(monkeypatch):
    monkeypatch.setattr("gfb.run._git_tags", lambda: [])
    with pytest.raises(SystemExit, match="prereg-v1"):
        require_prereg()
