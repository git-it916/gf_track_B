"""CLI entry point: python -X utf8 -m gfb.run <command>."""
import sys
from pathlib import Path

import pandas as pd

from gfb import ingest, titles

ROOT = Path(__file__).resolve().parents[1]
RAW, MANUAL, INTERIM, OUT = ROOT / "data/raw", ROOT / "data/manual", ROOT / "data/interim", ROOT / "outputs"


def _read_csv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() and path.stat().st_size > 0 else None


def korean_ided(eng: pd.DataFrame) -> pd.DataFrame:
    inc, cw = _read_csv(MANUAL / "korean_include.csv"), _read_csv(MANUAL / "crosswalk.csv")
    return titles.assign_title_ids(titles.korean_rows(eng, inc), cw)


def cmd_totals() -> None:
    eng = ingest.load_all(RAW)
    print(eng.groupby(["period", "is_other"]).hours.agg(["size", "sum"]))
    print("release_date counts:", eng.groupby("period").release_date.count().tolist())


def cmd_universe() -> None:
    eng = ingest.load_all(RAW)
    ided = korean_ided(eng)
    ided = ided[ided.release_date >= "2016-01-01"]
    panel = titles.build_panel(ided)
    uni = titles.universe(ided, panel)
    wiki = titles.wiki_sections(RAW / "wiki")
    INTERIM.mkdir(parents=True, exist_ok=True)
    uni.to_csv(INTERIM / "kr_universe.csv", index=False, encoding="utf-8-sig")
    titles.suspect_splits(ided).to_csv(INTERIM / "suspect_splits.csv", index=False, encoding="utf-8-sig")
    titles.gaps(panel).to_csv(INTERIM / "gaps.csv", index=False, encoding="utf-8-sig")
    titles.latin_korean_candidates(eng, wiki, _read_csv(MANUAL / "korean_include.csv")).to_csv(
        INTERIM / "latin_korean_candidates.csv", index=False, encoding="utf-8-sig")
    keep = uni[(uni.release_date >= "2023-01-01") | (uni.kind == "tv")]
    lab_path = MANUAL / "title_labels.csv"
    existing = pd.read_csv(lab_path, dtype=str) if lab_path.exists() else None
    titles.label_template(keep, wiki, existing).to_csv(lab_path, index=False, encoding="utf-8-sig")
    win = uni[(uni.release_date >= "2023-01-01") & (uni.release_date <= "2026-06-30")]
    print(f"Korean ids 2023-01..2026-06: {len(win)} | all (>=2016): {len(uni)} | template rows: {len(keep)}")


def _env(name: str) -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit(f"{name} missing in .env")


def cmd_dart(start: str = "2020-01-01", end: str | None = None) -> None:
    from gfb import dart
    end = end or f"{pd.Timestamp.today():%Y-%m-%d}"
    df = dart.sweep(_env("DART_API_KEY"), start, end, RAW / "dart" / "supply_docs")
    INTERIM.mkdir(parents=True, exist_ok=True)
    df.to_csv(INTERIM / "dart_filings.csv", index=False, encoding="utf-8-sig")
    print(f"Netflix supply-contract filings: {len(df)}")


COMMANDS = {"totals": cmd_totals, "universe": cmd_universe, "dart": cmd_dart}


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in COMMANDS:
        raise SystemExit(f"usage: python -m gfb.run [{'|'.join(COMMANDS)}]")
    COMMANDS[argv[0]](*argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
