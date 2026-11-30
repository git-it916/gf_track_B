"""Pre-registered parameters. Must mirror docs/research_design.md §6; changes after prereg-v1 need a §13 entry."""
from dataclasses import dataclass, replace

PERIODS: dict[str, tuple[str, str]] = {
    "2023H1": ("2023-01-01", "2023-06-30"), "2023H2": ("2023-07-01", "2023-12-31"),
    "2024H1": ("2024-01-01", "2024-06-30"), "2024H2": ("2024-07-01", "2024-12-31"),
    "2025H1": ("2025-01-01", "2025-06-30"), "2025H2": ("2025-07-01", "2025-12-31"),
    "2026H1": ("2026-01-01", "2026-06-30"),
}
PERIOD_ORDER: tuple[str, ...] = tuple(PERIODS)
AS_OF_PERIOD = "2026H1"
UNIVERSE_START = "2023-01-01"
CURVE_MIN_RELEASE = "2016-01-01"
SEQUEL_LOOKBACK_DAYS = 90
SPLIT_GAP_DAYS = 30
DART_THRESHOLD_RATE: dict[str, float] = {"KOSDAQ": 0.10}
OTHER_FOOTNOTE_HOURS: dict[str, int] = {"2024H2": 581_200_000, "2025H1": 662_600_000}

H_KEYS = ("low", "mid", "high")
D_GRID = (0.2, 0.4, 0.6, 0.8, 1.0)
PHI_GRID = (1.03, 1.10, 1.15)
PHI_PRIMARY = 1.10
SUPPORT_MIN, REJECT_MAX, MIN_UNITS_FOR_VERDICT = 30, 15, 10
BACKTEST_COHORTS = ("2023H1", "2023H2", "2024H1")
BACKTEST_TOL = 0.15
BOOT_B, BOOT_SEED = 1000, 20261119
CRRA_W = (0.1, 0.25, 0.5)
METHOD3_MIN_COVERAGE, STRATUM_MIN_TITLES = 0.5, 15
SG_S1_HOURS_28D, SG_S1_PAY_USD = 1.65e9, 21.4e6
KPDH_PAY_USD = (100e6, 140e6)


@dataclass(frozen=True)
class Config:
    stratum: str = "scripted_series"
    unit: str = "franchise"                  # | "season"
    release_window: tuple[str, str] = ("2023-01-01", "2025-12-31")
    first_original_in_window: bool = True
    method: str = "lifetime"                 # | "first365"
    curve_family: str = "weibull"            # | "loglogistic"
    curve_sample: str = "original"           # | "korean_scripted_all"
    sequel_dummy: bool = True
    horizon_days: int | None = 1461
    tail_factor: float = 1.10
    cost_grades: tuple[str, ...] = ("A", "B", "C")
    cost_bound: str = "mid"                  # | "low" | "high"
    fx_mode: str = "release_year"            # | "fixed_2025"
    bench_year: int = 2025
    include_other: bool = True
    discount_rate: float = 0.0
    exclude_top: int = 0
    aggregation: str = "ratio_of_sums"       # | "mean_of_ratios"
    price_basis: str = "nominal"             # | "cpi_2025"
    exclude_lb_violations: bool = False      # drop C-grade costs below the DART lower bound
    budget_cost_ids: tuple[str, ...] = ()    # cost rows read as production budget (×φ) instead of payment (R19)


PRIMARY = Config()
VARIANTS: dict[str, Config] = {
    "R1_top1": replace(PRIMARY, exclude_top=1),
    "R2_grade_AB": replace(PRIMARY, cost_grades=("A", "B")),
    "R2b_lb_check": replace(PRIMARY, exclude_lb_violations=True),
    "R3_season_all": replace(PRIMARY, unit="season", first_original_in_window=False),
    "R4_incl_2026H1": replace(PRIMARY, release_window=("2023-01-01", "2026-06-30")),
    "R5a_tf100": replace(PRIMARY, tail_factor=1.00),
    "R5b_tf115": replace(PRIMARY, tail_factor=1.15),
    "R6_weibull_inf": replace(PRIMARY, horizon_days=None, tail_factor=1.0),
    "R7_loglogistic": replace(PRIMARY, curve_family="loglogistic"),
    "R8_first365": replace(PRIMARY, method="first365", unit="season"),
    "R10_disc8": replace(PRIMARY, discount_rate=0.08),
    "R11a_fx2025": replace(PRIMARY, fx_mode="fixed_2025"),
    "R11b_cpi2025": replace(PRIMARY, price_basis="cpi_2025"),
    "R12a_cost_low": replace(PRIMARY, cost_bound="low"),
    "R12b_cost_high": replace(PRIMARY, cost_bound="high"),
    "R13a_fy2023": replace(PRIMARY, bench_year=2023, include_other=False),
    "R13b_fy2024": replace(PRIMARY, bench_year=2024, include_other=False),
    "R14_no_other": replace(PRIMARY, include_other=False),
    "R16_curve_all_kr": replace(PRIMARY, curve_sample="korean_scripted_all"),
    "R17_no_sequel": replace(PRIMARY, sequel_dummy=False),
    "R18_mean_ratio": replace(PRIMARY, aggregation="mean_of_ratios"),
    # added after η_K (design §13, 2026-11-30): press '제작비' quotes that may be producer cost, not Netflix payment
    "R19_basis_budget": replace(PRIMARY, budget_cost_ids=("c01", "c03", "c05", "c09")),
}
