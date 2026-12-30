"""통계연보 꼴 엑셀을 풀고 가리는 것(collectors/yearbook.py, hide.py). 값은 모두 지어낸 것."""
import io
import itertools
import json
import os
import random
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "collectors"))
import hide  # noqa: E402
import portal_files as pf  # noqa: E402
import tables  # noqa: E402
import yearbook as y  # noqa: E402

NS = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'


def col(j):
    return (chr(64 + j // 26) if j >= 26 else "") + chr(65 + j % 26)


def book(*sheets):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", "x")
        for n, rows in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{n}.xml", NS + "".join(
                "<row>" + "".join(f'<c r="{col(j)}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for j, v in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1)) + "</sheetData></worksheet>")
    return b.getvalue()


def abroad(level, body):
    """15077328 꼴: 까닭 셋, 나라 셋."""
    return [[level, "", "School"], ["3 - 10. 유 학 현 황"], ["구분", "", "총 계", "", "원인별", "", "", "", "", "", "국가별"],
            ["", "", "", "", "유학", "", "해외이주", "", "파견동행", "", "미국", "", "일본", "", "기타", ""],
            ["", "", "", "", "Studying Abroad", "", "Emigration", "", "Dispatch", "", "USA", "", "Japan", "", "Others", ""],
            ["", ""] + ["계", "여자"] * 7, ["", ""] + ["T", "F"] * 7] + body


def line(name, *v):
    return [name, "X"] + [str(x) if x else "-" for x in v]


GA = (43, 21, 20, 10, 12, 6, 11, 5, 20, 9, 13, 7, 10, 5)
GA1 = (40, 20, 18, 9, 12, 6, 10, 5, 19, 9, 12, 7, 9, 4)
GA2 = tuple(a - b for a, b in zip(GA, GA1))
NA = (57, 29, 30, 15, 15, 8, 12, 6, 30, 16, 15, 8, 12, 5)
SUM = tuple(a + b for a, b in zip(GA, NA))
BODY = [line("총계", *SUM), line("공립", *[a + b for a, b in zip(GA1, NA)]), line("사립", *GA2), line("가시", *GA), line("공립", *GA1), line("사립", *GA2),
        line("나시", *NA), line("공립", *NA)]


def special():
    """3033532 꼴: 표 여섯과 손대지 않을 직위별 표 하나."""
    ks = ["유치원 과정", "초등학교 과정", "중학교 과정", "고등학교 과정", "전공과 과정"]
    sexes = lambda n: ["", ""] + ["계", "여자"] * n  # noqa: E731
    pair = lambda names: [x for n in names for x in (n, "")]  # noqa: E731
    who = [("총계", 1), ("공립", 1), ("동구", 1), ("공립", 1)]
    v = [52, 25, 0, 0, 15, 6, 16, 9, 15, 7, 6, 3]
    one = [["구 분", "", "학 생 수"] + [""] * 11, ["", ""] + pair(["합 계"] + ks), sexes(6)] + [line(n, *v) for n, _ in who]
    age = [["구 분", ""] + pair(["합 계", "만 7세", "만 8세"]), sexes(3)] + [line(n, 52, 25, 47, 23, 5, 2) for n, _ in who]
    kind = [["구 분", ""] + pair(["합 계", "시각장애", "청각장애"]), sexes(3)] + [line(n, 52, 25, 49, 24, 3, 1) for n, _ in who]
    grade = [["구 분", "", "", "", "총 계", "초 등 학 교 과 정", "", "", ""], ["", "", "", "", "", "합 계", "단 식 학 급", "", "복 식 학 급"], ["", "", "", "", "", "", "계", "1학년", ""],
             ["총계", "Total", "학급수", "Classes", "9", "3", "2", "2", "1"], ["", "", "학생수", "Students", "52", "15", "11", "11", "4"],
             ["동구", "Dong-gu", "", "", "52", "15", "11", "11", "4"], ["공립", "Public", "", "", "52", "15", "11", "11", "4"]]
    after = [["구 분", ""] + pair(["고등학교과정 졸업자", "진학자", "취업자", "", "무직자 및 미상"]), ["", "", "", "", "", ""] + pair(["합 계", "공 예", ""]), sexes(5)] + [
        line(n, 20, 10, 4, 1, 3, 2, 3, 2, 13, 7) for n, _ in who]
    move = [["구 분", ""] + pair(["신 규 채 용", "퇴 직", "", "휴 직"]), ["", "", "", ""] + pair(["합 계", "질 병", "합 계"]), sexes(4)] + [
        line(n, 12, 4, 1, 1, 1, 1, 3, 2) for n in ("총계", "공립", "교(원)장", "공립", "동구", "공립")]
    post = [["구 분", ""] + pair(["합 계", "교 장", "교 감"]), sexes(3)] + [line(n, 5, 3, 2, 1, 3, 2) for n, _ in who]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, rows in (("10-1.개황", one), ("10-12.교원 변동 상황", move), ("10-3.연령별 학생수", age), ("10-4.학년별", grade), ("10-5.수용대상별", kind), ("10-6.졸업 후 상황", after), ("10-7.직위별 교원수", post)):
            z.writestr(n + ".xlsx", book(rows))
    return b.getvalue()


def item(pk):
    return {"pk": pk, "유형": "FILE", "갈래": "학교 기본", "자료": "가교육청_학교통계", "기관": "가", "수정일": "2026-12-01", "이용허락범위": "이용허락범위 제한 없음", "확장자": "xlsx",
            "원천": f"https://www.data.go.kr/data/{pk}/fileData.do"}


class Hide(unittest.TestCase):
    def test_no_small_value_can_be_worked_out(self):
        """가로 4, 세로 4 표를 가린 뒤, 보이는 것과 맞는 모든 표를 만들어 보아도 작은 수가 한 값으로 정해지지 않는다."""
        rnd = random.Random(7)
        for _ in range(12):
            v = [[rnd.choice([0, 1, 2, 3, 10, 12]) for _ in range(3)] for _ in range(3)]
            cells = {(i, j): v[i][j] for i in range(3) for j in range(3)}
            cells.update({(i, "계"): sum(v[i]) for i in range(3)})
            cells.update({("계", j): sum(r[j] for r in v) for j in range(3)})
            cells[("계", "계")] = sum(map(sum, v))
            axis = [0, 1, 2, "계"]
            sets = [[(i, j) for j in axis] for i in axis] + [[(i, j) for i in axis] for j in axis]
            out = hide.small(cells, sets)
            self.assertTrue(all(out.get(k) == "<10" for k, n in cells.items() if 0 < n < 10))
            self.assertTrue(all(cells[k] >= 10 for k, s in out.items() if s == "가림"))
            can = {k: set() for k in out}
            inner = [(i, j) for i in range(3) for j in range(3)]
            free = [k for k in inner if k in out]
            for pick in itertools.product(*[range(1, 10) if out[k] == "<10" else range(10, 27) for k in free[:-1]]) if len(free) <= 4 else []:
                t = {**cells, **dict(zip(free, pick))}
                for last in range(1, 10) if free and out[free[-1]] == "<10" else range(10, 27):
                    if free:
                        t[free[-1]] = last
                    for s in sets[:3] + sets[4:7]:
                        t[s[-1]] = sum(t[k] for k in s[:-1])
                    t[("계", "계")] = sum(t[k] for k in inner)
                    if all(t[k] == cells[k] if k not in out else (0 < t[k] < 10 if out[k] == "<10" else t[k] >= 10) for k in cells):
                        for k in out:
                            can[k].add(t[k])
            if free and len(free) <= 4:
                self.assertFalse([k for k, s in out.items() if s == "<10" and len(can[k]) == 1], (cells, out))

    def test_covered_cell_is_known_to_be_ten_or_more(self):
        """계 11 = 공립 10 + 사립 1. '가림' 은 늘 10 이상이라 계까지 보이면 사립이 1 로 나온다. 계도 가려야 한다."""
        out = hide.small({"계": 11, "공립": 10, "사립": 1}, [["공립", "사립", "계"]])
        self.assertEqual(out, {"사립": "<10", "공립": "가림", "계": "가림"})
        out = hide.small({"계": 25, "공립": 20, "사립": 5}, [["공립", "사립", "계"]])
        self.assertEqual(out, {"사립": "<10", "공립": "가림"})   # 1~9 가 다 될 수 있으면 계는 둔다

    def test_ghost_man(self):
        """계 12, 여 11 이면 남 1 이 나오므로 하나를 더 가린다."""
        out = hide.small({"계": 12, "여": 11}, [["여", "남", "계"]], {"남": 1})
        self.assertEqual(sorted(out.values()), ["가림"])


class Yearbook(unittest.TestCase):
    def test_abroad(self):
        b = book(abroad("초등학교", BODY), abroad("중학교", BODY[:3] + abroad("중학교", [])[:7] + BODY[3:]))   # 가운데에 되풀이된 제목 줄
        got, hold, hid = y.fix("15077328", b, [("시트1", []), ("시트2", [])])
        self.assertEqual(hold, {})
        for name, rows in got:
            self.assertEqual((len(rows), list(rows[4])[:7]), (8, ["학교급", "시군", "설립", "합계 계", "합계 여자", "유학 계", "유학 여자"]))
            self.assertEqual((rows[0]["합계 계"], rows[4]["시군"], rows[4]["설립"]), ("100", "가시", "공립"))
            self.assertFalse([(k, v) for r in rows for k, v in r.items() if v.isdigit() and 0 < int(v) < 10])
            self.assertGreater(hid[name], 20)
            self.assertIn("가림", [rows[3]["합계 계"], rows[4]["합계 계"]])   # 43 - 40 = 3(사립)

    def test_not_the_known_shape(self):
        """덧셈이 안 맞거나 글이 섞이거나 제목이 바뀌면 올리지 않는다."""
        bad = [BODY[0][:2] + ["999"] + BODY[0][3:]] + BODY[1:]
        note = [r[:2] + ["많음"] + r[3:] if r[0] == "나시" else r for r in BODY]
        for t in (abroad("초등학교", [BODY[0][:2] + ["50"] + BODY[0][3:]] + BODY[1:]), abroad("초등학교", note), abroad("어느 학교", BODY), [["가"], ["나"]]):
            got, hold, _ = y.fix("15077328", book(t), [("시트1", [{"가": "1"}])])
            self.assertIn("올리지 않음", hold["시트1"])
        left = y.sums(y.fold(y.gyeonggi([("시트1", abroad("초등학교", bad))], "15077328")[1]))[1]   # 합계가 더 크면 '나머지' 를 두고 함께 본다
        self.assertTrue(any(("시군", "나머지") in k for k in left))

    def test_born(self):
        """15077326 꼴: 옆으로 놓인 두 학교급, 시트마다 출생 갈래, 첫 시트에만 모두 더한 (D)."""
        def sheet(title, tag, rows, total=None):
            top = ["구 분", ""] + (["총계(D)", ""] if total else []) + [title, "", "", ""]
            low = ["", ""] + (["", ""] if total else []) + [f"소계({tag})", "", "일본", ""]
            two = lambda r: r + r  # noqa: E731
            head = [["초등학교", "Elem"] + [""] * (len(top) - 2) + ["중학교", "Mid"], two(top), two(low), two(["", ""] + ["계", "여자"] * (3 if total else 2))]
            return head + [two(line(n, *((*total, *v) if total else v))) for n, v in rows]
        rows = [(n, (30, 14, 30, 14)) for n in ("총계", "가시", "공립")]
        b = book(sheet("국제결혼가정의 국내출생 자녀", "A", rows, (54, 26)), sheet("국제결혼가정의 중도입국 자녀", "B", [(n, (3, 2, 3, 2)) for n, _ in rows]),
                 sheet("외국인가정 자녀", "C", [(n, (21, 10, 21, 10)) for n, _ in rows]))
        got, hold, _ = y.fix("15077326", b, [(f"시트{i}", []) for i in (1, 2, 3)])
        self.assertEqual(hold, {})
        self.assertEqual([(r["학교급"], r["출생 갈래"]) for r in got[0][1]][::3], [("초등학교", "국내출생"), ("중학교", "국내출생")])
        self.assertEqual(set(got[1][1][0].values()), {"중도입국", "초등학교", "총계", "계", "<10"})
        r = {g[1][0]["출생 갈래"]: g[1][0]["합계 계"] for g in got}
        self.assertTrue("가림" in (got[0][1][0]["전체 계"], r["국내출생"], r["외국인가정"]))   # 54 - 30 - 21 = 3

    def test_special_schools(self):
        """학생 표와 까닭별 교원 수는 가리고, 직위별 교원 수는 그대로 둔다. 표 사이로 같은 칸은 같이 가린다."""
        raw = special()
        got, hold, hid = y.fix("3033532", raw, tables.read(raw)[0])
        self.assertEqual((hold, len(got)), ({}, 7))
        for name, rows in got[:6]:
            for r in rows:
                for k, v in r.items():
                    if r.get("단위") != "학급수":
                        self.assertFalse(v.isdigit() and 0 < int(v) < 10, (name, k, v))
        t = dict(got)
        self.assertEqual(t["10-4.학년별.xlsx 시트1"][0]["초등학교과정 > 복식학급 > 계"], "1")       # 학급수는 사람 수가 아니다
        self.assertEqual(t["10-12.교원 변동 상황.xlsx 시트1"][0]["퇴직 > 질병 > 계"], "<10")
        self.assertIn("2", [str(v) for r in got[6][1] for v in r.values()])
        self.assertEqual(got[6], tables.read(raw)[0][6])

    def test_only_known_tables(self):
        """압축의 차례가 바뀌거나 다른 학교급 표가 앞에 서른 개 넘게 있어도, 정한 표만 모두 푼다."""
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for i in range(1, 35):
                z.writestr(f"4-{i}.교원 변동 상황.xlsx", book([["구", "수"], ["가구", "1"]]))
            with zipfile.ZipFile(io.BytesIO(special())) as s:
                for n in reversed(s.namelist()):
                    z.writestr(n, s.read(n))
        got = tables.read(b.getvalue(), "", y.ONLY["3033532"])[0]
        self.assertEqual({n.split(".")[0] for n, _ in got}, {"10-1", "10-3", "10-4", "10-5", "10-6", "10-7", "10-12"})
        self.assertEqual(y.fix("3033532", b.getvalue(), got)[1], {})

    def test_unknown_row_holds(self):
        """구 아래에 학교 이름 줄이 생기면 덧셈 관계를 모르므로 올리지 않는다."""
        t = [["구 분", "", "합 계", "", "만 7세", ""], ["", "", "계", "여자", "계", "여자"], line("총계", 20, 10, 20, 10), line("가나학교", 20, 10, 20, 10)]
        with self.assertRaises(y.Odd):
            y.daegu([("10-3.연령별.xlsx 시트1", t)], "3033532")

    def test_missing_table_holds_all(self):
        raw = special()
        got, hold, _ = y.fix("3033532", raw, tables.read(raw)[0][1:])
        self.assertEqual(len(hold), 5)

    def test_through_collector(self):
        """받는 길 끝까지: 아는 꼴이면 가린 표가, 아니면 까닭만 남는다."""
        keep = pf.fetch.portal_file
        try:
            with tempfile.TemporaryDirectory() as d:
                for body, want in ((BODY, "성공"), (BODY + [line("다시", *NA)], "정리본 없음")):
                    pf.fetch.portal_file = lambda *a, **k: (book(abroad("초등학교", body)), "")
                    st = pf.one(item("15077328"), d, lambda *a, **k: b"", "2026-12-30")
                    self.assertEqual(st["상태"], want, st)
                    with open(os.path.join(d, "15077328", "meta.json"), encoding="utf-8") as f:
                        part = json.load(f)["표"][0]
                    self.assertEqual("파일" in part, want == "성공")
                    self.assertEqual(part["가린 칸"] > 0, want == "성공")
        finally:
            pf.fetch.portal_file = keep


if __name__ == "__main__":
    unittest.main()
