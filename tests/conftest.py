import numpy as np, pandas as pd
from gfb.params import PERIODS, PERIOD_ORDER
from gfb.titles import exposure
from gfb.curve import CDFS, add_sequel_flags


def simulate_panel(n=120, scale=120.0, shape=0.6, boost=1.0, seed=0, family="weibull"):
    """Noise-free half-year hours from a known curve. Every 4th title (i%4==0) gets a season-2 released 400 days later;
    season 1's hours in flagged periods are multiplied by `boost`. Returns (panel, true_H, labels)."""
    rng = np.random.default_rng(seed)
    rel = pd.to_datetime(rng.integers(pd.Timestamp("2017-01-01").value // 10**9, pd.Timestamp("2026-05-01").value // 10**9, n), unit="s").normalize()
    H = pd.Series(np.exp(rng.normal(np.log(1e8), 1.0, n)), index=[f"t{i}" for i in range(n)])
    labels = pd.DataFrame({"title_id": H.index, "franchise_id": [f"f{i}" for i in range(n)], "season_no": 1, "release_date": rel})
    s2 = labels.iloc[::4].assign(title_id=lambda d: d.title_id + "_s2", season_no=2, release_date=lambda d: d.release_date + pd.Timedelta(days=400))
    s2 = s2[s2.release_date <= pd.Timestamp(PERIODS[PERIOD_ORDER[-1]][1])]
    labels = pd.concat([labels, s2], ignore_index=True)
    H = pd.concat([H, pd.Series(H.loc[s2.title_id.str[:-3]].values, index=s2.title_id.values)])
    rows = []
    for tid, r in zip(labels.title_id, labels.release_date):
        for p in PERIOD_ORDER:
            if pd.Timestamp(PERIODS[p][1]) < r:
                continue
            a, b = exposure(r, p)
            rows.append({"title_id": tid, "period": p, "release_date": r, "t_start": a, "t_end": b,
                         "hours": H[tid] * (CDFS[family](np.array([b]), scale, shape) - CDFS[family](np.array([a]), scale, shape))[0]})
    panel = add_sequel_flags(pd.DataFrame(rows), labels)
    panel = panel.assign(hours=panel.hours * np.where(panel.sequel == 1, boost, 1.0))
    return panel, H, labels
