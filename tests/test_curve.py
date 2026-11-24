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


from gfb.curve import first_n_days_hours, lifetime_share, discount_factor, backtest, backtest_summary


def test_backtest_exact_on_simulation():
    panel, _, labels = simulate_panel()
    rel = labels.set_index("title_id").release_date
    cohorts = {c: rel[(rel >= f"{c[:4]}-{'01' if c[-1] == '1' else '07'}-01") &
                      (rel <= f"{c[:4]}-{'06-30' if c[-1] == '1' else '12-31'}")].index.tolist() for c in ("2023H1", "2023H2")}
    s = backtest_summary(backtest(panel, cohorts, "weibull", True))
    assert abs(s["agg_err"]) < 0.01 and s["pass"]


def test_first_n_days_hours_on_simulation():
    panel, H, _ = simulate_panel()
    fit = fit_curve(panel, "weibull", False)
    f365 = first_n_days_hours(panel, fit, 365)
    rel = panel.groupby("title_id").release_date.first()
    ok = rel[(rel >= "2023-01-01") & (rel <= "2025-06-30")].index.difference(panel.loc[panel.sequel == 1, "title_id"])
    assert f365[ok].sum() / (H[ok] * weibull_cdf(np.array([365.0]), 120, 0.6)[0]).sum() == pytest.approx(1.0, rel=0.01)
    assert f365[rel[rel > "2025-07-01"].index].isna().all()


def test_lifetime_share_and_discount():
    fit = CurveFit("weibull", 120.0, 0.6, 0.0, 0.0, 1)
    assert lifetime_share(fit, 365, 1461, 1.1) == pytest.approx(weibull_cdf(np.array([365.0]), 120, .6)[0] / (weibull_cdf(np.array([1461.0]), 120, .6)[0] * 1.1))
    assert discount_factor(fit, 0.0) == 1.0 and 0.8 < discount_factor(fit, 0.08) < 1.0


def test_discount_factor_uses_primary_lifetime_definition():
    fit = CurveFit("weibull", 120.0, 0.6, 0.0, 0.0, 1)
    t = np.linspace(0, 1461, 1462); F = weibull_cdf(t, 120, 0.6); mid = (t[1:] + t[:-1]) / 2
    within = ((1.08 ** (-mid / 365)) * np.diff(F)).sum() / F[-1]
    expected = within / 1.1 + (1 - 1 / 1.1) * 1.08 ** (-1826 / 365)
    assert discount_factor(fit, 0.08, horizon_days=1461, tail_factor=1.1) == pytest.approx(expected, rel=1e-4)
    power_law = CurveFit("weibull", 1e58, 0.2, 0.0, 0.0, 1)          # degenerate real-data regime: F(∞) mass dominates
    assert 0.7 < discount_factor(power_law, 0.08, horizon_days=1461, tail_factor=1.1) < 1.0


def _powerlaw_panel(kappa=0.2, boost=1.5, n=120, seed=3):
    """Hours ∝ H·(b^κ − a^κ): the no-saturation regime observed on the real Korean panel."""
    from gfb.params import PERIODS, PERIOD_ORDER
    from gfb.titles import exposure
    from gfb.curve import add_sequel_flags
    rng = np.random.default_rng(seed)
    rel = pd.to_datetime(rng.integers(pd.Timestamp("2016-01-01").value // 10**9, pd.Timestamp("2026-05-01").value // 10**9, n), unit="s").normalize()
    labels = pd.DataFrame({"title_id": [f"t{i}" for i in range(n)], "franchise_id": [f"f{i}" for i in range(n)], "season_no": 1, "release_date": rel})
    s2 = labels.iloc[::4].assign(title_id=lambda d: d.title_id + "_s2", season_no=2, release_date=lambda d: d.release_date + pd.Timedelta(days=400))
    labels = pd.concat([labels, s2[s2.release_date <= "2026-06-30"]], ignore_index=True)
    H = dict(zip(labels.title_id, np.exp(rng.normal(np.log(1e7), 1.0, len(labels)))))
    rows = []
    for tid, r in zip(labels.title_id, labels.release_date):
        for p in PERIOD_ORDER:
            if pd.Timestamp(PERIODS[p][1]) < r:
                continue
            a, b = exposure(r, p)
            rows.append({"title_id": tid, "period": p, "release_date": r, "t_start": a, "t_end": b, "hours": H[tid] * (b ** kappa - a ** kappa)})
    panel = add_sequel_flags(pd.DataFrame(rows), labels)
    return panel.assign(hours=panel.hours * np.where(panel.sequel == 1, boost, 1.0))


def test_fit_recovers_power_law_limit_and_sequel_effect():
    fit = fit_curve(_powerlaw_panel(), "weibull", sequel_dummy=True)
    assert not np.isfinite(fit.scale)                                  # boundary detected → explicit power-law limit
    assert fit.shape == pytest.approx(0.2, rel=0.01)
    assert fit.beta == pytest.approx(np.log(1.5), abs=0.01)


def test_fit_falls_back_to_power_law_when_finite_fit_runs_off(monkeypatch):
    import gfb.curve as C
    real = C._fit

    def flaky(panel, family, sequel_dummy, power_law):
        if not power_law:
            raise RuntimeError("curve fit did not converge: Maximum number of iterations has been exceeded.")
        return real(panel, family, sequel_dummy, power_law)

    monkeypatch.setattr(C, "_fit", flaky)
    fit = C.fit_curve(_powerlaw_panel(), "weibull", True)
    assert not np.isfinite(fit.scale) and fit.shape == pytest.approx(0.2, rel=0.01)
