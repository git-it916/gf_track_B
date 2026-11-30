"""RS1 first-pass labels (rules + explicit overrides). Output: data/manual/title_labels.csv."""
import re, sys
import pandas as pd
sys.path.insert(0, sys.argv[1])
from gfb.titles import base_title

ROOT = sys.argv[1]
P = f"{ROOT}/data/manual/title_labels.csv"
t = pd.read_csv(P, encoding="utf-8-sig", dtype=str)
WIKI = "https://en.wikipedia.org/wiki/List_of_Netflix_original_programming"
DART = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="
SEC2STRAT = {"Non-English language scripted": "scripted_series", "Feature films": "film", "Documentaries": "docu",
             "Specials": "companion", "Unscripted": "unscripted", "Regional original programming": "unscripted",
             "Continuations": "unscripted"}

# explicit overrides: title_id -> (stratum, contract, grade, source, note)
ORIG_UNSCRIPTED = ["20230425_risqubusinessjap", "20230829_risqubusinesstai", "20240220_risqubusinessthe", "20231128_comedyroyale",
                   "20240507_superrichinkorea", "20240830_alisttoplaylist", "20241015_comedyrevenge", "20241119_zombieversenewbl",
                   "20250923_crimescenezero", "20251125_threeidiotsinken"]
ORIG_DOCU = ["20230303_inthenameofgodah", "20250815_theechoesofsurvi", "20230623_kingofclones"]
LICENSED_FILMS = ["20230725_dream", "20240726_wonderland", "20250203_bogotcityofthelo", "20260203_evenifthislovedi", "20260331_humint"]
DART_A = {  # title_id -> (contract, rcept_no, note)
    "20240209_akillerparadox": ("1", "20250819900067", "DART 쇼박스: OTT 콘텐츠 제작계약 (Netflix), 금액 공개"),
    "20251226_cashero": ("1", "20240417800511", "DART 콘텐트리중앙(SLL): 넷플릭스 오리지널 드라마 제작 공급 계약"),
    "20250307_whenlifegivesyou": ("1", "20230404900154", "DART 팬엔터테인먼트: OTT 콘텐츠(폭싹속았수다) 제작 공급계약"),
    "20231220_likeflowersinsan": ("3", "20230627900100", "DART 에이스토리: 해외 방영권 라이센스"),
}


def season_no(en: str, ko: str) -> int:
    m = re.search(r"(?:Season|Class) (\d+)", str(en)) or re.search(r"시즌 ?(\d+)", str(ko))
    return int(m.group(1)) if m else 1


def label(r: pd.Series) -> dict:
    tid, sec = r.title_id, r.wiki_section if isinstance(r.wiki_section, str) else None
    out = {"franchise_id": base_title(r.title_en).replace("class1", "").replace("class2", "") or tid,
           "season_no": season_no(r.title_en, r.title_ko), "release_pattern": "binge"}
    if tid in DART_A:
        c, rc, note = DART_A[tid]
        strat = "scripted_series"
        return {**out, "stratum": strat, "contract_type": c, "contract_grade": "A", "contract_source": DART + rc, "notes": note}
    if tid in ORIG_UNSCRIPTED or tid in ORIG_DOCU:
        return {**out, "stratum": "unscripted" if tid in ORIG_UNSCRIPTED else "docu", "contract_type": "1", "contract_grade": "C",
                "contract_source": WIKI, "notes": "Netflix Korean non-scripted original (manual; not matched by wiki key)"}
    if tid in LICENSED_FILMS:
        return {**out, "stratum": "film", "contract_type": "3", "contract_grade": "C", "contract_source": WIKI,
                "notes": "theatrical Korean film licensed to Netflix (not in Netflix original film lists)"}
    if tid == "20250425_weakheroclass2":
        return {**out, "stratum": "scripted_series", "contract_type": "1", "contract_grade": "C", "contract_source": WIKI,
                "notes": "Netflix original; Class 1 was a Wavve original licensed to Netflix"}
    if sec:
        strat = SEC2STRAT.get(sec.split("; ")[0], "scripted_series")
        if r.title_en.startswith(("Busted!", "New World")):
            strat = "unscripted"
        return {**out, "stratum": strat, "contract_type": "1", "contract_grade": "C", "contract_source": WIKI,
                "notes": f"wiki section: {sec}"}
    if r.release_date >= "2023-01-01" and r.kind == "tv":
        return {**out, "stratum": "scripted_series", "contract_type": "3", "contract_grade": "C", "contract_source": WIKI,
                "release_pattern": "weekly",
                "notes": "Korean TV broadcast drama, Netflix-branded global streaming; not in Netflix original lists (②/③ not distinguished)"}
    return {**out, "stratum": None, "contract_type": "3", "contract_grade": "C", "contract_source": WIKI,
            "notes": "pre-2023 non-original; stratum left blank (not used: R16 limited to 2023+ licensed scripted)"}


lab = pd.DataFrame([label(r) for _, r in t.iterrows()])
for c in lab.columns:
    t[c] = lab[c].values
t.loc[t.title_id == "20221230_theglory", "release_pattern"] = "split"
t.loc[t.title_id == "20221230_theglory", "notes"] = "Part 1 2022-12-30, Part 2 2023-03-10 (70-day gap)"
t.loc[t.title_id.isin(["20231222_gyeongseongcreat", "20250307_whenlifegivesyou"]), "release_pattern"] = "batch"  # parts <=30 days apart (design sec. 4)
t.to_csv(P, index=False, encoding="utf-8-sig")
print(pd.crosstab(t.stratum.fillna("-"), [t.contract_type, t.release_date >= "2023-01-01"]))
print(t[t.title_id.isin(list(DART_A) + ["20250425_weakheroclass2", "20221230_theglory"])][["title_id", "contract_type", "contract_grade", "franchise_id", "season_no", "release_pattern"]])
