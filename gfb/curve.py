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
