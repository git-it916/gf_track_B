# K-오리지널 가치 검증 파이프라인 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 넷플릭스 시청 보고서 7개, 10-K, 수작업 비용표로 한국 오리지널의 상대 효율 r, 손익분기 d\*, 45칸 판정, 강건성 표와 2층(제작사 위험) 지표를 재현 가능하게 계산한다.

**Architecture:**
- 패키지 `gfb`는 6개 모듈로 구성함: `params → ingest → titles → curve → valuation → run/report`.
- 사람이 채우는 CSV 3개(`data/manual/`)는 로드할 때 스키마를 검증함.
- 사전등록 태그 `prereg-v1`이 없으면 실제 비용으로 `analyze`를 실행할 수 없음.

**Tech Stack:**
- Python 3.13, pandas 2.3, numpy 2.4, scipy 1.17, matplotlib 3.10, openpyxl 3.1, beautifulsoup4 4.14 + lxml 6.0, requests 2.32, pytest 9.
- **전부 이미 설치되어 있음.**

**Spec:** `docs/research_design.md` (연구 설계 + 사전등록 v1.1). 원천은 기본계획 PDF(저장소 루트)와 검토 노트 2건이며, 둘 다 위 문서에 통합되어 있음.

**개정 2026-11-24:** 실제 데이터와 DART에 대조해 점검한 결과를 반영함. 변경 이유는 설계 §11의 13~22번에 있음.
- 한글 원제가 없는 한국 작품을 표본에 포함하는 규칙 추가
- 위키 파싱 규칙 수정
- DART 수집 태스크(5b) 추가
- 함수 `decision_units`와 `curve_panel`을 Task 8에서 Task 6으로 옮김 (실행 순서 오류 수정)
- 속편 표시 기간을 직전 90일까지 넓힘
- 2층 위험 지표를 비용가중으로 바꿈
- R2b, R11a/b 추가

## Global Constraints

- **의존성:** 위 목록 외의 새 패키지는 추가하지 않음.
- **Windows 실행:** 파이썬은 항상 `python -X utf8`로 실행함. 콘솔이 cp949라서 악센트 문자 출력에 실패하는 것을 확인함. CSV 출력은 `encoding="utf-8-sig"`로 함.
- **사전등록 값의 위치:**
  - 모든 사전등록 값은 `gfb/params.py`에만 두고, `docs/research_design.md` §6과 같아야 함.
  - `prereg-v1` 태그 이후에 바꾸려면 §13 변경 기록에 한 줄을 남겨야 함.
- **분석 실행 조건:** `python -X utf8 -m gfb.run analyze`는 `git tag --list prereg-v1`이 비어 있으면 종료함. 예외는 `--dry-run` 플래그이고, 이때 출력물에 DRY RUN을 표시함.
- **비용 추정 금지:** 비용은 추측해서 채우지 않음. 비용이 없는 작품은 제외하고, 사유를 `excluded` 표에 남김.
- **출처 필수:** 수작업 CSV의 모든 행에 출처 URL이 있어야 함. 로더가 이를 강제함.
- **불변성:**
  - 설정은 `@dataclass(frozen=True)`와 `dataclasses.replace`로 다룸.
  - DataFrame은 `inplace=True`를 쓰지 않고 새 객체를 반환함.
- **원본 데이터 취급:** `data/raw/`의 파일은 신뢰할 수 없는 데이터로 보고 파싱만 함. 그 디렉터리 안에서 스크립트를 실행하지 않음.
- **기간 정의:** H1 = 1/1~6/30, H2 = 7/1~12/31. 관측 마감일(AS_OF)은 2026-06-30(2026H1).
- **코드 크기:** 함수는 50줄 미만, 파일은 400줄 미만.

## Review Focus

이 다섯 가지는 이 데이터에서 실제로 확인된 함정이며, 각각 담당 태스크에 고정 테스트가 있음.

1. **보고서마다 제목 표기가 바뀜** (`Season 1` ↔ `Limited Series`, `’` ↔ `'`). 같은 작품이 ID 2개로 쪼개지면 시청시간이 과소 집계됨.
   → Task 3 `test_suffix_and_apostrophe_variants_share_id`
2. **한글 원제가 없는 한국 작품이 빠지거나, 이름만 같은 외국 작품이 들어옴.** 실제로 D.P. S2와 더 에이트 쇼가 빠졌고, 스페인 La influencer와 대만 작품 57행이 잘못 잡혔음.
   → Task 3 `test_korean_rows_includes_confirmed_latin_titles`, `test_wiki_sections_uses_nearest_heading_only`
3. **공개일 형식이 섞여 조용히 NaT가 됨.** 2023H1은 날짜형, 이후는 문자열임. 점검 중 실제로 발생함.
   → Task 1 `test_load_all_keeps_dates_across_formats`, 그리고 Step 5의 기간별 공개일 개수 확인
4. **사람이 입력한 비용 형식 오류.** 예: `253억`, `25,300,000,000`, basis 누락, 한 작품이 두 비용 그룹에 들어감.
   → Task 5 `test_load_costs_rejects_unit_suffix_and_commas`, `test_select_costs_rejects_title_in_two_groups`
5. **노출 일수가 0 이하가 되는 경우.** 반기 마지막 날 공개(셀러브리티 2023-06-30)나 공개일 오류가 원인임. 그러면 `log(0)`이 생기거나 조용히 잘못된 값이 나옴.
   → Task 3 `test_panel_one_day_exposure_and_rejects_future_release`, Task 4 `test_delta_f_floor_keeps_loglik_finite`

이 밖의 함정(Other 행의 이중 계산, 2023H1 혼합 시트 오분류)도 각 태스크 테스트에 고정되어 있음: `test_total_hours_adds_footnote_other_once`, `test_kind_resolved_from_later_sheets`.

---

## File Structure

```
pyproject.toml                      프로젝트 메타, pytest 설정 (pythonpath=["."])
gfb/__init__.py                     빈 파일
gfb/params.py                       사전등록 상수, Config, PRIMARY, VARIANTS
gfb/ingest.py                       보고서 로더, 넷플릭스 총시간, 재무·환율 로더, 누락 원본 다운로드
gfb/titles.py                       한국 작품 추출, title_id, 패널, 위키 사전 라벨, 라벨 템플릿과 검증
gfb/curve.py                        감쇠 곡선 적합, 평생 시청시간, 365일 배분, 할인, 백테스트
gfb/valuation.py                    기준값, 비용 검증과 지급액 환산, 단위 집계, r, d*, 45칸, 판정, 2층
gfb/dart.py                         DART 공급계약 공시 수집과 파싱 (Task 5b)
gfb/run.py                          Inputs, analyze, 부트스트랩, 사전등록 가드, CLI
gfb/report.py                       강건성 표, 커버리지 진단, 2층 표, 사례, 현장 업데이트, 경계 그림
tests/__init__.py, tests/conftest.py  시뮬레이션 패널 헬퍼(Task 4)와 sim_inputs fixture(Task 8)
tests/test_ingest.py · test_titles.py · test_curve.py · test_valuation.py · test_run.py · test_report.py
data/raw/…                          (확보 완료) MANIFEST.csv에 URL과 SHA-256
data/manual/netflix_financials.csv  Task 2 (아래 값 그대로 입력)
data/manual/crosswalk.csv           Task 3 (헤더만 만들고, 분할 의심 작품을 사람이 채움)
data/manual/title_labels.csv        Task 3이 템플릿을 만들고 RS1이 채움
data/manual/costs.csv               Task 5가 헤더를 만들고 RS2·RS3이 채움
data/manual/korean_include.csv      한글 원제가 없는 한국 작품. Task 3이 확인된 3건으로 미리 채우고, RS1이 추가함
data/manual/us_cpi.csv              Task 2 (BLS CPI-U 연평균)
data/manual/dart_contracts.csv      Task 5b 결과를 RS3이 title_id에 연결함
data/raw/dart/supply_docs/          DART 공시 원문 (2026-11-24에 110건 확보). corpCode.zip은 git에서 제외
data/manual/field_d.csv, choice.csv Task 12 (현장 이후)
data/interim/, outputs/             생성물 (git 제외, 이미 .gitignore에 반영함)
```

## 수작업 CSV 계약 (코드와 리서치 팀이 공유)

### `title_labels.csv`

| 컬럼 | 값 | 비고 |
| --- | --- | --- |
| `title_id`, `title_en`, `title_ko`, `kind`, `release_date`, `hours_total`, `wiki_section`, `contract_guess` | 자동 | 수정하지 않음 |
| `stratum` | `scripted_series` · `film` · `unscripted` · `docu` · `companion` | |
| `contract_type` | `1` · `2` · `3` · `X` | X는 비한국 제작 |
| `contract_grade` | `A` · `B` · `C` | A: DART·IR, B: 공식 발언, C: 보도·위키 |
| `contract_source` | URL | contract_type이 있으면 필수 |
| `franchise_id` | snake_case | 같은 프랜차이즈의 시즌은 같은 값 |
| `season_no` | 1 이상의 정수 | |
| `release_pattern` | `binge` · `batch` · `weekly` · `split` | split은 같은 시즌 행의 파트 사이 간격이 **30일을 넘는** 경우. 30일 이하로 나눠 공개되면 batch |
| `producer`, `producer_corp_code` | 문자열, DART 8자리 | |
| `notes` | 자유 기술 | |

### `costs.csv`

| 컬럼 | 규칙 |
| --- | --- |
| `cost_id` | 고유값 |
| `title_ids` | 하나 이상의 title_id를 `;`로 구분 (여러 시즌을 묶은 비용) |
| `amount` | 통화 단위의 **순수 정수** (쉼표·"억" 금지) |
| `currency` | `KRW` · `USD` |
| `basis` | `payment` · `budget` |
| `amount_low`, `amount_high` | 선택. 범위로 보도된 경우 low ≤ amount ≤ high |
| `grade` | `A` · `B` · `C` |
| `source_url` | 필수 |
| `source_date` | YYYY-MM-DD |
| `quote` | 원문 200자 이내 |
| `entered_by` | 입력자 |

### `korean_include.csv`

한글 원제가 없지만 한국 작품으로 확인된 행을 적음. 처음 3행은 2026-11-24 점검에서 확인한 것임.

```csv
title,release_date,evidence
"D.P.: Season 1",2021-08-27,"wiki Korean scripted; Netflix original"
"D.P.: Season 2",2023-07-28,"wiki Korean scripted; Netflix original"
"The 8 Show: Limited Series",2024-05-17,"wiki Korean scripted; Netflix original"
```

### `crosswalk.csv`

| 컬럼 | 규칙 |
| --- | --- |
| `title` | 보고서 원문 제목 그대로 |
| `release_date` | |
| `title_id` | 덮어쓸 ID |

---

### Task 0: 사전등록 잠금 (사람이 하는 관문, 코드 없음)

**Files:** `docs/research_design.md` (검토만 함)

- [ ] **Step 1:** 팀 4명이 `docs/research_design.md` §2, §4~§9를 읽고, 이견은 문서에 직접 고침. 기한은 12/04임.
- [ ] **Step 2:** 문서를 커밋하고 태그를 담.

```bash
git add docs/research_design.md && git commit -m "docs: preregister research design v1"
git tag prereg-v1 && git push origin prereg-v1
```

- [ ] **Step 3:** 태그를 단 뒤에 설계를 바꿔야 하면, §13 변경 기록에 날짜·항목·이유·"η_K 계산 전/후"를 남기고 별도 커밋으로 함.

---

### Task 1: 프로젝트 골격 + 시청 보고서 로더

**Files:**
- Create: `pyproject.toml`, `gfb/__init__.py`, `gfb/params.py`, `gfb/ingest.py`, `tests/__init__.py` (빈 파일. `from tests.conftest import …`가 가능하도록 함)
- Test: `tests/test_ingest.py`

**Interfaces:**
- Produces:
  - `params` 상수 — 아래 Step 3 표에 정의된 값
  - `params.Config`, `params.PRIMARY`, `params.VARIANTS: dict[str, Config]`
  - `ingest.REPORT_COLUMNS = ["period","kind","title","title_en","title_orig","available_globally","release_date","hours","runtime_h","views","is_other"]`
  - `ingest.load_report(path: Path, period: str) -> pd.DataFrame`
  - `ingest.load_all(raw_dir: Path) -> pd.DataFrame` (7개 보고서를 이어 붙인 결과)

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_ingest.py
import datetime as dt
import openpyxl, pandas as pd, pytest
from gfb.ingest import load_report, REPORT_COLUMNS

def _write(path, sheets, header=("Title","Available Globally?","Release Date","Hours Viewed","Runtime","Views")):
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for pre in ([], [None, "What We Watched"], [None, "Views from ..."], [], []):
            ws.append(pre)
        ws.append([None, *header])                 # header on row 6, data from column B (as in real files)
        for r in rows:
            ws.append([None, *r])
        ws.append([None, "*footnote text"])        # footnote row: no hours -> must be dropped
    wb.save(path)

def test_load_report_parses_columns_kinds_and_other(tmp_path):
    p = tmp_path / "r.xlsx"
    _write(p, {"Shows": [("Squid Game: Season 2 // 오징어 게임: 시즌 2", "Yes", "2024-12-26", 840300000, "7:10", 117300000),
                         ("Other Shows", "*", "*", 659000000, "*", "*")],
               "Movies": [("KPop Demon Hunters", "Yes", "2025-06-20", 802600000, "1:40", 481600000),
                          ("WWE SmackDown: June 13, 2025", "No", "2025-06-13", 100000, "2:03*", 100000)]})
    df = load_report(p, "2025H1")
    assert list(df.columns) == REPORT_COLUMNS and len(df) == 4
    sg = df.loc[df.title_en == "Squid Game: Season 2"].iloc[0]
    assert (sg.title_orig, sg.kind, sg.hours, sg.available_globally) == ("오징어 게임: 시즌 2", "tv", 840300000, True)
    assert sg.release_date == pd.Timestamp("2024-12-26") and sg.runtime_h == pytest.approx(7 + 10 / 60)
    other = df.loc[df.is_other]
    assert other.title_en.tolist() == ["Other Shows"] and pd.isna(other.release_date.iloc[0])
    assert df.loc[df.title_en.str.startswith("WWE")].runtime_h.iloc[0] == pytest.approx(2.05)
    kpdh = df.loc[df.title_en == "KPop Demon Hunters"].iloc[0]
    assert kpdh.kind == "film" and pd.isna(kpdh.title_orig)

def test_load_report_2023h1_layout(tmp_path):
    p = tmp_path / "r.xlsx"
    _write(p, {"Engagement": [("The Glory: Season 1 // 더 글로리: 시즌 1", "Yes", dt.datetime(2022, 12, 30), 622800000)]},
           header=("Title", "Available Globally?", "Release Date", "Hours Viewed"))
    df = load_report(p, "2023H1")
    assert df.kind.tolist() == ["mixed"] and df.runtime_h.isna().all() and df.views.isna().all()
    assert df.release_date.iloc[0] == pd.Timestamp("2022-12-30")

def test_load_report_rejects_unknown_sheet(tmp_path):
    p = tmp_path / "r.xlsx"
    _write(p, {"Foo": [("X", "Yes", "2024-01-01", 1, "1:00", 1)]})
    with pytest.raises(ValueError, match="Foo"):
        load_report(p, "2024H1")

def test_load_all_keeps_dates_across_formats(tmp_path):
    from gfb.ingest import load_all
    from gfb.params import PERIOD_ORDER
    (tmp_path / "engagement").mkdir()
    for p in PERIOD_ORDER:                      # 2023H1: datetime cell, others: "YYYY-MM-DD" string (as in real files)
        rel = dt.datetime(2023, 1, 5) if p == "2023H1" else "2023-01-05"
        hdr = ("Title", "Available Globally?", "Release Date", "Hours Viewed") if p == "2023H1" else \
              ("Title", "Available Globally?", "Release Date", "Hours Viewed", "Runtime", "Views")
        row = ("A // 가", "Yes", rel, 100000) if p == "2023H1" else ("A // 가", "Yes", rel, 100000, "1:00", 100000)
        _write(tmp_path / "engagement" / f"engagement_{p}.xlsx", {"Engagement" if p == "2023H1" else "Shows": [row]}, header=hdr)
    e = load_all(tmp_path)
    assert e.release_date.notna().all() and (e.release_date == pd.Timestamp("2023-01-05")).all()
```

- [ ] **Step 2: 테스트를 돌려 실패를 확인함**

Run: `python -X utf8 -m pytest tests/test_ingest.py -v` → FAIL (`ModuleNotFoundError: gfb`)

- [ ] **Step 3: 구현함**

`pyproject.toml`:
- `[project] name="gfb"`, `requires-python=">=3.13"`, 의존성은 위 목록
- `[tool.pytest.ini_options] pythonpath=["."]`, `testpaths=["tests"]`

`gfb/params.py` 상수 (설계 §6과 같아야 함):

| 상수 | 값 |
| --- | --- |
| `PERIODS` | `{"2023H1":("2023-01-01","2023-06-30"), …, "2026H1":("2026-01-01","2026-06-30")}` (7개, 순서대로) |
| `PERIOD_ORDER` | `tuple(PERIODS)` |
| `AS_OF_PERIOD` | `"2026H1"` |
| `UNIVERSE_START` | `"2023-01-01"` |
| `CURVE_MIN_RELEASE` | `"2016-01-01"` |
| `SEQUEL_LOOKBACK_DAYS` | `90` |
| `SPLIT_GAP_DAYS` | `30` (라벨 기준 문서화용) |
| `DART_THRESHOLD_RATE` | `{"KOSDAQ": 0.10}` (유가증권시장과 자회사 공시 비율은 RS3이 확인한 뒤 추가하고, 그 전에는 하한을 계산하지 않음) |
| `OTHER_FOOTNOTE_HOURS` | `{"2024H2": 581_200_000, "2025H1": 662_600_000}` |
| `H_KEYS` | `("low","mid","high")` |
| `D_GRID` | `(0.2, 0.4, 0.6, 0.8, 1.0)` |
| `PHI_GRID` | `(1.03, 1.10, 1.15)` |
| `PHI_PRIMARY` | `1.10` |
| `SUPPORT_MIN`, `REJECT_MAX`, `MIN_UNITS_FOR_VERDICT` | `30`, `15`, `10` |
| `BACKTEST_COHORTS`, `BACKTEST_TOL` | `("2023H1","2023H2","2024H1")`, `0.15` |
| `BOOT_B`, `BOOT_SEED` | `1000`, `20261119` |
| `CRRA_W` | `(0.1, 0.25, 0.5)` |
| `METHOD3_MIN_COVERAGE`, `STRATUM_MIN_TITLES` | `0.5`, `15` |
| `SG_S1_HOURS_28D`, `SG_S1_PAY_USD` | `1.65e9`, `21.4e6` |
| `KPDH_PAY_USD` | `(100e6, 140e6)` |

`Config` (frozen dataclass)와 기본값:

```python
@dataclass(frozen=True)
class Config:
    stratum: str = "scripted_series"
    unit: str = "franchise"                  # | "season"
    release_window: tuple[str, str] = ("2023-01-01", "2025-12-31")
    first_original_in_window: bool = True
    method: str = "lifetime"                 # | "first365"   ("flow" added in Task 13)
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
PRIMARY = Config()
```

`VARIANTS`는 설계 §8의 R1~R18 중 R9·R15를 뺀 항목을 `replace(PRIMARY, …)`로 정의함. R9·R15는 Task 13에서 추가함.

| 키 | 설정 |
| --- | --- |
| `R1_top1` | `exclude_top=1` |
| `R2_grade_AB` | `cost_grades=("A","B")` |
| `R2b_lb_check` | `exclude_lb_violations=True` |
| `R3_season_all` | `unit="season"`, `first_original_in_window=False` |
| `R4_incl_2026H1` | `release_window=("2023-01-01","2026-06-30")` |
| `R5a_tf100` / `R5b_tf115` | `tail_factor=1.00` / `1.15` |
| `R6_weibull_inf` | `horizon_days=None`, `tail_factor=1.0` |
| `R7_loglogistic` | `curve_family="loglogistic"` |
| `R8_first365` | `method="first365"`, `unit="season"` |
| `R10_disc8` | `discount_rate=0.08` |
| `R11a_fx2025` | `fx_mode="fixed_2025"` |
| `R11b_cpi2025` | `price_basis="cpi_2025"` |
| `R12a_cost_low` / `R12b_cost_high` | `cost_bound="low"` / `"high"` |
| `R13a_fy2023` / `R13b_fy2024` | `bench_year=2023` / `2024`, 둘 다 `include_other=False` |
| `R14_no_other` | `include_other=False` |
| `R16_curve_all_kr` | `curve_sample="korean_scripted_all"` |
| `R17_no_sequel` | `sequel_dummy=False` |
| `R18_mean_ratio` | `aggregation="mean_of_ratios"` |

`ingest.load_report`의 동작:
- **헤더 찾기:** 첫 번째 비어 있지 않은 셀이 `"Title"`인 행을 헤더로 쓰고, 그 열부터 컬럼 수만큼 읽음.
- **시트명 매핑:** `{"Engagement":"mixed","TV":"tv","Shows":"tv","Film":"film","Movies":"film"}`. 목록에 없는 시트명이면 `ValueError(f"unknown sheet {name}")`.
- **제목 분리:** `" // "`로 나눠 `title_en`/`title_orig`에 넣음. 구분자가 없으면 `title_orig`는 NaN.
- **Other 행:** `is_other = title in {"Other Shows","Other Movies"}`.
- **공개일:** datetime 또는 `"YYYY-MM-DD"` 문자열을 받고, `"*"`나 빈 값은 NaT로 둠.
- **러닝타임:** `"h:mm"`에서 끝의 `*`를 떼고 시간 단위 float로 바꿈. `"*"`나 컬럼이 없으면 NaN.
- **필터:** `Hours Viewed`가 숫자가 아닌 행(각주 등)은 버림.

`ingest.load_all`: `raw_dir/engagement/engagement_{period}.xlsx`를 `PERIOD_ORDER` 순서로 읽음. 파일이 하나라도 없으면 `FileNotFoundError`.
- 공개일은 반드시 `load_report` 안에서 **파일별로** datetime64로 바꾼 뒤에 합침.
- 합친 뒤에 문자열을 한꺼번에 `pd.to_datetime`하면 형식 추론 때문에 조용히 NaT가 됨(설계 §3.1-11).

- [ ] **Step 4: 테스트 통과를 확인함**

Run: `python -X utf8 -m pytest tests/test_ingest.py -v` → 4 passed

- [ ] **Step 5: 실제 데이터로 검증함**

Run: `python -X utf8 -c "from pathlib import Path; from gfb.ingest import load_all; e=load_all(Path('data/raw')); print(e.groupby(['period','is_other']).hours.agg(['size','sum']))"`

기대값 (작품 행 수, 시간 합계):

| 기간 | 작품 행 수 | 시간 합계 | Other 행 |
| --- | --- | --- | --- |
| 2023H1 | 18,214 | 93,455,200,000 | 없음 |
| 2023H2 | 15,994 | 90,023,100,000 | 없음 |
| 2024H1 | 16,161 | 94,003,500,000 | 없음 |
| 2024H2 | 15,563 | 94,115,100,000 | 없음 |
| 2025H1 | 16,182 | 95,186,500,000 | 없음 |
| 2025H2 | 16,468 | 95,450,600,000 | 2행, 757,200,000 |
| 2026H1 | 17,370 | 96,804,600,000 | 2행, 859,900,000 |

공개일이 있는 행 수도 확인함: `e.groupby('period').release_date.count()` → 4,855 / 4,968 / 5,069 / 4,984 / 5,474 / 5,716 / 6,046 (2023H1 → 2026H1). 값이 하나라도 작으면 날짜 파싱이 행을 잃은 것임.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml gfb/ tests/test_ingest.py && git commit -m "feat: engagement report loader and preregistered params"
```

---

### Task 2: 넷플릭스 기준값(η_N, h, m)과 환율

**Files:**
- Modify: `gfb/ingest.py`
- Create: `gfb/valuation.py`, `data/manual/netflix_financials.csv`
- Test: `tests/test_ingest.py`, `tests/test_valuation.py`

**Interfaces:**
- Consumes: `load_all`, `params.OTHER_FOOTNOTE_HOURS`
- Produces:
  - `ingest.netflix_total_hours(eng: pd.DataFrame, year: int, include_other: bool) -> float`
  - `ingest.load_financials(path: Path) -> pd.DataFrame` (index `year`, 컬럼 `revenue, content_amortization, operating_income`, 단위는 달러)
  - `ingest.fx_annual(path: Path) -> dict[int, float]` (KRW per USD, 연평균)
  - `ingest.load_cpi(path: Path) -> dict[int, float]` (`data/manual/us_cpi.csv`의 year → cpi)
  - `ingest.fetch_missing(manifest: Path, raw_dir: Path) -> list[str]` (없는 파일만 내려받고, 받은 경로 목록을 반환)
  - `valuation.Bench` (frozen: `eta_N: float`, `h: dict[str,float]`, `m: dict[str,float]`)
  - `valuation.netflix_benchmarks(fin_row: Mapping[str, float], total_hours: float) -> Bench`

- [ ] **Step 1: 재무 CSV를 만듦.** 아래 값을 그대로 넣음 (출처: XBRL companyfacts, FY2025 10-K 현금흐름표의 비교 연도 열).

```csv
year,revenue,content_amortization,operating_income,source
2023,33723297000,14197437000,6954003000,"10-K FY2023 XBRL; amortization: FY2025 10-K cash flow statement"
2024,39000966000,15301517000,10417614000,"10-K FY2024 XBRL; amortization: FY2025 10-K cash flow statement"
2025,45183036000,16422166000,13326603000,"10-K FY2025 (acc 0001065280-26-000034)"
```

`data/manual/us_cpi.csv`도 만듦. 컬럼은 `year,cpi,source`이고, BLS CPI-U(CUUR0000SA0) 연평균을 넣음.
- 2024 = 313.689 (월별 12개월 평균, 2026-11-24 확인).
- 2025 = BLS가 공표한 연평균 값을 넣음. 2025년 10월은 BLS가 발표하지 않았으므로, 11개월 평균(321.943)과 다르면 공표값을 쓰고 source에 그 사실을 적음.
- 2023 = BLS 표에서 옮겨 넣음. 공개 API v1은 최근 3년만 돌려줘서 2023년은 받지 못했음.
- 2026 = 연중 월평균.

- [ ] **Step 2: 실패하는 테스트를 작성함**

```python
# tests/test_ingest.py (append)
import json
from gfb.ingest import netflix_total_hours, fx_annual

def test_total_hours_adds_footnote_other_once():
    eng = pd.DataFrame({"period": ["2025H1", "2025H2", "2025H2"], "hours": [100, 200, 10], "is_other": [False, False, True]})
    assert netflix_total_hours(eng, 2025, include_other=True) == 100 + 662_600_000 + 210
    assert netflix_total_hours(eng, 2025, include_other=False) == 300

def test_total_hours_unknown_other_raises():
    eng = pd.DataFrame({"period": ["2023H1", "2023H2"], "hours": [1, 2], "is_other": [False, False]})
    with pytest.raises(ValueError, match="2023H1"):
        netflix_total_hours(eng, 2023, include_other=True)

def test_fx_annual(tmp_path):
    p = tmp_path / "fx.json"
    p.write_text(json.dumps({"rates": {"2023-01-02": {"KRW": 1300}, "2023-06-01": {"KRW": 1310}, "2024-01-02": {"KRW": 1400}}}))
    assert fx_annual(p) == {2023: 1305.0, 2024: 1400.0}
```

```python
# tests/test_valuation.py
import pytest
from gfb.valuation import netflix_benchmarks

def test_benchmarks_identity():
    b = netflix_benchmarks({"revenue": 45.0, "content_amortization": 15.0, "operating_income": 12.0}, total_hours=180.0)
    assert b.eta_N == pytest.approx(12.0)
    assert b.h["low"] * b.eta_N == pytest.approx(1.0)
    assert b.m == pytest.approx({"low": 1.0, "mid": 1.8, "high": 3.0})
```

- [ ] **Step 3: 실패를 확인함** — `python -X utf8 -m pytest tests/test_ingest.py tests/test_valuation.py -v` → FAIL (ImportError)

- [ ] **Step 4: 구현함**
  - `netflix_total_hours`: 해당 연도 H1, H2 두 기간의 작품 행 합계를 구함. `include_other=True`일 때 각 기간 처리:
    - 파일에 Other 행이 있으면 그 행을 포함함.
    - Other 행이 없으면 `OTHER_FOOTNOTE_HOURS[period]`를 더함.
    - 둘 다 없으면 `ValueError(f"Other hours unknown for {period}")`.
  - `fx_annual`: Frankfurter JSON의 `rates[date]["KRW"]`를 연도별로 평균냄.
  - `fetch_missing`: MANIFEST의 각 행에 대해 파일이 없을 때만 `requests.get(url, timeout=60)`로 받음. 해시 검증은 engagement와 wiki 파일만 하고, 불일치하면 경고만 출력함(top10은 매주 바뀌므로 검증하지 않음).
  - `netflix_benchmarks`:
    - `eta_N = H/A`
    - `h = {low: A/H, mid: (A+OI)/H, high: Rev/H}`
    - `m = h / h["low"]`

- [ ] **Step 5: 통과를 확인함** — 같은 명령 → 7 passed (ingest 6, valuation 1)

- [ ] **Step 6: 실제 값을 검증함**

Run: `python -X utf8 -c "from pathlib import Path; from gfb.ingest import *; from gfb.valuation import netflix_benchmarks; e=load_all(Path('data/raw')); H=netflix_total_hours(e,2025,True); f=load_financials(Path('data/manual/netflix_financials.csv')); print(H, netflix_benchmarks(f.loc[2025],H)); print(fx_annual(Path('data/raw/fx/usdkrw_ecb_2020_2026.json')))"`

기대값:
- `H = 192056900000`
- `eta_N ≈ 11.695`
- `h ≈ {low 0.08551, mid 0.15490, high 0.23526}`
- `m ≈ {1, 1.8115, 2.7513}`
- `fx[2023] ≈ 1306.85`, `fx[2024] ≈ 1363.53`, `fx[2025] ≈ 1421.52`

- [ ] **Step 7: Commit** — `git add gfb/ tests/ data/manual/netflix_financials.csv && git commit -m "feat: Netflix benchmarks (eta_N, h, m) and FX"`

---

### Task 3: 한국 작품 추출, title_id, 패널, 라벨 템플릿

**Files:**
- Create: `gfb/titles.py`, `data/manual/crosswalk.csv` (헤더만)
- Test: `tests/test_titles.py`

**Interfaces:**
- Consumes: `load_all`, `params.PERIODS`, `params.AS_OF_PERIOD`
- Produces:
  - `titles.base_title(title_en: str) -> str`
    - 끝의 `: Season N`, `: Limited Series`(뒤에 붙은 부제 포함)를 떼어 냄.
    - `’`를 `'`로 바꾸고, 소문자로 만든 뒤 영숫자만 남김.
  - `titles.assign_title_ids(rows: pd.DataFrame, crosswalk: pd.DataFrame | None) -> pd.DataFrame`
    - `title_id = f"{release:%Y%m%d}_{base_title(title_en)[:16]}"`
    - crosswalk의 `title`이 정확히 일치하면 그 ID로 덮어씀.
    - `kind_resolved` 컬럼을 추가함: 같은 ID의 `tv`/`film` 행 중 최빈값. `mixed`만 있으면 제목에 `: Season N`이나 `: Limited Series`가 있을 때 `tv`, 아니면 `film`.
  - `titles.korean_rows(eng, include: pd.DataFrame | None = None) -> pd.DataFrame`
    - 조건: `~is_other`이고 `release_date`가 있음.
    - 그리고 다음 중 하나: `title`에 한글(`[가-힣]`) 포함, 또는 (`title_en`, `release_date`)가 `include`(`korean_include.csv`)의 (`title`, `release_date`)와 정확히 일치.
  - `titles.latin_korean_candidates(eng, wiki, include) -> pd.DataFrame`
    - 공개일이 있고 한글이 없는 행 중 `base_title`이 위키 한국 목록 key와 같은 것을 모음.
    - 이미 include에 있는 행은 뺌. 결과는 사람이 확인할 목록임.
  - `titles.suspect_splits(ided) -> pd.DataFrame`: 같은 공개일에 title_id가 2개 이상인 경우 → 사람이 검토함.
  - `titles.exposure(release: pd.Timestamp, period: str) -> tuple[float, float]`
    - `t_start = max(0, (p0 - release).days)`, `t_end = (p1 - release).days + 1`
    - `p1 < release`이면 `ValueError`
  - `titles.build_panel(ided, as_of_period=AS_OF_PERIOD) -> pd.DataFrame` 컬럼 `[title_id, period, release_date, t_start, t_end, hours]`
    - 공개일 이후의 모든 기간(as_of까지)을 한 행씩 만들고, 보고서에 없는 기간은 `hours = 0`.
    - 같은 (title_id, period) 행이 2개 이상이면 `ValueError`로 목록을 알림.
  - `titles.gaps(panel) -> pd.DataFrame`: 처음과 마지막 양수 사이에 0이 낀 title_id (QA용)
  - `titles.runtime_by_title(ided) -> pd.Series`: title_id별 `runtime_h` 최댓값
  - `titles.universe(ided, panel) -> pd.DataFrame` 컬럼 `[title_id, title_en, title_ko, kind, release_date, n_periods, hours_total]`
  - `titles.wiki_sections(wiki_dir: Path) -> pd.DataFrame` 컬럼 `[key, wiki_section]`
    - 각 `table.wikitable`의 가장 가까운 h2를 섹션명으로 씀.
    - 한국 작품 판정: 표 바로 앞의 **가장 가까운 h2·h3·h4 하나**가 "Korean"으로 시작하거나, 그 행의 Language 칸에 "Korean"이 있을 때만.
    - "가장 가까운 2개 중 하나"로 하면 Korean 절 다음의 Mandarin 표까지 잡힘. 실제로 57행이 잘못 잡혔음.
    - `key = base_title(제목)[:16]`
  - `titles.label_template(universe, wiki, existing: pd.DataFrame | None) -> pd.DataFrame`
    - 자동 컬럼은 새로 씀.
    - 사람이 채운 컬럼은 `existing`에서 title_id 기준으로 보존함.
    - 새 작품은 행을 추가함.
    - `contract_guess`: wiki_section이 있으면 `"1?"`, 없으면 `"2/3?"`.
  - `titles.LABEL_ENUMS: dict[str, set[str]]`
  - `titles.load_labels(path: Path) -> pd.DataFrame`: enum과 필수값을 검증함. 위반하면 `ValueError`에 행 번호(헤더 = 1행)와 컬럼명을 담음.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_titles.py
import pandas as pd, pytest
from gfb.titles import assign_title_ids, build_panel, exposure, label_template, load_labels, korean_rows, wiki_sections

def _rows(items):  # (title, period, release, kind, hours)
    return pd.DataFrame([{"title": t, "title_en": t.split(" // ")[0], "period": p, "release_date": pd.Timestamp(r),
                          "kind": k, "hours": h, "runtime_h": 1.0, "is_other": False} for t, p, r, k, h in items])

def test_suffix_and_apostrophe_variants_share_id():
    ided = assign_title_ids(_rows([
        ("Siren: Survive the Island: Season 1 // 사이렌: 불의 섬: 시즌 1", "2023H1", "2023-05-30", "mixed", 1),
        ("Siren: Survive the Island: Limited Series // 사이렌: 불의 섬", "2023H2", "2023-05-30", "tv", 1),
        ("Single’s Inferno: Season 3 // 솔로지옥: 시즌 3", "2024H1", "2023-12-12", "tv", 1),
        ("Single's Inferno: Season 3 // 솔로지옥: 시즌 3", "2024H2", "2023-12-12", "tv", 1)]), crosswalk=None)
    assert ided.title_id.nunique() == 2

def test_same_day_different_titles_stay_distinct():
    ided = assign_title_ids(_rows([("Squid Game: Season 3 // 오징어 게임: 시즌 3", "2025H1", "2025-06-27", "tv", 1),
                                   ("Squid Game in Conversation // 오징어 게임 대담", "2025H1", "2025-06-27", "tv", 1)]), None)
    assert ided.title_id.nunique() == 2

def test_crosswalk_overrides():
    cw = pd.DataFrame({"title": ["Weird Name // 이상한"], "release_date": ["2024-01-01"], "title_id": ["fixed_id"]})
    ided = assign_title_ids(_rows([("Weird Name // 이상한", "2024H1", "2024-01-01", "tv", 1)]), cw)
    assert ided.title_id.tolist() == ["fixed_id"]

def test_kind_resolved_from_later_sheets():
    ided = assign_title_ids(_rows([("JUNG_E // 정이", "2023H1", "2023-01-20", "mixed", 1),
                                   ("JUNG_E // 정이", "2023H2", "2023-01-20", "film", 1),
                                   ("Physical: 100: Season 1 // 피지컬: 100: 시즌 1", "2023H1", "2023-01-24", "mixed", 1),
                                   ("Kill Boksoon // 길복순", "2023H1", "2023-03-31", "mixed", 1)]), None)
    k = ided.drop_duplicates("title_id").set_index("title_en").kind_resolved
    assert (k["JUNG_E"], k["Physical: 100: Season 1"], k["Kill Boksoon"]) == ("film", "tv", "film")

def test_panel_one_day_exposure_and_rejects_future_release():
    assert exposure(pd.Timestamp("2023-06-30"), "2023H1") == (0.0, 1.0)
    assert exposure(pd.Timestamp("2023-06-30"), "2023H2") == (1.0, 185.0)
    ided = assign_title_ids(_rows([("Celebrity: Limited Series // 셀러브리티", "2023H1", "2023-06-30", "tv", 2.6e6),
                                   ("Celebrity: Limited Series // 셀러브리티", "2024H1", "2023-06-30", "tv", 5e6)]), None)
    panel = build_panel(ided)
    assert panel.period.tolist() == ["2023H1", "2023H2", "2024H1", "2024H2", "2025H1", "2025H2", "2026H1"]
    assert panel.hours.tolist()[:3] == [2.6e6, 0.0, 5e6]
    bad = assign_title_ids(_rows([("Late // 늦음", "2023H1", "2023-08-01", "tv", 1)]), None)
    with pytest.raises(ValueError, match="Late"):
        build_panel(bad)

def test_panel_rejects_duplicate_period_rows():
    ided = assign_title_ids(_rows([("A // 가", "2024H1", "2024-01-05", "tv", 1), ("A // 가", "2024H1", "2024-01-05", "tv", 2)]), None)
    with pytest.raises(ValueError, match="duplicate"):
        build_panel(ided)

def test_label_template_preserves_human_edits():
    uni = pd.DataFrame({"title_id": ["a", "b"], "title_en": ["A", "B"], "title_ko": ["가", "나"], "kind": ["tv", "tv"],
                        "release_date": pd.to_datetime(["2023-01-01", "2024-01-01"]), "n_periods": [7, 5], "hours_total": [1, 2]})
    wiki = pd.DataFrame({"key": ["a"], "wiki_section": ["Non-English language scripted"]})
    existing = pd.DataFrame({"title_id": ["a"], "stratum": ["scripted_series"], "contract_type": ["1"]})
    t = label_template(uni, wiki, existing).set_index("title_id")
    assert t.loc["a", "stratum"] == "scripted_series" and pd.isna(t.loc["b", "stratum"])
    assert t.loc["b", "contract_guess"] == "2/3?"

def test_korean_rows_includes_confirmed_latin_titles():
    eng = _rows([("The 8 Show: Limited Series", "2024H1", "2024-05-17", "tv", 1),
                 ("The Influencer: Season 1 // La influencer: Temporada 1", "2024H1", "2023-12-13", "tv", 1),
                 ("Doona!: Season 1 // 이두나!: 시즌 1", "2024H1", "2023-10-20", "tv", 1)])
    inc = pd.DataFrame({"title": ["The 8 Show: Limited Series"], "release_date": pd.to_datetime(["2024-05-17"])})
    assert sorted(korean_rows(eng, inc).title_en) == ["Doona!: Season 1", "The 8 Show: Limited Series"]
    assert korean_rows(eng).title_en.tolist() == ["Doona!: Season 1"]

def test_wiki_sections_uses_nearest_heading_only(tmp_path):
    (tmp_path / "w.html").write_text(
        "<h2>Non-English language scripted</h2><h3>Korean</h3>"
        "<table class='wikitable'><tr><th>Title</th></tr><tr><td>Doona!</td></tr></table>"
        "<h3>Mandarin</h3><table class='wikitable'><tr><th>Title</th></tr><tr><td>Triad Princess</td></tr></table>"
        "<h2>Feature films</h2><table class='wikitable'><tr><th>Title</th><th>Language</th></tr>"
        "<tr><td>Kill Boksoon</td><td>Korean</td></tr><tr><td>Leo</td><td>English</td></tr></table>", encoding="utf-8")
    w = wiki_sections(tmp_path)
    assert sorted(w.key) == ["doona", "killboksoon"]

def test_load_labels_rejects_bad_enum(tmp_path):
    p = tmp_path / "l.csv"
    p.write_text("title_id,stratum,contract_type,contract_grade,contract_source,franchise_id,season_no,release_pattern,release_date\n"
                 "a,scripted_series,①,C,http://x,f,1,binge,2023-01-01\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"row 2.*contract_type"):
        load_labels(p)
```

- [ ] **Step 2: 실패를 확인함** — `python -X utf8 -m pytest tests/test_titles.py -v` → FAIL (ImportError)

- [ ] **Step 3: 시그니처대로 구현함.**
  - 위키 파싱은 bs4와 `lxml`을 씀.
  - 라벨 로더는 `contract_type`이 비어 있는 행을 허용함(작업 중인 상태). 다만 채워진 값은 enum 안에 있어야 함.

- [ ] **Step 4: 통과를 확인함** — 같은 명령 → 10 passed

- [ ] **Step 5: CLI `universe`를 추가하고 실제 데이터로 돌림.** 이 단계는 Task 8의 `gfb/run.py`를 먼저 만들어 둠(`main`에 `universe`, `totals` 서브커맨드만 있는 상태).
  - `universe`가 쓰는 파일:
    - `data/interim/kr_universe.csv`
    - `data/interim/suspect_splits.csv`
    - `data/interim/gaps.csv`
    - `data/interim/latin_korean_candidates.csv` (RS1이 확인해 include에 옮김)
    - `data/manual/title_labels.csv` (템플릿이고, 기존 편집은 보존함)
  - `data/manual/korean_include.csv`는 위 계약표의 3행으로 미리 만들어 둠.
  - 템플릿 범위: 한국 작품 중 공개일 ≥ 2023-01-01인 전체, 그리고 2016-01-01 ~ 2022-12-31 공개된 `kind_resolved == "tv"` 작품(곡선 공여작).

Run: `python -X utf8 -m gfb.run universe`

기대값:
- 2023-01-01 ~ 2026-06-30 공개 한국 title_id는 **약 159개** (한글 157 + include 2). 탐색 추출값이며, ±5를 넘으면 `suspect_splits.csv`를 보고 crosswalk로 고침.
- `latin_korean_candidates.csv`에는 Glitch(호주), Unlocked(2017), The Influencer(2023-12-13, 스페인)처럼 이름만 같은 작품이 나옴. 이것들은 include에 넣지 않음.
- `"Squid Game: Season 2"`는 ID 하나에 기간이 `2024H2~2026H1`.
- KPop Demon Hunters는 없음.
- 사이렌은 ID가 하나.

- [ ] **Step 6: Commit** — `git add gfb/titles.py gfb/run.py tests/test_titles.py data/manual/crosswalk.csv data/manual/title_labels.csv && git commit -m "feat: Korean title universe, ids, panel and label template"`

---

### Task 4: 감쇠 곡선 (방법 1의 핵심)

**Files:**
- Create: `gfb/curve.py`, `tests/conftest.py`
- Test: `tests/test_curve.py`

**Interfaces:**
- Consumes: 패널 형식 `[title_id, period, release_date, t_start, t_end, hours]`, 그리고 라벨의 `franchise_id, season_no, release_date`
- Produces:
  - `curve.weibull_cdf(t: np.ndarray, scale: float, shape: float) -> np.ndarray`
  - `curve.loglogistic_cdf(t, scale, shape) -> np.ndarray`: F = 1/(1 + (t/scale)^(−shape))
  - `CDFS: dict[str, Callable]`
  - `curve.CurveFit` (frozen: `family, scale, shape, beta, loglik, n_titles`; 메서드 `cdf(t) -> np.ndarray`)
  - `curve.add_sequel_flags(panel, labels) -> pd.DataFrame`: `sequel` 컬럼(0/1)을 추가함.
    - 같은 `franchise_id`에서 `season_no`가 더 큰 시즌의 `release_date`가 [기간 시작일 − 90일, 기간 마지막 날] 안에 있으면 1.
    - 90일 상수는 `params.SEQUEL_LOOKBACK_DAYS = 90`.
  - `curve.loglik(panel, family: str, scale: float, shape: float, beta: float) -> float` (아래 프로파일 우도, 최적화의 목적함수)
  - `curve.fit_curve(panel, family="weibull", sequel_dummy=True) -> CurveFit`
  - `curve.profile_H(panel, fit) -> pd.Series` (title_id별 Ĥ_i)
  - `curve.ultimate_hours(panel, fit, horizon_days: int | None, tail_factor: float) -> pd.Series`

- [ ] **Step 1: 시뮬레이션 헬퍼를 만듦** (`tests/conftest.py`). 정답을 정하는 테스트 코드이므로 본문을 그대로 씀.

```python
import numpy as np, pandas as pd
from gfb.params import PERIODS, PERIOD_ORDER
from gfb.titles import exposure
from gfb.curve import CDFS, add_sequel_flags

def simulate_panel(n=120, scale=120.0, shape=0.6, boost=1.0, seed=0, family="weibull"):
    """Noise-free half-year hours from a known curve. Every 4th title (i%4==0) gets a season-2 released 400 days later;
    season 1's hours in season-2's release period are multiplied by `boost`. Returns (panel, true_H, labels)."""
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
```

- [ ] **Step 2: 실패하는 테스트를 작성함**

```python
# tests/test_curve.py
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
```

- [ ] **Step 3: 실패를 확인함** — `python -X utf8 -m pytest tests/test_curve.py -v` → FAIL (ImportError)

- [ ] **Step 4: 구현함.** 시그니처와 테스트만으로는 정해지지 않는 알고리즘은 다음과 같음.

```text
g_ik(θ) = max(F(t_end) − F(t_start), 1e-12) · exp(β·sequel_ik)      # β fixed at 0 when sequel_dummy=False
Profile: Ĥ_i = Y_i / G_i,  Y_i = Σ_k y_ik,  G_i = Σ_k g_ik          # titles with Y_i = 0 are dropped
ℓ(θ) = Σ_ik y_ik·log g_ik + Σ_i Y_i·log(Y_i/G_i) − Σ_i Y_i           # y in millions of hours
θ = (log λ, log κ, β), start (log 150, log 0.7, 0), scipy.optimize.minimize(-ℓ, method="Nelder-Mead",
    options={"xatol":1e-8, "fatol":1e-10, "maxiter":20000}); raise RuntimeError if not res.success
ultimate: T_i = max t_end; obs_i = Σ y_ik
    horizon None → obs_i + Ĥ_i·(1 − F(T_i))
    else         → raise ValueError("... past horizon: ids") if any T_i ≥ horizon; tail_factor·(obs_i + Ĥ_i·(F(h) − F(T_i)))
```

`profile_H`는 주어진 곡선으로 아무 패널이든 Ĥ를 다시 계산함. 그래서 적합하지 않은 작품에도 쓸 수 있음.

- [ ] **Step 5: 통과를 확인함** — 같은 명령 → 7 passed

- [ ] **Step 6: Commit** — `git add gfb/curve.py tests/conftest.py tests/test_curve.py && git commit -m "feat: continuous-time decay curve with profiled title effects"`

---

### Task 5: 비용 입력 검증과 지급액(USD) 환산

**Files:**
- Modify: `gfb/valuation.py`
- Create: `data/manual/costs.csv` (헤더만)
- Test: `tests/test_valuation.py`

**Interfaces:**
- Produces:
  - `valuation.COST_COLUMNS` (계약표 순서 그대로)
  - `valuation.load_costs(path: Path, valid_title_ids: set[str]) -> pd.DataFrame`: `title_ids`를 `list[str]`로 파싱함. 빈 파일이면 빈 DataFrame.
  - `valuation.select_costs(costs, grades: tuple[str, ...]) -> pd.DataFrame`
    - 등급 필터를 적용함.
    - 같은 그룹(`frozenset(title_ids)`) 안에서는 등급 A > B > C, 등급이 같으면 `source_date`가 최신인 행을 고름.
    - 한 title_id가 서로 다른 그룹 2개에 들어 있으면 `ValueError`.
  - `valuation.payments_usd(costs, runtime_h: pd.Series, release_year: pd.Series, fx: dict[int,float], phi: float, bound: str = "mid", fx_mode: str = "release_year", cpi: dict[int, float] | None = None) -> pd.Series` (index title_id)
    - `cpi`가 주어지면 USD 값에 `cpi[2025] / cpi[release_year]`를 곱함(R11b).
  - `valuation.flag_lower_bounds(costs, bounds: pd.Series) -> pd.DataFrame`
    - `bounds`는 title_id → DART 하한(KRW). Task 5b가 만들고 RS3이 연결함.
    - `lb_violation` 컬럼을 추가함: KRW 비용 그룹의 amount가 그 그룹에 속한 작품 하한의 합보다 작으면 True.
    - `Config.exclude_lb_violations`가 켜지면 analyze가 C등급 위반 행을 뺌.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_valuation.py (append)
import pandas as pd
from gfb.valuation import load_costs, select_costs, payments_usd

HDR = "cost_id,title_ids,amount,currency,basis,amount_low,amount_high,grade,source_url,source_date,quote,entered_by\n"

def _costs(tmp_path, body, ids=("A", "B", "C")):
    p = tmp_path / "c.csv"; p.write_text(HDR + body, encoding="utf-8")
    return load_costs(p, set(ids))

def test_load_costs_rejects_unit_suffix_and_commas(tmp_path):
    for bad in ("253억", '"25,300,000,000"'):
        with pytest.raises(ValueError, match=r"row 2.*amount"):
            _costs(tmp_path, f"c1,A,{bad},KRW,payment,,,C,http://x,2024-01-01,q,me\n")

def test_load_costs_requires_source_basis_and_known_title(tmp_path):
    with pytest.raises(ValueError, match="source_url"):
        _costs(tmp_path, "c1,A,100,KRW,payment,,,C,,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="basis"):
        _costs(tmp_path, "c1,A,100,KRW,,,,C,http://x,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="Z"):
        _costs(tmp_path, "c1,Z,100,KRW,payment,,,C,http://x,2024-01-01,q,me\n")

def test_load_costs_range_must_bracket_amount(tmp_path):
    with pytest.raises(ValueError, match="amount_low"):
        _costs(tmp_path, "c1,A,100,KRW,payment,150,200,C,http://x,2024-01-01,q,me\n")

def test_select_costs_prefers_grade_then_date(tmp_path):
    c = _costs(tmp_path, "c1,A,100,KRW,payment,,,C,http://x,2024-05-01,q,me\n"
                         "c2,A,200,KRW,payment,,,B,http://y,2023-01-01,q,me\n"
                         "c3,A,300,KRW,payment,,,B,http://z,2024-01-01,q,me\n")
    assert select_costs(c, ("A", "B", "C")).cost_id.tolist() == ["c3"]
    assert select_costs(c, ("C",)).cost_id.tolist() == ["c1"]

def test_select_costs_rejects_title_in_two_groups(tmp_path):
    c = _costs(tmp_path, "c1,A;B,100,KRW,payment,,,C,http://x,2024-01-01,q,me\nc2,A,50,KRW,payment,,,C,http://y,2024-01-01,q,me\n")
    with pytest.raises(ValueError, match="A"):
        select_costs(c, ("A", "B", "C"))

def test_payments_usd_fx_basis_allocation_and_bounds(tmp_path):
    c = select_costs(_costs(tmp_path, "c1,A,13000000000,KRW,payment,12000000000,14000000000,C,http://x,2024-01-01,q,me\n"
                                      "c2,B;C,26000000000,KRW,budget,,,C,http://y,2024-01-01,q,me\n"), ("C",))
    rt, yr, fx = pd.Series({"A": 1.0, "B": 6.0, "C": 2.0}), pd.Series({"A": 2023, "B": 2023, "C": 2023}), {2023: 1300.0, 2025: 1400.0}
    p = payments_usd(c, rt, yr, fx, phi=1.1)
    assert p.to_dict() == pytest.approx({"A": 10_000_000, "B": 16_500_000, "C": 5_500_000})
    assert payments_usd(c, rt, yr, fx, 1.1, bound="low")["A"] == pytest.approx(12e9 / 1300)
    assert payments_usd(c, rt, yr, fx, 1.1, fx_mode="fixed_2025")["A"] == pytest.approx(13e9 / 1400)
    assert payments_usd(c, rt, yr, fx, 1.1, cpi={2023: 300.0, 2025: 330.0})["A"] == pytest.approx(13e9 / 1300 * 1.1)

def test_flag_lower_bounds(tmp_path):
    from gfb.valuation import flag_lower_bounds
    c = _costs(tmp_path, "c1,A,5000000000,KRW,payment,,,C,http://x,2024-01-01,q,me\n"
                         "c2,B,90000000000,KRW,payment,,,C,http://y,2024-01-01,q,me\n")
    f = flag_lower_bounds(c, pd.Series({"A": 7_500_000_000.0})).set_index("cost_id")
    assert f.loc["c1", "lb_violation"] and not f.loc["c2", "lb_violation"]
```

- [ ] **Step 2: 실패를 확인함** — `python -X utf8 -m pytest tests/test_valuation.py -v` → FAIL

- [ ] **Step 3: 구현함**
  - `amount`는 `str.isdigit()`인 문자열만 받음.
  - USD 행은 환율을 조회하지 않음. 그래서 fx에 해당 연도가 없어도 됨.
  - 오류 메시지는 `f"row {i+2}: {col} …"` 형식으로 함.
  - 여러 작품을 묶은 비용은 `runtime_h` 비율로 배분함. 그 그룹의 runtime 중 하나라도 NaN이면 균등 배분함.
  - `bound="low"/"high"`인데 해당 값이 비어 있으면 `amount`를 씀.

- [ ] **Step 4: 통과를 확인함** — 같은 명령 → 8 passed

- [ ] **Step 5: Commit** — `git add gfb/valuation.py tests/test_valuation.py data/manual/costs.csv && git commit -m "feat: validated cost table and USD payment conversion"`

---

### Task 5b: DART 공급계약 공시 수집 (계약유형 근거, 유보가 끝난 금액, 계약금액 하한)

**Files:**
- Create: `gfb/dart.py`
- Test: `tests/test_dart.py`
- Output: `data/interim/dart_filings.csv`. RS3이 이를 `data/manual/dart_contracts.csv`로 옮겨 title_id에 연결함.

**Interfaces:**
- Produces:
  - `dart.parse_filing(text: str) -> dict`
    - 키: `contract_desc, program, amount_krw: int | None, revenue_krw: int | None, counterparty, reserve_until: str | None, is_correction: bool`
    - 입력은 공시 원문을 태그 제거하고 공백을 정리한 텍스트임.
    - 정정 공시는 "정정후" 본문 값을 씀.
  - `dart.lower_bound(revenue_krw: int | None, market: str) -> float | None` = `DART_THRESHOLD_RATE[market] × revenue`. 비율을 모르는 시장이면 None.
  - `dart.sweep(api_key: str, start: str, end: str, cache_dir: Path) -> pd.DataFrame`
    - 3개월 창마다 `list.json`(`pblntf_ty="I"`, corp_code 없음)을 페이지 끝까지 읽음.
    - `report_nm`에 "단일판매ㆍ공급계약"이 있는 공시의 `document.xml`을 cache에 받음(이미 있으면 건너뜀).
    - 원문에 Netflix나 넷플릭스가 있는 공시만 `parse_filing`해서 반환함.
    - 결과 컬럼: `rcept_no, corp_name, stock_market, rcept_dt` + parse 결과 + `lower_bound_krw`.
    - `stock_market`은 list.json의 `corp_cls`를 바꾼 값임(Y → KOSPI, K → KOSDAQ, 나머지 → OTHER).
    - `gfb/run.py`에 `dart` 서브커맨드를 추가함.
    - **키는 절대 출력·로그·예외 메시지에 남기지 않음.** `requests` 예외는 URL 없이 예외 이름만 다시 던짐.
    - 키는 `.env`의 `DART_API_KEY`에서 읽음. `.env`는 이미 git에서 제외되어 있음.

- [ ] **Step 1: 실패하는 테스트를 작성함.** 2026-11-24에 확인한 실제 공시 원문을 줄여서 씀.

```python
# tests/test_dart.py
from gfb.dart import parse_filing, lower_bound

KILLER_PARADOX = ("정정신고(보고) 정정일자 2025-08-19 3. 정정사유 유보기한 종료에 따른 유보사항 공시 - 단일판매ㆍ공급계약체결 "
    "1. 판매ㆍ공급계약 내용 OTT 콘텐츠 제작계약 2. 계약내역 조건부 계약여부 미해당 확정 계약금액 17,769,380,521 조건부 계약금액 - "
    "계약금액 총액(원) 17,769,380,521 최근 매출액(원) 50,933,935,065 매출액 대비(%) 34.88 3. 계약상대방 Netflix Worldwide Entertainment, LLC "
    "6. 주요 계약조건 계약금ㆍ선급금 유무 무 대금지급 조건 등 1) 공급물품: 드라마 <살인자ㅇ난감 시즌1> 2) 제작편수: 8부작 "
    "9. 공시유보 관련내용 유보기한 - 유보사유 -")
CASHERO = ("단일판매ㆍ공급계약체결(자회사의 주요경영사항) 체결계약명 넷플릭스 오리지널 드라마 제작 공급 계약 2. 계약내역 계약금액(원) - "
    "최근매출액(원) 569,052,899,734 매출액대비(%) - 3. 계약상대 Netflix Worldwide Entertainment, LLC "
    "6. 주요 계약조건 - 프로그램명 : 드라마 <캐셔로> - 계약금액 : 유보기한 종료 후 공개예정 "
    "8. 공시유보 관련내용 유보사유 경영상 비밀유지 유보기한 2028-12-31")

def test_parse_disclosed_correction():
    p = parse_filing(KILLER_PARADOX)
    assert (p["amount_krw"], p["revenue_krw"], p["program"], p["reserve_until"], p["is_correction"]) == \
           (17_769_380_521, 50_933_935_065, "살인자ㅇ난감 시즌1", None, True)

def test_parse_withheld_original():
    p = parse_filing(CASHERO)
    assert (p["amount_krw"], p["program"], p["reserve_until"], p["is_correction"]) == (None, "캐셔로", "2028-12-31", False)
    assert "오리지널" in p["contract_desc"]

def test_lower_bound_only_for_known_market():
    assert lower_bound(753_145_749_935, "KOSDAQ") == pytest.approx(75_314_574_993.5)
    assert lower_bound(569_052_899_734, "KOSPI") is None
```

(맨 위에 `import pytest`를 넣음.)

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_dart.py -v` → 3 passed

- [ ] **Step 3: 실제로 수집함.** 2020-01-01 ~ 수집일 범위.

Run: `python -X utf8 -m gfb.run dart`

기대값: 2026-11-24 표본 점검(상장 제작사 10곳)에서 넷플릭스 관련 공시를 18건 확인함. 전체 상장사를 훑으므로 이보다 많아야 정상임. 반드시 들어 있어야 하는 건:
- 쇼박스 2025-08-19 정정(살인자ㅇ난감, 17,769,380,521원)
- 쇼박스 2024-07-31 정정(야차 라이선스, 15,000,000,000원)
- 콘텐트리중앙 2024-04-17(캐셔로, 2028-12-31까지 유보)

- [ ] **Step 4: Commit** — `git add gfb/dart.py tests/test_dart.py && git commit -m "feat: DART supply-contract sweep for contract type, amounts and lower bounds"`

---

### Task 6: 백테스트, 365일 배분, 할인 (방법 선택 관문)

**Files:**
- Modify: `gfb/curve.py`, `gfb/titles.py`, `gfb/run.py`
- Test: `tests/test_curve.py`, `tests/test_titles.py`

**Interfaces:**
- Consumes: `fit_curve`, `profile_H`, `exposure`, `params.BACKTEST_COHORTS`, `params.BACKTEST_TOL`
- Produces:
  - `curve.first_n_days_hours(panel, fit, n_days=365) -> pd.Series`
    - 기간마다 y × clip((F(min(t_end,n)) − F(t_start)) / (F(t_end) − F(t_start)), 0, 1)을 더함.
    - max t_end < n인 작품은 NaN.
  - `curve.lifetime_share(fit, n_days, horizon_days, tail_factor) -> float` = F(n) / (F(h)·TF)
  - `curve.discount_factor(fit, rate: float) -> float`
    - E_F[(1+rate)^(−t/365)]를 t = 0..36500일 격자의 dF로 계산함.
    - rate = 0이면 정확히 1.0.
  - `curve.backtest(panel, cohorts: dict[str, list[str]], family: str, sequel_dummy: bool, target_period: str = "2026H1") -> pd.DataFrame` 컬럼 `[cohort, title_id, pred, actual, err]`
    - 각 코호트 c마다 정보 시점 = c의 다음 기간으로 둠.
    - 정보 시점까지의 패널로 곡선을 적합함.
    - 예측값: pred = (정보 시점까지 관측한 합) + Ĥ·(F(T_target) − F(T_asof)). Ĥ는 정보 시점까지의 패널로 계산함.
    - 실제값: actual = target_period까지 관측한 합.
  - `curve.backtest_summary(bt) -> dict`: `{"agg_err": Σpred/Σactual − 1, "median_ape": …, "n": …, "pass": |agg_err| ≤ BACKTEST_TOL}`
  - `titles.netflix_tv_panel(eng, crosswalk) -> pd.DataFrame`
    - 대상: Other가 아닌 모든 행 중 공개일이 있고, `kind_resolved == "tv"`이며, 공개일 ≥ `CURVE_MIN_RELEASE`.
    - ID는 `assign_title_ids`로 같은 규칙을 씀.
    - 결과는 패널 형식.
  - **`titles.decision_units(labels, cfg) -> pd.DataFrame`** 컬럼 `[title_id, unit_id]`
    - 원래 Task 8에 있던 함수인데, 백테스트(Step 5)가 먼저 필요해서 여기로 옮김.
    - 시즌 선택: `stratum == cfg.stratum`, `contract_type == "1"`, `release_window` 안.
    - 첫 ①시즌 공개일 = 같은 franchise_id의 `contract_type=="1"` 시즌 중 최소 release_date(연도 제한 없음).
    - `first_original_in_window`이면 첫 ①시즌 공개일 ≥ 창 시작인 프랜차이즈만 남김.
    - `unit_id`: 프랜차이즈 단위면 franchise_id, 시즌 단위면 title_id.
  - **`titles.curve_panel(panel, labels, cfg) -> tuple[pd.DataFrame, bool]`** (패널, fallback 여부)
    - 원래 Task 8에 있던 함수이고, `Inputs` 대신 DataFrame을 직접 받음.
    - 대상: `stratum` 일치, 공개일 ≥ 2016-01-01, `release_pattern != "split"`, `contract_type`은 `{"1"}` 또는 `{"1","2","3"}`(korean_scripted_all).
    - korean_scripted_all이면 ②③ 작품의 마지막 양수 기간 뒤에 오는 0인 행을 버림. 서비스에서 내려간 경우로 보기 때문임(설계 R16).
    - 두 기간 이상 관측된 작품이 15개 미만이면 scripted_series 곡선 표본으로 대체하고 fallback을 True로 함.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_curve.py (append)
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
```

```python
# tests/test_titles.py (append) — the first-original-season rule with the real cases
def test_decision_units_first_original_rule():
    from dataclasses import replace
    from gfb.params import PRIMARY
    from gfb.titles import decision_units
    lab = pd.DataFrame({
        "title_id": ["dp1", "dp2", "wh1", "wh2", "gc1", "gc2", "bh2"],
        "franchise_id": ["dp", "dp", "wh", "wh", "gc", "gc", "bh"], "season_no": [1, 2, 1, 2, 1, 2, 2],
        "contract_type": ["1", "1", "3", "1", "1", "1", "1"], "stratum": "scripted_series",
        "release_date": pd.to_datetime(["2021-08-27", "2023-07-28", "2025-03-25", "2025-04-25",
                                        "2023-12-22", "2024-09-27", "2026-04-03"])})
    du = decision_units(lab, PRIMARY)
    # D.P. S2: first original season is 2021 → out; Weak Hero Class 1 is licensed → Class 2 stands alone; Bloodhounds S2 is past the window
    assert du.set_index("title_id").unit_id.to_dict() == {"gc1": "gc", "gc2": "gc", "wh2": "wh"}
    du3 = decision_units(lab, replace(PRIMARY, unit="season", first_original_in_window=False))
    assert "dp2" in set(du3.title_id) and (du3.unit_id == du3.title_id).all()
```

- [ ] **Step 2: 실패를 확인함** — `python -X utf8 -m pytest tests/test_curve.py -v` → FAIL

- [ ] **Step 3: 시그니처대로 구현함.**

- [ ] **Step 4: 통과를 확인함** — `python -X utf8 -m pytest tests/test_curve.py tests/test_titles.py -v` → curve 10 passed, titles 11 passed

- [ ] **Step 5: 실제 백테스트를 돌림.** RS1 라벨 중 2023H1~2024H1 공개 scripted ① 시즌의 라벨이 끝난 뒤에 실행함.
  - 코호트 선정: `decision_units(labels, PRIMARY)`에 든 시즌 중 그 코호트 기간에 공개됐고, 정보 시점 이후에 같은 프랜차이즈의 속편이 나오지 않은 시즌.
  - 곡선 표본은 `curve_panel(panel, labels, PRIMARY)`를 씀.
  - 라벨이 필요한 범위: 곡선 공여작(2016~2022 TV)과 2023H1~2024H1 공개분 (RS1의 11/30 마감분).

Run: `python -X utf8 -m gfb.run backtest`
- 출력 파일: `outputs/backtest.csv`, `outputs/backtest_decision.json` (`{"agg_err":…, "n":…, "pass":…, "primary_method": "lifetime" | "first365"}`)
- 판정 규칙: `pass`가 false이면 `analyze`가 이 파일을 읽어 주 방법을 `first365`로 바꿈(설계 §5.2). 숫자를 보고 사람이 규칙을 바꾸지 않음.

- [ ] **Step 6: Commit** — `git add gfb/ tests/test_curve.py && git commit -m "feat: rolling backtest gate, first-365-day allocation, discounting"`

---

### Task 7: 가치평가 핵심 (단위, r, d\*, 45칸, 판정)

**Files:**
- Modify: `gfb/valuation.py`
- Test: `tests/test_valuation.py`

**Interfaces:**
- Produces:
  - `valuation.build_units(seasons: pd.DataFrame, hours: pd.Series, pay: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]`
    - 입력 `seasons` 컬럼: `[title_id, unit_id]`
    - 반환 (units, excluded). units 컬럼 `[unit_id, hours, pay, n_seasons]`, excluded 컬럼 `[unit_id, reason]`
    - reason: 한 시즌이라도 비용이 없으면 `"missing_cost"`, 시청시간이 NaN이면 `"missing_hours"`
  - `valuation.relative_efficiency(units, eta_ref: float, aggregation: str = "ratio_of_sums") -> float`
  - `valuation.breakeven_d(r: float, m: float, discount: float = 1.0) -> float` = 1/(m·r·discount)
  - `valuation.grid_45(r_by_phi: dict[float, float], m: dict[str, float], discount: float = 1.0) -> pd.DataFrame`
    - 컬럼 `[h, d, phi, value, positive]`. value = d·m·r·D − 1, positive = value > 1e-12
  - `valuation.verdict(n_positive: int, n_units: int) -> str`
    - n_units < 10이면 `"underpowered"`
    - 그 외에는 ≥30 `"support"`, ≤15 `"reject"`, 나머지 `"depends"`

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_valuation.py (append)
import numpy as np
from gfb.params import PHI_GRID
from gfb.valuation import build_units, relative_efficiency, breakeven_d, grid_45, verdict

M = {"low": 1.0, "mid": 1.8115009311195611, "high": 2.751344493777496}

def test_build_units_bundles_franchise_and_drops_partial_cost():
    seasons = pd.DataFrame({"title_id": ["gc1", "gc2", "bk1", "x1", "x2"], "unit_id": ["gc", "gc", "bk", "x", "x"]})
    hours = pd.Series({"gc1": 300.0, "gc2": 100.0, "bk1": 50.0, "x1": 10.0, "x2": 5.0})
    units, excl = build_units(seasons, hours, pd.Series({"gc1": 10.0, "gc2": 5.0, "bk1": 2.0, "x1": 1.0}))
    assert units.set_index("unit_id").loc["gc", ["hours", "pay", "n_seasons"]].tolist() == [400.0, 15.0, 2]
    assert excl.set_index("unit_id").loc["x", "reason"] == "missing_cost" and "x" not in units.unit_id.values

def test_relative_efficiency_aggregations():
    u = pd.DataFrame({"hours": [100.0, 300.0], "pay": [10.0, 60.0]})
    assert relative_efficiency(u, 5.0) == pytest.approx(400 / 70 / 5)
    assert relative_efficiency(u, 5.0, "mean_of_ratios") == pytest.approx(1.5)

def test_grid_45_counts_and_verdict():
    g = grid_45({p: 2.0 for p in PHI_GRID}, M)       # low d>0.5 →3, mid d>0.276 →4, high d>0.182 →5; ×3 φ
    assert len(g) == 45 and g.positive.sum() == 36 and verdict(36, 20) == "support"

def test_grid_boundary_is_not_positive():
    g = grid_45({p: 2.5 for p in PHI_GRID}, M)       # low h, d=0.4 → exactly 1.0
    assert not g[(g.h == "low") & (g.d == 0.4)].positive.any()

@pytest.mark.parametrize("n,expected", [(30, "support"), (29, "depends"), (16, "depends"), (15, "reject")])
def test_verdict_thresholds(n, expected):
    assert verdict(n, 20) == expected

def test_verdict_underpowered():
    assert verdict(45, 9) == "underpowered"

def test_put_call_parity_identity():
    x = np.random.default_rng(1).lognormal(0, 1.5, 100_000); d, phi = 0.6, 1.1
    C, P = np.maximum(d * x - phi, 0).mean(), np.maximum(phi - d * x, 0).mean()
    assert C - P == pytest.approx((d * x).mean() - phi, abs=1e-12)

def test_squid_game_s1_sanity():
    r = 0.08550677429449294 * (1.65e9 / 21.4e6)       # h_low(FY2025) × η_pay
    assert breakeven_d(r, 1.0) == pytest.approx(0.15168, rel=1e-3)
    assert breakeven_d(r, M["mid"]) == pytest.approx(0.08373, rel=1e-3)
    assert grid_45({p: r for p in PHI_GRID}, M).positive.sum() == 45
```

- [ ] **Step 2: 실패를 확인함** — `python -X utf8 -m pytest tests/test_valuation.py -v` → FAIL

- [ ] **Step 3: 시그니처대로 구현함.**

- [ ] **Step 4: 통과를 확인함** — 같은 명령 → 전부 통과

- [ ] **Step 5: Commit** — `git add gfb/valuation.py tests/test_valuation.py && git commit -m "feat: units, relative efficiency r, breakeven d*, 45-cell verdict"`

---

### Task 8: `analyze` 파이프라인, 부트스트랩, 경계 그림, 사전등록 가드

**Files:**
- Modify: `gfb/run.py`
- Create: `gfb/report.py` (이 태스크에서는 `plot_boundary`만 만듦)
- Test: `tests/test_run.py`

**Interfaces:**
- Consumes: Task 1~7의 모든 Produces
- Produces:
  - `run.Inputs` (frozen)
    - 필드: `panel` (한국 작품 전체, 공개일 ≥ 2016), `labels`, `costs`, `runtime_h: pd.Series`, `fin: pd.DataFrame`, `total_hours: dict[tuple[int,bool], float]`, `fx: dict[int,float]`, `nflx_tv_panel: pd.DataFrame | None`, `cpi: dict[int,float] | None = None`, `dart_bounds: pd.Series | None = None`
    - 마지막 두 필드는 기본값이 있으므로 기존 fixture는 그대로 동작함.
  - `run.load_inputs(root: Path, need_nflx_panel: bool = False) -> Inputs`
  - Task 6의 `titles.decision_units`와 `titles.curve_panel`을 그대로 씀.
  - `run.Result` (frozen)
    - 필드: `cfg, r: dict[float,float], d_star: pd.DataFrame (index h, columns φ), grid, count45: int, verdict: str, units, excluded, fit: CurveFit, discount: float, curve_fallback: bool`
  - `run.analyze(inputs, cfg) -> Result`
  - `run.bootstrap_r(inputs, cfg, B: int, seed: int) -> np.ndarray` (φ = PHI_PRIMARY에서의 r 표본)
  - `run.require_prereg() -> None`
  - `report.plot_boundary(result, bench, path: Path) -> None`
  - CLI `analyze [--boot B] [--dry-run]`

- [ ] **Step 1: 실패하는 테스트를 작성함.** 기대값은 시뮬레이션의 정답에서 계산함. `sim_inputs` fixture는 `tests/conftest.py`에 추가해서 Task 9~12 테스트도 재사용함.

```python
# tests/conftest.py (append)
import pytest
from gfb.run import Inputs

@pytest.fixture
def sim_inputs():
    panel, H, lab = simulate_panel(n=80)
    labels = lab.assign(stratum="scripted_series", contract_type="1", release_pattern="binge")
    sample = labels[(labels.release_date >= "2023-01-01") & (labels.release_date <= "2025-12-31")]
    costs = pd.DataFrame({"cost_id": sample.title_id, "title_ids": [[t] for t in sample.title_id], "amount": 1_000_000,
                          "currency": "USD", "basis": "payment", "amount_low": np.nan, "amount_high": np.nan, "grade": "C",
                          "source_url": "http://x", "source_date": "2024-01-01"})
    fin = pd.DataFrame({"revenue": [45.0], "content_amortization": [15.0], "operating_income": [12.0]}, index=[2025])
    return Inputs(panel=panel, labels=labels, costs=costs, runtime_h=pd.Series(1.0, index=labels.title_id),
                  fin=fin, total_hours={(2025, True): 180.0}, fx={2025: 1400.0}, nflx_tv_panel=None)
```

```python
# tests/test_run.py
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

def test_prereg_guard_blocks_without_tag(monkeypatch):
    monkeypatch.setattr("gfb.run._git_tags", lambda: [])
    with pytest.raises(SystemExit, match="prereg-v1"):
        require_prereg()
```

- [ ] **Step 2: 실패를 확인함** — `python -X utf8 -m pytest tests/test_run.py -v` → FAIL

- [ ] **Step 3: 구현함.** `analyze`의 순서(설계 §5~§7을 그대로 옮긴 것):
  1. `panel = add_sequel_flags(inputs.panel, labels)`.
  2. `cp, fb = curve_panel(...)`, 그다음 `fit = fit_curve(cp, cfg.curve_family, cfg.sequel_dummy)`.
  3. `du = decision_units(labels, cfg)`. `analyze`는 파일을 읽지 않는 순수 함수로 둠.
     - 백테스트 관문은 CLI가 적용함.
     - `outputs/backtest_decision.json`의 `pass`가 false이면 CLI는 `replace(PRIMARY, method="first365", unit="season")`를 주 설정으로 씀.
     - 결정 파일이 없으면 `analyze` 명령을 거부함.
  4. 시청시간을 구함.
     - lifetime이면 `ultimate_hours(panel[du], fit, cfg.horizon_days, cfg.tail_factor)`.
     - first365이면 `first_n_days_hours`를 쓰고, 365일이 안 된 작품은 `"under_365d"`로 제외함.
  5. 기준값을 구함. `bench = netflix_benchmarks(fin.loc[y], total_hours[(y, include_other)])`.
     - `eta_ref = bench.eta_N`.
     - first365이면 여기에 `lifetime_share(fit_N, 365, 1461, cfg.tail_factor)`를 곱함. `fit_N`은 `nflx_tv_panel`에 적합한 곡선이고 β = 0임.
  6. φ마다 반복함.
     - 비용을 고름: `sel = select_costs(costs, cfg.cost_grades)`.
     - `cfg.exclude_lb_violations`이면 `flag_lower_bounds(sel, inputs.dart_bounds)`에서 `grade == "C" & lb_violation`인 행을 빼고 `"lb_violation"`으로 기록함.
     - `pay = payments_usd(sel, …, φ, cfg.cost_bound, cfg.fx_mode, cpi=inputs.cpi if cfg.price_basis == "cpi_2025" else None)`.
     - `units, excl = build_units(du, hours, pay)`.
     - 시청시간 상위 `exclude_top`개 단위를 빼고 `"top_excluded"`로 기록함.
     - `r[φ] = relative_efficiency(units, eta_ref, cfg.aggregation)`.
  7. 할인을 적용함. `D = discount_factor(fit, cfg.discount_rate)`.
  8. 결과를 만듦. `grid_45(r, bench.m, D)`, `verdict(count, len(units))`, `d_star[h][φ] = breakeven_d(r[φ], m[h], D)`.

  기타 구현 사항:
  - **`load_inputs`의 `total_hours`:** 2023~2025년 × include_other ∈ {True, False} 조합을 모두 계산하되, `ValueError`가 나는 조합(2023·2024년의 True)은 건너뜀.
  - **확실한 양수/음수 칸 (설계 §7):** CLI가 부트스트랩 후에 계산함.
    - 각 φ의 구간을 r_lo(φ) = r(φ) · (2.5분위 / r(1.10)), r_hi(φ)도 같은 방식으로 정함.
    - robust_pos = `grid_45(r_lo).positive.sum()`, robust_neg = `(~grid_45(r_hi).positive).sum()`.
    - 두 값을 `primary_result.json`에 `r_ci`와 함께 기록함.
  - **`bootstrap_r`:**
    - 곡선 표본의 franchise_id(없으면 title_id)를 복원 추출함.
    - 중복으로 뽑힌 프랜차이즈는 `f"{id}#{k}"`로 이름을 바꿔 적합함.
    - 표본 단위의 r은 원래 패널에 새 곡선을 적용해 U_j를 다시 구하고, 추출 횟수를 가중치로 써서 Σw·U / Σw·P / eta_ref로 계산함.
  - **`_git_tags()`:** `subprocess.run(["git","tag","--list"], capture_output=True, text=True).stdout.split()`.
  - **`require_prereg`:** `"prereg-v1"`이 없으면 `SystemExit("prereg-v1 태그가 없음: docs/research_design.md 잠금 후 실행")`.
  - **CLI `analyze`가 쓰는 파일:** `outputs/primary_result.json`, `d_star.csv`, `grid45.csv`, `units.csv`, `excluded.csv`, `boundary.png`, `provenance.json`.
    - `provenance.json`에는 git HEAD, 태그, `data/manual/*.csv`의 SHA-256을 기록함.
    - `--dry-run`이면 가드를 건너뛰고 모든 파일명 앞에 `DRYRUN_`을 붙임.
  - **`plot_boundary`:**
    - x축 h는 0.05~0.30, y축 d는 0~1.
    - 경계선 d = 1/(h·η_K^pay·D)을 그리고, 부트스트랩 밴드가 있으면 함께 그림.
    - h 세 점과 d 격자를 표시함.
    - 경계선 위쪽은 "IP 보유가 유리(가설 방향)", 아래쪽은 "양도가 유리"로 표시함.

- [ ] **Step 4: 통과를 확인함** — `python -X utf8 -m pytest -v` → 전부 통과

- [ ] **Step 5: 실제 데이터로 실행함.** 조건: 태그 `prereg-v1`, 비용 동결 태그 `costs-v1`, 그리고 백테스트 결정 파일이 모두 있어야 함.

Run: `python -X utf8 -m gfb.run analyze --boot 1000`

확인할 것:
- `units.csv`의 단위 수와 `excluded.csv`의 사유별 개수가 설계 §4의 예비 개수(약 36개에서 비용 미확보분을 뺀 값)와 맞는지.
- `n < 10`이면 판정이 `underpowered`로 나오는지.

- [ ] **Step 6: Commit** — `git add gfb/ tests/test_run.py && git commit -m "feat: analyze pipeline with bootstrap CI and preregistration guard"`

---

### Task 9: 강건성 표와 비용 확보 편향 진단

**Files:**
- Modify: `gfb/report.py`, `gfb/run.py` (CLI `robustness`)
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: `analyze`, `params.VARIANTS`, `Result`
- Produces:
  - `report.robustness_table(inputs, variants: dict[str, Config], primary: Result) -> pd.DataFrame`
    - 컬럼 `[variant, n_units, r, d_star_mid, count45, verdict, same_verdict]`
    - 첫 행은 `"primary"`, `d_star_mid`는 h=mid, φ=1.10 기준.
    - 한 변형이 실패하면(예: 비용 범위 값이 없음) 그 행의 verdict를 `"error: <msg>"`로 적고 다음 변형을 계속 돌림.
  - `report.jackknife_r(inputs, cfg) -> pd.Series`: 단위를 하나씩 뺀 r (index unit_id)
  - `report.coverage_diagnostic(inputs, cfg) -> dict`
    - 비용이 있는 ① 단위와 없는 ① 단위의 평생 시청시간 중앙값 비를 구함.
    - Mann–Whitney 검정은 `scipy.stats.mannwhitneyu`로 하고 p값을 냄.
    - 두 그룹의 단위 수도 함께 냄.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_report.py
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
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_report.py -v`

- [ ] **Step 3: 실제 실행** — `python -X utf8 -m gfb.run robustness` → `outputs/robustness.csv`, `outputs/jackknife.csv`, `outputs/coverage.json`
  - R8(방법 2)의 같은 단위 비교 대상은 R3임. 결과 문단에서 방법 1(주), R8, R9의 r과 판정 방향을 한 문장으로 적음(설계 §8).

- [ ] **Step 4: Commit** — `git commit -am "feat: robustness table, jackknife and cost-coverage diagnostic"`

---

### Task 10: 2층, 제작사 관점의 위험

**Files:**
- Modify: `gfb/valuation.py`, `gfb/report.py`
- Test: `tests/test_valuation.py`, `tests/test_report.py`

**Interfaces:**
- Produces:
  - `valuation.producer_risk(v: np.ndarray, d: float, phi: float, weights: np.ndarray | None = None) -> dict`
    - 키: `p_loss`, `p_loss_w`, `es`, `es_w`
    - x = d·φ·v. p_loss = mean(x < 1), es = mean(max(0, 1 − x)).
    - `_w`는 weights(= pay)로 가중한 값이며, **설계 §9에서 이쪽을 주 지표로 정함.**
  - `valuation.breakeven_crra(x: np.ndarray, sure: float, w: float, weights: np.ndarray | None = None, gamma_max: float = 50.0) -> float`
    - 최종 자산: 보유 시 W0 − 1 + x, 양도 시 W0 − 1 + sure, W0 = 1/w.
    - CRRA u(c) = c^(1−γ)/(1−γ)이고 γ = 1이면 log.
    - 모든 기대값은 weights로 가중함(None이면 동일 가중).
    - 가중 평균 x ≤ sure이면 0.0을 반환함.
    - [1e-6, gamma_max] 안에서 E[u(보유)] − u(양도) = 0의 근을 `scipy.optimize.brentq`로 찾음. 부호가 바뀌지 않으면 `np.inf`.
    - 보유 시 최종 자산이 0 이하가 되면 `ValueError`.
  - `report.layer2_table(result, bench) -> pd.DataFrame`
    - h = mid, φ = PHI_PRIMARY, d ∈ D_GRID 각각에 대해 `p_loss_w, es_w, gamma_star_w{0.1,0.25,0.5}`(가중치 = pay, 주)와 `p_loss, es`(동일 가중, 보조)를 냄.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_valuation.py (append)
from gfb.valuation import producer_risk, breakeven_crra

def test_producer_risk_simple():
    r = producer_risk(np.array([0.5, 2.0]), d=1.0, phi=1.0, weights=np.array([3.0, 1.0]))
    assert r == pytest.approx({"p_loss": 0.5, "p_loss_w": 0.75, "es": 0.25, "es_w": 0.375})

def test_breakeven_crra_uses_cost_weights():
    x, w8 = np.array([0.5, 2.0]), np.array([3.0, 1.0])     # equal-weight mean 1.25 > 1.1, cost-weighted mean 0.875 < 1.1
    assert breakeven_crra(x, 1.1, 0.25) > 0
    assert breakeven_crra(x, 1.1, 0.25, weights=w8) == 0.0

def test_breakeven_crra_edges_and_monotonicity():
    assert breakeven_crra(np.array([1.0, 1.1]), sure=1.1, w=0.25) == 0.0          # mean ≤ sure → no premium needed
    assert breakeven_crra(np.full(10, 1.3), sure=1.1, w=0.25) == np.inf            # riskless and better → never indifferent
    x = np.array([0.1, 0.2, 3.3])                                                  # mean 1.2 > sure 1.1
    g_small, g_big = breakeven_crra(x, 1.1, w=0.1), breakeven_crra(x, 1.1, w=0.5)
    assert 0 < g_big < g_small                                                     # bigger bet relative to wealth → lower γ*
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_valuation.py -v`

- [ ] **Step 3: 실제 실행** — `python -X utf8 -m gfb.run layer2` → `outputs/layer2.csv`
  - RS8의 상장 제작사 w(작품 비용 ÷ 자기자본) 범위를 표 옆에 함께 적음.

- [ ] **Step 4: Commit** — `git commit -am "feat: producer-side risk layer (loss probability, ES, breakeven CRRA)"`

---

### Task 11: 층별 결과와 사례

**Files:**
- Modify: `gfb/report.py`, `gfb/run.py` (CLI `strata`, `cases`)
- Test: `tests/test_report.py`

**Interfaces:**
- Produces:
  - `report.case_table(hours: float, pay_usd: float, bench: Bench) -> pd.DataFrame`
    - 컬럼 `[h, h_eta, d_star, positive_cells_of_15]`, h마다 한 행.
  - `report.early_shape_check(top10: pd.DataFrame, fit: CurveFit, releases: dict[str, pd.Timestamp]) -> pd.DataFrame`
    - 노트의 "초기 형태 보강"을 구현함. 형태를 점검만 하고, 곡선 추정에는 쓰지 않음.
    - 컬럼 `[season_title, d1, obs_share, fit_share]`.
    - Top 10의 `week`는 그 주의 마지막 날임. d1 = (첫 주 마지막 날 − 공개일) + 1.
    - obs_share = 1주차 시간 / 1~4주차 합. fit_share = F(d1) / F(d1 + 21).
    - `cumulative_weeks_in_top_10`이 1~4로 이어진 작품만 대상으로 함.
  - CLI `strata`: `analyze(replace(PRIMARY, stratum=s))`를 film과 unscripted에 대해 돌림. 결과 파일은 `outputs/strata.csv`이고, `curve_fallback`을 같이 표시하며 판정 컬럼은 비워 둠.
  - CLI `cases`: `outputs/cases.csv`를 씀.
    - <오징어 게임> S1: `SG_S1_HOURS_28D`, `SG_S1_PAY_USD`를 씀. `top10/all-weeks-global.tsv`의 첫 4주 합(1,496.62M시간)을 참고 열로 붙임.
    - KPDH: 보고서에서 `title_en == "KPop Demon Hunters"`인 행의 합을 쓰고, `KPDH_PAY_USD` 두 시나리오로 계산함.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_report.py (append)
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
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_report.py -v`

- [ ] **Step 3: Commit** — `git commit -am "feat: strata results and case studies (Squid Game S1, KPDH)"`

---

### Task 12: 현장 업데이트 (1/19 선택 실험, 1/22 d 범위)

**Files:**
- Modify: `gfb/report.py`, `gfb/run.py` (CLI `field`)
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: `data/manual/field_d.csv` `[respondent_id, d_min, d_mode, d_max]`, `data/manual/choice.csv` `[respondent_id, margin, choice]` (choice는 `keep` 또는 `transfer`, margin은 0.05~0.30)
- Produces:
  - `report.field_update(result, d_lo: float, d_hi: float) -> dict`
    - 키: `cells_in_range`, `positive_in_range`, `share_positive`, `d_star_position`
    - d_star_position은 h마다 φ=1.10에서 d\*가 범위의 "below", "inside", "above" 중 어디인지.
  - `report.d_range(field_csv: Path) -> tuple[float, float]` = (d_min의 중앙값, d_max의 중앙값). 0~1을 벗어나면 `ValueError`.
  - `report.switching_margin(choice_csv: Path) -> dict`
    - 키: `median`, `share_le_10pct`, `n`, `non_monotone`
    - 응답자별로 처음 `transfer`를 고른 margin을 전환 마진으로 씀. 그 위 margin에서 다시 `keep`을 고르면 non_monotone으로 세고 분석에서 제외함.

- [ ] **Step 1: 실패하는 테스트를 작성함**

```python
# tests/test_report.py (append)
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
    assert s == {"median": pytest.approx(0.15), "share_le_10pct": 0.5, "n": 2, "non_monotone": 1}
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_report.py -v`

- [ ] **Step 3: 1/22에 실제 실행** — `python -X utf8 -m gfb.run field` → `outputs/field_update.json`
  - **판정과 η는 바꾸지 않음.** 보고서에는 "현장 d 범위 조건부 결과"로만 적음.

- [ ] **Step 4: Commit** — `git commit -am "feat: field d-range update and choice-experiment switching margin"`

---

### Task 13 (선택, 마감 여유가 있을 때): 방법 3(R9)과 지역 가중 h(R15)

**Files:**
- Modify: `gfb/params.py` (`Config.method`에 `"flow"`, `Config.regional_h: bool = False` 추가, VARIANTS에 R9·R15 추가)
- Modify: `gfb/run.py`, `gfb/report.py`
- Create: `data/manual/regional.csv` `[region, revenue_2025, members_q4_2024, source]`
- Test: `tests/test_run.py`

**Interfaces:**
- Produces:
  - `run.flow_r(panel: pd.DataFrame, pay: pd.Series, fit_N: CurveFit, eta_N: float, tail_factor: float = 1.10) -> float`
    - 계산: Σ(2025H1 + 2025H2 관측 시간) / Σ P·(A(t_end) − A(t_start)) / η_N.
    - 상각 일정 A(t) (설계 §5.4):
      - t ≤ 1461이면 A(t) = F_N(t) / (F_N(1461)·TF).
      - t > 1461이면 A(t) = 1/TF + (1 − 1/TF)·(F_N(t) − F_N(1461)) / (1 − F_N(1461)).
    - 상각 항의 합은 2025년 두 기간에 대해 구함.
    - 2023년 이전 시즌도 비용이 있으면 포함함.
  - `run.flow_coverage(panel, covered_ids, all_ids) -> float`
    - 2025년 시청시간 기준으로 비용이 있는 작품의 비중을 냄.
    - 이 값이 `METHOD3_MIN_COVERAGE`보다 작으면 R9 행의 verdict는 `"skipped: coverage"`.
  - `run.regional_multiplier(shares: pd.DataFrame, g: pd.Series) -> pd.Series`
    - `shares`는 title_id × 지역 비중 표이고 행 합이 1. 결과는 `shares @ g`.
    - g_reg = (매출 비중_reg) / (회원 비중_reg). 회원은 2024년 4분기 마지막 공시값이고, 출처는 FY2024 10-K의 지역별 표에서 RS가 옮겨 적음.
    - shares는 `all-weeks-countries.tsv`에서 작품의 국가-주 Top 10 등장 횟수를 지역별로 나눈 비중. 한 번도 등장하지 않은 작품은 한국 작품 평균을 씀.
    - 국가 → 지역 매핑은 넷플릭스 4개 지역 정의를 따르고, 목록은 `data/manual/country_region.csv`에 둠.
    - R15에서는 h 대신 h × 단위별 승수(시즌 시청시간 가중)를 씀.

- [ ] **Step 1: 테스트 작성**

```python
# tests/test_run.py (append)
import pandas as pd
from gfb.curve import CurveFit
from gfb.run import flow_r, regional_multiplier

def test_flow_r_hand_computed():
    fit_N = CurveFit("weibull", 120.0, 0.6, 0.0, 0.0, 1)
    panel = pd.DataFrame({"title_id": "a", "period": ["2025H1", "2025H2"], "release_date": pd.Timestamp("2025-01-01"),
                          "t_start": [0.0, 181.0], "t_end": [181.0, 365.0], "hours": [3e6, 1e6]})
    F = lambda t: fit_N.cdf(np.array([t]))[0]
    expected = 4e6 / (1e6 * F(365.0) / (F(1461.0) * 1.10)) / 12.0
    assert flow_r(panel, pd.Series({"a": 1e6}), fit_N, eta_N=12.0, tail_factor=1.10) == pytest.approx(expected)

def test_regional_multiplier_is_one_when_uniform():
    shares = pd.DataFrame({"UCAN": [0.2, 0.0], "APAC": [0.8, 1.0]}, index=["a", "b"])
    assert regional_multiplier(shares, pd.Series({"UCAN": 1.0, "APAC": 1.0})).tolist() == [1.0, 1.0]
    assert regional_multiplier(shares, pd.Series({"UCAN": 1.5, "APAC": 0.6}))["a"] == pytest.approx(0.78)
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `python -X utf8 -m pytest tests/test_run.py -v`
- [ ] **Step 3: Commit** — `git commit -am "feat: optional flow method (R9) and regional h (R15)"`

---

## 리서치 태스크 (코드 아님, 결과물은 수작업 CSV)

| ID | 담당 | 할 일 | 결과물 | 기한 |
| --- | --- | --- | --- | --- |
| RS1 | 콘텐츠 리서치 | `title_labels.csv` 전 행을 채움: stratum, 계약유형과 근거, 프랜차이즈·시즌, 공개 방식(split은 30일 초과 기준). `contract_guess`는 출발점일 뿐임. ②③ 후보 47개는 원 방송사를 확인함. `latin_korean_candidates.csv`를 검토해 진짜 한국 작품만 `korean_include.csv`에 추가함 | `title_labels.csv` (`load_labels` 통과), `korean_include.csv` | **곡선 공여작(2016~2022 TV)과 2023H1~2024H1 공개분은 11/30(백테스트용)**, 전체는 12/03 |
| RS2 | 산업·계약 리서치 | 주 표본 후보 약 43개 시즌과 층별 작품의 제작비를 찾음. 출처 순서는 DART(A) → 공식 발언(B) → 보도(C). DART 금액은 대부분 유보되어 있어 **대부분 C등급이 될 것으로 보고 시작함**. basis는 기사 문맥으로 판정하고("넷플릭스 투자", "제작비 전액 지원"이면 payment), 원문을 인용함. DART 하한(RS3)보다 작은 보도치는 notes에 적음 | `data/manual/costs.csv` (`load_costs` 통과) | 12/10. 동결 시 `git tag costs-v1` |
| RS3 | 산업·계약 리서치 | Task 5b의 `dart_filings.csv`를 작품에 연결함. ① 계약 내용("오리지널 제작 공급" 또는 "방영권 라이선스")을 라벨의 A등급 근거로 씀. ② 공개된 금액은 costs.csv에 A등급으로 넣음. 2026-11-24 기준 표본 작품은 살인자ㅇ난감 S1(17,769,380,521원, payment) 1건임. ③ 하한을 `dart_contracts.csv`에 넣음. ④ 유가증권시장과 자회사 공시의 기준 비율을 거래소 공시규정에서 확인해 `DART_THRESHOLD_RATE`에 추가함 | `data/manual/dart_contracts.csv` `[rcept_no, title_id, contract_kind, amount_krw, lower_bound_krw, reserve_until]`, costs.csv의 A등급 행, 라벨 근거 | 12/05 |
| RS4 | 산업·계약 리서치 | 넷플릭스서비시스코리아 감사보고서(FY2020~2025)에서 매출, 본사 지급 비용, 영업이익, 법인세를 정리하고 세금 분쟁 보도도 찾음 | `docs/notes/netflix_korea_audit.md` (보고서 §2.2용) | 12/17 |
| RS5 | 산업·계약 리서치 | Bloomberg 원문에서 "impact value"의 정의를 확인함(시청시간 기반인지, 가입자 기반인지). h 상한 참고값(약 0.54$/시간) 사용 여부를 정함 | 설계 §10에 각주 | 12/10 |
| RS6 | 산업·계약 리서치 | Park et al.(2023)이 110%의 근거로 인용한 2020년 단행본 원문, CNBC "미국 30%" 원문, 소니 KPDH 계약 내역(2,000만 + 500만 + 1,500만)을 확인함 | 설계 §10, φ 범위 각주 | 12/10 |
| RS7 | 콘텐츠 리서치 | 연구 공백을 재검색함(Google Scholar, KCI, SSRN, 노트 5절 검색어). 제약 라이선스 실물옵션 논문의 서지를 확정함 | 기본계획 5절 업데이트 | 12/17 |
| RS8 | 산업·계약 리서치 | 상장 제작사 FY2024·2025 자기자본과 매출, 대표작 제작비를 모아 w 범위를 정함 | `data/manual/producer_fin.csv` | 12/17 |
| RS9 | 현장·사회 | IRB 확인, d 설문 문항(②형 기준 시나리오, 최소/최빈/최대), 선택 실험 설계(마진 5~30%), 컨택 목록 작성 | 설문지·실험지 | IRB는 11/30, 컨택은 12/15 |

**역할 통합** (기본계획의 표 2개를 하나로 합침):

| 역할 | 맡는 일 |
| --- | --- |
| 가설 검정·모델링 | Task 1~13(5b 포함), 백테스트, r·d\* 표, 2층 |
| 콘텐츠 리서치 | RS1, RS7 |
| 산업·계약 리서치 | RS2~RS6, RS8 |
| 현장·사회 | RS9, Task 12의 입력 데이터 |

## 일정

| 날짜 | 마일스톤 |
| --- | --- |
| 11/24 ~ 11/27 | Task 1~3과 5b. RS1·RS2·RS9 시작. `universe` 실행 후 템플릿을 배포함. 원래 일정보다 4일 늦게 시작함 |
| 11/28 ~ 12/03 | Task 4~7. RS1 완료. 11/30 이후 백테스트(Task 6 Step 5) |
| **12/04** | **팀 검토 후 `prereg-v1` 태그 (Task 0)** |
| **12/10** | **비용표 동결, `costs-v1` 태그** |
| 12/11 ~ 12/18 | Task 8~11 실행, 결과 초안 작성 (주 결과, 강건성, 2층, 층별, 사례) |
| 1/19, 1/22 | 선택 실험과 d 범위 수집 → Task 12 |
| 2027년 1분기 | 2026년 연간 시청 보고서가 나오면 표본 외 검증을 추가함(선택). 반기 7개 기반의 판정은 바꾸지 않음 |
