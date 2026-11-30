"""Build 결과.pdf: a plain explainer of the results for readers new to the project.

Every number is read from outputs/ (or recomputed from data/manual) at build time, so the PDF cannot drift from the run.
Run after analyze / robustness / layer2 / cases and scripts/explore_e1_imputed_costs.py:
    PYTHONPATH=. python -X utf8 scripts/build_result_pdf.py
"""
import io
import json
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from gfb import titles  # noqa: E402
from gfb.params import PHI_PRIMARY, PRIMARY, REJECT_MAX, SUPPORT_MIN  # noqa: E402
from gfb.run import MANUAL, OUT, ROOT, load_inputs  # noqa: E402
from gfb.valuation import load_costs, select_costs  # noqa: E402

CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")  # ponytail: Windows path; pass another if needed
BUILD = OUT / "pdf"
FONT_DIR = Path(r"C:\Windows\Fonts")
BLUE, ORANGE, GREY, INK, INK2, RULE = "#257de0", "#f47230", "#9aa3ad", "#191919", "#666666", "#d9d9d9"
KO = {"whenlifegivesyoutangerines": "폭싹 속았수다", "akillerparadox": "살인자ㅇ난감", "trigger": "트리거",
      "the8show": "더 에이트 쇼", "gyeongseongcreature": "경성크리처 S1+S2", "doona": "이두나!", "blackknight": "택배기사",
      "goodbyeearth": "종말의 바보", "songofthebandits": "도적: 칼의 소리"}
TANG = "whenlifegivesyoutangerines"
VARIANT_KO = {"R1_top1": "R1 최상위 1단위(폭싹) 제외", "R2_grade_AB": "R2 비용 등급 A·B만", "R2b_lb_check": "R2b DART 하한 미만 제외",
              "R3_season_all": "R3 시즌 단위 + 속편 포함", "R4_incl_2026H1": "R4 2026H1 공개작 포함", "R5a_tf100": "R5a 꼬리 배수 1.00",
              "R5b_tf115": "R5b 꼬리 배수 1.15", "R6_weibull_inf": "R6 와이블 ∞ 외삽", "R7_loglogistic": "R7 로그-로지스틱 곡선",
              "R8_first365": "R8 공개 후 365일", "R10_disc8": "R10 할인율 8%", "R11a_fx2025": "R11a 환율 2025 고정",
              "R11b_cpi2025": "R11b CPI로 2025년 달러", "R12a_cost_low": "R12a 비용 범위 하한", "R12b_cost_high": "R12b 비용 범위 상한",
              "R13a_fy2023": "R13a FY2023 기준값", "R13b_fy2024": "R13b FY2024 기준값", "R14_no_other": "R14 Other 제외",
              "R16_curve_all_kr": "R16 곡선 표본 확대", "R17_no_sequel": "R17 속편 더미 없음", "R18_mean_ratio": "R18 단순 평균",
              "R19_basis_budget": "R19 '제작비' 4건을 원가로 (사후)"}


def r_needed(m: dict[str, float], cells: int) -> float:
    t = sorted(1 / (d * m[h]) for h in m for d in (0.2, 0.4, 0.6, 0.8, 1.0))
    return t[-(-cells // 3) - 1]


def numbers() -> dict:
    """Everything the text quotes, gathered in one place."""
    pr = json.loads((OUT / "primary_result.json").read_text())
    units = pd.read_csv(OUT / "units.csv").assign(name=lambda d: d.unit_id.map(KO)).set_index("unit_id")
    eta = pr["eta_ref"]
    units = units.assign(r_unit=units.hours / units.pay / eta, share_u=units.hours / units.hours.sum())
    rob = pd.read_csv(OUT / "robustness.csv").set_index("variant")
    ds = pd.read_csv(OUT / "d_star.csv", index_col=0)
    grid = pd.read_csv(OUT / "grid45.csv")
    e1 = json.loads((OUT / "e1_imputed_costs.json").read_text())
    m = {"low": 1.0, "mid": 1 / ds.loc["mid", "1.1"] / pr["r"]["1.1"], "high": 1 / ds.loc["high", "1.1"] / pr["r"]["1.1"]}
    H, P = units.hours.sum(), units.pay.sum()
    alt = lambda krw: H / (P - units.pay[TANG] + units.pay[TANG] * krw / 80.896511e9) / eta  # noqa: E731
    inp = load_inputs()
    du = titles.decision_units(inp.labels, PRIMARY)
    obs = inp.panel[inp.panel.title_id.isin(du[du.unit_id.isin(units.index)].title_id)].hours.sum()
    costs = select_costs(load_costs(MANUAL / "costs.csv", set(inp.labels.title_id)), PRIMARY.cost_grades)
    return {"pr": pr, "units": units, "rob": rob, "ds": ds, "grid": grid, "e1": e1, "m": m, "eta": eta,
            "r": pr["r"]["1.1"], "ci": pr["r_ci95_phi110"], "r600": alt(60e9), "r847": alt(84.736611e9),
            "r_r8_same": (H - units.hours["trigger"]) / (P - units.pay["trigger"]) / eta,
            "proj_share": 1 - obs / H, "tf_share": 1 - 1 / PRIMARY.tail_factor,
            "thr_reject": r_needed(m, REJECT_MAX + 1), "thr_support": r_needed(m, SUPPORT_MIN),
            "layer2": pd.read_csv(OUT / "layer2.csv"), "cov": json.loads((OUT / "coverage.json").read_text()),
            "bt": json.loads((OUT / "backtest_decision.json").read_text()), "cases": pd.read_csv(OUT / "cases.csv"),
            "shape": pd.read_csv(OUT / "early_shape.csv"), "costs": costs, "jk": pd.read_csv(OUT / "jackknife.csv", index_col=0)}


def _svg(fig) -> str:
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    s = buf.getvalue()
    return s[s.index("<svg"):]


def _style(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(RULE)
    ax.tick_params(colors=INK2, length=0)


def fig_units(N: dict) -> str:
    u = N["units"].sort_values("r_unit")
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    colors = [ORANGE if i == TANG else BLUE for i in u.index]
    ax.barh(u.name, u.r_unit, height=0.55, color=colors)
    for y, (v, s) in enumerate(zip(u.r_unit, u.share_u)):
        ax.text(v + 0.02, y, f"{v:.2f}", va="center", fontsize=8.5, color=INK, bbox=dict(fc="white", ec="none", pad=0.4))
    ax.axvline(1.0, color=INK2, lw=1)
    ax.text(1.015, len(u) - 0.35, "넷플릭스 평균 (r = 1)", fontsize=8, color=INK2, va="bottom")
    ax.axvline(N["r"], color=INK, lw=1, ls=(0, (4, 3)))
    ax.text(N["r"] - 0.015, len(u) - 0.35, f"9개 단위 합산 r = {N['r']:.2f}", fontsize=8, color=INK, ha="right", va="bottom")
    ax.set_xlim(0, 1.75)
    ax.set_ylim(-0.6, len(u) + 0.3)
    ax.set_xlabel("작품별 효율 r  (지급액 1달러당 평생 시청시간 ÷ 넷플릭스 평균)", fontsize=8.5, color=INK2)
    ax.tick_params(axis="y", labelsize=9, labelcolor=INK)
    ax.tick_params(axis="x", labelsize=8)
    _style(ax)
    return _svg(fig)


def fig_scenarios(N: dict) -> str:
    rob = N["rob"]
    rows = [("주 분석 (폭싹 = 공시 역산 809억)", N["r"], N["ci"]),
            ("폭싹 = 언론 보도 600억 (이전 판)", N["r600"], None),
            ("폭싹 = 드라마 수출 합계 847억", N["r847"], None),
            ("'제작비' 보도 4건을 원가로 보면 (R19)", rob.loc["R19_basis_budget", "r"], None),
            ("비용 없는 27개 단위를 채우면 (E1, 중앙값)", N["e1"]["scenarios"]["median"]["r_all36"], None),
            ("폭싹 한 편을 빼면 (R1)", rob.loc["R1_top1", "r"], None),
            ("속편 계약까지 넣으면 (R3, 오징어 게임 S2·S3)", rob.loc["R3_season_all", "r"], None)]
    pre = rob.drop(index=["primary", "R3_season_all", "R6_weibull_inf", "R19_basis_budget"]).r.dropna()
    fig, ax = plt.subplots(figsize=(7.4, 3.9))
    lo_x, hi_x = 0.4, 1.8
    ax.axvspan(lo_x, N["thr_reject"], color="#f2f2f2", lw=0)
    ax.axvspan(N["thr_support"], hi_x, color="#f2f2f2", lw=0)
    n = len(rows) + 1
    for x, lab in ((N["thr_reject"], f"{N['thr_reject']:.3f}"), (N["thr_support"], f"{N['thr_support']:.2f}")):
        ax.axvline(x, color=GREY, lw=0.8)
        ax.text(x, -0.75, lab, fontsize=7.5, color=INK2, ha="center", va="bottom")
    ax.axvline(1.0, color=GREY, lw=0.8, ls=":")
    top = n - 0.35
    ax.text((lo_x + N["thr_reject"]) / 2, top, "기각 구간\n(45칸 중 ≤15)", ha="center", va="bottom", fontsize=8, color=INK2)
    ax.text((N["thr_reject"] + N["thr_support"]) / 2, top, "가정에 따라 다름\n(16~29칸)", ha="center", va="bottom", fontsize=8, color=INK2)
    ax.text((N["thr_support"] + hi_x) / 2, top, "지지 구간\n(≥30칸)", ha="center", va="bottom", fontsize=8, color=INK2)
    for i, (lab, r, ci) in enumerate(rows):
        y = n - 1 - i
        if ci:
            ax.hlines(y, ci[0], ci[1], color=BLUE, lw=2)
        ax.plot(r, y, "o", ms=7, color=ORANGE if i == 0 else BLUE, mec="white", mew=1.5, zorder=3)
        ax.text(r + 0.035, y + 0.12, f"{r:.3f}", fontsize=8, color=INK, va="bottom")
    ax.plot(pre, np.zeros(len(pre)), "o", ms=6, color=BLUE, alpha=0.55, mec="white", mew=1, zorder=3)
    ax.text(pre.min() - 0.03, 0, f"{pre.min():.2f}", fontsize=8, color=INK, ha="right", va="center")
    ax.text(pre.max() + 0.03, 0, f"{pre.max():.2f}", fontsize=8, color=INK, ha="left", va="center")
    ax.set_yticks(range(n), ["사전등록 변형 19개 (R3·R6 제외)"] + [r[0] for r in rows][::-1], fontsize=8.5, color=INK)
    ax.set_xlim(lo_x, hi_x)
    ax.set_ylim(-0.8, n + 0.6)
    ax.set_xlabel("r  (1 = 넷플릭스 평균; 가로선 = 부트스트랩 95% 구간)", fontsize=8.5, color=INK2)
    ax.tick_params(axis="x", labelsize=8)
    _style(ax)
    return _svg(fig)


def fig_e1(N: dict) -> str:
    t, rate = N["e1"]["tipping"], N["e1"]["usd_per_runtime_hour"]
    rt = t["missing_runtime_h"]
    q1, med, q3 = (rt * rate[k] / 1e6 for k in ("q1", "median", "q3"))
    fig, ax = plt.subplots(figsize=(7.2, 1.9))
    ax.hlines(0, q1, q3, color=BLUE, lw=3)
    ax.plot(med, 0, "o", ms=8, color=BLUE, mec="white", mew=1.5, zorder=3)
    ax.text(med, 0.18, f"비슷한 작품 단가로 채운 값\n{q1:.0f}~{q3:.0f} (중앙값 {med:.0f})", ha="center", va="bottom", fontsize=8, color=INK)
    for k, lab, ha in (("leave_reject", "이 아래면 기각 구간을 벗어남", "right"), ("support", "이 아래면 지지 구간", "right")):
        x = t[k]["x_usd"] / 1e6
        ax.axvline(x, color=ORANGE if k == "leave_reject" else GREY, lw=1.2)
        ax.text(x + (-8 if ha == "right" else 8), -0.25, f"{lab}\n{x:.0f} ({t[k]['vs_median']:+.0%})", ha=ha, va="top", fontsize=8,
                color=INK)
    ax.set_xlim(100, 820)
    ax.set_ylim(-0.95, 0.75)
    ax.set_yticks([])
    ax.set_xlabel("비용이 공개되지 않은 27개 단위의 지급액 합계 (백만 달러)", fontsize=8.5, color=INK2)
    ax.tick_params(axis="x", labelsize=8)
    _style(ax)
    return _svg(fig)


def grid_html(N: dict) -> str:
    g = N["grid"]
    signs = g.groupby(["h", "d"]).positive.nunique()
    assert (signs == 1).all(), "sign differs across φ; the 15-cell view would hide that"
    g = g[np.isclose(g.phi, PHI_PRIMARY)].set_index(["h", "d"])
    hk = {"low": "낮음", "mid": "중간", "high": "높음"}
    head = "".join(f"<th>d = {d:.1f}</th>" for d in (0.2, 0.4, 0.6, 0.8, 1.0))
    body = ""
    for h in ("low", "mid", "high"):
        cells = "".join(f"<td class='{'pos' if g.loc[(h, d), 'positive'] else 'neg'}'>{'＋' if g.loc[(h, d), 'positive'] else '－'}"
                        f"<small>{g.loc[(h, d), 'value']:+.0%}</small></td>" for d in (0.2, 0.4, 0.6, 0.8, 1.0))
        body += f"<tr><th>h {hk[h]}<small>${N['m'][h] / N['eta']:.3f}/시간</small></th>{cells}</tr>"
    return f"<table class='grid'><tr><th></th>{head}</tr>{body}</table>"


def table(df: pd.DataFrame, cls: str = "") -> str:
    head = "".join(f"<th>{c}</th>" for c in df.columns)
    rows = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for r in df.astype(str).itertuples(index=False))
    return f"<table class='{cls}'><tr>{head}</tr>{rows}</table>"


def html(N: dict) -> str:
    u, rob, ds, e1, l2, cov = N["units"], N["rob"], N["ds"], N["e1"], N["layer2"], N["cov"]
    r, ci, tp = N["r"], N["ci"], e1["tipping"]
    tang = u.loc[TANG]
    dmid = ds.loc["mid", "1.1"]
    dmid_ci = sorted(1 / (N["m"]["mid"] * x) for x in ci)
    cnt = int(N["pr"]["count45"])
    pre = rob.drop(index=["primary", "R3_season_all", "R6_weibull_inf", "R19_basis_budget"])
    basis = {"payment": "지급액", "budget": "예산 (×φ)"}
    c = N["costs"][~N["costs"].title_ids.map(lambda t: any("squidgame" in x for x in t))]
    cost_rows = pd.DataFrame({
        "작품": [KO[titles_key(t)] for t in c.title_ids],
        "금액 (억 원)": [f"{a / 1e8:,.1f}" if a % 1e8 else f"{a / 1e8:,.0f}" for a in c.amount],
        "기준": c.basis.map(basis), "등급": c.grade,
        "출처": c.source_url.map(source_name)})
    unit_rows = u.sort_values("r_unit", ascending=False).assign(
        U=lambda d: d.hours.map(lambda v: f"{v / 1e8:.2f}"), P=lambda d: d.pay.map(lambda v: f"{v / 1e6:.1f}"),
        S=lambda d: d.share_u.map(lambda v: f"{v:.0%}"), R=lambda d: d.r_unit.map(lambda v: f"{v:.2f}"))[["name", "U", "P", "S", "R"]]
    unit_rows.columns = ["작품", "평생 시청 (억 시간)", "지급액 (백만 달러)", "시청 비중", "효율 r"]
    l2t = pd.DataFrame({"d": l2.d.map(lambda v: f"{v:.1f}"), "손실 확률 (지급액 가중)": l2.p_loss_w.map(lambda v: f"{v:.0%}"),
                        "기대 손실": l2.es_w.map(lambda v: f"{v:.2f}"),
                        "γ* (작품=자산의 10%)": l2["gamma_star_w0.1"].map(lambda v: f"{v:.1f}"),
                        "γ* (25%)": l2["gamma_star_w0.25"].map(lambda v: f"{v:.1f}"),
                        "γ* (50%)": l2["gamma_star_w0.5"].map(lambda v: f"{v:.1f}")})
    shape = N["shape"]
    r8 = rob.loc["R8_first365", "r"]
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>흥행은 누구의 것인가 — 결과 설명</title>
<style>
@page {{ size: A4; margin: 17mm 17mm 16mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: 'Malgun Gothic', sans-serif; font-size: 9.6pt; line-height: 1.62; color: {INK}; background: #fff; margin: 0; }}
h1 {{ font-size: 19pt; margin: 0 0 2mm; line-height: 1.3; }}
h2 {{ font-size: 13pt; margin: 0 0 3mm; padding-bottom: 1.5mm; border-bottom: 1.5px solid {INK}; }}
h3 {{ font-size: 10.5pt; margin: 5mm 0 1.5mm; }}
p {{ margin: 0 0 2.4mm; }}
.sub {{ color: {INK2}; font-size: 10.5pt; margin-bottom: 6mm; }}
.meta {{ color: {INK2}; font-size: 8.5pt; }}
section {{ break-before: page; }}
section.first {{ break-before: auto; }}
.box {{ border: 1px solid {RULE}; border-radius: 4px; padding: 3.5mm 4.5mm; margin: 3mm 0 4mm; }}
.box.key {{ border-left: 3px solid {INK}; }}
.tiles {{ display: flex; gap: 3mm; margin: 4mm 0; }}
.tile {{ flex: 1; border: 1px solid {RULE}; border-radius: 4px; padding: 3mm 3.5mm; }}
.tile b {{ display: block; font-size: 17pt; line-height: 1.2; margin: 1mm 0; }}
.tile span {{ color: {INK2}; font-size: 8.3pt; line-height: 1.4; display: block; }}
table {{ border-collapse: collapse; width: 100%; margin: 2mm 0 3mm; font-size: 8.6pt; }}
th, td {{ border-bottom: 1px solid {RULE}; padding: 1.3mm 2mm; text-align: left; vertical-align: top; }}
th {{ color: {INK2}; font-weight: 500; }}
table.num td:not(:first-child), table.num th:not(:first-child) {{ text-align: right; }}
table.grid td, table.grid th {{ text-align: center; border: 1px solid #fff; }}
table.grid td {{ font-size: 11pt; width: 15%; }}
table.grid small, table.grid th small {{ display: block; font-size: 7.5pt; color: {INK2}; }}
td.pos {{ background: #dceafb; }} td.neg {{ background: #f2f2f2; }}
figure {{ margin: 2mm 0 3mm; }} figure svg {{ width: 100%; height: auto; }}
figcaption {{ font-size: 8.3pt; color: {INK2}; margin-top: 1mm; }}
.flow {{ display: flex; align-items: stretch; gap: 2mm; margin: 3mm 0; }}
.flow div {{ flex: 1; border: 1px solid {RULE}; border-radius: 4px; padding: 2.5mm; text-align: center; font-size: 8.5pt; }}
.flow b {{ display: block; font-size: 14pt; }}
.flow i {{ align-self: center; font-style: normal; color: {INK2}; }}
.keep {{ break-inside: avoid; }}
.two {{ display: flex; gap: 4mm; }} .two > div {{ flex: 1; }}
ul, ol {{ margin: 0 0 2.4mm; padding-left: 5mm; }} li {{ margin-bottom: 1mm; }}
dt {{ font-weight: 700; }} dd {{ margin: 0 0 2mm 0; }}
</style></head><body>

<section class="first">
<h1>흥행은 누구의 것인가</h1>
<div class="sub">흥행의 수익은 어디로 가는가 — 넷플릭스 오리지널 계약에서 한국 제작사가 넘긴 '대박의 몫'은 받은 '안전'보다 컸나 (결과 설명 자료)</div>
<p class="meta">2026-11-30 · 비용표 v3 기준 · 자세한 내용은 <code>결과.md</code>, 설계는 <code>docs/research_design.md</code></p>

<div class="box key">
<p><b>한 줄 답.</b> 공개 자료로는 아직 판정할 수 없습니다. 지급액이 공개된 작품이 9개 단위뿐이라, 미리 정해 둔 판정 기준(10개 이상)에 못 미칩니다.</p>
<p style="margin:0">그 9개만 보면, 한국 오리지널은 넷플릭스가 쓴 돈 1달러당 넷플릭스 평균보다 약 {1 - r:.0%} 적은 시청시간을 냈습니다(r = {r:.2f}).
이 값은 "넷플릭스가 대박의 몫을 싸게 샀다"는 가설을 <b>기각하는 쪽의 경계</b>에 있습니다. 하지만 불확실성 구간({ci[0]:.2f}~{ci[1]:.2f})이 넓어서, 어느 쪽으로도 결론을 내리기는 이릅니다.</p>
</div>

<div class="tiles">
<div class="tile"><span>지급액 대비 시청 효율</span><b>r = {r:.2f}</b><span>넷플릭스 평균 = 1.00<br>95% 구간 {ci[0]:.2f}~{ci[1]:.2f}</span></div>
<div class="tile"><span>제작사에게 필요한 독자 회수율</span><b>d* ≈ {dmid:.2f}</b><span>IP를 직접 가졌을 때 넷플릭스 수준의 {dmid:.0%} 이상을 벌 수 있어야 보유가 유리 (중간 가정)</span></div>
<div class="tile"><span>사전등록 판정</span><b>표본 부족</b><span>45개 가정 조합 중 {cnt}개에서 가설 방향.<br>표본이 충분했다면 '기각'(≤15)에 해당</span></div>
</div>

<h3>결과를 가장 크게 흔드는 세 가지</h3>
<ol>
<li><b>대박 한 편.</b> 《폭싹 속았수다》가 9개 단위 전체 시청시간의 {tang.share_u:.0%}를 차지합니다. 이 작품을 빼면 r은 {rob.loc['R1_top1', 'r']:.2f}로 떨어집니다.</li>
<li><b>'제작비'가 실제로 넷플릭스가 준 돈인가.</b> 언론이 보도한 "제작비"는 넷플릭스 지급액일 수도, 제작사의 원가일 수도 있습니다. 확인이 가능했던 《폭싹 속았수다》에서는 공시로 역산한 지급액(809억 원)이 보도치(600억 원)보다 {80.896511 / 60 - 1:.0%} 컸습니다.</li>
<li><b>시청 1시간의 가치(h)와 제작사의 독자 회수율(d).</b> 둘 다 공개 자료로는 관측되지 않습니다. 판정은 r보다 이 두 가정에 더 크게 좌우됩니다.</li>
</ol>

<h3>무엇을 했나</h3>
<p>2023~2025년에 공개된 한국 넷플릭스 오리지널 드라마를 대상으로, ① 넷플릭스 시청 보고서로 작품별 평생 시청시간을 추정하고, ② 공시와 보도로 넷플릭스 지급액을 모은 뒤, ③ 두 값의 비율을 넷플릭스 전체 평균과 비교했습니다. 판정 규칙과 분석 방법은 결과를 보기 전에 문서로 고정(사전등록)했습니다.</p>
</section>

<section>
<h2>1. 질문을 쉽게 풀면</h2>
<div class="two">
<div class="box"><b>넷플릭스 오리지널 계약</b>
<ul style="margin-top:1.5mm"><li>넷플릭스가 제작비에 일정 이윤을 얹어(흔히 제작비의 약 110%) 미리 지급합니다.</li><li>작품이 망해도 제작사는 손해를 보지 않습니다 → <b>손실 보장(풋)</b>을 받은 셈입니다.</li><li>대신 IP와 흥행 수익은 넷플릭스가 가집니다 → 대박의 몫(<b>콜</b>)을 넘긴 셈입니다.</li></ul></div>
<div class="box"><b>제작사가 IP를 직접 가졌다면</b>
<ul style="margin-top:1.5mm"><li>제작비를 스스로 떠안고, 흥행에 따라 돈을 법니다.</li><li>다만 넷플릭스의 전 세계 유통망이 없으므로, 같은 작품이라도 넷플릭스가 얻는 가치의 일부(<b>d</b>, 0~1)만 회수한다고 봅니다.</li></ul></div>
</div>
<p><b>질문:</b> 제작사가 넘긴 콜의 값이 받은 풋의 값보다 큰가? 큰 쪽이 맞다면 "넷플릭스가 대박의 몫을 싸게 샀다"는 가설이 맞습니다.</p>

<h3>어떻게 비교하나</h3>
<p>풋과 콜을 함께 따지면 비교는 단순해집니다. 제작사가 IP를 가졌을 때 기대할 수 있는 수익(넷플릭스가 얻는 시청 가치의 d배)이 넷플릭스에게서 받은 지급액보다 크면 가설이 맞습니다. 이를 세 개의 숫자로 나누면 다음과 같습니다.</p>
<table>
<tr><th style="width:18%">기호</th><th>뜻</th><th style="width:26%">이 연구의 값</th></tr>
<tr><td><b>r</b></td><td>한국 오리지널에 1달러를 줬을 때 얻은 평생 시청시간 ÷ 넷플릭스가 콘텐츠 상각비 1달러로 얻는 평균 시청시간({N['eta']:.2f}시간)</td><td>추정 {r:.3f} (자료에서 계산)</td></tr>
<tr><td><b>h</b> (m)</td><td>시청 1시간의 가치. 넷플릭스 재무제표에서 세 가지로 잡음: 낮음 = 상각비 ÷ 시청시간, 중간 = (상각비 + 영업이익) ÷ 시청시간, 높음 = 매출 ÷ 시청시간. m은 '낮음' 대비 배수</td><td>${N['m']['low'] / N['eta']:.3f} / ${N['m']['mid'] / N['eta']:.3f} / ${N['m']['high'] / N['eta']:.3f}<br>(m = 1 / {N['m']['mid']:.2f} / {N['m']['high']:.2f})</td></tr>
<tr><td><b>d</b></td><td>제작사가 IP를 가졌을 때 넷플릭스 대비 스스로 회수하는 비율. 관측 불가라 0.2~1.0 다섯 값을 모두 봄</td><td>가정 (0.2, 0.4, 0.6, 0.8, 1.0)</td></tr>
<tr><td><b>φ</b></td><td>제작비(원가)가 보도된 경우, 넷플릭스 지급액 = 원가 × φ로 환산</td><td>가정 (1.03, 1.10, 1.15)</td></tr>
</table>
<p><b>가설이 맞는 조건:</b> d × m × r &gt; 1. 이 조건이 딱 성립하는 d를 <b>손익분기 회수율 d* = 1 ÷ (m × r)</b>이라 부릅니다. 제작사의 실제 회수율이 d*보다 높으면 IP 보유가, 낮으면 IP 양도가 유리합니다.</p>
<h3>판정 규칙 (사전등록)</h3>
<p>h 3개 × d 5개 × φ 3개 = <b>45개 가정 조합</b>마다 조건을 따져, 성립하는 조합이 <b>30개 이상이면 지지, 15개 이하이면 기각</b>, 그 사이면 "가정에 따라 다름"으로 판정합니다. 단, 결정단위가 10개 미만이면 판정하지 않고 <b>"표본 부족"</b>으로 보고합니다. 결정단위는 같은 프랜차이즈의 시즌을 하나로 묶은 계약 단위입니다.</p>
</section>

<section>
<h2>2. 데이터</h2>
<div class="flow">
<div><b>159편</b>2023-01~2026-06 공개된 한국 넷플릭스 작품</div><i>→</i>
<div><b>36개 단위</b>그중 2023~2025년 공개 오리지널 드라마 (시즌 43개)</div><i>→</i>
<div><b>9개 단위</b>넷플릭스 지급액(또는 제작비)이 공개된 단위 (시즌 10개)</div>
</div>
<p><b>왜 9개뿐인가.</b> 넷플릭스는 작품별 제작비를 공개하지 않고, 보도는 일부 대작에만 나옵니다. 상장 제작사의 공급계약 공시(DART)도 넷플릭스 계약금액은 "경영상 비밀"로 2028~2029년까지 공개를 미룹니다. 금액이 그대로 공개된 2023년 이후 작품은 《살인자ㅇ난감》 하나뿐입니다.</p>
<p><b>쓴 자료:</b> 넷플릭스 반기별 시청 보고서 7개(2023H1~2026H1), 넷플릭스 10-K(FY2023~2025), ECB 환율·미국 CPI, DART 공시, 언론 보도.</p>
<h3>9개 단위의 비용</h3>
{table(cost_rows)}
<p class="meta">등급: A = 공시된 계약금액, B = 공시·인터뷰에서 파생, C = 언론 보도. 같은 작품에 여러 값이 있으면 A &gt; B &gt; C 순으로 씁니다(사전등록 규칙).</p>
<div class="box"><b>《폭싹 속았수다》 지급액은 어떻게 역산했나</b>
<p style="margin-top:1.5mm">계약금액은 2028년까지 비공개입니다. 대신 제작사 팬엔터테인먼트의 사업보고서에는 "매출의 10% 이상을 차지하는 고객"의 매출이 고객 이름 없이 나옵니다. 같은 고객의 매출이 2023년 592.1억, 2024년 206.4억, 2025년 10.5억 원이고, 합계는 <b>809.0억 원</b>입니다.</p>
<p style="margin:0">이 고객을 넷플릭스로 본 근거: ① 반기마다 이 고객의 매출이 회사의 해외 매출과 거의 같습니다(2023년 하반기 284.8억 대 285.3억). ② 이 작품의 계약 상대방은 넷플릭스 해외 법인입니다. 한계: 고객 이름은 공개되지 않았고, 다른 매출이 섞였거나 공동제작사 몫이 빠졌을 수 있습니다. 그래서 A가 아닌 B등급으로 넣었고, 보도치 600억 원으로 계산한 결과도 함께 보고합니다.</p></div>
</section>

<section>
<h2>3. 결과</h2>
<h3>작품별 효율</h3>
<figure>{fig_units(N)}<figcaption>그림 1. 9개 단위의 효율. 7개가 넷플릭스 평균(1)보다 낮습니다. 합산값을 끌어올리는 것은 《폭싹 속았수다》 한 편입니다.</figcaption></figure>
{table(unit_rows, 'num')}
<p>평생 시청시간 = 2026년 상반기까지 관측된 시청 + 공개 후 4년까지 곡선으로 늘린 추정분 + 4년 이후 꼬리(×{PRIMARY.tail_factor:.2f}). 9개 단위 합계에서 관측분이 아닌 추정분은 <b>{N['proj_share']:.1%}</b>입니다(꼬리 {N['tf_share']:.1%} 포함).</p>
<div class="keep">
<h3>45개 조합 판정 (φ = 1.10, 다른 φ도 부호 같음)</h3>
{grid_html(N)}
<p>＋는 "제작사가 IP를 가졌다면 더 벌었다(가설 방향)", 숫자는 d × m × r − 1입니다. 시청가치를 낮게 잡으면(h 낮음) 어떤 d에서도 양도가 유리하고, 중간이면 d가 0.8 이상일 때만, 높으면 0.6 이상일 때 보유가 유리합니다. φ 3개를 곱하면 45개 중 <b>{cnt}개</b>가 ＋입니다.</p>
<p>손익분기 회수율 d*는 h 낮음 {ds.loc['low', '1.1']:.2f} / 중간 {dmid:.2f} / 높음 {ds.loc['high', '1.1']:.2f}입니다. 중간 가정에서 r의 95% 구간을 넣으면 d*는 {dmid_ci[0]:.2f}~{dmid_ci[1]:.2f}로 넓어집니다. 이 구간은 시청 곡선의 불확실성만 반영하며, 비용·기준값·꼬리 가정은 고정한 값입니다. 구간 상한(r = {N['ci'][1]:.2f})도 지지 경계({N['thr_support']:.2f})에 못 미칩니다.</p>
</div>
</section>

<section>
<h2>4. 결론은 얼마나 단단한가</h2>
<figure>{fig_scenarios(N)}<figcaption>그림 2. 같은 규칙에서 가정만 바꿨을 때의 r. 회색 구간은 표본이 충분했다면 기각(왼쪽)·지지(오른쪽)가 되는 영역입니다. 점추정이 기각 경계({N['thr_reject']:.3f})에서 {N['thr_reject'] / r - 1:.1%} 아래에 있어, 작은 변화로도 칸이 바뀝니다.</figcaption></figure>
<ul>
<li><b>대부분의 변형은 같은 방향입니다.</b> 사전등록 변형 21개를 실행했고(R9는 실행 조건 미충족), 의미가 정의되지 않는 R6과 표본 범위를 바꾸는 R3을 뺀 19개의 r은 {pre.r.min():.2f}~{pre.r.max():.2f}, 45칸 중 {int(pre.count45.min())}~{int(pre.count45.max())}칸입니다.</li>
<li><b>R3이 '지지'로 뒤집히는 이유는 오직 《오징어 게임》 S2·S3입니다.</b> 시즌 단위로 나누기만 하면 r은 그대로({r:.3f})입니다. S2·S3을 넣어야 r = {rob.loc['R3_season_all', 'r']:.2f}가 됩니다. 이 속편들은 S1(2021)으로 흥행이 이미 확인된 뒤 맺은 계약이라, "계약 시점의 불확실성"을 전제로 한 이 비교에는 맞지 않습니다.</li>
<li><b>관측 기간의 영향.</b> 공개 후 365일까지만 쓰는 방법(R8)은 r = {r8:.3f}입니다. 365일이 안 된 《트리거》가 빠지므로, 같은 시즌들로 주 방법을 쓴 값({N['r_r8_same']:.3f})과 비교하는 것이 공정합니다.</li>
<li><b>'제작비' 해석이 방향을 정합니다.</b> 보도된 "제작비" 4건이 제작사 원가라면 넷플릭스 지급액은 더 크고, r은 {rob.loc['R19_basis_budget', 'r']:.2f}로 내려갑니다. 반대로 《폭싹 속았수다》에 보도치 600억을 쓰면 r은 {N['r600']:.3f}, 45칸 중 21칸이 됩니다.</li>
</ul>
<h3>비용이 없는 27개 단위는? (탐색 분석, 사전등록 아님)</h3>
<figure>{fig_e1(N)}<figcaption>그림 3. 비용이 없는 27개 단위의 지급액을 비용이 있는 9개 단위의 '런타임 1시간당 지급액'으로 채우면, 36개 전체의 r은 {e1['scenarios']['q3']['r_all36']:.2f}~{e1['scenarios']['q1']['r_all36']:.2f}로 모두 기각 구간입니다. 판정이 바뀌려면 27개 단위의 실제 지급액이 이 가정보다 {-tp['leave_reject']['vs_median']:.0%} 이상 낮아야 합니다.</figcaption></figure>
<p>비용이 있는 단위와 없는 단위의 시청시간 분포는 비슷했습니다(중앙값 비 {cov['median_ratio']:.2f}, Mann–Whitney p = {cov['p_value']:.2f}). 다만 이것은 "비용 공개 여부가 시청시간과 무관해 보인다"는 뜻일 뿐, 비용이 무작위로 빠졌다거나 빠진 작품의 단가가 비슷하다는 증거는 아닙니다.</p>
</section>

<section>
<h2>5. 제작사 입장에서 보면 (시나리오)</h2>
<p>넷플릭스처럼 수많은 작품에 분산투자하는 회사와 달리, 제작사는 한 작품에 회사의 큰 몫을 겁니다. 그래서 기대값이 조금 불리하더라도 손실 위험을 넘기는 것이 합리적일 수 있습니다. 아래는 h 중간, φ = 1.10에서 IP를 가졌다고 가정한 시나리오입니다.</p>
{table(l2t, 'num')}
<p class="meta">손실 확률 = 원가를 회수하지 못할 확률(지급액 가중). γ* = IP 양도와 보유가 똑같아지는 위험회피 계수. 0이면 위험을 따지기 전부터 양도가 유리하고, 값이 클수록 웬만큼 위험을 싫어해도 보유가 낫다는 뜻입니다. 경제학에서 흔히 쓰는 범위는 대략 1~4입니다.</p>
<ul>
<li>d가 0.6 이하이면 기대값만으로도 양도가 유리합니다(γ* = 0).</li>
<li>d = 0.8이면 기대값으로는 보유가 유리하지만, 한 작품에 자산의 절반을 거는 제작사라면 γ* ≈ {l2.loc[l2.d.round(1) == 0.8, 'gamma_star_w0.5'].item():.1f}에서 양도가 합리적입니다. 자산 대비 작품이 작은 제작사(10%)라면 γ* ≈ {l2.loc[l2.d.round(1) == 0.8, 'gamma_star_w0.1'].item():.0f}이 필요하므로 보유가 낫습니다.</li>
<li>이 표는 "어떤 조건이면 양도가 합리적인가"를 보여 주는 시나리오이며, 실제 계약이 공정했는지를 측정한 것은 아닙니다.</li>
</ul>
<h3>참고 사례 (표본 밖)</h3>
<p>《오징어 게임》 S1은 첫 28일 시청만으로 d* = {N['cases'].d_star.iloc[1]:.2f}(h 중간)였습니다. 넷플릭스가 상승분 대부분을 가져간 대표 사례지만, 한 편의 사례로 가설을 검증할 수는 없습니다. 《케이팝 데몬 헌터스》는 지급액을 1억 달러로 가정하면 d* = {N['cases'].d_star.iloc[4]:.2f}로, 한국 주 표본과 비슷한 자리에 놓입니다.</p>
</section>

<section>
<h2>6. 한계와 다음 단계</h2>
<ol>
<li><b>표본이 작고 비용 품질이 낮습니다.</b> 9개 단위 중 6개가 언론 보도(C등급)이고, 보도의 "제작비"가 지급액인지 원가인지 구별되지 않습니다.</li>
<li><b>판정을 좌우하는 h와 d는 관측되지 않습니다.</b> 같은 r이라도 h 가정에 따라 d*가 {ds.loc['low', '1.1']:.2f}에서 {ds.loc['high', '1.1']:.2f}까지 움직입니다. 제작사의 독자 회수율 d는 현장 조사(설문, 선택 실험)로만 좁힐 수 있습니다.</li>
<li><b>평생 시청시간의 {N['proj_share']:.0%}는 추정입니다.</b> 시청 곡선은 공개 후 두 반기까지의 자료로 2026년 상반기까지의 누적을 예측하는 검증을 17편에서 통과했습니다(합계 오차 {N['bt']['agg_err']:+.1%}). 그러나 4년 누적과 그 이후 꼬리는 이 검증 밖의 외삽입니다. 또 곡선은 공개 첫 주에 시청을 과하게 몰아 놓습니다(첫 4주 중 첫 주 비중: 관측 {shape.obs_share.min():.2f}~{shape.obs_share.max():.2f}, 곡선 {shape.fit_share.iloc[0]:.2f}). 이는 반기 합계에는 거의 영향을 주지 않지만, 공개 직후 며칠만 관측된 작품의 추정은 덜 안정적입니다.</li>
<li><b>사후 변경이 있었습니다.</b> 《폭싹 속았수다》 지급액(비용표 v3)과 R19는 결과를 본 뒤 추가했습니다. 둘 다 설계 문서 §13에 기록했고, 판정 규칙과 파라미터는 바꾸지 않았습니다.</li>
<li><b>영화·예능은 다루지 않았습니다.</b> 비용 자료가 없어 결과가 없습니다.</li>
</ol>
<h3>결론</h3>
<div class="box key"><p style="margin:0">비용 자료를 확보한 9개 결정단위의 지급액 대비 추정 시청 효율은 넷플릭스 기준의 {r:.2f}배였다(95% 구간 {ci[0]:.2f}~{ci[1]:.2f}). 사전등록 기준에 따라 가설 판정은 <b>표본 부족</b>이다. 중간 시청가치 가정에서 IP 보유의 손익분기 회수율은 약 {dmid:.0%}였고, 이 경계는 제작비의 성격(보도된 제작비가 지급액인지 원가인지), 흥행작의 포함 여부, 시청시간 외삽에 민감했다. 공개 자료로는 "넷플릭스가 대박의 몫을 싸게 샀다"는 주장을 뒷받침할 근거를 찾지 못했다.</p></div>
<h3>다음에 하면 좋은 것</h3>
<ul><li>2028~2029년 DART 유보 기한이 끝나면 넷플릭스 계약금액이 공개됩니다. 그때 A등급 비용으로 표본을 다시 채울 수 있습니다.</li>
<li>제작사 대상 조사로 d의 범위를 좁히면, 45개 조합 중 해당 범위만 보고 결론을 좁힐 수 있습니다.</li></ul>
<h3>용어</h3>
<dl>
<dt>결정단위</dt><dd>같은 프랜차이즈의 시즌을 묶은 계약 단위(예: 경성크리처 S1+S2).</dd>
<dt>사전등록</dt><dd>결과를 보기 전에 방법과 판정 규칙을 문서로 고정하는 것. 결과를 보고 규칙을 바꾸는 것을 막습니다.</dd>
<dt>부트스트랩 95% 구간</dt><dd>시청 곡선을 만드는 작품 표본을 1,000번 다시 뽑아 계산한 r의 범위.</dd>
<dt>콜 / 풋</dt><dd>콜 = 값이 오를 때 이익을 얻을 권리(여기서는 흥행 수익). 풋 = 값이 떨어질 때 손실을 막는 권리(여기서는 선지급).</dd>
</dl>
</section>
</body></html>"""


def titles_key(ids: list[str]) -> str:
    t = ids[0].split("_", 1)[1]  # title_id suffixes are truncated franchise ids
    return next(k for k in KO if k.startswith(t))


def check_claims(N: dict) -> None:
    """The text states these facts in words; fail the build if a rerun makes any of them false."""
    u, g, l2, e1, rob = N["units"], N["grid"], N["layer2"], N["e1"], N["rob"]
    g = g[np.isclose(g.phi, PHI_PRIMARY)]
    pos = {h: sorted(g[(g.h == h) & g.positive].d.round(1)) for h in ("low", "mid", "high")}
    assert int(N["pr"]["count45"]) <= REJECT_MAX and N["r"] < N["thr_reject"], "text: point estimate in reject zone"
    assert N["ci"][0] < N["thr_reject"] < N["ci"][1] < N["thr_support"], "text: interval spans reject boundary, below support"
    assert int((u.r_unit < 1).sum()) == 7 and u.r_unit.idxmax() == TANG, "text: 7 of 9 below 1, Tangerines top"
    assert pos == {"low": [], "mid": [0.8, 1.0], "high": [0.6, 0.8, 1.0]}, f"text: grid pattern {pos}"
    assert (l2[l2.d <= 0.6 + 1e-9].filter(like="gamma").to_numpy() == 0).all(), "text: γ*=0 for d ≤ 0.6"
    assert all(s["count45"] <= REJECT_MAX for s in e1["scenarios"].values()), "text: all E1 scenarios in reject zone"
    assert int((N["costs"].grade == "C").sum()) - 1 == 6, "text: 6 of 9 units are grade C (minus Squid Game row)"
    assert rob.loc["R3_season_all", "r"] > N["thr_support"], "text: R3 flips to support"
    assert pd.isna(rob.loc["R6_weibull_inf", "r"]), "text: R6 left blank"


def source_name(url: str) -> str:
    for k, v in {"dart.fss": "DART 공시", "kukinews": "국민일보", "koreaherald": "코리아헤럴드", "tenasia": "텐아시아 (감독 인터뷰)",
                 "vogue": "보그 코리아", "dealsite": "딜사이트", "tvreport": "TV리포트", "joongang": "코리아중앙데일리"}.items():
        if k in url:
            return v
    return url


def main() -> None:
    for f in ("malgun.ttf", "malgunbd.ttf"):
        font_manager.fontManager.addfont(str(FONT_DIR / f))
    plt.rcParams.update({"font.family": "Malgun Gothic", "svg.fonttype": "none", "axes.unicode_minus": False})
    N = numbers()
    check_claims(N)
    BUILD.mkdir(parents=True, exist_ok=True)
    page = BUILD / "result.html"
    page.write_text(html(N), encoding="utf-8")
    pdf = BUILD / "result.pdf"
    subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                    page.as_uri()], check=True, capture_output=True, timeout=120)
    (ROOT / "결과.pdf").write_bytes(pdf.read_bytes())
    print("wrote", ROOT / "결과.pdf", pdf.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
