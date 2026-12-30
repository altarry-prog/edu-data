"""사이트 자료 만들기(tools/build_site.py) 시험."""
import csv
import glob
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_site as B  # noqa: E402


def c(*rows):
    f = io.StringIO()
    w = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("utf-8-sig")


def pop(sido, sgg, n, ym="202610"):
    return {"시도": sido, "시군구": sgg, "총인구": n, "male0AgeNmprCnt": 10, "feml0AgeNmprCnt": 10, "male10AgeNmprCnt": 20, "feml10AgeNmprCnt": 20, "statsYm": ym}


def school(name, addr, level="초등학교"):
    return {"SCHOOL_NM": name, "SCHOOL_SE": level, "FOND_TYPE": "공립", "BNHH_SE": "본교", "OPER_STTUS": "운영", "RDNMADR": addr, "LNMADR": "",
            "EDC_SPORT_NM": "가교육지원청", "REFERENCE_DATE": "2026-10-01", "LATITUDE": "37.1234", "LONGITUDE": "126.1234"}


FAKE = {
    "data/population/by_sigungu.csv": c(pop("경기도", "부천시", 1000), pop("경기도", "부천시 원미구", 600), pop("전남광주통합특별시", "동구", 500), pop("세종특별자치시", "", 300), pop("인천광역시", "서해구", 90)),
    "data/school-location/latest.csv.gz": c(school("가초", "경기도 부천시 원미구 길 1"), school("나중", "광주광역시 동구 길 2", "중학교"), school("다초", "세종특별자치시 한누리대로 3"), school("라초", "")),
    "data/schoollib-teachers/by_sigungu.csv": c({"시도": "경기도", "시군구": "부천시 원미구", "항목": "공립 초중고 학교 수", "값": 3, "기준일": "2026년"},
                                                {"시도": "경기도", "시군구": "부천시 소사구", "항목": "공립 초중고 학교 수", "값": 4, "기준일": "2026년"}),
    "data/lifelong-facility/latest.csv.gz": c(*[{"REG_STTS_SE_NM": s, "FLCT_SE_NM": "학교형태", "CTPV_NM": "경기도", "SGG_NM": "부천시", "LCTN_ROAD_NM_ADDR": "", "LCTN_LOTNO_ADDR": "", "CRTR_YMD": "2026-01-01"} for s in ("개원", "폐원")]),
    "data/lifelong-lecture/latest.csv.gz": c(*[{"EDC_START_DAY": d, "EDC_RDNMADR": "", "INSTT_NM": "경기도 부천시"} for d in ("2026-01-01", "2026-02-01", "2025-01-01")]),
    "data/closed-school/latest.csv.gz": c({"RDNMADR": "", "LNMADR": "전라남도 동구 1", "CTPV_NM": "", "SGG_NM": "", "PRCUSE_STUS_SE_NM": "대부", "CLS_CO_NM": "마초", "SCHL_RK_SE_NM": "초등학교", "CLS_CO_YR": "1999", "CRTR_YMD": "2026-01-01"}),
    "docs/index_data.json": json.dumps({"칸": ["저장소", "폴더", "자료", "원천", "기준일", "이용조건", "상태", "건수"], "줄": [
        ["culture-files", "data/1", "부천시_평생학습 강좌", "https://www.data.go.kr/data/111/fileData.do", "2026-01-01", "제한 없음", "성공", 5],
        ["culture-files", "data/2", "부천시_공원", "https://www.data.go.kr/data/112/fileData.do", "", "", "성공", 5],
        ["gov-lib-data", "dg/3", "학교 통계", "", "", "", "성공", 5]]}).encode(),
}
for _, f in B.POP:
    FAKE["data/population/" + f] = c(pop("경기도", "부천시", 1100), pop("광주광역시", "동구", 510), pop("인천광역시", "서구", 99))


def get(repo, path):
    return b'{"\xec\x9e\x90\xeb\xa3\x8c": "x"}' if path.endswith("meta.json") else FAKE[path]


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def go(self, g=get, day="2026-12-23"):
        return B.build(self.root, g, day, log=lambda *_: None)

    def read(self, p):
        return B.load_json(os.path.join(self.root, "docs", "data", p))

    def test_regions(self):
        self.assertEqual(self.go(), [])
        d = self.read("regions.json")
        by = {(x["시도"], x["시군구"]): x for x in d["시군구"]}
        bc, gj = by["경기도", "부천시"], by["전남광주통합특별시", "동구"]
        self.assertEqual(bc["인구"]["2026-10"], [1000, 20, 40])             # 일반구를 두 번 세지 않음
        self.assertEqual(bc["사서"]["공립"], 7)                             # 일반구를 시로 모음
        self.assertEqual((sum(bc["평생시설"].values()), bc["강좌"]), (1, 2))   # 폐원 빼고, 신고가 가장 많은 해만
        self.assertEqual((gj["학교"]["중학교"]["공립"], gj["폐교"], gj["인구"]["2022-12"][0]), (1, {"대부": 1}, 510))   # 옛 이름을 지금 이름으로
        self.assertEqual(by[B.SEJONG, B.SEJONG]["학교"]["초등학교"]["공립"], 1)
        self.assertEqual(d["합"]["전국"]["학교"]["초등학교"]["공립"], 3)       # 지역 모르는 학교도 전국 합에는 들어감
        self.assertEqual(d["지역을 정하지 못한 줄"], {"학교": 1})

    def test_own_standard_data(self):
        """edu-data 가 받은 표준데이터가 있으면 그것을, 큰 표는 Release 주소에서 읽는다. 덜 받은 판이면 앞 판을 둔다."""
        def put(pk, body, **m):
            at = os.path.join(self.root, "data", "portal", pk)
            os.makedirs(at, exist_ok=True)
            with open(os.path.join(at, "meta.json"), "w", encoding="utf-8") as f:
                json.dump({"자료": "학교 위치", "원천": "https://www.data.go.kr/data/%s/standard.do" % pk, "상태": "성공", "표": [{"파일": "1.csv.gz"}], **m}, f)
            with open(os.path.join(at, "1.csv.gz"), "wb") as f:
                f.write(body)
        far = "https://github.com/altarry-prog/edu-data/releases/download/portal-0/15013110_1.csv.gz"
        put(B.SCHOOL, c(school("바초", "경기도 부천시 1"), school("사초", "경기도 부천시 2")))
        put(B.LECTURE, b"", 표=[{"파일": far}])
        lec = c({"EDC_START_DAY": "2026-03-01", "EDC_RDNMADR": "경기도 부천시 1", "INSTT_NM": "가"})
        self.assertEqual(self.go(lambda r, p: lec if p == far else get(r, p)), [])
        d = self.read("regions.json")
        b = next(x for x in d["시군구"] if x["시군구"] == "부천시")
        self.assertEqual((b["학교"]["초등학교"]["공립"], b["강좌"], sum(b["평생시설"].values())), (2, 1, 1))
        self.assertIn("https://github.com/altarry-prog/edu-data/tree/main/data/portal/15021148", [s["정리본"] for s in d["원천"]])
        put(B.SCHOOL, c(school("바초", "경기도 부천시 1")), 상태="일부")
        self.assertEqual(self.go(lambda r, p: lec if p == far else get(r, p), "2026-12-24"), ["지역"])
        self.assertEqual(self.read("regions.json"), d)

    def test_renamed_reporter_counted_once(self):
        a = {"INSTT_NM": "광주광역시교육청", "LCTRE_NM": "가", "EDC_START_DAY": "1", "EDC_START_TIME": "9"}
        rows = [a, {**a, "INSTT_NM": "전남광주통합특별시교육청"}, {**a, "INSTT_NM": "전라남도교육청", "LCTRE_NM": "나"}, {**a, "INSTT_NM": "전라남도 광양시"}, {**a, "INSTT_NM": "경기도 부천시"}]
        self.assertEqual([r["INSTT_NM"] for r in B.current(rows)[0]], ["전남광주통합특별시교육청", "전라남도 광양시", "경기도 부천시"])   # 새 이름의 기관이 없으면 그대로
        kept, n = B.current(rows, ("LCTRE_NM", "EDC_START_DAY", "EDC_START_TIME"))
        self.assertEqual((n, [r["LCTRE_NM"] for r in kept if r["INSTT_NM"] == "전라남도교육청"]), (1, ["나"]))   # 새 이름에 없는 강좌는 남김
        self.assertEqual(B.current([{"X": "1"}]), ([{"X": "1"}], 0))

    def test_facility_without_state_is_told(self):
        f = B.table(FAKE["data/lifelong-facility/latest.csv.gz"])
        more = {**FAKE, "data/lifelong-facility/latest.csv.gz": c(*f, {**f[0], "REG_STTS_SE_NM": " "})}
        self.assertEqual(self.go(lambda r, p: get(r, p) if p.endswith("meta.json") else more[p]), [])
        b = next(x for x in self.read("regions.json")["시군구"] if x["시군구"] == "부천시")
        self.assertEqual((sum(b["평생시설"].values()), b["시설 상태 모름"]), (2, 1))

    def test_same_portal_data_once(self):
        row = lambda st, repo, pk="1", n="가": [n, "", "", st, 1, "", "", f"https://www.data.go.kr/data/{pk}/fileData.do", f"https://github.com/altarry-prog/{repo}/tree/main/x" if repo else ""]  # noqa: E731
        got = B.once([row("받음", "edu-data"), row("받음", "culture-files"), row("주소만", "edu-data", "2"), row("받음", "culture-files", "2"), row("받음", "culture-files", "2", "나")])
        self.assertEqual([(r[8].split("/")[4], r[0]) for r in got], [("edu-data", "가"), ("culture-files", "가"), ("culture-files", "나")])

    def test_abroad_counts_what_is_up(self):
        at = os.path.join(self.root, "data", "world", "x")
        os.makedirs(at)
        with open(os.path.join(at, "catalog.csv"), "wb") as f:
            f.write(c({"id": "a", "상태": "성공", "줄": 5}, {"id": "b", "상태": "목록만", "줄": 90}))
        self.assertEqual(B.abroad(self.root, "x", {"상태": "일부", "표": 2, "목록": 2, "줄": 95}), {"자료": "x", "상태": "일부", "표": 1, "목록": 2, "줄": 5})

    def test_no_coordinates_or_address(self):
        self.go()
        t = json.dumps(self.read("schools/경기도.json"), ensure_ascii=False)
        self.assertIn("가초", t)
        self.assertNotRegex(t, r"37\.1234|원미구 길")

    def test_index_state_and_no_repeat(self):
        for name, rows in [("data/portal/_state.csv", [{"pk": "9", "자료": "유치원 현황", "기관": "가", "갈래": "유치원과 돌봄", "상태": "성공", "건수": 3, "수정일": "", "이용조건": "", "원천": ""}]),
                           ("catalog/edu_catalog.csv", [{"pk": p, "자료": "학교 " + p, "기관": "", "갈래": "학교 기본", "수정일": "", "이용허락범위": "", "원천": ""} for p in ("9", "111", "77")])]:
            p = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(c(*rows))
        self.go()
        rows = {r[0]: r[3] for r in self.read("index.json")["줄"]}
        self.assertIn("https://github.com/altarry-prog/gov-lib-data/tree/main/data/dg/3", [r[8] for r in self.read("index.json")["줄"]])
        self.assertEqual(rows, {"유치원 현황": "받음", "부천시_평생학습 강좌": "받음", "학교 통계": "받음", "학교 77": "아직 안 받음"})

    def test_network_error_keeps_old_and_goes_on(self):
        self.go()
        before = self.read("regions.json")

        def broken(repo, path):
            if "population" in path:
                raise OSError("끊김")
            return get(repo, path)
        os.remove(os.path.join(self.root, "docs/data/index.json"))
        self.assertEqual(self.go(broken, "2026-12-24"), ["지역"])
        self.assertEqual(self.read("regions.json"), before)
        self.assertTrue(self.read("index.json"))

    def test_same_content_not_rewritten(self):
        self.go()
        self.go(day="2026-12-24")
        self.assertEqual(self.read("regions.json")["만든 날"], "2026-12-23")


class Published(unittest.TestCase):
    """올라간 사이트 자료에 전화, 좌표, 이메일이 없는지 본다."""
    def test_clean(self):
        for p in glob.glob(os.path.join(ROOT, "docs", "data", "**", "*.json"), recursive=True):
            with open(p, encoding="utf-8") as f:
                t = f.read()
            self.assertNotRegex(t, r"(?<![\d-])0\d{1,2}-\d{3,4}-\d{4}(?!\d)", p)
            self.assertNotRegex(t, r"[\w.]+@[\w-]+\.\w", p)
            self.assertNotRegex(t, re.compile(r"latitude|longitude|telno|(?<!\d)3[3-8]\.\d{4,}", re.I), p)


if __name__ == "__main__":
    unittest.main()
