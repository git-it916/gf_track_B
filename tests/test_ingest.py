import datetime as dt
import openpyxl, pandas as pd, pytest
from gfb.ingest import load_report, REPORT_COLUMNS


def _write(path, sheets, header=("Title", "Available Globally?", "Release Date", "Hours Viewed", "Runtime", "Views")):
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
