import csv
import gzip
import io
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "collectors"))
import clean  # noqa: E402
import shares  # noqa: E402
import world  # noqa: E402


def rows_of(z):
    return list(csv.reader(io.StringIO(gzip.decompress(z).decode(), newline="")))


def table(head, rows):
    return "\n".join([",".join(head), *(",".join(map(str, r)) for r in rows)]).encode() + b"\n"


class Shares(unittest.TestCase):
    def setUp(self):
        self.r = random.Random(3)

    def go(self, head, rows, last, told=None, alt=()):
        return rows_of(world.tidy(table(head, [*rows, *last]), ",", True, alt, not alt, told=told)[0])[-len(last):]

    def test_figure(self):
        self.assertEqual([shares.figure(v) for v in ("83,90%", "17 ", "1,944", "가림", "")], [(83.9, 0.01), (17.0, 1.0), None, None, None])

    def exams(self, n=60):
        out = []
        for i in range(n):
            p = self.r.randint(20, 200)
            a = self.r.randint(10, p - 1)
            out.append([f"E{i}", p, a, round(100 * a / p, 1)])
        return out

    def test_part_or_whole_hidden(self):
        """합격자나 응시자 한쪽을 가렸으면 합격률도 가린다. 다 보이는 줄은 둔다."""
        got = self.go(["etablissement", "presents", "admis", "taux_reussite"], self.exams(), [["A", 40, 7, 17.5], ["B", 40, 30, 75.0], ["C", 7, 6, 85.7]])
        self.assertEqual(got, [["A", "40", "<10", "가림"], ["B", "40", "30", "75.0"], ["C", "<10", "<10", "가림"]])   # 85.7% 는 7명 가운데 6명뿐

    def test_ratio_that_fixes_nothing_stays(self):
        """둘 다 가렸고 여러 값이 맞으면(1/2, 2/4 ...) 비율은 둔다."""
        got = self.go(["etablissement", "presents", "admis", "taux_reussite"], self.exams(), [["A", 8, 4, 50.0], ["B", 9, 9, 100.0]])
        self.assertEqual([x[3] for x in got], ["50.0", "100.0"])

    def test_top_not_in_table(self):
        """분자가 표에 없어도 단계별 비율을 겹치면 학생 수가 나온다(12.5% 와 25% 면 8명)."""
        rows = []
        for i in range(80):
            n = self.r.randint(10, 90)
            a = self.r.randint(1, n - 2)
            b = self.r.randint(1, n - a)
            rows.append([f"E{i}", n, round(100 * a / n, 1), round(100 * b / n, 1), self.r.randint(180, 300)])
        got = self.go(["uai_etablissement", "effectif", "groupe_1", "groupe_2", "score_moyen"], rows, [["A", 8, 12.5, 25.0, 240], ["B", 80, 12.5, 25.0, 240]])
        self.assertEqual(got, [["A", "<10", "가림", "가림", "240"], ["B", "80", "12.5", "25.0", "240"]])

    def test_sum_of_grades(self):
        """언급률 × 응시자 = 등급별 합격자의 합. 가린 등급이 한 값으로 나오는 줄만 언급률을 가린다."""
        rows = []
        for i in range(80):
            x = [self.r.randint(10, 40) for _ in range(3)]
            p = sum(x) + self.r.randint(5, 30)
            rows.append([f"E{i}", p, *x, round(100 * sum(x) / p, 2)])
        head = ["etablissement", "nb_candidats", "nb_mentions_ab", "nb_mentions_b", "nb_mentions_tb", "taux_men"]
        got = self.go(head, rows, [["A", 100, 30, 1, 1, 32.0], ["B", 100, 30, 3, 4, 37.0]])
        self.assertEqual(got, [["A", "100", "30", "<10", "<10", "가림"], ["B", "100", "30", "<10", "<10", "37.0"]])

    def test_rate_from_another_table(self):
        """분모가 다른 표에 있으면 적어 둔 비율을 가린다(대만 학과별 외국 학생)."""
        zh = world.CHINESE["taiwan"]
        told = {"함께": ["在學比率(%)"]}
        got = self.go(["學校名稱", "外國學生小計", "在學比率(%)"], [["某大學", 30 + i, 3.5] for i in range(20)], [["某大學", 3, 1.94], ["某大學", 0, "0.00"], ["某大學", 20, 13.33]], told, zh)
        self.assertEqual(got, [["某大學", "<10", "가림"], ["某大學", "0", "0.00"], ["某大學", "20", "13.33"]])

    def test_listed_groups(self):
        """적어 둔 덧셈과 빼면 나오는 불합격 수."""
        told = {"칸": ["participants", "certifies"], "묶음": [["certifies", "!불합격", "participants"]]}
        got = self.go(["uai", "participants", "certifies"], [[i, 50, 50] for i in range(5)], [["A", 92, 88], ["B", 92, 70], ["C", 92, 92]], told)
        self.assertEqual(got, [["A", "92", "가림"], ["B", "92", "70"], ["C", "92", "92"]])

    def test_listed_column_gone(self):
        """적어 둔 칸이 원천에서 사라지면 가리지 못한 채 올리지 않는다."""
        with self.assertRaises(RuntimeError):
            world.tidy(table(["uai", "b"], [["A", 1]]), ",", True, (), True, told={"칸": ["certifies"]})
        z, _, gone, _ = world.tidy(table(["uai", "b", "total"], [["A", 1, 2]]), ",", True, (), True, told={"뺄 칸": ["total"]})
        self.assertEqual((rows_of(z)[0], gone), (["uai", "b"], ["total"]))

    def test_twice_is_same(self):
        """한 번 거른 표를 다시 걸러도 그대로다."""
        b = table(["etablissement", "presents", "admis", "taux_reussite"], [*self.exams(), ["A", 40, 7, 17.5], ["C", 7, 6, 85.7]])
        once = gzip.decompress(world.tidy(b, ",", True, (), True)[0])
        self.assertEqual(gzip.decompress(world.tidy(once, ",", True, (), True)[0]), once)

    def test_clashing_sums(self):
        """우연히 맞아 잘못 찾은 덧셈(영어 1 + 영어 2 = 합계)이 진짜 덧셈과 어긋나도 진짜 덧셈의 1~9 를 지킨다."""
        r = {"영1": "7", "스1": "10", "영2": "8", "스2": "9", "계": "17"}
        rule = {"칸": list(r), "묶음": [["영1", "영2", "계"], ["영1", "스1", "계"], ["영2", "스2", "계"]]}
        got = clean.mask_listed([r], rule)[0][0]
        self.assertEqual((got["영1"], got["스1"]), ("<10", "가림"))

    def test_file(self):
        """적어 둔 해외 표는 이름이 '원천/표 id' 이고, 쓰는 말이 정해져 있다."""
        with open(os.path.join(world.ROOT, "catalog", "kid_cols.json"), encoding="utf-8") as f:
            d = json.load(f)["world"]
        for k, v in d.items():
            self.assertIn(k.split("/")[0], world.SOURCES)
            self.assertTrue(v["까닭"])
            self.assertLessEqual(set(v), {"까닭", "칸", "묶음", "함께", "뺄 칸"})
        self.assertEqual(world.listed("taiwan", "26208_0")["함께"], ["外國學生數之在學比率(%)"])
        self.assertEqual(world.listed("taiwan", "없는 표"), {})
        self.assertEqual(clean.LOW, "<10")


if __name__ == "__main__":
    unittest.main()
