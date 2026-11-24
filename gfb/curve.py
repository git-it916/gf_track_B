"""Continuous-time viewing decay: hours_ik = H_i·[F(t_end)−F(t_start)]·exp(β·S_ik), H_i profiled out (Poisson)."""
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from gfb.params import PERIODS, SEQUEL_LOOKBACK_DAYS

FLOOR = 1e-12


def weibull_cdf(t: np.ndarray, scale: float, shape: float) -> np.ndarray:
    return 1.0 - np.exp(-(np.maximum(np.asarray(t, float), 0.0) / scale) ** shape)


def loglogistic_cdf(t: np.ndarray, scale: float, shape: float) -> np.ndarray:
    t = np.maximum(np.asarray(t, float), 0.0)
    with np.errstate(divide="ignore"):
        return np.where(t > 0, 1.0 / (1.0 + (t / scale) ** (-shape)), 0.0)


CDFS: dict[str, Callable[[np.ndarray, float, float], np.ndarray]] = {"weibull": weibull_cdf, "loglogistic": loglogistic_cdf}


@dataclass(frozen=True)
class CurveFit:
    family: str
    scale: float
    shape: float
    beta: float
    loglik: float
    n_titles: int

    def cdf(self, t: np.ndarray) -> np.ndarray:
        return CDFS[self.family](np.asarray(t, float), self.scale, self.shape)


def add_sequel_flags(panel: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """sequel=1 if a later season of the same franchise premiered in [period start − 90d, period end]."""
    lab = labels.dropna(subset=["franchise_id"]).set_index("title_id")
    later: dict[str, list[pd.Timestamp]] = {}
    for tid, r in lab.iterrows():
        sib = lab[(lab.franchise_id == r.franchise_id) & (lab.season_no > r.season_no)]
        later[tid] = list(pd.to_datetime(sib.release_date))
    lb = pd.Timedelta(days=SEQUEL_LOOKBACK_DAYS)

    def flag(tid: str, p: str) -> int:
        p0, p1 = map(pd.Timestamp, PERIODS[p])
        return int(any(p0 - lb <= d <= p1 for d in later.get(tid, [])))

    return panel.assign(sequel=[flag(t, p) for t, p in zip(panel.title_id, panel.period)])


def _g(panel: pd.DataFrame, family: str, scale: float, shape: float, beta: float) -> np.ndarray:
    F = CDFS[family]
    seq = panel["sequel"].to_numpy() if "sequel" in panel else np.zeros(len(panel))
    return np.maximum(F(panel.t_end.to_numpy(), scale, shape) - F(panel.t_start.to_numpy(), scale, shape), FLOOR) * np.exp(beta * seq)


def loglik(panel: pd.DataFrame, family: str, scale: float, shape: float, beta: float) -> float:
    y = panel.hours.to_numpy() / 1e6
    g = _g(panel, family, scale, shape, beta)
    df = pd.DataFrame({"id": panel.title_id.to_numpy(), "y": y, "g": g}).groupby("id")[["y", "g"]].sum()
    df = df[df.y > 0]
    return float((y * np.log(g)).sum() + (df.y * np.log(df.y / df.g)).sum() - df.y.sum())


def fit_curve(panel: pd.DataFrame, family: str = "weibull", sequel_dummy: bool = True) -> CurveFit:
    def neg(th: np.ndarray) -> float:
        return -loglik(panel, family, np.exp(th[0]), np.exp(th[1]), th[2] if sequel_dummy else 0.0)

    res = minimize(neg, [np.log(150.0), np.log(0.7), 0.0], method="Nelder-Mead",
                   options={"xatol": 1e-8, "fatol": 1e-10, "maxiter": 20000})
    if not res.success:
        raise RuntimeError(f"curve fit did not converge: {res.message}")
    beta = float(res.x[2]) if sequel_dummy else 0.0
    return CurveFit(family, float(np.exp(res.x[0])), float(np.exp(res.x[1])), beta, float(-res.fun),
                    int(panel.title_id.nunique()))


def profile_H(panel: pd.DataFrame, fit: CurveFit) -> pd.Series:
    g = _g(panel, fit.family, fit.scale, fit.shape, fit.beta)
    df = pd.DataFrame({"id": panel.title_id.to_numpy(), "y": panel.hours.to_numpy(), "g": g}).groupby("id")[["y", "g"]].sum()
    return df.y / df.g


def ultimate_hours(panel: pd.DataFrame, fit: CurveFit, horizon_days: int | None, tail_factor: float) -> pd.Series:
    """Observed hours + projected remainder (chain-ladder ultimate), × tail factor beyond the horizon."""
    T = panel.groupby("title_id").t_end.max()
    obs = panel.groupby("title_id").hours.sum()
    H = profile_H(panel, fit)
    if horizon_days is None:
        return obs + H * (1.0 - fit.cdf(T.to_numpy()))
    past = T[T >= horizon_days].index.tolist()
    if past:
        raise ValueError(f"titles past horizon {horizon_days}d: {past[:10]}")
    return tail_factor * (obs + H * (fit.cdf(np.array([float(horizon_days)]))[0] - fit.cdf(T.to_numpy())))


def first_n_days_hours(panel: pd.DataFrame, fit: CurveFit, n_days: int = 365) -> pd.Series:
    """Hours in the first n days: each period's observed hours × the curve's share of that period inside [0, n]."""
    a, b = panel.t_start.to_numpy(), panel.t_end.to_numpy()
    den = np.maximum(fit.cdf(b) - fit.cdf(a), FLOOR)
    share = np.clip((fit.cdf(np.minimum(b, n_days)) - fit.cdf(a)) / den, 0.0, 1.0) * (a < n_days)
    out = pd.Series(panel.hours.to_numpy() * share).groupby(panel.title_id.to_numpy()).sum()
    T = panel.groupby("title_id").t_end.max()
    return out.where(T.reindex(out.index) >= n_days)


def lifetime_share(fit: CurveFit, n_days: int, horizon_days: int, tail_factor: float) -> float:
    F = fit.cdf(np.array([float(n_days), float(horizon_days)]))
    return float(F[0] / (F[1] * tail_factor))


def discount_factor(fit: CurveFit, rate: float, horizon_days: int | None = None, tail_factor: float = 1.0) -> float:
    """PV factor E[(1+rate)^(-t/365)] of the viewing-time distribution.

    With a horizon (primary definition): the fitted curve normalised within [0, horizon] carries weight 1/TF and the
    tail (1 − 1/TF) is placed one year after the horizon. Without: the curve's own lifetime (unstable if the fit is a
    power law with no saturation)."""
    if rate == 0:
        return 1.0
    end = float(horizon_days) if horizon_days is not None else 36500.0
    t = np.linspace(0.0, end, int(end) + 1)
    F = fit.cdf(t)
    mid = (t[1:] + t[:-1]) / 2
    pv = ((1 + rate) ** (-mid / 365) * np.diff(F)).sum()
    if horizon_days is None:
        return float(pv + (1 - F[-1]) * (1 + rate) ** (-100))
    tail_t = horizon_days + 365
    return float(pv / F[-1] / tail_factor + (1 - 1 / tail_factor) * (1 + rate) ** (-tail_t / 365))


def backtest(panel: pd.DataFrame, cohorts: dict[str, list[str]], family: str, sequel_dummy: bool,
             target_period: str = "2026H1") -> pd.DataFrame:
    """Per cohort c: fit on reports through the period after c, project cumulative hours to target_period."""
    from gfb.params import PERIOD_ORDER
    order = {p: i for i, p in enumerate(PERIOD_ORDER)}
    rows = []
    for c, ids in cohorts.items():
        asof = PERIOD_ORDER[order[c] + 1]
        sub = panel[panel.period.map(order) <= order[asof]]
        fit = fit_curve(sub, family, sequel_dummy)
        tgt = panel[(panel.period.map(order) <= order[target_period]) & panel.title_id.isin(ids)]
        s = sub[sub.title_id.isin(ids)]
        H = profile_H(s, fit)
        Ta, Tt = s.groupby("title_id").t_end.max(), tgt.groupby("title_id").t_end.max()
        obs = s.groupby("title_id").hours.sum()
        pred = obs + H * (fit.cdf(Tt.reindex(obs.index).to_numpy()) - fit.cdf(Ta.reindex(obs.index).to_numpy()))
        act = tgt.groupby("title_id").hours.sum().reindex(obs.index)
        rows += [(c, t, pred[t], act[t]) for t in obs.index]
    bt = pd.DataFrame(rows, columns=["cohort", "title_id", "pred", "actual"])
    return bt.assign(err=bt.pred / bt.actual - 1)


def backtest_summary(bt: pd.DataFrame) -> dict:
    from gfb.params import BACKTEST_TOL
    agg = float(bt.pred.sum() / bt.actual.sum() - 1)
    return {"agg_err": agg, "median_ape": float(bt.err.abs().median()), "n": int(len(bt)), "pass": abs(agg) <= BACKTEST_TOL}
