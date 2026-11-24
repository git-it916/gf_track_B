"""DART supply-contract filings with Netflix: contract type evidence, disclosed amounts, disclosure lower bounds.

The API key is never printed, logged, or included in exception messages."""
import html
import io
import re
import time
import zipfile
from pathlib import Path

import pandas as pd

from gfb.params import DART_THRESHOLD_RATE

API = "https://opendart.fss.or.kr/api/"
MARKET = {"Y": "KOSPI", "K": "KOSDAQ"}


def _num(m: re.Match | None) -> int | None:
    return int(m.group(1).replace(",", "")) if m else None


def parse_filing(text: str) -> dict:
    """Fields from a tag-stripped filing; for corrections the post-correction body (last section) is used."""
    starts = [m.start() for m in re.finditer(r"1\.\s*판매ㆍ공급계약|체결계약명", text)]
    body = text[starts[-1]:] if starts else text
    desc = re.search(r"(?:판매ㆍ공급계약 내용|체결계약명)\s+(.+?)\s+2\.\s*계약내역", body)
    prog = re.search(r"(?:공급물품|프로그램명)\s*:\s*[^<]{0,20}<([^>]+)>", body) or re.search(r"<([^>]+)>", desc.group(1) if desc else "")
    amount = re.search(r"계약금액 총액\(원\)\s+([\d,]+)", body) or re.search(r"계약금액\(원\)\s+([\d,]+)", body)
    cp = re.search(r"계약상대(?:방)?\s+(.+?)\s+(?:-|4\.)", body)
    res = re.search(r"유보기한\s+(\d{4}-\d{2}-\d{2})", body)
    return {"contract_desc": desc.group(1).strip() if desc else "", "program": prog.group(1).strip() if prog else "",
            "amount_krw": _num(amount), "revenue_krw": _num(re.search(r"최근\s*매출액\(원\)\s+([\d,]+)", body)),
            "counterparty": cp.group(1).strip() if cp else "", "reserve_until": res.group(1) if res else None,
            "is_correction": bool(re.search(r"정정신고|정정사유", text))}


def lower_bound(revenue_krw: int | None, market: str) -> float | None:
    rate = DART_THRESHOLD_RATE.get(market)
    return None if rate is None or revenue_krw is None else rate * revenue_krw


def doc_text(zip_bytes: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    raw = b"".join(z.read(m) for m in z.namelist())
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            t = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        t = raw.decode("utf-8", errors="replace")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


def _get(path: str, api_key: str, **params):
    import requests
    try:
        r = requests.get(API + path, params={"crtfc_key": api_key, **params}, timeout=60)
        r.raise_for_status()
        return r
    except requests.RequestException as ex:
        raise RuntimeError(f"DART {path} failed: {type(ex).__name__}") from None


def _list_window(api_key: str, bgn: str, end: str) -> list[dict]:
    out, page = [], 1
    while True:
        j = _get("list.json", api_key, bgn_de=bgn, end_de=end, pblntf_ty="I", page_no=page, page_count=100).json()
        if j.get("status") not in ("000", "013"):
            raise RuntimeError(f"DART list status {j.get('status')}: {j.get('message')}")
        out += [it for it in j.get("list", []) if "단일판매ㆍ공급계약" in it["report_nm"]]
        if page >= int(j.get("total_page", 1) or 1):
            return out
        page += 1
        time.sleep(0.1)


def sweep(api_key: str, start: str, end: str, cache_dir: Path) -> pd.DataFrame:
    """All supply-contract filings in [start, end] (3-month windows, no corp filter) that mention Netflix."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for w0 in pd.date_range(start, end, freq="3MS"):
        w1 = min(w0 + pd.DateOffset(months=3) - pd.Timedelta(days=1), pd.Timestamp(end))
        for it in _list_window(api_key, f"{w0:%Y%m%d}", f"{w1:%Y%m%d}"):
            f = cache_dir / f"{it['rcept_no']}.zip"
            if not f.exists():
                content = _get("document.xml", api_key, rcept_no=it["rcept_no"]).content
                if content[:2] != b"PK":
                    continue
                f.write_bytes(content)
                time.sleep(0.1)
            text = doc_text(f.read_bytes())
            if not re.search(r"Netflix|NETFLIX|넷플릭스", text):
                continue
            p = parse_filing(text)
            market = MARKET.get(it.get("corp_cls"), "OTHER")
            rows.append({"rcept_no": it["rcept_no"], "corp_name": it["corp_name"], "stock_market": market,
                         "rcept_dt": it["rcept_dt"], **p, "lower_bound_krw": lower_bound(p["revenue_krw"], market)})
    return pd.DataFrame(rows)
