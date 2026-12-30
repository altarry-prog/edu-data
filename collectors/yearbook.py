"""통계연보 꼴 엑셀(시군이나 구 × 나라, 까닭, 나이)을 풀고 작은 사람 수를 되짚을 수 없게 가린다.

한 시트에 표가 옆으로 여러 개 놓이고, 합계가 가로, 세로, 시트 사이로 얽혀 있어 칸만 따로 가리면 빼기로 되살아난다.
칸마다 '무엇을 센 것인지'(열쇠: {("시군", "부천시"), ("나라", "일본"), ("성", "여")})를 붙이고, 열쇠에서 하나를 뺀 것이 그 합계라는 것을 써서 덧셈 묶음을 만든다.
제목이나 덧셈이 아는 꼴과 다르면 Odd 를 내고, 부르는 쪽은 그 자료를 올리지 않는다.
"""
import collections
import io
import re
import zipfile

import hide
import tables

HAN = re.compile(r"[가-힣]")
NUM = re.compile(r"-|\d[\d,]*")
EST = ("국립", "공립", "사립")
UNIT = ("학급수", "학생수")
ALL = ("계", "총계", "합계", "소계")
BORN = (("국내출생", "국내출생"), ("중도입국", "중도입국"), ("외국인가정", "외국인가정"))
LEVEL = ("초등학교", "중학교", "고등학교", "기타학교")
WHY = ("유학", "자비유학", "해외이주", "파견동행")


class Odd(ValueError):
    """아는 꼴이 아니다."""


def flat(s):
    return re.sub(r"\s+", "", str(s))


def count(s):
    s = flat(s)
    if not NUM.fullmatch(s):
        raise Odd(f"수가 아닌 칸: {HAN.sub('가', s)[:12]}")
    return 0 if s == "-" else int(s.replace(",", ""))


def is_body(r):
    """이름 뒤로 수나 '-' 가 이어지는 줄. 쪽이 넘어가며 되풀이된 제목 줄은 아니다."""
    full = [flat(c) for c in r if flat(c)]
    n = sum(bool(NUM.fullmatch(c)) for c in full)
    return n >= 3 and len(full) - n <= max(4, n * 0.2) and any(HAN.search(c) for c in full if not NUM.fullmatch(c))


def panels(t):
    """옆으로 놓인 표들. 값 줄의 첫 이름 칸('총계', '소계')이 다시 나오는 자리에서 가른다."""
    at = next((i for i, r in enumerate(t) if flat(r[0] if r else "") in ALL and is_body(r)), None)
    if at is None:
        raise Odd("값이 시작하는 줄을 못 찾음")
    w = max(map(len, t))
    t = [list(r) + [""] * (w - len(r)) for r in t]
    start = [j for j, c in enumerate(t[at]) if flat(c) in ALL] + [w]
    return [[r[a:b] for r in t] for a, b in zip(start, start[1:])], at


def heads(t, at):
    """칸마다 제목 조각들(한글 줄만, 합친 칸은 채움). 이름 칸은 빈 목록."""
    rows = [r for r in t[:at] if len([c for c in r if HAN.search(str(c))]) > 1 and not any(re.match(r"[※(]|주\s*:", flat(c)) for c in r)]
    if not rows:
        raise Odd("제목 줄 없음")
    return [[flat(x) for x in p.split(" > ") if HAN.search(x)] for p in tables.stack([[c if HAN.search(str(c)) else "" for c in r] for r in rows])]


def rows_of(t, at):
    return [r for r in t[at:] if is_body(r)]


def fold(cells):
    """[(열쇠, 수)] → {열쇠: 수}. 같은 열쇠가 다른 수면 잘못 푼 것이다."""
    out = {}
    for k, v in cells:
        if out.setdefault(k, v) != v:
            raise Odd(f"같은 칸의 수가 다름: {'/'.join(sorted(d for d, _ in k))}")
    return out


def sums(cells):
    """덧셈 묶음과 유령 칸(남 = 계 - 여, 나머지 = 합계 - 보이는 것)."""
    val, ghost = dict(cells), {}
    for k, v in cells.items():
        if ("성", "여") in k:
            all_ = k - {("성", "여")}
            if all_ not in cells or cells[all_] < v:
                raise Odd("여자 수가 계보다 많거나 계가 없음")
            ghost[all_ | {("성", "남")}] = cells[all_] - v
    val.update(ghost)
    by = collections.defaultdict(list)
    for k in val:
        for d in k:
            if k - {d} in val:
                by[(k - {d}, d[0])].append(k)
    sets = []
    for (total, dim), part in by.items():
        left = val[total] - sum(val[k] for k in part)
        if left < 0:
            raise Odd(f"{dim} 합이 합계보다 {-left} 많음({'/'.join(sorted(d for d, _ in total)) or '총계'})")
        if left:
            r = total | {(dim, "나머지")}
            ghost[r] = left
            part = part + [r]
        sets.append(part + [total])
    return sets, ghost


def seal(cells):
    """{열쇠: 수} → {열쇠: 보일 글}."""
    sets, ghost = sums(cells)
    out = hide.small(cells, sets, ghost)
    return {k: out.get(k, str(v)) for k, v in cells.items()}


def key(*pairs):
    return frozenset(p for p in pairs if p and p[1])


def lines(t, at):
    """표 하나를 [(이름, 설립, 단위, [(칸 제목 조각들, 값)])] 으로. 설립 줄은 바로 위 시군이나 구에 딸린다."""
    head, body, out, name = heads(t, at), rows_of(t, at), [], ""
    first = next((j for j in range(len(head)) if sum(bool(NUM.fullmatch(flat(r[j]))) for r in body) > len(body) / 2), None)
    if first is None:
        raise Odd("값 칸을 못 찾음")
    for r in body:
        lab = [flat(c) for c in r[:first] if HAN.search(str(c))]
        unit = next((x for x in lab if x in UNIT), "")
        lab = [x for x in lab if x not in UNIT]
        est = lab[0] if lab and lab[0] in EST else ""
        if lab and not est:
            name = "" if lab[0] in ALL else lab[0]
        out.append((name, est, unit, [(head[j], r[j]) for j in range(first, len(head)) if head[j] and flat(r[j])]))
    return out


def split(path):
    """(제목 조각들에서 계와 성을 뗀 것, 성)."""
    sex = "여" if path[-1] in ("여", "여자") else ""
    return [x for x in path[:-1] + ([] if sex else path[-1:]) if x not in ALL], sex


def gyeonggi(sheets, pk):
    """15077326(출생 갈래 × 학교급 × 시군 × 나라)과 15077328(학교급 × 시군 × 까닭이나 나라). 줄마다 갈래, 학교급, 시군, 설립."""
    got, cells = [], []
    for name, t in sheets:
        ps, at = panels(t)
        born = next((v for k, v in BORN if any(k in flat(c) for r in t[:at] for c in r)), "")
        for p in ps:
            level = next((x for r in p[:at] for x in LEVEL if any(x in flat(c) for c in r)), "")
            if not level or bool(born) != (pk == "15077326"):
                raise Odd("학교급이나 출생 갈래를 못 찾음")
            for city, est, _, vals in lines(p, at):
                row = []
                for path, v in vals:
                    mid, sex = split(path)
                    all_born = bool(mid) and mid[0].startswith("총계")   # (D) = (A) + (B) + (C)
                    mid = [x for x in mid if not re.match(r"(?:총|소|합)계|(?:원인|국가)별$", x) and not any(k in x for k, _ in BORN)]
                    if len(mid) > 1:
                        raise Odd("칸 제목이 여러 겹")
                    what = mid[0] if mid else ""
                    k = key(("무엇", pk), ("급", level), ("시군", city), ("설립", est), ("출생", "" if all_born else born), ("성", sex),
                            ("까닭" if what in WHY else "나라", what))
                    row.append((f"{'전체' if all_born and born else what or '합계'} {'여자' if sex else '계'}", k))
                    cells.append((k, count(v)))
                got.append((name, {**({"출생 갈래": born} if born else {}), "학교급": level, "시군": city or "총계", "설립": est or "계"}, row))
    return got, cells


def daegu_row(no, name):
    """특수학교 표의 줄 이름 → 열쇠 짝."""
    if not name:
        return None
    for dim, pat in (("과정", r"(?:유치원|초등학교|중학교|고등학교|전공과)과정"), ("장애", r".+장애"), ("구", r"[가-힣]{1,4}[구군]")):
        if re.fullmatch(pat, name):
            return dim, name
    if no == "10-12" and re.search(r"교\(?원?\)?[장감]$|교사", name):
        return "직위", name
    raise Odd(f"모르는 줄 이름: {name[:20]}")   # 학교 이름처럼 구에 딸린 줄이면 덧셈 관계를 모르고 가리게 된다


def daegu_col(no, mid):
    """표 번호와 제목 조각들(계와 성은 뗀 것) → 열쇠 짝들. 사람 수가 아니면 None."""
    one = lambda dim: [(dim, mid[0] if mid else "")]   # noqa: E731
    if no in ("10-1", "11-1"):     # 개황: 학생 수만
        if not mid or mid[0] != "학생수":
            return None
        return [("무엇", "학생" if no == "10-1" else "각종학교 학생"), ("과정", mid[1] if len(mid) > 1 else "")]
    if no == "10-3":
        return [("무엇", "학생")] + one("나이")
    if no == "10-5":
        return [("무엇", "학생")] + one("장애")
    if no == "10-4":     # 과정 > 단식, 복식 학급 > 학년
        rest = [x for x in mid if not x.endswith("과정")]
        return [("무엇", "학생"), ("과정", next((x for x in mid if x.endswith("과정")), "")),
                ("학급", next((x for x in rest if x.endswith("학급")), "")), ("학년", next((x for x in rest if x.endswith("학년")), ""))]
    if no == "10-6":     # 졸업자 = 진학 + 취업(직종) + …
        if not mid or mid[0].endswith("졸업자"):
            return [("무엇", "졸업")]
        return [("무엇", "졸업"), ("뒤", mid[0]), ("직종", mid[1] if len(mid) > 1 else "")]
    if no == "10-12":    # 교원 변동: 갈래 > 까닭
        return [("무엇", "교원 변동 " + (mid[0] if mid else "")), ("까닭", mid[1] if len(mid) > 1 else "")]
    raise Odd("모르는 표")


def daegu(sheets, pk):
    got, cells = [], []
    for name, t in sheets:
        no = re.match(r"\d+-\d+", name)[0]
        ps, at = panels(t)
        if len(ps) != 1:
            raise Odd("옆으로 놓인 표가 여럿")
        for who, est, unit, vals in lines(ps[0], at):
            row = []
            for path, v in vals:
                mid, sex = split(path)
                dims = None if unit == "학급수" else daegu_col(no, mid)
                k = None if dims is None else key(*dims, daegu_row(no, who), ("설립", est), ("성", sex))
                row.append((" > ".join(mid + ["여자" if sex else "계"]), k if k else v))
                if k:
                    cells.append((k, count(v)))
            got.append((name, {"구분": who or "총계", "설립": est or "계", **({"단위": unit or "학생수"} if no == "10-4" else {})}, row))
    if {n.split(".")[0] for n, _ in sheets} - {n.split(".")[0] for n, _, row in got if any(isinstance(k, frozenset) for _, k in row)}:
        raise Odd("사람 수 칸을 하나도 못 찾은 표가 있음")
    return got, cells


FIX = {"15077326": gyeonggi, "15077328": gyeonggi, "3033532": daegu}
WANT = re.compile(r"(?:11-1|10-1|10-3|10-4|10-5|10-6|10-12)\.")   # 3033532 에서 사람 수가 구나 장애 갈래로 나뉜 표
# 3033532 는 학교급마다 같은 꼴의 표가 든 큰 압축이고 해마다 차례가 바뀐다. 열어 보고 정한 표(특수학교 전부, 각종학교 개황과 시설)만 푼다.
# 나머지에는 까닭별 교원 수나 작은 학생 수가 있을 수 있어, 볼 때까지 올리지 않는다.
ONLY = {"3033532": re.compile(r"(?:10-(?:[1-9]|1\d|20)|11-(?:1|10|11|12|13))\.")}
NOTE = "작은 수를 되짚을 수 없게 가리는 법을 못 대어 올리지 않음(collectors/yearbook.py): "


def grids(b):
    """[(tables.read 와 같은 이름, 격자)]."""
    z = zipfile.ZipFile(io.BytesIO(b))
    if "xl/workbook.xml" in z.namelist():
        return tables._xlsx(z)
    out = []
    for i in z.infolist():
        name = tables.zip_name(i).rsplit("/", 1)[-1]
        if name.lower().endswith(".xlsx") and WANT.match(name):
            out += [(f"{name} {n}", t) for n, t in tables._xlsx(zipfile.ZipFile(io.BytesIO(z.read(i))))]
    return [(n, t) for n, t in out if t]


def fix(pk, b, got):
    """(표 목록, {표 이름: 올리지 않는 까닭}, {표 이름: 가린 칸 수}). 통계연보 꼴이 아니면 그대로 돌려준다."""
    if pk not in FIX:
        return got, {}, {}
    names = [n for n, _ in got if pk != "3033532" or WANT.match(n)]
    try:
        if pk == "3033532" and len({n.split(".")[0] for n in names} - {"11-1"}) != 6:   # 하나라도 이름이 바뀌었으면 어느 표가 빠졌는지 모른다
            raise Odd("표 여섯이 다 있지 않음")
        sheets = [(n, t) for n, t in grids(b) if n in names]
        rows, cells = FIX[pk](sheets, pk)
        show = seal(fold(cells))
    except (ValueError, IndexError, KeyError, TypeError) as e:
        return got, {n: NOTE + str(e) for n, _ in got} if pk != "3033532" else {n: NOTE + str(e) for n in names}, {}
    new, hid = collections.OrderedDict((n, []) for n in names), collections.Counter()
    for name, lab, row in rows:
        vals = [(c, show[k] if isinstance(k, frozenset) else k) for c, k in row]
        if len(dict(vals)) != len(vals):
            return got, {n: NOTE + "칸 이름이 겹침" for n in names}, {}
        hid[name] += sum(v in (hide.LOW, hide.HID) for _, v in vals)
        new[name].append({**lab, **dict(vals)})
    return [(n, new.get(n, r)) for n, r in got], {}, hid
