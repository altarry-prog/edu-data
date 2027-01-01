import csv
import gzip
import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "collectors"))
import catalog  # noqa: E402
import clean  # noqa: E402
import fetch  # noqa: E402
import personal  # noqa: E402
import portal_files as pf  # noqa: E402
import reclean  # noqa: E402
import release  # noqa: E402
import tables  # noqa: E402
import unit  # noqa: E402
import world  # noqa: E402
import world_unit  # noqa: E402

pf.WAIT = 0   # 시험에서는 쉬지 않는다

ROW = {"목록키": "1", "목록유형": "FILE", "목록명": "", "분류체계": "", "제공기관": "", "확장자(데이터포맷)": "CSV", "수정일": "2026-01-01",
       "목록 URL": "https://www.data.go.kr/data/1/fileData.do", "관리부서 전화번호": "032-000-0000"}


class Catalog(unittest.TestCase):
    def names(self, *names, **kw):
        return [x["자료"] for x in catalog.pick([{**ROW, "목록명": n, **kw} for n in names])]

    def test_pick(self):
        good = ["경기도 부천시_학교 현황", "경기도교육청_학급편성", "전국유치원표준데이터", "수원시_평생학습관 강좌"]
        bad = ["국립환경과학원_대기질", "농림수산식품교육문화정보원_경락가격", "부천시_도로 현황", "교육청 업무추진비", "학교별 학업성취도", "초등학교 시간표"]
        self.assertEqual(sorted(self.names(*good, *bad)), sorted(good))

    def test_order_have_and_no_phone(self):
        rows = [{**ROW, "목록명": "대전_학교 현황", "목록 URL": "https://www.data.go.kr/data/11/fileData.do"},
                {**ROW, "목록명": "부천시_학교 현황", "목록 URL": "https://www.data.go.kr/data/12/fileData.do"}]
        got = catalog.pick(rows, {"11": "culture-files data/11"})
        self.assertEqual([x["pk"] for x in got], ["12", "11"])
        self.assertEqual(got[1]["이미 있음"], "culture-files data/11")
        self.assertNotIn("032-000-0000", str(got))
        own = catalog.pick([{**ROW, "목록명": "전국초중등학교위치표준데이터", "목록 URL": "https://www.data.go.kr/data/15021148/standard.do"}], {"15021148": "culture-standard data/school-location"})
        self.assertEqual(own[0]["이미 있음"], "")   # 문화 쪽 저장소가 비공개라 직접 받는다

    def test_empty_keeps_old(self):
        old = catalog.fetch.portal_file
        catalog.fetch.portal_file = lambda *a, **k: ("목록명\n없음\n".encode(), "x")
        try:
            with tempfile.TemporaryDirectory() as d, self.assertRaises(RuntimeError):
                catalog.run(d, http=lambda *a, **k: b"{}", log=lambda *a: None)
        finally:
            catalog.fetch.portal_file = old


class Clean(unittest.TestCase):
    def test_columns_dropped(self):
        rows = [{"학교명": "가초", "전화번호": "032-1", "위도": "37.5", "경도": "126.7", "교장명": "홍길동", "비고": "문의 032-625-0000 a@b.co.kr"}]
        out, gone, _, _ = clean.clean(rows, "1")
        self.assertEqual(list(out[0]), ["학교명", "비고"])
        self.assertEqual(out[0]["비고"], "문의 [전화 지움] [메일 지움]")
        self.assertEqual(len(gone), 4)

    def test_posts_and_people_rows(self):
        rows = [{"제목": "가", "게시물내용": "장학사 홍길동", "책임자": "홍길동", "설명": "긴 글" * 200, "문의": "(037-770-5641) 031-324-479612월"}]
        out, gone, _, why = clean.clean(rows, "1", "보도자료")
        self.assertEqual((set(out[0]), why), ({"제목", "문의"}, ""))
        self.assertNotRegex(out[0]["문의"], r"\d{3}-\d{3}")
        self.assertTrue(clean.clean([{"가": "나"}], "1", "하남시 묻고답하기 정보")[3])
        self.assertFalse(clean.clean([{"가": "나"}], "1", "이용자별 도서대출정보_합성데이터")[3])

    def test_account_and_plate_columns(self):
        """2026-12-24: 직원 계정·아이피·통학차량 번호 칸이 올라가 있었다. 뺀다. 시설·글 번호 칸은 둔다."""
        row = dict.fromkeys(["학교명", "수정ID", "승인자ID", "최초등록아이디", "아이피", "아이피주소", "차량번호", "시설ID", "글번호"], "1")
        self.assertEqual(list(clean.clean([row], "1", "학교 현황")[0][0]), ["학교명", "시설ID", "글번호"])

    def test_transfer_and_headcount_cells(self):
        out, n = clean.mask_small([{"이전학교": "가중", "성별": "남자", "지원건수": "1"}], "중학교 전입학 지원 현황")
        self.assertEqual((out[0]["지원건수"], n), ("<10", 1))
        self.assertEqual(clean.mask_small([{"학교명": "가중", "학년": "1", "현원": "7", "정원": "8"}], "")[0][0], {"학교명": "가중", "학년": "1", "현원": "<10", "정원": "8"})
        self.assertTrue(clean.people_table(["성별", "국적명", "체류자격", "학교명"], "유학생관리정보"))
        self.assertFalse(clean.people_table(["성별", "국적", "유학생수"], "유학생 현황"))

    def test_people_tables(self):
        for cols, name in ((["학년도", "학교ID", "성별", "생년월일", "키"], "건강검사"), (["학년", "성별", "키"], "검사"), (["지역", "gen"] + [f"q{i}" for i in range(6)], "진로교육 현황"),
                           (["시도명", "직종", "근무연수"], "실태조사")):
            self.assertTrue(clean.clean([dict.fromkeys(cols, "1")], "1", name)[3], cols)
        for cols, name in ((["구분", "성별", "키(cm)", "검사인원수"], "조사결과"), (["학교명", "성별", "학생수"], "표본조사"), (["이름", "생년월일"], "한국사 인물")):
            self.assertFalse(clean.people_table(cols, name), cols)

    def test_withdraw_overwrites_release(self):
        put = []
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
                json.dump({"표": [{"파일": "https://x/download/portal-0/1_1.csv.gz"}, {"파일": "2.csv.gz"}]}, f)
            pf.withdraw(d, [{"정리본": "올리지 않음"}], lambda *a: put.append(a[:2]))
        self.assertEqual(put, [("portal-0", "1_1.csv.gz")])

    def test_names_in_text(self):
        for v in ("제3대 홍길동 교장 취임", "교장 홍길동", "강사: 홍길동 / 재료비", "홍길동 선생님"):
            self.assertNotIn("홍길동", clean.scrub_names(v))
        for v in ("교장선생님 말씀", "전문 강사 등으로", "학교 설립 인가"):
            self.assertEqual(clean.scrub_names(v), v)
        self.assertEqual(clean.scrub_names("강사 홍길동", "도서명"), "강사 홍길동")

    def test_branch_school_is_not_a_person(self):
        """2026-12-24: '송정분교장' 이 '[이름 지움]교장' 이 되어 폐교 이름을 못 썼다. 사람일 수 있는 것은 그대로 지운다."""
        for v, col in (("옥계초 송정분교장", "학교명"), ("길 1(구산면,구산초등학교 송정분교장)", "ROAD_NM_AD"), ("유구초등학교 송정분교장 개교", "연혁"), ("안일초 송정분교장 운동장 볼라드 구입", "건명"),
                       ("조안분교장 4학급, 송촌분교장 2학급 편성", "연혁"), ("대상 : 구 송정분교장", "내용"), ("관내 고등학교장 추천", "자격"), ("한국불교사 연구", "제목"),
                       ("구청 3층 정보화교육장", "교육장소"), ("(가칭)신월초 교사 신축공사", "공사명")):
            self.assertEqual(clean.scrub_names(v, col), v)
        for v, col in (("제22대 이순분교장 부임", "연혁"), ("초대 이순분교장", "학교명"), ("이순분교장(광주서초) 퇴임기념", "제목"), ("국원고등학교 이순분교장, 서훈", "제목"), ("이순분교장", "검색어"),
                       ("유구초등학교 이순분교장, 홍길동 교사", "내용"), ("이순분 교장", "학교명"), ("홍길동교장", "학교명"), ("홍길동 교사 부임", "제목")):
            self.assertIn("[이름 지움]", clean.scrub_names(v, col), v)

    def test_names_in_brackets_of_listed_column(self):
        """업무 내용에 담당자 이름을 괄호로 적은 표: 괄호 속 이름과, 같은 이름이 글 다른 곳에 나온 것을 지운다. 학교 줄임말과 흔한 말은 둔다."""
        rows = [{"교육명": "서류 수합(홍길동)"}, {"교육명": "점검(하남중, 방과후) 홍길동 주무관이 감. 홍길동전 읽기"}, {"교육명": "협의(김철수, 이영희)"}]
        got = [r["교육명"] for r in clean.clean(rows, "15090128", "주간계획")[0]]
        self.assertEqual(got, ["서류 수합([이름 지움])", "점검(하남중, 방과후) [이름 지움] 주무관이 감. 홍길동전 읽기", "협의([이름 지움], [이름 지움])"])
        self.assertEqual(clean.clean(rows, "1", "주간계획")[0][0]["교육명"], "서류 수합(홍길동)")   # 적어 둔 표만

    def test_sample_names(self):
        """강좌 표의 신청 이름 적는 법에 든 보기 이름을 지운다. 홍길동과 '학생명/학년' 은 둔다."""
        go = lambda v: clean.clean([{"유의사항": v}], "1", "도서관 강좌 정보")[0][0]["유의사항"]  # noqa: E731
        self.assertEqual(go("예: 이상록/매화초/1학년"), "예: [이름 지움]/매화초/1학년")
        self.assertEqual(go("예_박지민(매화초/5학년)"), "예_[이름 지움](매화초/5학년)")
        self.assertEqual(go("예:매화초/4학년/이상록"), "예:매화초/4학년/[이름 지움]")
        for v in ("예: 홍길동/2학년", "학생명/학년 기재", "어린이이름/4학년"):
            self.assertEqual(go(v), v)

    def test_looked_table_beats_name(self):
        """표를 직접 보고 사람 표가 아니라고 적은 자료는 이름에 '신청 정보' 가 있어도 거르기만 하고 올린다."""
        rows = [{"프로그램명": "궁궐 배움", "대상": "초등", "문의": "강사 홍길동"}]
        good, _, _, why = clean.clean(rows, "15177654", "국립고궁박물관_교육 신청 정보")
        self.assertEqual((len(good), why), (1, ""))
        self.assertNotIn("홍길동", str(good))
        self.assertEqual(clean.clean(rows, "1", "국립고궁박물관_교육 신청 정보")[3], "사람마다 한 줄인 자료로 보임")

    def test_class_size_decimals(self):
        """합계를 가린 줄의 학급당 학생 수는 2.2999 같은 소수여도 가린다(학급 수를 곱하면 나온다)."""
        a, b = "학급수 > 학생수 > 합계 > 계", "학급수 > 학생수 > 학급당학생수 > 계"
        rows = [{"학교명": "가초", a: "7", "학급수 > 학생수 > 합계 > 남": "3", "학급수 > 학생수 > 합계 > 여": "4", b: "2.2999999999999998"}]
        self.assertEqual(clean.clean(rows, "1", "학급 학생")[0][0][b], clean.HID)

    def test_course_applicants_kept(self):
        """강좌 신청자를 갈래로 나눈 수는 학생 칸도 그대로 둔다(7절 라)."""
        r = {"교육강좌명": "독서", "신청인원": "12", "신청인원_일반": "9", "학생": "3", "교직원": "0"}
        self.assertEqual(clean.clean([r], "15164904", "교육 강좌 정보")[0], [r])

    def test_new_name_columns(self):
        rows = [{"학교명": "가초", "교사명": "홍길동", "작성이름": "홍길동", "관리자아이디": "홍길동", "대학장": "홍길동"}]
        self.assertEqual(clean.clean(rows, "1", "현황")[0], [{"학교명": "가초"}])
        self.assertNotIn("홍길동", clean.scrub_names("제3대 홍길동교장선생님 취임") + clean.scrub_names("[홍길동주무관님]"))

    def test_listed_tables_stay_out(self):
        """팀장이 공개에서 빼기로 한 표(catalog/personal_private.json)는 칸이 멀쩡해 보여도 올리지 않는다."""
        for pk in ("15144823", "15082070", "15082071"):
            self.assertTrue(clean.clean([{"설문번호": "1"}], pk, "설문")[3])

    def test_one_person_rows_found_2026_12_25(self):
        """학생 설문, 입학 지원자, 비식별 아이디, 아동 조사처럼 이름 없이 한 줄이 한 사람인 표는 통째로 내린다. 집계표와 합성데이터는 둔다."""
        ask = ["참여일시", "학교", "학년", "성별", "1-4 집에 함께 살고 있는 인원은 몇 명입니까", "1-5 할머니와 함께 살고있나요", "2-3 학교로 갈 때", "2-4 위험은", "2-5-1 가는 길에", "2-5-2 위험요소기타"]
        for cols in (ask, ["설문명", "사용자비식별아이디", "설문응답"], ["지원당시나이", "성별", "학력"], ["아동_성별", "아동_키", "가구원 수"], ["참여자 정보 순번", "학년", "성별"]):
            self.assertTrue(clean.people_table(cols, "조사"), cols)
            self.assertTrue(clean.clean([dict.fromkeys(cols, "1")], "1", "조사")[3])
            self.assertFalse(clean.clean([dict.fromkeys(cols, "1")], "1", "조사_합성데이터")[3])
        for cols in (["학교", "성별", "1-5인미만", "6-50인미만", "51-100인미만", "101-300인미만", "301-1000명미만"], ["학교명", "성별", "학생수"]):
            self.assertFalse(clean.people_table(cols, "현황"), cols)

    def test_scholarship_headcount_masked(self):
        self.assertEqual(clean.mask_small([{"대학": "가", "대출인원수": "5", "대출금액": "9"}], "농촌출신대학(원)생 학자금대출")[0][0], {"대학": "가", "대출인원수": "<10", "대출금액": "9"})
        self.assertEqual(clean.mask_small([{"1학기 지원인원(건수)": "3"}], "취업연계 장학금 지원 현황")[0][0], {"1학기 지원인원(건수)": "<10"})
        self.assertEqual(clean.mask_small([{"지원인원": "3"}], "신입생 입시")[0][0], {"지원인원": "3"})   # 입시 지원자 수는 재학생 수가 아니다

    def test_names_in_brackets_with_title(self):
        got = personal.paren_names(["교육(강사명: 홍길동)", "코칭(김철수대표)", "과정(기본편)", "교육(위반자)"])
        self.assertEqual(got, {"홍길동", "김철수"})
        self.assertEqual(personal.hide_known("코칭_김철수 대표, 김철수대표", got), "코칭_[이름 지움] 대표, [이름 지움]대표")

    def test_mask_low_and_partner(self):
        out, n = clean.mask_small([{"학교명": "가초", "남학생수": "40", "여학생수": "5", "학생수": "45", "학급수": "3"}])
        self.assertEqual(out[0], {"학교명": "가초", "남학생수": "가림", "여학생수": "<10", "학생수": "45", "학급수": "3"})
        self.assertEqual(n, 2)

    def test_mask_generic_columns_only_with_student_context(self):
        self.assertEqual(clean.mask_small([{"1학년": "7", "2학년": "8", "교원수": "4"}], "학생 현황")[0][0], {"1학년": "<10", "2학년": "<10", "교원수": "4"})
        self.assertEqual(clean.mask_small([{"도서관": "가", "계": "7"}], "열람석")[0][0]["계"], "7")

    def test_mask_total_row(self):
        rows = [{"학교": "가", "학생수": "5"}, {"학교": "나", "학생수": "30"}, {"학교": "다", "학생수": "90"}, {"학교": "합계", "학생수": "125"}]
        self.assertEqual([r["학생수"] for r in clean.mask_small(rows)[0]], ["<10", "가림", "90", "125"])

    def test_mask_long_format(self):
        rows = [{"항목": "학생수", "값": "3"}, {"항목": "학교수", "값": "3"}]
        self.assertEqual([r["값"] for r in clean.mask_small(rows)[0]], ["<10", "3"])

    def test_zero_and_big_stay(self):
        self.assertEqual(clean.mask_small([{"학생수": "0"}, {"학생수": "1,234"}])[1], 0)

    def test_person_rows_not_public(self):
        out, _, _, why = clean.clean([{"성별": "여", "연령": "11", "신청과목": "수영"}], "1")
        self.assertTrue(why and not out)

    def test_role_columns_by_value(self):
        rows = [{"학교명": f"{a}초", "교장": n, "설립자(운영자)": n, "ISSN": f"1234-567{i}"} for i, (a, n) in enumerate((("가", "홍길동"), ("나", "김철수"), ("다", "이영희")))]
        self.assertEqual(clean.clean(rows, "1")[0][0], {"학교명": "가초", "ISSN": "1234-5670"})
        self.assertEqual(clean.clean([{"시도": "경기", "교장": "1200"}], "1")[1], [])   # 교장 수
        self.assertTrue(clean.clean([{"신고제목": "가"}], "1", "누리집 익명신고 현황정보")[3])

    def test_phone_without_area_code(self):
        rows = [{"학교": "가", "칸11": f"629-148{i}", "학년도": "2025-2026", "438-9321": ""} for i in range(4)]
        self.assertEqual(list(clean.clean(rows, "1")[0][0]), ["학교", "학년도"])

    def test_mask_more_student_columns(self):
        f = lambda r, name="": clean.mask_small([r], name)[0][0]  # noqa: E731
        self.assertEqual(f({"원아수_2": "3", "학급수_2": "3"}), {"원아수_2": "<10", "학급수_2": "3"})
        self.assertEqual(f({"졸업자_남": "50", "프리랜서_남": "2", "모집인원_계": "4"})["프리랜서_남"], "<10")
        self.assertEqual(f({"모집인원_계": "4", "졸업자": "50"})["모집인원_계"], "4")
        self.assertEqual(f({"반": "가", "남자아이수": "5", "여자아이수": "8"}), {"반": "가", "남자아이수": "<10", "여자아이수": "<10"})
        self.assertEqual(f({"국가": "가", "교환학생": "3"})["교환학생"], "<10")

    def test_region(self):
        self.assertEqual(clean.region({"도로명주소": "(14500) 경기도 부천시 원미구 1"}), ("경기도", "부천시"))
        self.assertEqual(clean.region({"시도명": "경기", "시군구명": "부천시"}), ("경기도", "부천시"))
        self.assertEqual(clean.region({"이름": "가"}), ("", ""))
        self.assertEqual(clean.region({"CTPV_NM": "전남광주통합특별시", "SGG_NM": "광양시"}), ("전남광주통합특별시", "광양시"))
        self.assertEqual(clean.region({"RDNMADR": "전남광주통합특별시 동구 1"})[0], "전남광주통합특별시")

    def test_standard_data_people(self):
        got, gone, *_ = clean.clean([{"LCTRE_NM": "홍길동 작가 초청", "INSTRCTR_NM": "홍길동", "LCTRE_CO": "강사 홍길동 이력", "OPER_PHONE_NUMBER": "1", "EDC_PLACE": "정보화 교육장"},
                                     {"LCTRE_NM": "전자책 작가 되기, 작가 김길동, 박길동의 요가", "INSTRCTR_NM": "박길동 외 1명", "LCTRE_CO": "", "OPER_PHONE_NUMBER": "", "EDC_PLACE": ""}], "15013110", "전국평생학습강좌표준데이터")
        self.assertEqual(got, [{"LCTRE_NM": "[이름 지움] 작가 초청", "EDC_PLACE": "정보화 교육장"}, {"LCTRE_NM": "전자책 작가 되기, 작가 [이름 지움], [이름 지움]의 요가", "EDC_PLACE": ""}])
        self.assertEqual(sorted(gone), ["INSTRCTR_NM", "LCTRE_CO", "OPER_PHONE_NUMBER"])
        got, gone, *_ = clean.clean([{"CLS_CO_NM": "거진초 송정분교장", "PIC_TELNO": "1", "FNDR_NM": "홍길동", "LATITUDE": "37.1", "LONGITUDE": "127.1"}], "1", "전국폐교재산기본정보표준데이터")
        self.assertEqual(got, [{"CLS_CO_NM": "거진초 송정분교장"}])


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return b.getvalue()


    def test_name_with_particle_only_in_chosen_tables(self):
        """'홍길동 작가와' 는 강좌, 행사, 보도자료, 게시글 표에서만 지운다. 책 제목 칸과 도서 목록, 돌아가신 분은 둔다."""
        row = lambda n, c, v: clean.clean([{c: v, "일자": "2026-01-01"}], "1", n)[0][0][c]  # noqa: E731
        self.assertEqual(row("가시_도서관 강좌 현황", "강좌명", "홍길동 작가와 함께"), "[이름 지움] 작가와 함께")
        self.assertEqual(row("가교육지원청_보도자료", "제목", "홍길동교장선생님을 만나다"), "[이름 지움]교장선생님을 만나다")
        for n, c, v in (("가시_도서관 소장도서 목록", "비고", "홍길동 교수의 과학"), ("가시_도서관 강좌 현황", "교재명", "홍길동 교수의 과학"), ("가시_행사 정보", "제목", "윤동주 시인의 길"),
                        ("가시_행사 정보", "제목", "선정된 강사에 따라 바뀜"), ("가시_행사 정보", "제목", "소속학교장의 추천"), ("가시_행사 정보", "제목", "한국어 교사와 함께")):
            self.assertEqual(row(n, c, v), v)


class Unit(unittest.TestCase):
    """줄 하나가 무엇인지 보기."""
    def look(self, name, *rows):
        return unit.look(list(rows[0]), list(rows), name)[0]

    def test_kinds(self):
        self.assertEqual(self.look("가시_직원 교육 이수현황", {"번호": "1", "입사연도": "2003", "직급": "3급", "과정명": "안전"}, {"번호": "2", "입사연도": "2010", "직급": "4급", "과정명": "안전"}), unit.PERSON)
        self.assertEqual(self.look("가시_만족도 설문", {f"SQ{i}": "1" for i in range(6)}, {f"SQ{i}": "2" for i in range(6)}), unit.PERSON)
        self.assertEqual(self.look("가시_교육 이수자 현황", {"성별": "남", "연령대": "30대", "이수인원": "31"}, {"성별": "여", "연령대": "30대", "이수인원": "42"}), "집계")
        self.assertEqual(self.look("가시_학교 현황", {"학교명": "가초", "주소": "부천"}), "기관과 시설")
        self.assertEqual(self.look("가시_강좌", {"강좌명": "요가", "대상": "성인"}), "과정과 행사")
        self.assertEqual(self.look("가시_어떤 표", {"가": "나", "다": "라"}), unit.UNKNOWN)
        grant = [{"학교명": f"가{i % 7}대학교", "학년": str(i % 4 + 1), "지원금액(원)": "1500000"} for i in range(60)]
        self.assertEqual(self.look("가재단_장학금 지원 현황", *grant), unit.PERSON)
        self.assertEqual(self.look("고려대학교_학생 현황", {"성별": "남", "학년": "1", "거주지": "부천"}), unit.PERSON)   # 학교 이름의 '고려' 는 역사 자료가 아니다

    def test_one_persons_act(self):
        """시간, 점수, 인덱스 칸이 있어도 한 줄이 한 사람의 신청, 수료, 응답, 접속이면 사람이다. 40개 자료가 이 틈으로 공개됐다(2026-12-29)."""
        many = lambda **c: [{k: (f"{i * 7 + 3}" if v == "#" else f"2024-0{i % 9 + 1}-11" if v == "날" else v[i % len(v)]) for k, v in c.items()} for i in range(120)]  # noqa: E731
        for name, rows in (("가시_온라인교육 수료정보", many(강의인덱스="12", 강의명=["가", "나"], 강의시작시간="날", 발급인덱스="#")), ("가시_교육 후기", many(**{"수강코드(FK)": "#", "평점": "45", "등록일자": "날"})),
                           ("가시_학습출결", many(**{"입과번호(ENRL_NO)": "#", "집계학습수(TOT_LRNG_CNT)": "123"})), ("가시_도서대출정보현황", many(도서명=["가", "나"], 대출일="날")),
                           ("가시_메뉴만족도조사정보", many(메뉴명=["공지", "일정"], 메뉴평가점수="345", 등록연도=["2020", "2021"])), ("가시_방문통계", many(방문일시="날", 방문자브라우저유형=["가", "나"], 방문자단말기유형=["PC", "폰"])),
                           ("가시_도서관 비치희망정보", many(제목=["가", "나"], 작가=["다", "라"], 출판사=["마", "바"])), ("가시_수강내역(과목점수)", many(수강번호="#", 평가항목명=["출석", "시험"], 평가총점="#")),
                           ("가시_사업공고 경력사항", many(**{"신청 시퀀스": "#", "기업 이름": ["가", "나"], "직무": ["다", "라"]})), ("가시_외부검증위원 이수 현황", many(**{"회원아이디 비식별화": "#", "교육과정명": ["가", "나"]}))):
            self.assertEqual(unit.look(list(rows[0]), rows, name)[0], unit.PERSON, name)
        for name, rows, kind in (("가시_교육 수료 현황", many(과정명=["가", "나"], 수료인원="#"), "집계"), ("가시_강좌 신청 안내", many(강좌명=["가", "나"], 신청시작일="날", 교육시간="234"), "과정과 행사"),
                                 ("가시_학교 현황", many(학교명=["가초", "나초"], 평가점수="345"), "집계"), ("가시_시설 예약", many(시설명=["가", "나"], 예약인원="#"), "집계"),
                                 ("가시_설문 문항", many(설문제목=["가", "나"], 문항내용=["다", "라"]), "글"), ("가시_교육신청 분류", many(구분=["가", "나"], 명칭=["다", "라"]), unit.UNKNOWN)):
            self.assertEqual(unit.look(list(rows[0]), rows, name)[0], kind, name)

    def test_gate(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "row_unit.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"본 것": {"1": "글", "2/2": "사람"}}, f)
            odd = [{"가": "나"}]
            self.assertEqual(unit.gate("1", 1, odd, [], "표", path=p), ("글", ""))
            self.assertIn("한 사람", unit.gate("2", 2, odd, [], "표", path=p)[1])
            self.assertIn("모름", unit.gate("2", 1, odd, [], "표", path=p)[1])
            self.assertIn("이름 칸", unit.gate("3", 1, [{"과정명": "안전", "회사명": "가"}], ["성명"], "교육 이수", path=p)[1])
            self.assertEqual(unit.gate("3", 1, [{"제목": "안내"}], ["성명"], "게시글", path=p)[1], "")

    def test_listed_tables(self):
        """AI교육 선도학교 설문 3건은 한 줄이 응답한 교사라 늘 내린다."""
        for pk in ("15152372", "15152374", "15152375"):
            self.assertTrue(clean.clean([{"변수명": "No"}], pk, "설문")[3], pk)


class Tables(unittest.TestCase):
    def test_cp949_and_title_row(self):
        got, _ = tables.read("학교 현황,,\n학교명,주소,비고\n가초,부천,x\n".encode("cp949"), "csv")
        self.assertEqual(got[0][1], [{"학교명": "가초", "주소": "부천", "비고": "x"}])

    def test_zip_of_csv(self):
        got, _ = tables.read(zipped({"a/1.csv": "가,나\n1,2\n", "읽기.txt": "x"}))
        self.assertEqual(got[0][1], [{"가": "1", "나": "2"}])

    def test_xlsx_two_sheets(self):
        s = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' \
            '<row><c r="A1" t="inlineStr"><is><t>학교</t></is></c><c r="C1" t="inlineStr"><is><t>수</t></is></c></row><row><c r="A2"><v>1</v></c><c r="C2"><v>2</v></c></row></sheetData></worksheet>'
        got, _ = tables.read(zipped({"xl/workbook.xml": "x", "xl/worksheets/sheet1.xml": s, "xl/worksheets/sheet2.xml": s}))
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0][1][0]["수"], "2")

    def test_xlsx_head_far_below(self):
        """제목 위에 표 이름, 안내, 빈 줄이 길어도 여러 줄 제목을 찾는다(인천 늘봄학교, 2026-12-29)."""
        rows = [["[별첨]"], [], ["운영 현황"], [], ["<작성 유의 사항>"], [], ["교육청", "시군구", "학생 수용 현황", "", "", "", "", ""], ["", "", "1. 신청 학생 수", "", "", "2. 수용 학생 수", "", ""],
                ["", "", "1학년", "2학년", "계", "1학년", "2학년", "계"], ["인천", "계", "88", "70", "158", "88", "70", "158"], ["인천", "중구", "50", "5", "55", "50", "5", "55"], ["인천", "동구", "38", "65", "103", "38", "65", "103"]]
        cell = lambda v, i, j: f'<c r="{"ABCDEFGH"[j]}{i}" t="inlineStr"><is><t>{v.replace("<", "&lt;").replace(">", "&gt;")}</t></is></c>'  # noqa: E731
        s = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(
            f'<row r="{i}">' + ("".join(cell(v, i, j) for j, v in enumerate(r) if v) or f'<c r="H{i}"/>') + "</row>" for i, r in enumerate(rows, 1)) + "</sheetData></worksheet>"
        got = tables.read(zipped({"xl/workbook.xml": "x", "xl/worksheets/sheet1.xml": s}))[0][0][1]
        self.assertEqual((len(got), got[1]["학생 수용 현황 > 1. 신청 학생 수 > 2학년"]), (3, "5"))
        self.assertEqual(clean.mask_small(got)[0][1]["학생 수용 현황 > 1. 신청 학생 수 > 2학년"], "<10")

    def test_csv_named_xlsx(self):
        """이름표만 xlsx 인 CSV 는 표로 푼다. 웹 화면이나 글이 아닌 파일은 아니다."""
        for enc in ("cp949", "utf-8-sig", "utf-16"):
            self.assertEqual(tables.read("학교,수\n가초,2\n".encode(enc), "xlsx")[0][0][1], [{"학교": "가초", "수": "2"}], enc)
        for b in (b"<html><table>a,b</table></html>", b"\x01\x00\x02,\n1,2\n", b"", b"\xff\xff\xff,1\n2,3\n"):
            self.assertEqual(tables.read(b, "xlsx"), ([], "xlsx"))
        self.assertEqual(tables.read("가,나\n1,2\n".encode(), "hwpx"), ([], "hwpx"))

    def test_tabs_inside_quotes(self):
        t = '"가 ID","나","다",\n"1","' + "글\n\t\t\t\t\t" * 20 + '","b",\n'
        r = tables.read(t.encode(), "csv")[0][0][1]
        self.assertEqual((r[0]["가 ID"], r[0]["다"], len(r)), ("1", "b", 1))
        self.assertEqual(tables.read("가\t나\t다\n1\t2, 3\t4\n".encode(), "csv")[0][0][1], [{"가": "1", "나": "2, 3", "다": "4"}])

    def test_pdf_and_bomb(self):
        self.assertEqual(tables.read(b"%PDF-1.4")[0], [])
        old, tables.MAX_UNZIP = tables.MAX_UNZIP, 5
        try:
            self.assertEqual(tables.read(zipped({"a.csv": "가,나\n1,2\n"}))[0], [])
        finally:
            tables.MAX_UNZIP = old


PAGE = "이용허락범위 <td>이용허락범위 제한 없음</td> fn_fileDataDown('{0}', 'u', 'F{0}', '1', '')"


def web(csvs, broken=()):
    """가짜 포털. csvs: 번호 → 내용"""
    def http(url, data=None, **_):
        pk = data["publicDataPk"] if data else url.split("/data/")[1].split("/")[0] if "/data/" in url else url.split("atchFileId=F")[1].split("&")[0]
        if pk in broken:
            raise OSError("끊김")
        if data:
            return json.dumps({"status": True, "atchFileId": "F" + pk, "fileDetailSn": "1", "dataSetFileDetailInfo": {"dataNm": "가"}}).encode()
        return PAGE.format(pk).encode() if "/data/" in url else csvs[pk]
    return http


class Files(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = self.t.name

    def tearDown(self):
        self.t.cleanup()

    def cat(self, pks, lic="이용허락범위 제한 없음", day="2026-01-01"):
        os.makedirs(os.path.join(self.d, "catalog"), exist_ok=True)
        rows = [{"pk": p, "유형": "FILE", "갈래": "학교 기본", "자료": "학교 현황", "기관": "부천시", "확장자": "csv", "수정일": day, "이용허락범위": lic,
                 "원천": f"https://www.data.go.kr/data/{p}/fileData.do"} for p in pks]
        pf.write_csv(os.path.join(self.d, "catalog", "edu_catalog.csv"), rows, catalog.COLS)

    def go(self, http, **kw):
        return pf.run(self.d, http=http, delay=0, log=lambda *a: None, **{"today": "2026-12-23", **kw})

    def states(self):
        return {s["pk"]: s["상태"] for s in pf.load(os.path.join(self.d, "data", "portal", "_state.csv"))}

    def test_network_error_goes_on_and_resumes(self):
        """망 오류가 나도 끝까지 간다. 다음 실행은 받은 것을 다시 받지 않는다."""
        self.cat("123")
        ok = {p: "학교명,주소,학생수\n가초,경기도 부천시 1,5\n나초,서울특별시 중구 1,50\n".encode() for p in "123"}
        m = self.go(web(ok, broken="2"))
        self.assertEqual(self.states(), {"1": "성공", "2": "실패", "3": "성공"})
        self.assertEqual((m["남은 것"], m["건수"], m["가린 칸"]), (0, 4, 2))
        with gzip.open(os.path.join(self.d, "data/portal/1/1.csv.gz"), "rt", encoding="utf-8-sig") as f:
            self.assertEqual([r["학생수"] for r in csv.DictReader(f)], ["<10", "50"])
        self.assertTrue(os.path.exists(os.path.join(self.d, "data/portal/1/by_sigungu.csv")))
        self.assertEqual(self.go(web(ok))["이번에 본 것"], 0)
        self.assertEqual(self.go(web(ok), today="2026-12-31")["이번에 본 것"], 1)
        self.assertEqual(self.states()["2"], "성공")

    def test_blocked_portal_stops_and_keeps_state(self):
        """포털이 통째로 안 열리면 세 건에서 멈추고 앞 상태를 그대로 둔다. 자료만 고장이면 끝까지 간다."""
        ok = {p: "학교명\n가초\n".encode() for p in "12345"}
        self.cat("12345")
        only = web(ok, broken="1234")
        self.assertEqual(self.go(lambda u, *a, **k: b"ok" if u == pf.HOME else only(u, *a, **k))["이번에 본 것"], 5)
        was = self.states()
        self.assertEqual(was, {**dict.fromkeys("1234", "실패"), "5": "성공"})
        tried = []

        def dead(url, *a, **k):
            tried.append(url)
            raise OSError("timed out")
        m = self.go(dead, today="2027-01-20")
        self.assertEqual((m["이번에 본 것"], m["남은 것"], m["이어 달리기"], len(tried)), (0, 4, False, 4))
        self.assertIn("막힌", m["멈춘 까닭"])
        self.assertEqual(self.states(), was)
        self.assertEqual(self.go(web(ok), today="2027-01-21")["이번에 본 것"], 4)   # 7일을 기다리지 않는다
        self.assertEqual(set(self.states().values()), {"성공"})

    def test_meta_has_years_and_codes(self):
        self.cat("1")
        self.go(web({"1": "학교명,학년도,시군구코드\n가초,2021,41190\n나초,2023,\n".encode()}))
        with open(os.path.join(self.d, "data/portal/1/meta.json"), encoding="utf-8") as f:
            t = json.load(f)["표"][0]
        self.assertEqual((t["연도 범위"], t["코드가 붙은 줄"]), ("2021~2023", 1))

    def test_fetch_again_once_and_first(self):
        """'다시 받기' 에 적은 것은 새것보다 먼저 한 번만 다시 받는다. 실패하면 앞 판을 두고 다음에 또 한다."""
        ok = {p: "학교명\n가초\n".encode() for p in "123"}
        self.cat("12")
        self.go(web(ok))
        self.cat("312")
        with open(os.path.join(self.d, "catalog", "recheck.json"), "w", encoding="utf-8") as f:
            json.dump({"다시 받기": {"판": "a", "portal": ["1", "2"]}}, f)
        self.assertEqual(self.go(web(ok, broken="1"), max_n=2)["이번에 본 것"], 2)
        self.assertEqual(self.states(), {"1": "성공", "2": "성공"})
        self.assertEqual(self.go(web(ok))["이번에 본 것"], 2)   # 못 받은 1 과 새것 3
        self.assertEqual(self.go(web(ok))["이번에 본 것"], 0)

    def test_unknown_unit_stays_out(self):
        """무엇인지 못 가린 표는 정리본 없이 까닭만 남긴다."""
        self.cat("12")
        self.go(web({"1": "가,나\n다,라\n".encode(), "2": "학교명\n가초\n".encode()}))
        self.assertEqual(self.states(), {"1": "정리본 없음", "2": "성공"})
        self.assertEqual(os.listdir(os.path.join(self.d, "data/portal/1")), ["meta.json"])
        with open(os.path.join(self.d, "data/portal/2/meta.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["표"][0]["줄 하나"], "기관과 시설")

    def test_failed_refresh_keeps_old_files(self):
        self.cat("1")
        ok = {"1": "학교명,주소\n가초,부천\n".encode()}
        self.go(web(ok))
        self.cat("1", day="2026-02-01")
        self.go(web(ok, broken="1"))
        self.assertTrue(os.path.exists(os.path.join(self.d, "data/portal/1/1.csv.gz")))

    def test_unreadable_refresh_keeps_old_table(self):
        """앞 판은 표였는데 이번 파일을 못 풀면 앞 판을 두고 실패로 적는다(다시 받기든 원천이 고쳤든)."""
        self.cat("1")
        self.go(web({"1": "학교명\n가초\n".encode()}))
        os.makedirs(os.path.join(self.d, "catalog"), exist_ok=True)
        with open(os.path.join(self.d, "catalog", "recheck.json"), "w", encoding="utf-8") as f:
            json.dump({"다시 받기": {"판": "a", "portal": ["1"]}}, f)
        bad = web({"1": b"%PDF-1.4"})
        self.go(bad)
        self.assertEqual(self.states(), {"1": "성공"})
        self.cat("1", day="2026-02-01")
        self.go(bad)
        self.assertEqual(self.states(), {"1": "실패"})
        self.assertTrue(os.path.exists(os.path.join(self.d, "data/portal/1/1.csv.gz")))

    def test_no_derivative_is_link_only(self):
        self.cat("1", lic="공공저작물 : 출처표시, 변경금지 (제 3유형)")
        self.go(web({"1": b"x"}))
        self.assertEqual(self.states()["1"], "주소만")
        self.assertEqual(os.listdir(os.path.join(self.d, "data/portal/1")), ["meta.json"])

    def test_portal_down_stops_without_marking(self):
        pks = [str(i) for i in range(100, 140)]
        self.cat(pks)
        m = self.go(web({}, broken=pks))
        self.assertEqual(self.states(), {})
        self.assertFalse(m["이어 달리기"])
        self.assertEqual(m["남은 것"], 40)

    def test_space_limit(self):
        self.cat("12")
        self.assertIn("edu-files", self.go(web({}), full=-1)["멈춘 까닭"])

    def test_standard(self):
        def http(url, data=None, **_):
            if "columList" in url:
                return json.dumps({"totalCount": 2, "tableVO": {"colNmList": "SCHUL_NM,위도", "svcTableNm": "t"}}).encode()
            return json.dumps([{"SCHUL_NM": "가", "위도": "37.1"}, {"SCHUL_NM": "나", "위도": "37.2"}]).encode()
        self.assertEqual(len(pf.standard_rows("9", http)[0]), 2)

    def test_standard_zero_then_full(self):
        """처음에 0건이라고 하고 그다음에 도중에 끊겨도 다시 받아 다 채운다. 끝내 0건이면 0건이다."""
        n = []

        def send(url, data=None, **_):
            if "columList" in url:
                n.append(1)
                return json.dumps({"totalCount": 0 if len(n) == 1 else 2, "tableVO": {"colNmList": "가"}}).encode()
            return json.dumps([{"가": 1}, {"가": 2}][:len(n) - 1]).encode()
        self.assertEqual(pf.standard_rows("9", send), ([{"가": 1}, {"가": 2}], 2))
        self.assertEqual(len(n), 3)
        self.assertEqual(pf.standard_rows("9", lambda *a, **k: b"{}"), ([], 0))

    def test_standard_cut_keeps_old(self):
        rows = [{"SCHUL_NM": "가초", "위도": "37.1"}, {"SCHUL_NM": "나초", "위도": "37.2"}]
        send = lambda n: lambda url, data=None, **_: json.dumps({"totalCount": 2, "tableVO": {"colNmList": "SCHUL_NM,위도", "svcTableNm": "t"}} if "columList" in url else rows[:n]).encode()  # noqa: E731
        c = {"pk": "9", "유형": "STD", "갈래": "학교 기본", "자료": "전국학교표준데이터", "기관": "가", "수정일": "2026-12-01", "이용허락범위": "", "원천": "https://www.data.go.kr/data/9/standard.do"}
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(pf.one(c, d, send(2), "2026-12-30")["상태"], "성공")
            st = pf.one(c, d, send(1), "2027-01-30")
            self.assertEqual((st["상태"], st["비고"]), ("실패", "2줄 가운데 1줄만 받음, 앞 판을 둠"))
            with open(os.path.join(d, "9", "meta.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["건수"], 2)


class Http(unittest.TestCase):
    def test_retry_then_ok(self):
        calls = []

        class R(io.BytesIO):
            pass

        def opener(req, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise OSError("끊김")
            return R(b"ok")
        self.assertEqual(fetch.http("https://x", wait=0, opener=opener), b"ok")


def world_run(items, d, **k):
    src = {"x": ("시험", "https://x", "CC BY 4.0", items, 0, k.pop("org", False))}
    return world.collect("x", root=d, http=None, today=k.pop("today", "2026-12-23"), log=lambda *_: None, sleep=lambda *_: None, sources=src, put=k.pop("put", None), **k)


def boom():
    raise OSError("끊김")


class World(unittest.TestCase):
    def test_network_error_goes_on_and_resumes(self):
        calls = []
        ok = lambda: calls.append(1) or b"geo,2024\nKR,5\n"  # noqa: E731
        make = lambda h: [world.item("a", "가", "1", load=boom), world.item("b", "나", "1", load=ok)]  # noqa: E731
        with tempfile.TemporaryDirectory() as d:
            m = world_run(make, d)
            self.assertEqual((m["상태"], m["상태별"]), ("일부", {"실패": 1, "성공": 1}))
            world_run(make, d)
            self.assertEqual(len(calls), 1)
            self.assertTrue(os.path.exists(os.path.join(d, "data", "world", "x", "b.csv.gz")))

    def test_list_down_keeps_old(self):
        with tempfile.TemporaryDirectory() as d:
            world_run(lambda h: [world.item("b", "나", "1", load=lambda: b"a,b\n1,2\n")], d)
            m = world_run(lambda h: boom(), d)
            self.assertEqual((m["상태"], m["건수"], m["목록"], m["상태별"]), ("일부", 1, 1, {"성공": 1}))   # 줄 수와 표 수가 사라지지 않는다
            self.assertEqual(len(world.read_cat(os.path.join(d, "data", "world", "x", "catalog.csv"))), 1)

    def test_blocked_source_stops(self):
        with tempfile.TemporaryDirectory() as d:
            m = world_run(lambda h: [world.item(i, "가", load=boom) for i in range(30)], d)
            self.assertEqual(m["상태별"], {"실패": 12, "대기": 18})

    def test_closed_licence_is_list_only(self):
        with tempfile.TemporaryDirectory() as d:
            m = world_run(lambda h: [world.item("a", "가", load=lambda: b"a,b\n1,2\n", lic="CC BY-NC 4.0"), world.item("b", "나", load=lambda: b"a,b\n1,2\n", lic="Licence Ouverte v2.0")], d)
            self.assertEqual(m["상태별"], {"목록만": 1, "성공": 1})

    def test_tidy_masks_school_rows(self):
        b = "nom_etablissement;telephone;latitude;nb_eleves_filles;nb_eleves_garcons;nb_eleves_total;taux_eleves\nA;01;48.1;4;30;34;7\n".encode()
        z, n, gone, hid = world.tidy(b, None, True)
        self.assertEqual(gzip.decompress(z).decode().split(), ["nom_etablissement,nb_eleves_filles,nb_eleves_garcons,nb_eleves_total,taux_eleves", "A,<10,가림,34,7"])
        self.assertEqual((n, gone, hid), (1, ["telephone", "latitude"], 2))

    def test_big_table_goes_to_release(self):
        big = b"a,b\n" + b"".join(b"%d,%s\n" % (i, os.urandom(20).hex().encode()) for i in range(60000))
        put = []
        with tempfile.TemporaryDirectory() as d:
            m = world_run(lambda h: [world.item("a", "가", "1", load=lambda: big)], d, put=lambda t, n, b: put.append((t, n)) or "https://r/a")
            self.assertEqual((put, m["Release 표"], m["상태"]), ([("world-x", "a.csv.gz")], 1, "성공"))
            world_run(lambda h: [world.item("a", "가", "1", load=boom)], d)
            self.assertEqual(world.read_cat(os.path.join(d, "data", "world", "x", "catalog.csv"))["a"]["상태"], "성공")

    def test_person_columns_dropped(self):
        for c in ("prenom", "nom", "prenom_nom", "orcid", "auteur", "principal_name", "coordonnees"):
            self.assertTrue(world.DROP.search(c), c)
        for c in ("COORDINATE", "nom_etablissement", "nom_regroupement", "economy", "country_name"):
            self.assertFalse(world.DROP.search(c), c)

    def test_person_values_dropped_and_people_rows_skipped(self):
        who = ["Mr. PANG Chor-fu", "HO Yin-ping, Anita", "Abbott, John", "Nelly DUPONT"]
        b = "Name,School\n" + "".join(f"{w}{x},S{x}\n" if "," not in w else f'"{w}{x}",S{x}\n' for w in who for x in "abc")
        _, n, gone, _ = world.tidy(b.encode() + b"")
        self.assertEqual((n, gone), (12, ["Name"]))
        self.assertEqual(world.tidy(b"Name,v\n" + b"".join(b"Alpha School %d,1\n" % i for i in range(20)))[2], [])
        with self.assertRaises(world.Skip):
            world.tidy(b"NAME,FATHER\nA,B\n")
        for c in ("Phone", "phone_number", "FAXNUMMER", "姓名", "校監姓名", "电话", "name_of_school_principal", "latlng", "mail"):
            self.assertTrue(world.DROP.search(c), c)
        for c in ("population", "francophone", "Principal_network", "libelle_long", "relative_access", "負責單位", "SCHOOL NAME"):
            self.assertFalse(world.DROP.search(c), c)

    def test_big5(self):
        z = world.tidy("學校,數\n明愛,3\n".encode("big5"), alt=world.CHINESE["taiwan"])[0]
        self.assertIn("明愛", gzip.decompress(z).decode())

    def test_old_big_body_moves_to_release(self):
        with tempfile.TemporaryDirectory() as d:
            make = lambda h: [world.item("a", "가", "1", load=lambda: b"a,b\n1,2\n")]  # noqa: E731
            world_run(make, d)
            keep, world.SMALL = world.SMALL, 5
            try:
                m = world_run(make, d, put=lambda t, n, b: "https://r/a")
            finally:
                world.SMALL = keep
            self.assertEqual(m["Release 표"], 1)
            self.assertFalse(os.path.exists(os.path.join(d, "data", "world", "x", "a.csv.gz")))

    def test_release_retries_then_gives_url(self):
        class R:
            def __init__(self, c):
                self.returncode, self.stderr, self.stdout = c, "", ""
        codes = iter([1, 0, 1, 0])
        release._files.clear()
        self.assertTrue(release.put("t", "n.gz", b"x", gh=lambda *a: R(next(codes)), sleep=lambda *_: None).endswith("/t/n.gz"))

    def test_full_release_goes_to_next(self):
        """파일 1,000개 한도: 찬 묶음 다음 것으로 가고, 이미 있는 이름은 제자리에 덮어쓴다."""
        class R:
            returncode, stderr = 0, ""

            def __init__(self, out="", code=0):
                self.stdout, self.returncode = out, code

        def gh(*a):
            calls.append(a[:3])
            return (R("\n".join(f"{i}.gz" for i in range(1000))) if a[2] == "w" else R(code=1)) if a[1] == "view" else R()
        calls = []
        release._files.clear()
        self.assertIn("/w-2/new.gz", release.put("w", "new.gz", b"x", gh=gh))
        self.assertIn("/w/5.gz", release.put("w", "5.gz", b"x", gh=gh))
        self.assertIn("/w-2/new2.gz", release.put("w", "new2.gz", b"x", gh=gh))
        self.assertEqual(sum(c[1] == "create" for c in calls), 1)
        release._files.clear()

    def test_chinese_names_masked_orgs_kept(self):
        who = ["王小明", "李 大 同", "陳美", "林志玲", "張三豐", "黃一中", "吳念真", "劉若英", "國立臺灣大學", "高雄市"]
        b = ("年度,受款人,姓  名\n" + "".join(f"1,{w},{w}\n" for w in who)).encode()
        z, _, gone, _ = world.tidy(b, ",", True, world.CHINESE["taiwan"])
        t = gzip.decompress(z).decode()
        self.assertEqual(gone, ["姓  名"])
        self.assertNotIn("王小明", t)
        self.assertNotIn("李 大 同", t)
        self.assertIn("國立臺灣大學", t)
        self.assertIn("高雄市", t)

    def test_phone_in_taiwan_tax_id(self):
        """대만 급식 재료 공급자 칸: 사업자번호 자리에 적힌 전화만 지운다."""
        b = "學校,食材供應商統編,學校總機\n甲,18010775,02-1234-5678\n乙,0912-345-678,1\n丙,06-1234567,1\n".encode()
        z, _, gone, _ = world.tidy(b, ",", True, world.CHINESE["taiwan"])
        self.assertEqual(gzip.decompress(z).decode().split(), ["學校,食材供應商統編", "甲,18010775", "乙,[전화", "지움]", "丙,[전화", "지움]"])
        self.assertEqual(gone, ["學校總機"])

    def test_person_number_in_taiwan_tax_id(self):
        """사업자번호 칸에 적힌 신분증 번호와 별표 붙은 전화는 지우고, 사업자번호와 등기, 인증 번호는 둔다. 번호는 지어낸 것."""
        for v in ("A123456789", "a12345678", "A1234567890", "123456789", "9000000000", "B123***", "只有A123456789"):
            self.assertIn("[번호 지움]", world.zh_tax(v), v)
            self.assertNotIn("123", world.zh_tax(v), v)
        for v in ("0900000000*", "(04)0000-000", "(08)-000-0000", "00 0000 0000", "08-0000000**", "055-00000"):
            self.assertIn("[전화 지움]", world.zh_tax(v), v)
        for v in ("18010775", "09601657", "4351626", "N074608", "台內社字第0910000000", "食品GMP第170040002號", "T200072004000001", "99-661009-00", "MOA1510141", "無", "0"):
            self.assertEqual(world.zh_tax(v), v)
        b = "學校,認證號碼,說明\n甲,A123456789,一、聯絡電話：03-0000000、03-0000001、03-0000002。\n乙,A123456788,編號07-10700000\n".encode()   # 검산이 맞는 것만
        t = gzip.decompress(world.tidy(b, ",", True, world.CHINESE["taiwan"])[0]).decode()
        self.assertEqual(t.splitlines()[1:], ["甲,[번호 지움],一、聯絡電話：[전화 지움]、[전화 지움]、[전화 지움]。", "乙,A123456788,編號07-10700000"])

    def test_name_in_grant_memo(self):
        """받은 곳 칸이 없는 보조금 표의 적요에서도 사람 이름을 지운다. 이름은 지어낸 것."""
        b = "學校,補助計畫摘要\n甲,教官兼任行政職務王小明上校等8員加班費\n乙,教官遇缺遞補\n".encode()
        t = gzip.decompress(world.tidy(b, ",", True, world.CHINESE["taiwan"])[0]).decode()
        self.assertEqual(t.splitlines()[1:], ["甲,教官兼任行政職務[이름 지움]上校等8員加班費", "乙,教官遇缺遞補"])

    def test_dutch_course_text(self):
        """네덜란드 과정 소개 글의 강사 이름과 전화. 날짜와 과정 번호는 둔다. 이름은 지어낸 것."""
        go = lambda v: gzip.decompress(world.tidy(f'CODE,OMSCHRIJVING\n1,"{v}"\n'.encode(), ",", True, (), False, True)[0]).decode().split(",", 2)[2].strip().strip('"')  # noqa: E731
        self.assertEqual(go("Jan van der Test - Zwolle - 06-00000000"), "[이름 지움] - Zwolle - [전화 지움]")
        self.assertEqual(go("contact op met Anna Test via 076-0000000."), "contact op met [이름 지움] via [전화 지움].")
        for v in ("Tel: 024 0000000", "(079) 00 00 000", "0032-400000000"):
            self.assertIn("[전화 지움]", go(v))
        for v in ("per 01-08-2026", "ED0CBCEE-0776-1939-0671-54F0618D4488", "periode 01-04-2026 - 30-09-2026"):
            self.assertEqual(go(v), v)

    def test_cut_mail(self):
        """끝이 잘린 주소도 전자우편이다."""
        self.assertEqual(world.clean.scrub_mail("a.b@example.f, x"), "[메일 지움], x")
        self.assertEqual(world.clean.scrub_mail("q@46.51,3.5"), "q@46.51,3.5")

    def test_people_among_payees(self):
        """대만 보조금 내역: 기관이 거의 다여도 사람 이름은 지우고, 기관과 원천이 가린 이름은 둔다. 이름은 지어낸 것."""
        orgs = [f"第{i}高級中學" for i in range(30)] + ["教育部", "曉劇場", "矯正署", "無", "許○瑋"]
        b = ("日期,摘要,受款單位,金額\n" + "".join(f"1,補助經費,{w},9\n" for w in orgs) + "1,慰問金,段小明,9\n1,補助,某某協會王小明,9\n1,補助,歐陽小明,9\n"
             "1,商借光明高中林小明老師至本署,新北市政府,9\n1,商借教師陳小華至本署,新北市政府,9\n1,商借何小玲等3名教師,新北市政府,9\n"
             "1,國中兼任輔導教師鐘點費,新北市政府,9\n1,國立宜蘭高中等20所,新北市政府,9\n").encode()
        t = gzip.decompress(world.tidy(b, ",", True, world.CHINESE["taiwan"])[0]).decode()
        for w in ("小明", "小華", "小玲"):
            self.assertNotIn(w, t)
        for w in orgs + ["某某協會[", "國中兼任輔導教師鐘點費", "國立宜蘭高中等20所", "光明高中[", "老師至本署"]:
            self.assertIn(w, t)
        self.assertEqual(t.count("[이름 지움]"), 6)

    def test_chinese_student_counts_masked(self):
        """대만과 홍콩 표: 학생 수 1~9 는 가리고 교원 수, 학급 수, 정원, 비율은 둔다."""
        def go(t, name="taiwan"):
            z, _, _, hid = world.tidy(t.encode(), ",", True, world.CHINESE[name])
            return gzip.decompress(z).decode().split()[1:], hid
        self.assertEqual(go("學校名稱,1年級男學生數,1年級女學生數,教師數,1年級班級數,核定人數,註冊率(%)\n甲,3,0,5,1,8,7\n"), (["甲,<10,0,5,1,8,7"], 1))
        self.assertEqual(go("學校名稱,休學人數,因病退學人數,上學年男畢業生數[人]\n甲,40,2,30\n"), (["甲,40,<10,가림"], 2))   # 합계에서 빼면 알 수 있는 꼴
        self.assertEqual(go("学校名称,学生人数低班_上午班,注册课室数目\n甲,4,5\n", "hongkong"), (["甲,<10,5"], 1))
        self.assertEqual(go("年度,人數\n1,3\n"), (["1,3"], 0))   # 누구 수인지 알 수 없고 학교 칸도 없음
        self.assertEqual(go("學校名稱,人數\n甲,3\n"), (["甲,<10"], 1))
        for c in ("一年級男生", "女生計", "港澳生小計", "舊生人數", "修讀輔系人次小計", "當學年度總量內新生招生核定名額之實際註冊人數(C)", "互助教保服務中心幼生數_部落互助式"):
            self.assertTrue(world.ZH_KID.search(c) and not world.ZH_KID_NOT.search(c), c)
        for c in ("教師數", "男職員數", "學生來源所在地代碼", "學生宿舍床位數(床)", "有無交換學生", "生師比", "助教人數男", "新生註冊率"):
            self.assertFalse(world.ZH_KID.search(c) and not world.ZH_KID_NOT.search(c), c)

    def test_small_counts_in_school_tables(self):
        """원천이 '기관 단위' 가 아니어도 학교가 적힌 줄의 학생 수 1~9 는 가린다. 비율과 빼면 드러나는 짝도 함께."""
        def go(t, org=False):
            z, _, _, hid = world.tidy(t.encode(), ",", org)
            return gzip.decompress(z).decode().splitlines()[1:], hid
        self.assertEqual(go("school_name,cohort_count,pupil_count,pupil_percent\nA,20,8,40\n,20,8,40\nz,20,8,40\nA,20,z,c\n"),
                         (["A,20,<10,가림", ",20,8,40", "z,20,8,40", "A,20,z,c"], 2))   # 나라 합계 줄과 원천이 이미 가린 칸은 둔다
        self.assertEqual(go("school_urn,pupil_count,attainment8_sum,attainment8_average,eng_94_total,eng_94_percent\n1,8,320,40,0,0\n"), (["1,<10,가림,40,0,0"], 2))
        self.assertEqual(go("school_name,eligible_boys_on_roll,eligible_girls_on_roll,percent_boys_on_roll,percent_girls_on_roll\nA,3,40,7,93\n"), (["A,<10,가림,가림,가림"], 4))
        self.assertEqual(go("school_name,school_count,progress_percent,pupil_teacher_ratio\nA,3,4,5\n"), (["A,3,4,5"], 0))
        self.assertEqual(go("region,pupil_count\nA,3\n"), (["A,3"], 0))
        self.assertEqual(go("INSTELLINGSNAAM,NIVEAU,MAN2021,VROUW2021,JAAR_2022,TOTAAL MBO\nA,3,8,-1,12,5\n", True), (["A,3,<10,-1,12,<10"], 2))
        self.assertEqual(go("PROVINCIE,JAAR_2022\nA,3\n", True), (["A,3"], 0))
        self.assertEqual(go("School_Name,2009,2010\nA,425,8.4\n", True), (["A,425,<10"], 1))   # 전일제로 환산한 학생 수
        self.assertEqual(go("School_Name,2009,2010\nA,92.5,8.4\n", True), (["A,92.5,8.4"], 0))   # 출석률

    def test_sums_found_in_values(self):
        """합계와 나머지 칸이 보여 '<10' 이 한 값으로 나오는 줄을 막는다. 덧셈은 칸 이름이 아니라 값에서 찾는다(2026-12-30 수집 점검)."""
        body = "".join(f"甲,{a},{b},{c},{d},{a + c},{b + d},{a + b + c + d}\n" for a, b, c, d in ((20 + i, 31 + 2 * i, 45 + i * i, 17 + 3 * i) for i in range(12)))
        t = "學校名稱,一年級男生,一年級女生,二年級男生,二年級女生,男生計,女生計,總計\n" + body
        go = lambda x: gzip.decompress(world.tidy((t + x + "\n").encode(), ",", True, world.CHINESE["taiwan"])[0]).decode().split("\r\n")[-2]  # noqa: E731
        self.assertEqual(go("甲,20,31,45,17,65,48,113"), "甲,20,31,45,17,65,48,113")
        got = go("甲,1,8,0,10,1,18,19")
        self.assertFalse({"1", "8"} & set(got.split(",")))
        self.assertIn(clean.HID, got)   # 계 19 와 여 18 이 함께 보이면 남은 1
        self.assertFalse("18" in got and "19" in got)
        # 이미 '<10' 으로 가린 표를 다시 거를 때도, '가림' 이 10 이상인 것까지 알고 막는다(계 11 이면 1)
        got = go("甲,<10,0,0,가림,<10,가림,11").split(",")
        self.assertNotEqual(got[-1], "11")

    def test_sums_not_by_chance(self):
        cols, rows = ["school", "pupils", "a", "b"], [["x", "30", str(i + 1), str(40 + i)] for i in range(30)]
        self.assertEqual(world.links(cols, rows, {1}), [])
        rows = [[str(3 * i + 2), str(i + 1), str(2 * i + 1), "7"] for i in range(30)]
        self.assertEqual(world.links(["eleves", "filles", "garcons", "code"], rows, {0}), [[1, 2, 0]])
        self.assertEqual(world.links(["eleves", "filles", "variation", "code"], rows, {0}), [])
        self.assertEqual(world.links(["eleves", "filles", "garcons", "code"], rows, set()), [])

    def test_sums_in_columns_named_after_a_year(self):
        """이름에 해가 들어도 값이 사람 수면 덧셈에 넣고, 값이 해면 뺀다(2026-12-31 수집 점검: cap_1ere_annee_filles, 人數(107學年度新增))."""
        rows = [[str(2020 + i % 5), str(3 * i + 41), str(i + 12), str(2 * i + 29)] for i in range(30)]
        self.assertEqual(world.links(["annee", "cap_1ere_annee", "cap_1ere_annee_filles", "cap_1ere_annee_garcons"], rows, {2, 3}), [[2, 3, 1]])
        rows = [[str(107 + i % 3), r[1], r[2], r[3]] for i, r in enumerate(rows)]
        self.assertEqual(world.links(["學年度", "人數(107學年度新增)-小計", "人數(107學年度新增)-男", "人數(107學年度新增)-女"], rows, {2, 3}), [[2, 3, 1]])
        self.assertTrue(world.is_year("time_year", [2024, None, 202526]))
        rows = [[str(1950 + 2 * i), str(950 + i), str(1000 + i)] for i in range(30)]   # 해와 우연히 맞는 덧셈은 보지 않는다
        self.assertEqual(world.links(["year", "a", "b"], rows, {1, 2}), [])

    def test_sums_seldom_all_visible(self):
        """세 칸이 함께 보이는 줄이 드물어도 덧셈을 찾는다(2026-12-31 수집 점검: 영국 학교별 특수교육 학생 수)."""
        rows = [["<10", str(11 + i % 9), str(13 + i % 9), str(60 + i % 50), "20"] for i in range(3000)]
        for i in range(0, 3000, 300):
            rows[i] = [str(10 + i // 300), "14", str(24 + i // 300), "<10", "<10"]   # 다 보이는 줄은 다른 칸이 가려져 있다
        self.assertEqual(world.links(["ehc", "support", "either", "pupils", "eal"], rows, {0, 1, 2, 3, 4}), [[0, 1, 2]])

    def test_french_sex_columns(self):
        go = lambda t: gzip.decompress(world.tidy(t.encode(), ",", True, (), True)[0]).decode().split("\r\n")[1]  # noqa: E731
        self.assertEqual(go("numero_college,3eme_filles,3emes_garcons,taux_filles\nA,3,24,5\n"), "A,<10,24,5")
        self.assertEqual(go("academie,3eme_filles\nA,3\n"), "A,3")   # 학교 칸이 없는 시도 표

    def test_french_level_columns(self):
        """학년, 외국어, 특수학급마다의 학생 수도 가린다(2026-12-31 수집 점검)."""
        for c in ("2ndes_gt_lv1_allemand", "1eres_pro", "nombre_de_6emes_ulis", "nombre_total_de_5emes", "terminales_sthr", "cap_en_1_an_services", "bma_1ere_annee", "eff_2nde", "nb6esegpa",
                  "nb3egretard", "nbdima", "02_hist_geo_geopolitique", "participants_dictincts", "certifies", "certified_learner_count"):
            self.assertTrue(world.FR_LEVEL.search(c), c)
        for c in ("nbetab", "nb2etab", "rentree_scolaire", "region", "numero_ed", "capacite", "code_departement", "nbenseignants", "taux_acces_2nde", "sessions_finalisees", "2nd_cycle", "participation"):
            self.assertFalse(world.FR_LEVEL.search(c), c)
        go = lambda t: gzip.decompress(world.tidy(t.encode(), ",", True, (), True)[0]).decode().split("\r\n")[1]  # noqa: E731
        self.assertEqual(go("numero_college,nombre_de_6emes_ulis,taux_acces_2nde\nA,3,5\n"), "A,<10,5")
        self.assertEqual(go("academie,nombre_de_6emes_ulis\nA,3\n"), "A,3")   # 학교 칸이 없는 시도 표

    def test_reclean_same(self):
        self.assertTrue(reclean.same(gzip.compress(b"a,b\n"), b"a,b\n"))
        self.assertFalse(reclean.same(gzip.compress(b"a,b\n"), b"a,b\n1"))
        self.assertFalse(reclean.same(gzip.compress(b"a,b\n1"), b"a,b\n"))

    def test_phone_in_chinese_remarks(self):
        """비고 글 속 전화는 지우고 주소와 연도는 둔다."""
        b = "學校,備註\n甲,臺北辦事處：11492臺北市某路1號電話：02-0000-0000 傳真：(02)0000-0000\n乙,電話 104 年設置\n".encode()
        t = gzip.decompress(world.tidy(b, ",", True, world.CHINESE["taiwan"])[0]).decode()
        self.assertNotIn("0000", t)
        self.assertIn("11492臺北市某路1號電話：[전화 지움]", t)
        self.assertIn("電話 104 年設置", t)

    def test_school_coordinates_and_telnum(self):
        for c in ("telnum", "EASTING", "NORTHING", "坐標東", "坐標北", "名字", "Name of officer / member and position"):
            self.assertTrue(world.DROP.search(c), c)
        for c in ("northing_area", "行政區名字母", "目標", "座位數"):
            self.assertFalse(world.DROP.search(c), c)

    def test_french_international_numbers(self):
        for v in ("Fax: +33-1/00-00-0000, E", "Tel: +33 00 00 00 00", "phone:+33 (0)300 000 000", "Télécopieur : (+33) 2 00 00 00 00"):
            self.assertIn("[전화 지움]", world.fr_phone(v), v)
        for v in ("lat +33.1234567890", "code a+331234567890"):
            self.assertEqual(world.fr_phone(v), v)

    def test_more_contact_columns(self):
        for c in ("fax_no", "fax_no_2", "first_vp_name", "服務專線", "市話", "LocalCall Service", "電子信箱", "得獎同學", "團隊名單", "課程教師", "指導教授", "出席委員", "主席"):
            self.assertTrue(world.DROP.search(c), c)
        for c in ("教師專長", "獲獎學校", "指導教師數", "主席國", "halifax"):
            self.assertFalse(world.DROP.search(c), c)
        self.assertEqual(clean.scrub_mail("a.b@é-univ.fr, c@d_e.com, https://x.org/@48.85,2.3"), "[메일 지움], [메일 지움], https://x.org/@48.85,2.3")

    def test_old_release_file_is_covered(self):
        """Release 에 있던 표가 본문으로 옮겨 가거나 내려가면 옛 파일을 안내로 덮는다. 못 덮어도 받은 표는 남는다."""
        put = []
        with tempfile.TemporaryDirectory() as d:
            j = os.path.join(d, "data", "world", "x")
            os.makedirs(j)
            old = [{"id": i, "갱신일": "1", "상태": "성공", "자리": f"https://r/download/world-x/{i}.csv.gz", "수집일": "2026-12-01"} for i in ("a", "b")]
            pf.write_csv(os.path.join(j, "catalog.csv"), old, world.CAT)
            make = lambda h: [world.item("a", "가", "2", load=lambda: b"a,b\n1,2\n"), world.item("b", "나", "2", load=lambda: b"FATHER,b\n1,2\n")]  # noqa: E731
            world_run(make, d, put=lambda t, n, b: put.append((t, n, b)))
            self.assertEqual(put, [("world-x", "a.csv.gz", world.NOTICE), ("world-x", "b.csv.gz", world.NOTICE)])
            cat = world.read_cat(os.path.join(j, "catalog.csv"))
            self.assertEqual([(r["상태"], r["자리"]) for r in cat.values()], [("성공", "본문"), ("목록만", "")])

    def test_left_release_files(self):
        """recheck.json '남은 Release': 지금 쓰는 파일은 건드리지 않고 한 번만 덮는다."""
        put = []
        with tempfile.TemporaryDirectory() as d:
            j = os.path.join(d, "data", "world", "x")
            os.makedirs(j)
            os.makedirs(os.path.join(d, "catalog"))
            pf.write_csv(os.path.join(j, "catalog.csv"), [{"id": "a", "상태": "성공", "자리": "https://r/download/world-x/a.csv.gz"}], world.CAT)
            reclean.save(os.path.join(d, "catalog", "recheck.json"), {"판": "1", "남은 Release": ["world-x/a.csv.gz", "world-x/b.csv.gz"]})
            for _ in range(2):
                self.assertEqual(reclean.run(d, http=None, put=lambda *a: put.append(a), log=lambda *_: None), {})
            self.assertEqual(put, [("world-x", "b.csv.gz", world.NOTICE)])

    def test_paged_list_is_ordered_and_unique(self):
        """프랑스 목록: 순서를 정해 부르고, 쪽이 겹쳐 두 번 온 것은 한 번만 적는다."""
        seen = []

        def http(u, **_):
            seen.append(u)
            return json.dumps({"total_count": 150, "results": [{"dataset_id": f"d{i}"} for i in (range(100) if "offset=0" in u else range(90, 140))]}).encode()
        got = [x["id"] for x in world.ods("https://x")(http)]
        self.assertEqual((len(got), len(set(got))), (140, 140))
        self.assertTrue(all("order_by=dataset_id" in u for u in seen))

    def test_travel_rows_lose_staff_name(self):
        z = world.tidy(b"Name,Destination,Reason for travel\nA B,Seoul,x\n")[0]
        self.assertEqual(gzip.decompress(z).decode().split("\r\n")[0], "Destination,Reason for travel")

    def test_french_phones(self):
        for v in ("01 23 45 67 80", "01.23.45.67.80", "0123456780", "+33 1 23 45 67 80", "+33 (0)1 23 45 67 80", "Tél : 33 1 23 45 67 80", "tel:0123456780", "01\u00a023\u00a045\u00a067\u00a080",
                  "camping0123456780", "à\n0123456780/0623456780.", "0123 45 67 80", "Téléphone01 23 45 67 80 "):
            w = world.fr_phone(v)
            self.assertIn("[전화 지움]", w)
            self.assertNotRegex(w, r"\d\d", v)
        for v in ("du 08/07/23-22/07/23", "01/07/2016-31/12/2016", "Bât 01-02-03-04-05", "IRSC:0579001152", "12.0033791296061", "https://a.fr/0123456780", "ark:/40015/5ea1c699b4dffa0140813996",
                  "a2e5cd07-2565-4334-819d-f70737f6", "2023-09-01 10:00"):
            self.assertEqual(world.fr_phone(v), v)
        self.assertEqual(world.fr_phone("01 -23.4567-80, a", "lien_d_inscription"), "[전화 지움], a")

    def test_french_people_and_coordinates(self):
        b = "ville,geo,animateurs,org_pers,note\nLyon,\"45.7558, 4.8022\",A B,Organisme,06 12 34 56 78\nNice,\"43.7012, 7.2683\",C D,Personne,x\n".encode()
        z, n, gone, _ = world.tidy(b, ",", True, (), True)
        self.assertEqual((gzip.decompress(z).decode().split("\r\n"), n, gone), (["ville,org_pers,note", "Lyon,Organisme,[전화 지움]", ""], 1, ["geo", "animateurs"]))
        self.assertIn("06 12 34 56 78", gzip.decompress(world.tidy(b, ",", True)[0]).decode())   # 다른 나라 표에서는 숫자를 건드리지 않는다

    def test_french_sole_traders(self):
        """개인사업자 줄은 상호가 사람 이름이고 주소가 집일 수 있어 뺀다. 회사와 코드 꼴이 다른 외국 기관은 둔다."""
        b = "libelle,code_de_categorie_juridique\nA B,1500\nC D,2210\nSMEL,5499\nLycee,7331\nX,\nY,2900\n".encode()
        z, n, *_ = world.tidy(b, ",", True, (), True)
        self.assertEqual((n, gzip.decompress(z).decode().split("\r\n")[1:-1]), (4, ["SMEL,5499", "Lycee,7331", "X,", "Y,2900"]))
        self.assertEqual(world.tidy(b, ",", True)[1], 6)   # 프랑스 표에만
        b = 'id,legalcategory\n1,"{""code"": ""1000"", ""label"": null}"\n2,"{""code"": ""5710"", ""label"": null}"\n3,{}\n4,"{""code"": ""111""}"\n'.encode()
        self.assertEqual(world.tidy(b, ",", True, (), True)[1], 3)

    def test_french_sole_traders_by_number(self):
        """분류 칸이 없는 표는 같은 원천의 명부에서 찾은 사업자번호로 뺀다. 명부를 못 읽으면 올리지 않고 오류를 낸다."""
        i = world.FR_BY_ID[0]
        book = b"siren,code_de_categorie_juridique\n111,1000\n222,5710\n333,2210\n"
        ids = world.solo_ids("france_sup", i, lambda u: gzip.compress(book))
        self.assertEqual((ids, world.solo_ids("france_sup", "x", None), world.solo_ids("taiwan", i, None)), ({"111", "333"}, frozenset(), frozenset()))
        z, n, *_ = world.tidy(b"siren,entreprise\n111,A B\n222,SA\n,X\n", ",", True, (), True, solos=ids)
        self.assertEqual((n, gzip.decompress(z).decode().split("\r\n")[1:-1]), (2, ["222,SA", ",X"]))
        with self.assertRaises(RuntimeError):
            world.solo_ids("france_sup", i, lambda u: b"siren,code_de_categorie_juridique\n222,5710\n")
        with self.assertRaises(RuntimeError):
            world.tidy(b"a,b\n1,2\n", ",", True, (), True, solos=ids)

        def down(u):
            if u == world.FR_BOOK:
                raise OSError("끊김")
            return b"siren,entreprise\n111,A B\n"
        with tempfile.TemporaryDirectory() as d, self.assertRaises(OSError):
            reclean.foreign(d, "france_sup", {"id": i, "상태": "성공", "자리": f"https://r/download/w/{i}.csv.gz", "뺀 칸": "", "가린 칸": "0"}, down, None, False)

    def test_wide_cell(self):
        self.assertEqual(world.tidy(b"a,b\n1," + b"x" * 200000 + b"\n")[1], 1)

    def test_tidy_rejects_html(self):
        with self.assertRaises(RuntimeError):
            world.tidy(b"<!DOCTYPE html><html>,</html>")

    def test_sdmx_list(self):
        x = ('<s:Dataflows><s:Dataflow id="DSD_EAG" agencyID="OECD.EDU.IMEP" version="1.0" isFinal="true"><c:Name xml:lang="en">Enrolment</c:Name></s:Dataflow>'
             '<s:Dataflow id="TAX" agencyID="OECD.CTP" version="1.0"><c:Name xml:lang="en">Tax</c:Name></s:Dataflow></s:Dataflows>').encode()
        self.assertEqual([i["제목"] for i in world.OECD(lambda *a, **k: x)], ["Enrolment"])

    def test_eurostat_list_and_table(self):
        def http(u, **k):
            return (b'"title"\t"code"\t"type"\t"last update"\n"  Pupils"\t"educ_uoe_enra01"\t"dataset"\t"01.12.2026"\n"Tax"\t"gov_x"\t"dataset"\t"1"\n'
                    if "toc" in u else b"freq,geo\\TIME_PERIOD\t2023 \t2024 \nA,DE\t1 \t: \n")
        got = world.eurostat(http)
        self.assertEqual([x["id"] for x in got], ["educ_uoe_enra01"])
        self.assertEqual(got[0]["load"]().decode().split(), ["freq,geo,2023,2024", "A,DE,1,:"])


class TextLeaks(unittest.TestCase):
    """글 속에 남던 것(2026-12-28 수집 점검): 계좌번호와 예금주, 띄어 쓴 전화, 값 속 좌표, 지운 전화 옆의 이름. 번호는 모두 지어낸 것."""
    def test_account(self):
        for v, w in (("재료 입금계좌: 농협 111111-22-333333(홍길동)/문자", "재료 입금계좌: 농협 [계좌 지움]([이름 지움])/문자"),
                     ("(입금계좌 : 우리은행 홍길동 111-222222-33333)", "(입금계좌 : 우리은행 [이름 지움] [계좌 지움])"),
                     ("2만원(농협 111-22-333333 예금주:홍길동)", "2만원(농협 [계좌 지움] 예금주:[이름 지움])"),
                     ("(계좌 111-2222-3333-44 농협)", "(계좌 [계좌 지움] 농협)"), ("국민은행 11112222333344", "국민은행 [계좌 지움]"),
                     ("제주은행 11 -22 -333333", "제주은행 [계좌 지움]"),
                     ("*재료비 입금계좌:홍길동 농협(111-22-333***)재료비입금", "*재료비 입금계좌:[이름 지움] 농협([계좌 지움])재료비입금"),   # 원천이 끝을 별표로 가린 것
                     ("국민은행 111122****3344 홍길동", "국민은행 [계좌 지움] [이름 지움]"), ("농협 ***-22-333333", "농협 [계좌 지움]")):
            self.assertEqual(clean.scrub(v), w)
        for v in ("국민은행 ***-**-******", "하나 ****2026", "기업 123-45-*****", "우리 학교 2026-03-**", "계좌 안내 ********** 문의", "우리 학교 2026-03-02 ~ 2026-12-31", "하나 9788993439000", "ISBN 978-89-92953-10-1", "계좌이체 123-45-67890", "기업 인쇄물 제작 1001020304_17v2.1", "은행나무 20260302-20261231", "계좌 1860-10-0912"):
            self.assertEqual(clean.scrub(v), v)

    def test_wide_phone_and_mail(self):
        for v in ("042 -111 -2222", "031/111-2222", "031·111·2222", "031-111-.2222"):
            self.assertEqual(clean.scrub("문의 " + v), "문의 [전화 지움]")
        for v in ("02/2026", "2026/02/1111-2222", "core @2.1GHz", "We@ver4.0", "US@69.6bn"):
            self.assertEqual(clean.scrub(v), v)
        self.assertEqual(clean.scrub("abc＠example.co.kr 엮음"), "[메일 지움] 엮음")
        self.assertEqual(clean.scrub("abc @ example.ac.kr"), "[메일 지움]")

    def test_local_phone_in_text(self):
        """지역번호 없는 전화. 안내 말이 앞에 있거나 글 칸이면 지우고, 책 번호와 지번과 범위는 둔다."""
        for c, v, w in (("비", "문 의: 운영팀 222-3333, 3334", "문 의: 운영팀 [전화 지움], 3334"), ("비", "전화(222-3333, 222-3334)로", "전화([전화 지움], [전화 지움])로"),
                        ("비", "별도 연락 바랍니다(222-3333)", "별도 연락 바랍니다([전화 지움])"), ("주소", "교무실 ☎ 222-3333~4", "교무실 ☎ [전화 지움]~4"),
                        ("검색어", "222-3333", "[전화 지움]"), ("담당", "운영지원 222-3333", "운영지원 [전화 지움]"), ("칸18", "222-3333", "[전화 지움]")):
            self.assertEqual(clean.scrub_local(v, c), w)
        for c, v in (("청구기호", "문의 843-1000"), ("주소", "가동 791-1932"), ("서명", "유럽 농업사 500-1850년"), ("구분", "656-1034"), ("ISSN", "2466-1465"), ("비", "제국(916-1125)의 자기"),
                     ("내용", "2025-2026 학년도"), ("내용", "4000-6000점"), ("내용", "010-2222-3333"), ("내용", "2026-12-31"), ("내용", "GK-2108, 650×450×900-1100mm"), ("모델명", "617-1000L")):
            self.assertEqual(clean.scrub_local(v, c), v)
        out = clean.clean([{"교육내용": "문의 : 생활팀 홍길동 222-3333", "청구기호": "843-1000"}], "0", "가 교육")[0]
        self.assertEqual(out, [{"교육내용": "문의 : 생활팀 [이름 지움] [전화 지움]", "청구기호": "843-1000"}])

    def test_coordinates_in_values(self):
        for v in ("POINT (126.9019 35.1895)", "MULTIPOINT ((126.9219 35.1654))", "MDSYS.SDO_GEOMETRY(2001, NULL, MDSYS.SDO_POINT_TYPE(127.06, 35.83, NULL), NULL, NULL)"):
            self.assertEqual(clean.scrub(v), "[좌표 지움]")
        self.assertEqual(clean.scrub("https://m.kr/?dlevel=12&lat=37.27&lng=127.13&query=a"), "https://m.kr/?dlevel=12&lat=&lng=&query=a")
        for v in ("AutoCAD 기초 명령어 (POLYGON, ELLIPSE)", "https://m.kr/?flat=3.5"):
            self.assertEqual(clean.scrub(v), v)

    def test_name_beside_phone(self):
        for v, w in (("신도초 홍길동([전화 지움])", "신도초 [이름 지움]([전화 지움])"), ("협의회 홍길동 사회복지사 ☎ [전화 지움]", "협의회 [이름 지움] 사회복지사 ☎ [전화 지움]"), ("문의가협의회홍길동 사회복지사 ☎ [전화 지움]", "문의가협의회[이름 지움] 사회복지사 ☎ [전화 지움]")):
            self.assertEqual(clean.scrub_near(v), w)
        for v in ("검암도서관([전화 지움])", "문의는 [전화 지움]", "금요일 [전화 지움]", "담당 주무관 [전화 지움]", "대표전화 [전화 지움]"):
            self.assertEqual(clean.scrub_near(v), v)
        self.assertIn("홍길동", clean.clean([{"서명": "홍길동([전화 지움])"}], "0", "가 도서관 소장도서")[0][0]["서명"])

    def test_phone_column_with_odd_name(self):
        rows = [{"학교명": f"가{i}대", "학교대표 번호": "02-111-2222" if i else "0211112222"} for i in range(9)]
        self.assertEqual(clean.clean(rows, "0", "대학교 정보")[0][0], {"학교명": "가0대"})

    def test_history_is_not_an_institute(self):
        for n in ("한국사학진흥재단_융자", "한국사회보장정보원_운영과정"):
            self.assertFalse(unit.HISTORY.search(n) or clean.HISTORY.search(n))
        self.assertTrue(unit.HISTORY.search("한국사데이터베이스") and clean.HISTORY.search("한국사데이터베이스"))

    def test_user_number_is_a_person(self):
        for c in ("사용자일련번호", "회원고유번호"):
            self.assertEqual(unit.look([c, "회사명", "부서"], [{c: "7", "회사명": "가", "부서": "나"}] * 3, "행사 관리")[0], unit.UNKNOWN)


class Reclean(unittest.TestCase):
    """이미 올린 표 다시 거르기: 본문은 새로 쓰고, Release 는 덮어쓰고, 한 건이 실패해도 끝까지 간다."""
    def test_all(self):
        def gz(t):
            return gzip.compress(t.encode("utf-8-sig"), mtime=0)
        far = {"https://r/download/portal-2/2_1.csv.gz": gz("학교명,총장\n가대,홍길동\n"), "https://r/download/world-taiwan/t.csv.gz": "年度,學校名稱,校長\n1,甲國小,王小明\n".encode()}   # world.get 은 압축을 풀어서 준다
        put = {}

        def http(u):
            if u not in far:
                raise OSError("끊김")
            return far[u]
        with tempfile.TemporaryDirectory() as d:
            j = os.path.join
            os.makedirs(j(d, "catalog"))
            for pk, name, part in (("1", "학교 현황", {"파일": "1.csv.gz", "칸": ["학교명", "교장"]}), ("2", "대학", {"파일": "https://r/download/portal-2/2_1.csv.gz", "칸": ["학교명", "총장"]}),
                                   ("3", "익명신고 현황", {"파일": "1.csv.gz", "칸": ["제목"]}), ("4", "끊기는 것", {"파일": "https://r/download/portal-4/4_1.csv.gz", "칸": ["가"]})):
                os.makedirs(j(d, "data", "portal", pk))
                reclean.save(j(d, "data", "portal", pk, "meta.json"), {"자료": name, "상태": "성공", "비고": "", "표": [{"표": "표", "뺀 칸": [], "가린 칸": 0, **part}]})
            for pk, t in (("1", "학교명,교장\n가초,홍길동\n"), ("3", "제목\n가\n")):
                with open(j(d, "data", "portal", pk, "1.csv.gz"), "wb") as f:
                    f.write(gz(t))
            pf.write_csv(j(d, "data", "portal", "_state.csv"), [{"pk": p, "상태": "성공"} for p in "1234"], pf.STATE)
            os.makedirs(j(d, "data", "world", "taiwan"))
            pf.write_csv(j(d, "data", "world", "taiwan", "catalog.csv"), [{"id": "t", "상태": "성공", "자리": "https://r/download/world-taiwan/t.csv.gz"}], world.CAT)
            reclean.save(j(d, "catalog", "recheck.json"), {"판": "1", "portal": ["4", "1", "2", "3"], "world": {"taiwan": ["t"]}})
            go = lambda: reclean.run(d, http=http, put=lambda t, n, b: put.update({(t, n): gzip.decompress(b).decode("utf-8-sig")}), log=lambda *_: None)  # noqa: E731
            self.assertEqual(list(go()), ["portal/4"])
            self.assertEqual({k: v.split() for k, v in put.items()}, {("portal-2", "2_1.csv.gz"): ["학교명", "가대"], ("world-taiwan", "t.csv.gz"): ["年度,學校名稱", "1,甲國小"]})
            with gzip.open(j(d, "data", "portal", "1", "1.csv.gz"), "rt", encoding="utf-8-sig") as f:
                self.assertEqual(f.read().split(), ["학교명", "가초"])
            self.assertEqual({s["pk"]: s["상태"] for s in pf.load(j(d, "data", "portal", "_state.csv"))}, {"1": "성공", "2": "성공", "3": "정리본 없음", "4": "성공"})
            self.assertFalse(os.path.exists(j(d, "data", "portal", "3", "1.csv.gz")))
            put.clear()
            self.assertEqual((list(go()), put), (["portal/4"], {}))   # 끝낸 것은 다시 하지 않고, 실패한 것만 다시 한다


    def test_counts_of_withdrawn_table_go(self):
        """표를 내리면 그 표의 시군구별 줄 수도 지운다. 남은 표가 있으면 그 표의 줄로 다시 센다."""
        near = "시도,시군구,학교명\n경기도,부천시,가\n서울특별시,중구,나\n서울특별시,중구,다\n"
        with tempfile.TemporaryDirectory() as d:
            for keep in (False, True):
                parts = [{"표": "가", "정리본": "올리지 않음: 한 줄이 한 사람"}] + ([{"표": "나", "파일": "2.csv.gz", "칸": ["시도", "시군구", "학교명"]}] if keep else [])
                reclean.save(os.path.join(d, "meta.json"), {"자료": "학교 현황", "상태": "성공", "비고": "", "기준일": "2026-01-01", "표": parts})
                with open(os.path.join(d, "2.csv.gz"), "wb") as f:
                    f.write(gzip.compress(near.encode("utf-8-sig")))
                f = os.path.join(d, "by_sigungu.csv")
                pf.write_csv(f, [{"시도": "경기도", "시군구": "부천시", "값": 7}], ["시도", "시군구", "값"])
                reclean.portal(d, "0", None, None, False)
                self.assertEqual([(r["시군구"], r["값"]) for r in pf.load(f)], [("부천시", "1"), ("중구", "2")] if keep else [])
                self.assertEqual(os.path.exists(f), keep)

    def test_whole_foreign_table_comes_down(self):
        """통째로 내릴 해외 표: Release 는 안내로 덮고 본문 파일은 지우고, 목록에는 까닭만 남긴다."""
        i, put = "fr-esr-iuf-les-membres", {}
        with tempfile.TemporaryDirectory() as d:
            r = {"id": i, "상태": "성공", "자리": f"https://r/download/world-france_sup/{i}.csv.gz", "줄": "1", "크기": "9", "뺀 칸": "", "가린 칸": "0", "비고": ""}
            far = dict(r)
            reclean.foreign(d, "france_sup", far, lambda u: b"annee,sexe\n1999,homme\n", lambda t, n, b: put.update({(t, n): b}), False)
            self.assertEqual(put, {("world-france_sup", f"{i}.csv.gz"): reclean.NOTICE})
            near, f = {**r, "자리": "본문"}, os.path.join(d, f"{i}.csv.gz")
            with open(f, "wb") as h:
                h.write(gzip.compress(b"annee,sexe\n1999,homme\n"))
            reclean.foreign(d, "france_sup", near, None, None, True)
            self.assertFalse(os.path.exists(f))
            for x in (far, near):
                self.assertEqual((x["상태"], x["자리"], x["줄"]), ("목록만", "", ""))
                self.assertTrue(x["비고"])


class ValuesKept(unittest.TestCase):
    """거르기가 멀쩡한 값을 지우던 것(2026-12-28): 생몰년, 분류 번호, 파일 이름, 줄 전체가 따옴표인 CSV."""
    def test_years_are_not_phones(self):
        for v in ("최양업, 1821-1861", "정약용(1562-1636)", "학문의 역사 1567-1608", "1894-1910", "1899-1990", "G01030203040", "a300671d-1567-4123-8ffe-bba0e565abcd"):
            self.assertEqual(clean.scrub(v), v)
        for v in ("문의 1588-1900", "☎ 1577-1366", "대표전화 1544-1900", "1588-1234", "1588-2000", "1899-1234", "TEL" + "010" + "2" * 8, "홍 " + "010" + "2" * 8, "02-123-4567"):
            self.assertIn("[전화 지움]", clean.scrub(v), v)
            self.assertFalse(re.search(r"\d{4}$", clean.scrub(v)), v)

    def test_year_column_stays(self):
        rows = [{"제목": f"가{i}", "발행년도": f"15{60 + i}-16{10 + i}"} for i in range(9)]
        self.assertEqual(clean.clean(rows, "0", "고서 목록")[:2], (rows, []))

    def test_whole_line_quoted(self):
        b = '"가 ID,""나"",""다"",""라"""\r\n"1,""a,b"",""1567-1608"",""x"""\r\n"2,""c\n둘째 줄"",""d"",""y"""\r\n'.encode()
        got = tables.read(b, "csv")[0][0][1]
        self.assertEqual(got, [{"가 ID": "1", "나": "a,b", "다": "1567-1608", "라": "x"}, {"가 ID": "2", "나": "c\n둘째 줄", "다": "d", "라": "y"}])
        same = [{"글": "가, 나, 다, 라"}, {"글": "마"}]   # 칸이 하나뿐인 표의 쉼표는 건드리지 않는다
        self.assertEqual(tables.read('글\n"가, 나, 다, 라"\n마\n'.encode(), "csv")[0][0][1], same)

    def test_no_column_is_not_success(self):
        self.assertEqual(unit.gate("0", 1, [{}, {}], ["가"], "자료")[1], "거르고 나니 남은 칸이 없음")


class ManyHeads(unittest.TestCase):
    """제목이 여러 줄인 엑셀(2026-12-29): 첫 학교의 줄이 칸 이름이 되어 학생 수를 못 가리던 것."""
    P = ["교육청명", "학교명", "학교영문명"]

    def test_heads_are_joined_and_first_school_kept(self):
        t = [self.P + ["학급수", "학생수", "", "", "학급 구분별", "", "", ""], [""] * 7 + ["일반학급", "", "특수학급", ""], [""] * 7 + ["학급수", "학생수", "학급수", "학생수"],
             [""] * 4 + ["계", "남", "여", "", "계", "", "계"], ["경기", "가초등학교", "Ga", "7", "105", "60", "45", "6", "100", "1", "5"], ["경기", "나초등학교", "Na", "7", "100", "60", "40", "7", "100", "0", "0"]]
        r = tables.to_dicts(t)
        self.assertEqual([x["학교명"] for x in r], ["가초등학교", "나초등학교"])
        self.assertEqual(r[0]["학급 구분별 > 특수학급 > 학생수 > 계"], "5")
        a = clean.clean(r, "1", "학교 현황")[0][0]
        self.assertEqual((a["학급 구분별 > 특수학급 > 학생수 > 계"], a["학급 구분별 > 일반학급 > 학생수 > 계"], a["학생수 > 계"]), ("<10", "가림", "105"))   # 전체에서 일반학급을 빼면 나온다
        self.assertEqual((a["학급수"], a["학급 구분별 > 특수학급 > 학급수"]), ("7", "1"))

    def test_grades_and_sex(self):
        c = ["학교명", "학생수 > 합계 > 계", "학생수 > 합계 > 남", "학생수 > 합계 > 여", "학생수 > 1학년 > 계", "학생수 > 1학년 > 남", "학생수 > 1학년 > 여", "학생수 > 2학년 > 계", "학생수 > 2학년 > 남", "학생수 > 2학년 > 여"]
        r = clean.mask_small([dict(zip(c, ["가초", "50", "30", "20", "20", "15", "5", "30", "15", "15"]))])[0][0]
        for g in (c[1:4], c[4:7], c[7:10], c[1::3], c[2::3], c[3::3]):   # 어느 덧셈에서도 가린 칸이 하나만 남지 않음
            self.assertNotEqual(sum(r[k] in ("<10", "가림") for k in g), 1, g)
        r = clean.mask_small([{"학교명": "가", "학생수 > 계": "20", "학생수 > 여": "15"}])[0][0]
        self.assertEqual((r["학생수 > 계"], r["학생수 > 여"]), ("20", "가림"))   # 남은 5명이 뺄셈으로 나온다

    def test_second_head_below(self):
        r = tables.to_dicts([self.P + ["학생변동", ""], ["", "", "", "전출", "전입"], ["", "", "", "", ""], ["경기", "가초", "Ga", "5", "16"], ["경기", "나초", "Na", "15", "16"]])
        self.assertEqual((len(r), r[0]["학생변동 > 전출"], r[0]["학생변동 > 전입"]), (2, "5", "16"))

    def test_three_heads_below(self):
        r = tables.to_dicts([["학교명", "편성학급수", "", "학생수", "", ""], ["", "계", "특수", "일반학급", "", "특수학급"], ["", "", "", "1학년", "2학년", ""], ["가초", "7", "1", "20", "30", "5"], ["나초", "6", "0", "20", "30", "0"]])
        self.assertEqual((len(r), list(r[0])), (2, ["학교명", "편성학급수 > 계", "편성학급수 > 특수", "학생수 > 일반학급 > 1학년", "학생수 > 일반학급 > 2학년", "학생수 > 특수학급"]))
        self.assertEqual(clean.mask_small(r)[0][0]["학생수 > 특수학급"], "<10")

    def test_head_between_two_heads(self):
        """고른 제목 줄의 위에도 아래에도 제목이 있는 꼴(인천 유치원 표)."""
        t = [["구", "유치원명", "유치원 현황", "", "", "", ""], ["", "", "학급수", "원아수", "일반학급 원아수", "", ""], ["", "", "", "", "3세", "4세", "계"], ["미추홀구", "가유치원", "2", "36", "4", "30", "34"], ["미추홀구", "나유치원", "1", "30", "10", "20", "30"]]
        r = tables.to_dicts(t)
        self.assertEqual((len(r), r[0]["유치원 현황 > 일반학급 원아수 > 3세"], r[0]["구"]), (2, "4", "미추홀구"))
        self.assertEqual(clean.mask_small(r)[0][0]["유치원 현황 > 일반학급 원아수 > 3세"], "<10")
        half = [dict(zip(["구", "유치원명", "현황 > 학급수", "현황 > 원아수", "현황 > 일반학급 원아수", "칸6", "칸7"], x)) for x in t[2:]]   # 아래 제목을 잃은 채 올린 표
        self.assertEqual(tables.rehead(half)[0]["현황 > 일반학급 원아수 > 4세"], "30")
        self.assertEqual(tables.rehead(r), r)

    def test_rehead_published_table(self):
        c = ["시도", "지역", "학교명", "학생수", "칸5"]
        rows = [dict(zip(c, v)) for v in (["", "", "", "1학년", "2학년"], ["경기", "부천시", "가초", "30", "5"], ["경기", "부천시", "나초", "30", "15"])]
        new = tables.rehead(rows)
        self.assertEqual((len(new), new[0]["학생수 > 1학년"], new[0]["학생수 > 2학년"]), (2, "30", "5"))
        self.assertEqual(tables.rehead(rows[1:]), rows[1:])

    def test_plain_table_is_the_same(self):
        self.assertEqual(tables.to_dicts([["목록"], ["이름", "1", "2", "3"], ["가", "4", "5", "6"]]), [{"이름": "가", "1": "4", "2": "5", "3": "6"}])
        self.assertEqual(tables.to_dicts([["이름", "수", ""], ["", "가", "나"]]), [{"이름": "", "수": "가", "칸3": "나"}])

        note = [["학원 현황", "", "", ""], ["※ 설명", "", "", "(기준일: 2026. 6. 30.)"], ["학원 수", "1419", "100", "116"], ["정원", "5", "6", "7"]]
        self.assertEqual(list(tables.to_dicts(note)[0]), ["학원 수", "1419", "100", "116"])   # 위가 설명뿐이면 전과 같이

    def test_no_head_is_not_published(self):
        rows = [{"경기": "경기", "김포제일고등학교": "나고등학교", "36": "1", "1192": "5", "610": "2"}]
        self.assertIn("머리글", clean.clean(rows, "1", "학급 학생")[3])
        self.assertFalse(clean.lost_head(["구분", "일반고등학교", "2024", "2025", "2026"]))


class KidCols(unittest.TestCase):
    """칸 이름에 '학생' 이 없는 학생 수(2026-12-29 검증)."""
    def test_seats(self):
        f = lambda r, name="": clean.mask_small([r], name)[0][0]  # noqa: E731
        for c in ("신청인원", "참가인원", "여행 참가 인원", "재실인원", "인원", "현원수", "인원수"):
            self.assertEqual(f({"학교명": "가초", c: "6"})[c], "<10", c)
        self.assertEqual(f({"어린이집명": "가", "현원": "7", "보육교직원수": "5", "정원수": "9"}), {"어린이집명": "가", "현원": "<10", "보육교직원수": "5", "정원수": "9"})
        self.assertEqual(f({"강좌명": "가", "교육 장소": "나", "인원": "5"})["인원"], "5")
        self.assertEqual(f({"학교명": "가", "관리인원": "3", "수용인원": "4", "총사용가능인원": "5"}), {"학교명": "가", "관리인원": "3", "수용인원": "4", "총사용가능인원": "5"})
        self.assertEqual(f({"학교명": "가", "수용 학생 수": "3", "학생 수용률": "9"}), {"학교명": "가", "수용 학생 수": "<10", "학생 수용률": "9"})

    RULE = {"칸": ["가", "나", "계"], "묶음": [["가", "나", "계"]], "세로": {"열쇠": ["학교"], "나눔": "학년"}, "함께": ["율"]}

    def rows(self, *v):
        return [dict(zip(["학교", "학년", "가", "나", "계", "율"], ["갑", *x])) for x in v]

    def test_listed_table(self):
        got, n = clean.mask_listed(self.rows(["전체", "60", "45", "105", "50"], ["1학년", "5", "20", "25", "50"], ["2학년", "25", "12", "37", "50"], ["3학년", "30", "13", "43", "50"]), self.RULE)
        g = [[r[c] in ("<10", "가림") for c in ("가", "나", "계")] for r in got]
        self.assertEqual(g[1:3], [[True, True, False], [True, True, False]])   # 1학년만 가리면 2학년의 덧셈으로 5가 되짚힌다. 1학년의 계는 도로 보여도 된다
        can = [a for a in range(1, 10) if min(25 - a, 60 - 30 - a, 45 - 13 - (25 - a)) >= 10]   # 보이는 칸만으로 셈한 1학년 '가'
        self.assertGreater(len(can), 1)
        self.assertEqual((n, got[1]["가"], got[1]["율"]), (sum(map(sum, g)), "<10", "가림"))

    def test_ghost_cells(self):
        """표에 합계가 없어도 더하면 같은 두 묶음('?'), 계와 여만 있어 빼면 나오는 남('!')도 되짚히지 않게 가린다."""
        rule = {"칸": ["내국인", "외국인", "남", "여"], "묶음": [["내국인", "외국인", "?합"], ["남", "여", "?합"]]}
        got = clean.mask_listed([{"내국인": "150", "외국인": "2", "남": "99", "여": "53"}], rule)[0][0]
        self.assertEqual((got["외국인"], sum(v in ("<10", "가림") for v in got.values())), ("<10", 2))
        rule = {"칸": ["계", "여"], "묶음": [["여", "!남", "계"]]}
        got = clean.mask_listed([{"계": "23", "여": "20"}, {"계": "50", "여": "20"}], rule)[0]
        self.assertEqual(got, [{"계": "23", "여": "가림"}, {"계": "50", "여": "20"}])
        rule = {"칸": ["여", "합"], "묶음": [["남", "여", "계"], ["여", "?합"]]}   # 이 표에 합계 칸이 없는 묶음은 보지 않는다
        self.assertEqual(clean.mask_listed([{"여": "3", "합": "12"}], rule)[0], [{"여": "<10", "합": "12"}])

    def test_vacancy_is_not_a_child(self):
        """결원은 학생 수가 아니라 1~9 도 두지만, 현원을 가린 학년의 결원은 정원에서 빼면 현원이 나와 가린다(2026-12-31)."""
        r = {"학교명": "가중", "1학년 정원": "27", "1학년 현재인원": "9", "1학년 결원": "18", "2학년 정원": "116", "2학년 현재인원": "109", "2학년 결원": "7", "특수학급 정원": "6", "특수학급 현재인원": "9", "특수학급 결원": "-3"}
        got = clean.mask_small([r])[0][0]
        self.assertEqual([got[k] for k in r], ["가중", "27", "<10", "가림", "116", "109", "7", "6", "<10", "가림"])
        got = clean.mask_small([{"학교명": "가고", "1학년정원": "5", "1학년현원": "5", "1학년결원": "0"}])[0][0]   # 결원이 0 이면 현원은 정원과 같다
        self.assertEqual((got["1학년현원"], got["1학년결원"]), ("<10", "가림"))
        self.assertEqual(clean.mask_small([got])[0][0], got)   # 다시 걸러도 그대로

    def test_planned_seats_are_children(self):
        c = "학생 수용 현황 > 2. 수용{}학생 수 > 6학년"
        for x in (" 예정 ", "(예정) ", " "):
            self.assertEqual(clean.mask_small([{"시군구": "가구", c.format(x): "3"}])[0][0][c.format(x)], "<10", x)

    def test_base_hidden_in_rate(self):
        """다른 표와 이으면 가린 수가 나오는 분모 칸은 빼고, 비율에서 그 분모가 도로 나오는 줄은 비율도 가린다(2026-12-31)."""
        rule = {"칸": ["계", "재적"], "함께": ["율"], "되짚는 비율": {"비율": "율", "분자": "계", "분모": "재적"}, "뺄 칸": ["재적"]}
        rows = [{"학교명": "가대", "계": "20", "재적": "106", "율": "18.9"}, {"학교명": "나대", "계": "12", "재적": "1000", "율": "1.2"}, {"학교명": "다대", "계": "0", "재적": "50", "율": "0"}]
        old, clean.listed = clean.listed, lambda: {"9": rule}
        try:
            got, gone, _, _ = clean.clean(rows, "9")
            again = clean.clean(got, "9")[0]
        finally:
            clean.listed = old
        self.assertEqual([r["율"] for r in got], ["가림", "1.2", "0"])
        self.assertTrue("재적" in gone and all("재적" not in r for r in got))
        self.assertEqual(again, got)

    def test_covered_is_ten_or_more(self):
        """'가림' 은 늘 10 이상이다. 계가 11 이면 '<10' 이 1 로 나오므로 계도 가린다(2026-12-30)."""
        f = lambda r, name="": clean.mask_small(r, name)[0]  # noqa: E731
        k = [f"졸업자 > 합계 > {x}" for x in ("계", "남", "여")]   # 합계가 앞에 있는 표
        self.assertEqual(list(f([{"학교명": "가", **dict(zip(k, ("11", "10", "1")))}])[0].values()), ["가", "가림", "가림", "<10"])
        self.assertEqual(list(f([{"학교명": "가", **dict(zip(k, ("11", "가림", "<10")))}])[0].values()), ["가", "가림", "가림", "<10"])   # 이미 올린 표
        self.assertEqual(f([{"학교명": "가", **dict(zip(k, ("25", "20", "5")))}])[0][k[0]], "25")   # 1~9 가 다 될 수 있으면 둔다
        big = [{"학교명": "나", "남학생": str(n), "여학생": str(n), "계": str(2 * n)} for n in (20, 30, 40)]
        self.assertEqual(f([{"학교명": "가", "남학생": "10", "여학생": "1", "계": "11"}] + big, "학생 현황")[0], {"학교명": "가", "남학생": "가림", "여학생": "<10", "계": "가림"})
        off = [{**r, "계": "500"} for r in big]   # 더해서 맞지 않는 칸은 묶음으로 보지 않는다
        self.assertEqual(clean.flat_sums(off, ["남학생", "여학생", "계"]), [])

    def test_only_what_is_needed(self):
        """특수학급 여학생 하나를 지키려고 학교 전체의 남녀까지 가리지는 않는다."""
        n = {"남": ("200", "189", "11"), "여": ("189", "188", "1"), "계": ("389", "377", "12")}
        r = {"학교명": "가"}
        for x, (a, b, c) in n.items():
            r.update({f"학생수 > {x}": a, f"학급 > 일반학급 > 학생수 > {x}": b, f"학급 > 특수학급 > 학생수 > {x}": c})
        got = clean.mask_small([r])[0][0]
        self.assertEqual((got["학급 > 특수학급 > 학생수 > 여"], got["학생수 > 계"], got["학생수 > 남"]), ("<10", "389", "200"))

    def test_sums_that_do_not_add_up(self):
        """원천의 덧셈이 안 맞아도 끝난다."""
        s = {k: (10, 10 ** 9) for k in "abcd"}
        clean.pinned([["a", "b", "c"], ["c", "d", "a"]], s)

    def test_autonomous_school_and_quota(self):
        """'자율고' 의 '율' 과 '정원내' 의 '정원' 때문에 학생 수 칸을 놓치지 않는다. 충원율과 학생정원은 그대로 둔다."""
        c = "중학교 진학 > 자율고 > 남"
        self.assertEqual(clean.mask_small([{"학교명": "가중", c: "3"}])[0][0][c], "<10")
        r = {"학교명": "가대", "학과명": "나과", "재학생_여_정원내": "4", "정원내 재학생충원율": "9", "학생정원": "5", "모집인원_정원내": "6"}
        self.assertEqual(list(clean.mask_small([r])[0][0].values()), ["가대", "나과", "<10", "9", "5", "6"])

    def test_all_ones(self):
        got = clean.mask_listed(self.rows(["1학년", "1", "1", "2", ""]), {"칸": ["가", "나", "계"], "묶음": [["가", "나", "계"]]})[0][0]
        self.assertEqual(got["계"], "<10")
        r = [{"가": "1", "나": "1", "다": "30", "라": "40", "계": "72"}]
        got = clean.mask_listed(r, {"칸": list(r[0]), "묶음": [list(r[0])]})[0][0]
        self.assertEqual(got["다"], "가림")   # 남은 둘의 합이 2 면 둘 다 1 이다

    def test_catalog(self):
        for pk, r in clean.listed().items():
            self.assertTrue(pk.isdigit() and r["까닭"] and (r["칸"] or "가리지 않는다" in r["까닭"]), pk)
            for g in r.get("묶음", []):
                self.assertLessEqual({c for c in g if c[0] not in "?!"}, set(r["칸"]), pk)
        got, _, n, _ = clean.clean([{"대학교": "가대", "학사": "3", "석사": "20"}], "15070981", "입학 지원자")
        self.assertEqual((got[0]["학사"], n), ("<10", 1))


class WorldUnit(unittest.TestCase):
    """해외 표를 올리기 전 단계(2026-12-28): 줄 하나, 제목 줄, 값 속 번호와 좌표."""
    def look(self, text, name="", gone=()):
        r = list(csv.reader(io.StringIO(text)))
        return world_unit.look(r[0], r[1:], name, gone)[0]

    def test_person(self):
        P = world_unit.PERSON
        self.assertEqual(self.look("Student ID,Gender,Year Level\n" + "".join(f"{i},F,7\n" for i in range(30))), P)
        self.assertEqual(self.look("Gender,Age,Position\nF,34,Teacher\nM,41,Principal\n"), P)
        self.assertEqual(self.look("sexe,date_naissance,ville\nF,1990-01-01,Lyon\n"), P)
        self.assertEqual(self.look("Destination,Reason for travel,Cost\nSeoul,x,100\n"), P)
        self.assertEqual(self.look("學校,職稱\n甲國小,教師\n", gone=["姓名"]), P)
        self.assertEqual(self.look("學年度,學校\n114,甲\n", "教師名單"), P)

    def test_not_person(self):
        for t, k in (("Year,Sex,Age group,Enrolments\n2020,F,5-9,100\n2020,M,5-9,120\n", "집계"), ("geo,sex,age,2019,2020\nKR,F,Y5,1,2\n", "집계"), ("學年度,學校名稱,男學生人數\n114,甲,30\n", "집계"),
                     ("School Name,Suburb\nA,B\n", "기관과 시설"), ("titre,lien\na,http://b\n", "책과 글"), ("instelling,opleiding\na,b\n", "기관과 시설")):
            self.assertEqual(self.look(t), k, t)

    def test_unknown_waits_for_a_mark(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "u.json")
            reclean.save(f, {"본 것": {"world/uk/b": "코드와 갈래", "world/uk/c": "사람"}})
            go = lambda i: world_unit.gate("uk", i, ["aa", "bb"], [["x", "y"]], path=f)  # noqa: E731
            self.assertIn("줄 하나가 무엇인지 모름", go("a")[1])
            self.assertEqual(go("b"), ("코드와 갈래", ""))
            self.assertIn("한 사람", go("c")[1])

    def test_title_row(self):
        t = b"List of schools 2026,,\n,,\nSchool,Telephone,Email\nA,123,b\n"
        z, n, gone, _ = world.tidy(t, ",", True)
        self.assertEqual((gzip.decompress(z).decode("utf-8-sig").split("\r\n")[:2], n, gone), (["School", "A"], 1, ["Telephone", "Email"]))

    def test_school_headcount_by_grade(self):
        """칸 이름에 학생이라는 말이 없는 학교별 학생 수(호주 태즈메이니아, 퀸즐랜드)도 1~9 를 가린다. 교직원 수는 둔다."""
        t = b"SCHOOL NAME,2018 - GRADE 11 - FTE,1ST TERM CENSUS - HEADCOUNT - 2020 - YEAR 12,TEACHING STAFF FTE\nA,2.7,3,4\nB,28.1,196,5\n"
        got = gzip.decompress(world.tidy(t, ",", True)[0]).decode("utf-8-sig").split("\r\n")
        self.assertEqual(got[1:3], ["A,<10,<10,4", "B,28.1,196,5"])
        t = b"School Code,School,2014,2015\n1,A,232,7\n2,B,611,616\n"
        self.assertIn("1,A,232,<10", gzip.decompress(world.tidy(t, ",", True)[0]).decode())

    def test_values(self):
        for v, w in (("DE89 3704 0044 0532 0130 00", "[계좌 지움]"), ("GB82WEST12345698765432", "[계좌 지움]"), ("ID A123456(3)", "ID [신분증 번호 지움]"), ("S1234567D", "[신분증 번호 지움]"), ("11010519491231002X", "[신분증 번호 지움]"),
                     ("帳號：0012345678901", "帳號：[계좌 지움]"), ("https://maps.x/@48.85661,2.35222,15z", "https://maps.x/@[좌표 지움]"), ("https://m/?q=48.8566,2.3522", "https://m/?q=[좌표 지움]"),
                     ("https://m/?lat=48.8566&lng=2.3522&z=1", "https://m/?lat=&lng=&z=1"), ('{"type": "Point", "coordinates": [2.35, 48.85]}', "[좌표 지움]")):
            self.assertEqual(world.scrub_value(v), w if "신분증" not in w else w.replace("[신분증 번호 지움]", world.NO_ID))
        self.assertEqual(world.scrub_value('{"city": "Vilnius", "gps": {"lat": 54.893889, "lon": 23.9}}'), '{"city": "Vilnius", "gps": {"lat": null, "lon": null}}')
        self.assertEqual(world.scrub_value("1號 GOOGLE座標位置:22.752706, 120.363934"), "1號 GOOGLE座標位置:[좌표 지움]")
        self.assertEqual(world.scrub_value("Coordonnées GPS : 48.698815, 2.172714"), "Coordonnées GPS : [좌표 지움]")
        self.assertEqual(world.scrub_value("GPS 1.5 m, 座標系統"), "GPS 1.5 m, 座標系統")
        self.assertEqual(world.scrub_value('{"coordinates": [[[[2.875, 47.84], [2.876, 47.85]]]], "type": "MultiPolygon"}'), '{"coordinates": [], "type": "MultiPolygon"}')
        for v in ("DE89370400440532013001", "A123456(4)", "S1234567A", "110105194912310021", "123456789012345678", "1234.567890", "point (a) of the act", "FR12345678901234", "https://x/?q=school", "2019-2020 12345678"):
            self.assertEqual(world.scrub_value(v), v)

    def test_collect(self):
        """사람 표는 안 올리고, 원천이 뺀 표의 줄은 지키고, 다시 받을 표는 한 번만 다시 받고, 망 오류가 나도 끝까지 간다."""
        def boom():
            raise OSError("끊김")
        hits = []

        def good(i):
            hits.append(i)
            return b"School,Students total\nA,10\n"
        L = {"p": lambda: b"Gender,Age,Position\nF,34,T\n", "x": boom, "a": lambda: good("a"), "b": lambda: good("b"), "gone": lambda: good("gone")}
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "catalog"))

            def go(ids, day, redo=None):
                reclean.save(os.path.join(d, "catalog", "recheck.json"), {"다시 받기": {"world": redo or {}}})
                src = {"z": ("t", "h", "CC-BY", lambda http: [world.item(i, i, "1", "u", L[i], "CC-BY") for i in ids], 0, True)}
                m = world.collect("z", root=d, http=None, today=day, log=lambda *_: None, sleep=lambda *_: None, sources=src)
                return m, world.read_cat(os.path.join(d, "data", "world", "z", "catalog.csv"))
            m, c = go(["p", "x", "gone", "a", "b"], "2026-12-01")
            self.assertEqual({k: r["상태"] for k, r in c.items()}, {"p": "목록만", "x": "실패", "gone": "성공", "a": "성공", "b": "성공"})
            self.assertIn("한 사람", c["p"]["비고"])
            self.assertEqual(c["a"]["줄 하나"], "집계")
            for _ in range(2):
                m, c = go(["p", "a", "b"], "2026-12-28", {"날짜": "2026-12-28", "z": ["a"]})
            self.assertEqual(hits, ["gone", "a", "b", "a"])
            self.assertEqual((c["gone"]["상태"], m["건수"]), ("성공", 3))
            self.assertIn("목록에서 빠짐", c["gone"]["비고"])


class PublicData(unittest.TestCase):
    """올라간 자료에 공개하면 안 되는 칸이 없는지 본다."""
    def test_no_forbidden_columns(self):
        root = os.path.join(os.path.dirname(__file__), "..", "data")
        bad = []
        for a, _, fs in os.walk(root):
            for f in fs:
                if f.endswith(".csv.gz"):
                    with gzip.open(os.path.join(a, f), "rt", encoding="utf-8-sig", newline="") as g:
                        drop = world.DROP if os.sep + "world" in a else clean.DROP
                        bad += [(a, c) for c in next(csv.reader(g), []) if drop.search(c)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
