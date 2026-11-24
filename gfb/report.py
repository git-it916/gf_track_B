"""Report outputs: boundary figure, robustness table, diagnostics, producer-risk table, cases, field update."""
from pathlib import Path

import numpy as np
import pandas as pd


def plot_boundary(result, bench, path: Path, r_band: tuple[float, float] | None = None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from gfb.params import D_GRID, PHI_PRIMARY
    eta_pay = result.r[PHI_PRIMARY] * result.eta_ref
    h = np.linspace(0.05, 0.30, 200)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(h, np.clip(1 / (h * eta_pay * result.discount), 0, 1.2), color="#1f4e79", lw=2, label="break-even d* = 1/(h·η_K)")
    if r_band:
        lo, hi = (r / result.r[PHI_PRIMARY] * eta_pay for r in r_band)
        ax.fill_between(h, np.clip(1 / (h * hi * result.discount), 0, 1.2), np.clip(1 / (h * lo * result.discount), 0, 1.2),
                        color="#1f4e79", alpha=0.15, label="95% bootstrap band")
    for k, v in bench.h.items():
        ax.axvline(v, color="grey", ls=":", lw=1)
        ax.text(v, 1.02, f"h {k}", ha="center", fontsize=8)
    for d in D_GRID:
        ax.axhline(d, color="lightgrey", lw=0.6)
    ax.set(xlim=(0.05, 0.30), ylim=(0, 1.1), xlabel="h ($ value per viewing hour)", ylabel="d (recovery share if producer kept IP)")
    ax.text(0.27, 0.95, "above: keeping IP better\n(hypothesis direction)", ha="right", va="top", fontsize=8)
    ax.text(0.27, 0.05, "below: transfer better", ha="right", va="bottom", fontsize=8)
    ax.legend(loc="center right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
