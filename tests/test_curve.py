import numpy as np, pandas as pd, pytest
from gfb.curve import weibull_cdf, loglogistic_cdf, fit_curve, ultimate_hours, loglik, CurveFit
from tests.conftest import simulate_panel


def test_cdf_values():
    assert weibull_cdf(np.array([0.0, 120.0]), 120.0, 0.6) == pytest.approx([0.0, 1 - np.exp(-1)])
    assert loglogistic_cdf(np.array([120.0]), 120.0, 2.0) == pytest.approx([0.5])


def test_fit_recovers_parameters_on_exact_data():
    panel, _, _ = simulate_panel()
    fit = fit_curve(panel, "weibull", sequel_dummy=True)
    assert fit.scale == pytest.approx(120.0, rel=0.01) and fit.shape == pytest.approx(0.6, rel=0.01)


def test_fit_recovers_sequel_boost():
    panel, _, _ = simulate_panel(boost=1.5)
    assert fit_curve(panel, "weibull", sequel_dummy=True).beta == pytest.approx(np.log(1.5), abs=0.01)


def test_ultimate_matches_truth():
    panel, H, _ = simulate_panel()
    fit = fit_curve(panel, "weibull", True)
    recent = panel.groupby("title_id").release_date.first().loc[lambda s: s >= "2023-01-01"].index
    u = ultimate_hours(panel[panel.title_id.isin(recent)], fit, horizon_days=1461, tail_factor=1.0)
    truth = H[recent] * weibull_cdf(np.array([1461.0]), 120.0, 0.6)[0]
    assert u.sum() / truth.sum() == pytest.approx(1.0, rel=0.01)
    assert ultimate_hours(panel[panel.title_id.isin(recent)], fit, 1461, 1.10).sum() == pytest.approx(1.10 * u.sum())


def test_ultimate_rejects_titles_past_horizon():
    panel, _, _ = simulate_panel()
    old = panel.groupby("title_id").t_end.max().loc[lambda s: s >= 1461].index[:1]
    with pytest.raises(ValueError, match="horizon"):
        ultimate_hours(panel[panel.title_id.isin(old)], fit_curve(panel, "weibull", True), 1461, 1.0)


def test_sequel_flag_covers_late_period_release():
    from gfb.curve import add_sequel_flags
    labels = pd.DataFrame({"title_id": ["s1", "s2"], "franchise_id": "sg", "season_no": [1, 2],
                           "release_date": pd.to_datetime(["2021-09-17", "2024-12-26"])})
    panel = pd.DataFrame({"title_id": "s1", "period": ["2024H1", "2024H2", "2025H1", "2025H2"]})
    assert add_sequel_flags(panel, labels).sequel.tolist() == [0, 1, 1, 0]


def test_delta_f_floor_keeps_loglik_finite():
    panel = pd.DataFrame({"title_id": ["a", "a"], "period": ["2023H1", "2023H2"], "release_date": pd.Timestamp("2023-06-30"),
                          "t_start": [0.0, 1.0], "t_end": [1.0, 185.0], "hours": [1e5, 2e5], "sequel": [0, 0]})
    assert np.isfinite(loglik(panel, "weibull", 1e6, 5.0, 0.0))     # F(1), F(185) ≈ 0 → ΔF floored at 1e-12
