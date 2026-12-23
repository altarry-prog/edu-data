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
        ["culture-files", "data/2", "부천시_공원", "https://www.data.go.kr/data/112/fileData.do", "", "", "성공", 5]]}).encode(),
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
        self.assertEqual(rows, {"유치원 현황": "받음", "부천시_평생학습 강좌": "받음", "학교 77": "아직 안 받음"})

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
