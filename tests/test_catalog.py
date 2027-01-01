"""색인 만들기(tools/build_catalog.py) 시험."""
import csv
import gzip
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_catalog as K  # noqa: E402

CODES = {("경기도", "부천시"): "41190", ("경기도", "부천시 원미구"): "41192", ("인천광역시", "서해구"): "28275", ("인천광역시", "검단구"): "28290",
         ("세종특별자치시", "세종특별자치시"): "36110", ("대구광역시", "군위군"): "27720", ("전남광주통합특별시", "동구"): "12210", ("강원특별자치도", "정선군"): "51770"}
PLACES = [("시군구", {"부천시", "동구", "군위군"}), ("시도", {"경기", "강원", "전남"})]


def put(root, path, rows=None, obj=None):
    p = os.path.join(root, path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if obj is not None:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
    else:
        K.write(p, rows)


def std(i, name, addr, level="초등학교", office="경기도부천교육지원청"):
    return {"SCHOOL_ID": i, "SCHOOL_NM": name, "SCHOOL_SE": level, "FOND_TYPE": "공립", "BNHH_SE": "본교", "OPER_STTUS": "운영", "FOND_DATE": "1990-03-01", "RDNMADR": addr, "LNMADR": "",
            "CDDC_CODE": "7530000", "CDDC_NM": "경기도교육청", "EDC_SPORT": office, "EDC_SPORT_NM": office, "REFERENCE_DATE": "2026-10-01"}


def meal(code, name, area, level="2"):
    return {"정보공시 학교코드": code, "학교명": name, "지역": area, "학교급코드": level}


class Rules(unittest.TestCase):
    def test_open(self):
        for lic, want in [("이용허락범위 제한 없음", "예"), ("공공저작물 : 출처표시 (제 1유형)/인공지능 학습용", "예"), ("공공저작물 : 출처표시, 상업적 이용금지 (제 2유형)", "예(비상업만)"),
                          ("제3자 권리 포함 : 저작권 표시, 비영리, 변경금지/공공저작물 : 출처표시 (제 1유형)", "아니오(변경금지)"), ("", "미확인"),
                          ("학교알리미 공시정보 OpenAPI. 출처표시 후 자유 이용", "미확인"), ("자료마다 catalog.csv", "자료마다 다름(catalog.csv)"), ("CC0", "예")]:
            self.assertEqual(K.can_open(lic), want, lic)
        self.assertTrue(K.can_open("이용허락범위 제한 없음", "정리본 없음").startswith("아니오"))
        self.assertTrue(K.can_open("이용허락범위 제한 없음", closed=True).startswith("아니오"))

    def test_unit_years_codes(self):
        self.assertEqual(K.look([(["학교명", "시군구명", "학년도"], [{"학교명": "가", "시군구명": "나", "학년도": "2021"}, {"학년도": "2024"}])], "가", PLACES), ("학교", "2021~2024", 0))
        self.assertEqual(K.look([(["구분", "값"], [{"구분": "부천시"}, {"구분": "동구"}, {"구분": "합계"}])], "가", PLACES)[0], "시군구")
        self.assertEqual(K.look([(["시군구코드", "2019년", "2022년"], [{"시군구코드": "41190"}, {"시군구코드": ""}])], "가", PLACES), ("시군구", "2019~2022", 1))
        self.assertEqual(K.look([(["제목"], [{"제목": "x"}])], "가", PLACES), (K.NO_PLACE, K.ONE_TIME, 0))
        self.assertEqual(K.look([(["학교코드", "연도"], None)], "가", PLACES), ("학교", "", ""))   # 적힌 값이 없는 Release 표는 모름으로 둔다
        noted = {"연도 범위": "2019~2024", "코드가 붙은 줄": 3}
        self.assertEqual(K.look([(["학교코드", "연도"], noted), (["연도"], [{"연도": "2025"}])], "가", PLACES), ("학교", "2019~2025", 3))
        self.assertEqual(K.look([(["학교명"], None)], "대학 현황", PLACES)[0], "대학")

    def test_locate(self):
        for a, want in [("경기도 부천시 원미구 길 1", ("경기도", "부천시 원미구")), ("경기 부천시 길 1", ("경기도", "부천시")), ("세종특별자치시 한누리대로 1", ("세종특별자치시", "세종특별자치시")),
                        ("경상북도 군위군 군위읍", ("대구광역시", "군위군")), ("광주광역시 동구 길", ("전남광주통합특별시", "동구")), ("인천광역시 서구 길", None), ("", None)]:
            self.assertEqual(K.locate(a, CODES), want, a)

    def test_one_row(self):
        self.assertEqual(K.one_row("가 현황", [{"시도": "경기도", "학생수": "10"}, {"시도": "강원", "학생수": "20"}]), "집계")
        self.assertEqual(K.one_row("가 현황", [{"성별": "여", "나이": "12"}, {"성별": "남", "나이": "13"}]), "사람")
        self.assertEqual([K.one_row("가", None), K.one_row("가", []), K.one_row("가", None, noted="글")], ["", K.EMPTY, "글"])
        self.assertEqual([K.kinds(["글", "집계", "집계"]), K.kinds(["글", ""]), K.kinds([])], ["집계 · 글", "", ""])   # 하나라도 못 읽었으면 빈칸

    def test_refine(self):
        """강좌 하나가 한 줄인 표를 '집계' 로 두지 않는다. 사람과 모름, 진짜 집계는 그대로."""
        for kind, cols, want in [("집계", ["연번", "강좌명", "개강일", "강의일수"], "과정과 행사"), ("집계", ["과정명", "졸업생수"], "집계"),
                                 ("집계", ["센터명", "훈련과정명", "교육시작일", "모집인원"], "과정과 행사"), ("집계", ["교육강좌아이디", "교육강좌명", "신청인원"], "과정과 행사"),
                                 ("집계", ["기관명", "과정명", "접수시작일", "인원"], "집계"), ("사람", ["센터명", "강좌명", "교육시작일"], "사람"), ("집계", ["시설명", "정원", "주요프로그램"], "집계"),
                                 ("집계", ["교육기관명", "교육인원", "교육기간"], "집계"), ("기관과 시설", ["INSTT_NM", "LCTRE_NM", "EDC_START_DAY"], "과정과 행사"),
                                 ("과정과 행사", ["등록번호", "교육관명", "종목명", "소재지"], "기관과 시설"), ("과정과 행사", ["시설명", "강좌명"], "과정과 행사"),
                                 ("사람", ["강좌명", "접수일자"], "사람"), ("모름", ["강좌명", "접수일자"], "모름")]:
            self.assertEqual(K.refine(kind, cols), want, cols)
        self.assertEqual(K.refine("집계", ["프로그램", "기간"], [{"프로그램": "12", "기간": "3"}] * 3), "집계")   # 이름 칸처럼 보여도 값이 숫자면 센 값이다

    def test_base_day(self):
        """표를 보고 적은 기준일은 본 원본일 때만 따른다."""
        with tempfile.TemporaryDirectory() as t:
            put(t, "r.json", obj={"기준일 본 것": {"1": {"기준일": "2026-04-01", "원본 sha256": "a"}}})
            go = lambda pk, sha: K.base_day({"번호": pk, "기준일": "2025-12-05", "원본 sha256": sha}, os.path.join(t, "r.json"))  # noqa: E731
            self.assertEqual([go("1", "a"), go("1", "b"), go("2", "a")], ["2026-04-01", "2025-12-05", "2025-12-05"])

    def test_club(self):
        """동아리 하나가 한 줄이면 회원 수가 있어도 집계가 아니다. 수상 한 건은 그대로."""
        self.assertEqual([K.refine(k, c) for k, c in (("집계", ["연번", "동아리명", "회원수"]), ("과정과 행사", ["동아리명", "모임장소"]), ("과정과 행사", ["동아리명", "대회내용"]), ("집계", ["학교명", "동아리명", "인원"]), ("사람", ["동아리명"]))],
                         ["기관과 시설", "기관과 시설", "과정과 행사", "집계", "사람"])

    def test_place(self):
        """'위치', '장소' 는 값이 주소일 때만 시설. 누리집 주소와 메뉴 위치는 지역이 아니다."""
        for col, v, want in [("위치", "대구광역시 수성구 교학로 3", "시설"), ("위치", "홈 > 공지사항", K.NO_PLACE), ("교육장소", "다목적실", K.NO_PLACE), ("바로가기 주소(URL)", "x", K.NO_PLACE),
                             ("시설주소(도로명)", "x", "시설"), ("시설명칭", "x", "시설")]:
            self.assertEqual(K.unit([col], [{col: v}] * 3, "가", PLACES), want, col)

    def test_shut_repos(self):
        """비공개로 바뀐 저장소의 자료는 '예' 로 두지 않는다(정리층이 읽지 않게). 다른 판정은 그대로."""
        rows = K.shut_repos([{"저장소": r, "공개 가능 여부": c} for r, c in (("edu-data", "예"), ("culture-files", "예(비상업만)"), ("culture-files", "아니오(변경금지)"), ("gov-lib-data", "예"))])
        self.assertEqual([(r["저장소 공개"], r["공개 가능 여부"]) for r in rows],
                         [("공개", "예"), ("비공개", "안에서만(저장소 비공개, 원천 조건은 예(비상업만))"), ("비공개", "아니오(변경금지)"), ("공개", "예")])

    def test_small_counts(self):
        """작은 학생 수를 못 가려 내린 표는 '사람 단위' 가 아니다."""
        with tempfile.TemporaryDirectory() as t:
            m = {"자료": "가_다문화학생현황", "제공기관": "가", "번호": "7", "갈래": "학교 기본", "원천": "https://a.b", "수집일": "2026-12-23", "기준일": "2026-01-01", "이용조건": "제한 없음", "상태": "정리본 없음", "건수": 5}
            for why, want in (("올리지 않음: 시군과 나라마다 센 학생 수 1~9 가 남아 있어 내려 둠", ("집계", "아니오(작은 학생 수를 못 가림)")), ("올리지 않음: 사람마다 한 줄인 자료로 보임", ("사람", "아니오(사람 단위 자료)"))):
                put(t, "7/meta.json", obj={**m, "표": [{"칸": ["가"], "줄 하나": "", "정리본": why}]})
                r = K.portal_row((os.path.join(t, "7/meta.json"), PLACES))
                self.assertEqual((r["줄 하나"], r["공개 가능 여부"]), want)

    def test_twice(self):
        """이름이 바뀐 시도의 같은 줄이 두 이름으로 함께 있으면 센다. 한쪽에만 있거나 해가 다르면 세지 않는다."""
        def row(sido, name, y="2001"):
            return {"CTPV_NM": sido, "CLS_CO_NM": name, "CLS_CO_YR": y}
        rows = [row("전라남도", "가 초"), row("전남광주통합특별시", "가초"), row("광주광역시", "나초"), row("전남광주통합특별시", "나초", "2002"), row("경기도", "가초")]
        self.assertEqual([K.twice(rows), K.twice([{"학교명": "가"}]), K.twice([])], [1, 0, 0])

    def test_fallen(self):
        a = {"저장소": "x", "폴더": "1", "이름": "가", "건수": 10}
        self.assertEqual(K.fallen([a], [{**a, "이름": "나"}]), [])   # 이름만 바뀐 것은 사라진 것이 아니다
        self.assertEqual([r["뒤"] for r in K.fallen([a, {**a, "폴더": "2"}], [{**a, "건수": 7}])], [7, "없음"])

    def test_world_held(self):
        """내리기로 한 해외 표는 상태표가 바뀌기 전에도 세지 않는다."""
        with tempfile.TemporaryDirectory() as t:
            put(t, "catalog/personal_private.json", obj={"자료": {"world": {"taiwan/2": {"통째로 비공개": "사람"}, "taiwan/3": {"뺄 칸": ["가"]}}}})
            put(t, "data/world/taiwan/meta.json", obj={"자료": "대만", "원천": "https://a.b", "상태": "성공", "수집일": "2026-12-23", "이용조건": "CC0"})
            put(t, "data/world/taiwan/catalog.csv", [{"id": i, "갱신일": "2026-01-01", "상태": "성공", "줄": n} for i, n in (("1", "5"), ("2", "70"), ("3", "6"))])
            self.assertEqual([(r["건수"], r["줄 하나"]) for r in K.world_rows(t)], [(11, "표마다 다름")])

    def test_culture_blanks(self):
        """표를 안 올린 문화 쪽 자료는 meta.json 의 칸 이름으로, 그것도 없으면 까닭으로 채운다."""
        base = {"자료": "가_강좌", "원천": "https://a.b", "저장소": "culture-files", "수집일": "", "기준일": "202610", "이용조건": "제한 없음", "상태": "성공", "건수": 5, "공간 단위": "미확인", "연도 범위": "", "코드 붙은 줄": 0, "비공개로 옮김": ""}
        with tempfile.TemporaryDirectory() as t:
            def row(n, meta, **k):
                put(t, f"culture-files/data/{n}/meta.json", obj=meta)
                r = K.culture_row(({**base, "폴더": f"data/{n}", **k}, t, PLACES))
                return [r[c] for c in ("건수", "줄 하나", "공간 단위", "연도 범위")]
            self.assertEqual(row(1, {"남긴 칸": ["제목", "순서"]}), [5, K.NOT_READ, K.NO_PLACE, K.ONE_TIME])
            self.assertEqual(row(2, {"정리본 안 둔 이유": "개인정보: 대출 한 건마다"}), [5, "사람", K.UNREAD, K.UNREAD])
            self.assertEqual(row(3, {}, **{"상태": "성공(원본만)", "건수": ""}), [K.NO_TABLE] * 4)
            put(t, "culture-files/data/4/items.csv", [{"안건명": "가", "회의일": "2019-01-02"}, {"안건명": "나", "회의일": "2024-01-02"}])
            self.assertEqual(row(4, {})[3], "2019~2024")
            for n, rows, want in ((5, [{"성별": "여", "나이": "12"}, {"성별": "남", "나이": "13"}], "아니오(사람 단위 자료)"), (6, [{"가나": "다"}], "미확인(줄 하나가 무엇인지 모름)"), (7, [{"강좌명": "다"}], "예")):
                put(t, f"culture-files/data/{n}/latest.csv.gz", rows)
                self.assertEqual(K.culture_row(({**base, "폴더": f"data/{n}"}, t, PLACES))["공개 가능 여부"], want)

    def test_culture_seen(self):
        """직접 보고 적은 '줄 하나' 가 규칙보다 앞서고, 못 읽은 표는 '예' 로 두지 않는다."""
        base = {"자료": "가_강좌", "원천": "https://a.b", "저장소": "culture-files", "수집일": "", "기준일": "202610", "이용조건": "제한 없음", "상태": "성공", "건수": 5, "공간 단위": "미확인", "연도 범위": "", "코드 붙은 줄": 0, "비공개로 옮김": ""}
        old = K.row_unit.RULES
        with tempfile.TemporaryDirectory() as t:
            put(t, "rules.json", obj={"문화 쪽 본 것": {"data/1": "사람", "data/2": "글"}})
            K.row_unit.RULES = os.path.join(t, "rules.json")
            try:
                put(t, "culture-files/data/1/latest.csv.gz", [{"강좌명": "가"}])
                put(t, "culture-files/data/2/latest.csv.gz", [{"가나": "다"}])
                put(t, "culture-files/data/3/meta.json", obj={"남긴 칸": ["제목"]})
                got = [K.culture_row(({**base, "폴더": f"data/{n}"}, t, PLACES)) for n in (1, 2, 3)]
            finally:
                K.row_unit.RULES = old
        self.assertEqual([(r["줄 하나"], r["공개 가능 여부"]) for r in got], [("사람", "아니오(사람 단위 자료)"), ("글", "예"), (K.NOT_READ, "미확인(표를 안 읽음)")])

    def test_copies(self):
        """두 저장소에 다 있는 자료는 서로를 가리키고, 한쪽이 사람 단위면 다른 쪽도 '예' 가 아니다."""
        def row(repo, folder, pk, kind="집계", can="예"):
            return {"저장소": repo, "폴더": folder, "원천": f"https://www.data.go.kr/data/{pk}/fileData.do", "줄 하나": kind, "공개 가능 여부": can, "건수": 9, "상태": "성공", "연도 범위": K.ONE_TIME, "두 번 세는 줄": ""}
        shut = "아니오(사람 단위 자료)"
        rows = [row("edu-data", "data/portal/1", 1), row("culture-files", "data/1", 1), row("edu-data", "data/portal/2", 2, "사람", shut), row("culture-files", "data/2", 2),
                row("edu-data", "data/portal/3", 3, "사람", shut), row("culture-files", "data/3", 3, "과정과 행사"), row("edu-data", "data/portal/4", 4, "합성 자료"), row("culture-files", "data/4", 4, "사람", shut),
                row("edu-data", "data/portal/5", 5), row("culture-files", "data/5", 5, "모름", "미확인(줄 하나가 무엇인지 모름)"), row("edu-data", "data/portal/6", 6)]
        K.copies(rows, {"문화 쪽 본 것": {"data/3": "과정과 행사"}, "가공에 안 쓰는 것": {"data/portal/6": "까닭"}})
        self.assertEqual([r["공개 가능 여부"] for r in rows], ["예", "예", shut, "아니오(같은 자료가 사람 단위)", shut, "예", "예", shut, "미확인(같은 자료의 줄 하나를 모름)", "미확인(줄 하나가 무엇인지 모름)", shut])
        self.assertEqual([rows[0]["같은 자료"], rows[1]["같은 자료"], rows[-1]["같은 자료"]], ["culture-files data/1", "edu-data data/portal/1", ""])

    def test_copies_borrow(self):
        """Release 에 있어 줄을 못 읽은 표는 줄 수까지 같은 사본에서 센 것(두 번 세는 줄, 연도 범위)을 옮긴다. 줄 수가 다르면 옮기지 않는다."""
        def pair(n):
            same = {"원천": "https://www.data.go.kr/data/1/standard.do", "줄 하나": "과정과 행사", "공개 가능 여부": "예", "상태": "성공"}
            rows = [{**same, "저장소": "edu-data", "폴더": "data/portal/1", "건수": 30, "연도 범위": K.ONE_TIME, "두 번 세는 줄": ""},
                    {**same, "저장소": "culture-standard", "폴더": "data/a", "건수": n, "연도 범위": "2015~2026", "두 번 세는 줄": 7}]
            return [K.copies(rows, {})[0][c] for c in ("연도 범위", "두 번 세는 줄")]
        self.assertEqual([pair(30), pair(29)], [["2015~2026", 7], [K.ONE_TIME, ""]])

    def test_carry(self):
        """우리 표가 그대로면 사본의 줄 수가 달라져도 앞 판의 값을 지킨다. 새로 받았거나 새로 센 값이 있으면 지키지 않는다."""
        old = {"저장소": "edu-data", "폴더": "data/portal/1", "상태": "성공", "수집일": "2026-12-30", "건수": "30", "연도 범위": "2015~2026", "두 번 세는 줄": "7"}

        def now(**k):
            r = K.carry([{**old, "건수": 30, "연도 범위": K.ONE_TIME, "두 번 세는 줄": "", **k}], [old])[0]
            return [r["연도 범위"], r["두 번 세는 줄"]]
        self.assertEqual(now(), ["2015~2026", "7"])
        self.assertEqual([now(건수=29), now(수집일="2027-01-01"), now(저장소="culture-files")], [[K.ONE_TIME, ""]] * 3)
        self.assertEqual(now(**{"연도 범위": "2020", "두 번 세는 줄": 3}), ["2020", 3])

    def test_told_first(self):
        """표를 보고 적은 '줄 하나' 가 받을 때 규칙이 적은 것보다 앞선다."""
        with tempfile.TemporaryDirectory() as t:
            tab = {"파일": "1.csv.gz", "칸": ["CLS_CO_NM"], "건수": 1, "줄 하나": "집계"}
            put(t, "data/portal/7/meta.json", obj={"자료": "가", "번호": "7", "상태": "성공", "제공기관": "나", "갈래": "학교 기본", "원천": "", "수집일": "", "기준일": "", "건수": 1, "이용조건": "제한 없음", "표": [tab]})
            put(t, "data/portal/7/1.csv.gz", [{"CLS_CO_NM": "가나초"}])
            old = K.row_unit.seen
            try:
                K.row_unit.seen = lambda pk, i, path=None: "기관과 시설"
                r = K.portal_row((os.path.join(t, "data/portal/7/meta.json"), PLACES))
            finally:
                K.row_unit.seen = old
        self.assertEqual((r["줄 하나"], r["공간 단위"]), ("기관과 시설", "학교"))

    def test_portal_held(self):
        """내리기로 적은 표는 다시 거르기가 돌기 전이라도 내린 것으로 센다."""
        with tempfile.TemporaryDirectory() as t:
            tab = {"파일": "1.csv.gz", "칸": ["가"], "건수": 1, "줄 하나": "집계"}
            put(t, "data/portal/7/meta.json", obj={"자료": "가", "번호": "7", "상태": "성공", "제공기관": "나", "갈래": "학교 기본", "원천": "", "수집일": "", "기준일": "", "건수": 2, "이용조건": "제한 없음", "표": [tab, {**tab, "파일": "2.csv.gz"}]})
            for n in "12":
                put(t, f"data/portal/7/{n}.csv.gz", [{"가": "1"}])
            old = K.row_unit.seen
            try:
                for notes, want in [({}, ("성공", "예")), ({2: "사람"}, ("정리본 일부만", "아니오(사람 단위 자료)")), ({1: "사람", 2: "사람"}, ("정리본 없음", "아니오(사람 단위 자료)"))]:
                    K.row_unit.seen = lambda pk, i, path=None: notes.get(i, "")
                    r = K.portal_row((os.path.join(t, "data/portal/7/meta.json"), PLACES))
                    self.assertEqual((r["상태"], r["공개 가능 여부"]), want)
            finally:
                K.row_unit.seen = old

    def test_year_of(self):
        self.assertEqual([K.year_of(v) for v in ("1999", "1998-03-01", "43160", "45226.7", "", "미정")], ["1999", "1998", "2018", "2023", "", ""])


class Schools(unittest.TestCase):
    def test_codes_and_offices(self):
        rows = K.school_region([std("B1", "가 초등학교", "경기도 부천시 원미구 길 1"), std("B2", "나초등학교", "인천광역시 서해구 길", office="인천광역시서부교육지원청"),
                                std("B3", "다초등학교", "인천광역시 검단구 길", office="인천광역시서부교육지원청"), std("B4", "라초등학교", "경기도 부천시 길")], CODES)
        K.add_disclosure_code(rows, [meal("S1", "가초등학교", "경기도 부천시"), meal("S2", "나초등학교", "인천광역시 서구"), meal("S9", "가초등학교", "경기도 부천시", "3"),
                                     meal("S4", "라초등학교", "경기도 부천시"), meal("S5", "라초등학교", "경기도 부천시")], CODES)
        got = {r["학교ID"]: r for r in rows}
        self.assertEqual([got["B1"]["시군구코드"], got["B1"]["시 단위 코드"], got["B1"]["학교알리미 코드"]], ["41192", "41190", "S1"])
        self.assertEqual(got["B2"]["학교알리미 코드"], "S2")   # 구가 나뉘어도 시도 안에서 하나뿐이면 잇는다
        self.assertEqual([got["B3"]["학교알리미 코드"], got["B4"]["학교알리미 코드"]], ["", ""])   # 없거나 둘이면 비운다
        note = {r["교육지원청"]: r["맞음"] for r in K.office_region(rows)}
        self.assertEqual(note, {"경기도부천교육지원청": "하나씩 맞음", "인천광역시서부교육지원청": "시군구 여럿을 맡음"})

    def test_closed_merge(self):
        K.BLOTTED.clear()
        a = K.closed_source([{"학교명": "하양초 화성분교", "폐교일자": "1999", "지역": "경기", "주소": "부천시 가동 1"}, {"학교명": "신림초 [이름 지움]교장", "폐교일자": "1996", "지역": "경기", "주소": "부천시"},
                             {"학교명": "가대학교", "폐교일자": "2000", "지역": "경기", "주소": "부천시"}], "한국교육학술정보원", "가", CODES)
        b = K.closed_source([{"학교명": "하양초등학교화성분교장", "폐지일자": "36586", "통합학교명": "하양초등학교"}], "경기도교육청", "나", CODES)
        out = K.school_closed(a + b, CODES)
        self.assertEqual(len(out), 1)
        self.assertEqual([out[0][k] for k in ("학교급", "시군구", "시 단위 코드", "출처마다 다른 해", "합쳐진 학교", "출처")], ["초등학교", "부천시", "41190", "1999·2000", "하양초등학교", "가 · 나"])
        self.assertEqual(dict(K.BLOTTED), {"가": 1})

    def test_no_name_or_year_column(self):
        self.assertEqual(K.closed_source([{"칸1": "가"}], "", "가", CODES), [])
        self.assertEqual(K.closed_source([], "", "가", CODES), [])


class Build(unittest.TestCase):
    def test_all(self):
        with tempfile.TemporaryDirectory() as t:
            root, g = os.path.join(t, "edu-data"), os.path.join(t, "gov-lib-data")
            put(root, "catalog/edu_catalog.csv", [{"pk": str(i), "유형": u, "갈래": "학교 기본", "자료": "가", "신청 구분": "포털 활용신청", "이미 있음": h} for i, u, h in
                                                  [(1, "FILE", ""), (2, "FILE", ""), (3, "FILE", "예"), (4, "API", ""), (5, "FILE", "")]])
            put(root, "data/portal/_state.csv", [{"pk": "1", "상태": "성공", "수집일": "2026-12-23", "비고": ""}, {"pk": "2", "상태": "주소만", "수집일": "2026-12-23", "비고": "변경금지"}])
            m = {"자료": "가_학교 현황", "제공기관": "경기도교육청", "번호": "1", "갈래": "학교 기본", "원천": "https://www.data.go.kr/data/1/fileData.do", "수집일": "2026-12-23", "기준일": "2026-01-01",
                 "이용조건": "이용허락범위 제한 없음", "상태": "성공", "건수": 1, "표": [{"칸": ["학교명"], "파일": "1.csv.gz"}]}
            put(root, "data/portal/1/meta.json", obj=m)
            put(root, "data/portal/1/1.csv.gz", [{"학교명": "가"}])
            put(g, "data/codes/sigungu.csv", [{"시도": a, "시군구": b, "시군구코드": c} for (a, b), c in CODES.items()])
            base = {"자료": "나_학교 도서관", "원천": "https://www.data.go.kr/data/3/fileData.do", "수집일": "", "기준일": "", "이용조건": "제한 없음", "상태": "성공", "건수": 5, "공간 단위": "미확인", "연도 범위": "",
                    "코드 붙은 줄": 0, "비공개로 옮김": ""}
            put(g, "catalog/all_index.json", obj={"자료": [{**base, "저장소": "culture-files", "폴더": "data/3"}, {**base, "저장소": "culture-research", "폴더": "x"}]})
            put(t, "culture-files/data/3/latest.csv.gz", [{"시군구": "부천시"}])
            put(t, "culture-standard/data/school-location/latest.csv.gz", [std("B1", "가초등학교", "경기도 부천시 길 1")])
            put(t, "culture-standard/data/closed-school/latest.csv.gz", [{"CLS_CO_NM": "나초등학교", "CLS_CO_YR": "2001", "RDNMADR": "경기도 부천시 길", "SCHL_RK_SE_NM": "초등학교"}])
            for d in ("school-location", "closed-school"):
                put(t, f"culture-standard/data/{d}/meta.json", obj={"자료": d})
            meta = K.build(root, t, today="2026-12-24", log=lambda *a: None)
            self.assertEqual(meta["색인"]["저장소별"], {"edu-data": 1, "culture-files": 1})   # 비공개 저장소는 싣지 않는다
            self.assertEqual({r["번호"]: r["받음 여부"] for r in K.read(os.path.join(root, "catalog/compare.csv"))}, {"1": "받음", "2": "안 받음", "3": "문화 쪽에 있음", "4": "아직", "5": "아직"})
            self.assertEqual([meta["학교표"]["학교"], meta["폐교표"]["학교"]], [1, 1])
            put(root, "data/portal/6/meta.json", obj={**m, "번호": "6", "상태": "정리본 없음", "표": [{"칸": ["나이"], "파일": None}]})   # 사람 단위라 안 올린 표
            row = K.portal_row((os.path.join(root, "data/portal/6/meta.json"), PLACES))
            self.assertEqual([row[k] for k in ("공간 단위", "연도 범위", "공개 가능 여부")], ["사람", K.UNREAD, "아니오(사람 단위 자료)"])
            row["폴더"] = "data/portal/1"
            self.assertEqual(K.compare(root, [row])[0]["받음 여부"], "받았으나 안 올림")   # 받은 뒤에 내린 자료
            os.remove(os.path.join(root, "data/portal/6/meta.json"))
            K.write(os.path.join(root, "data/portal/1/1.csv.gz"), [], ["학교명"])   # 올라간 표가 비었으면 받은 것으로 치지 않는다
            again = K.build(root, t, log=lambda *a: None)
            self.assertEqual([again["올라간 표가 빈 자료"], again["대조표"]["받음 여부별"].get("받음")], [["data/portal/1"], None])
            put(root, "data/portal/1/1.csv.gz", [{"학교명": "가"}])
            K.build(root, t, log=lambda *a: None)
            put(root, "data/portal/1/meta.json", obj={**m, "건수": 0})
            self.assertEqual(K.build(root, t, log=lambda *a: None)["건수가 20% 넘게 줄거나 사라진 자료"], [{"이름": "가_학교 현황", "폴더": "data/portal/1", "앞": 1, "뒤": 0}])


class Published(unittest.TestCase):
    """올린 표에 개인정보나 비공개 저장소가 섞이지 않았는지."""
    def test_files(self):
        for name in ("index.csv", "compare.csv", "office_region.csv", "school_region.csv.gz", "school_closed.csv.gz"):
            with open(os.path.join(ROOT, "catalog", name), "rb") as f:
                b = f.read()
            text = (gzip.decompress(b) if name.endswith(".gz") else b).decode("utf-8-sig")
            head = next(csv.reader(io.StringIO(text)))
            self.assertFalse([c for c in head if re.search(r"전화|좌표|위도|경도|교장|담당", c)], name)
            self.assertNotRegex(text, r"\b0\d{1,2}-\d{3,4}-\d{4}\b")
            self.assertNotRegex(text, r"culture-research|gov-ax-lab|edu-lab")
        index = K.read(os.path.join(ROOT, "catalog", "index.csv"))
        self.assertEqual(list(index[0]), K.COLS)
        self.assertFalse([r["이름"] for r in index if r["저장소"] in K.SHUT_REPOS and (r["공개 가능 여부"].startswith("예") or r["저장소 공개"] != "비공개")])
        self.assertFalse([r["이름"] for r in index if "변경금지" in r["이용조건"] and r["공개 가능 여부"].startswith("예")])
        ids = [r["학교ID"] for r in K.read(os.path.join(ROOT, "catalog", "school_region.csv.gz"))]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
