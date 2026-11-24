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


def test_netflix_tv_panel_right_censors_delisted_titles():
    from gfb.titles import netflix_tv_panel
    eng = _rows([("Gone Show: Season 1", "2023H1", "2023-01-05", "tv", 5e6), ("Gone Show: Season 1", "2023H2", "2023-01-05", "tv", 1e6),
                 ("Stay Show: Season 1", "2023H1", "2023-01-05", "tv", 5e6), ("Stay Show: Season 1", "2026H1", "2023-01-05", "tv", 1e5)])
    p = netflix_tv_panel(eng, None)
    assert p[p.title_id.str.contains("gone")].period.tolist() == ["2023H1", "2023H2"]      # trailing zeros after delisting dropped
    assert len(p[p.title_id.str.contains("stay")]) == 7                                      # interior zeros kept
