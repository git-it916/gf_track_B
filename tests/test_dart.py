import pytest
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
