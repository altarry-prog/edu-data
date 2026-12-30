"""받은 파일을 표로 푼다(CSV, XLSX, 그 둘이 든 ZIP). 바깥 꾸러미 없이."""
import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
MAX_UNZIP = 300 * 1024 * 1024   # 압축을 풀었을 때 크기 한도(압축 폭탄 막기)
csv.field_size_limit(10 ** 8)


def decode(b):
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return b.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return b.decode("cp949", "replace")


def _xlsx(z):
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(NS + "si")]
    names = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
    out = []
    for i, n in enumerate(names[:20]):
        rows = []
        for row in ET.fromstring(z.read(n)).iter(NS + "row"):
            cells = {}
            for c in row.findall(NS + "c"):
                col = 0
                for ch in re.match(r"[A-Z]*", c.get("r", "A"))[0] or "A":
                    col = col * 26 + ord(ch) - 64
                v, t = c.find(NS + "v"), c.get("t")
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else ""
                cells[col - 1] = (val or "").strip()
            if cells:
                rows.append([cells.get(j, "") for j in range(max(cells) + 1)])
        out.append((f"시트{i + 1}", rows))
    return out


_NUM = re.compile(r"-?[\d,]*\d(?:\.\d+)?%?")
_NOTE = re.compile(r"[※▶*]|\(?\s*(?:단위|기준일|작성\s*기준)")
_YEAR = re.compile(r"(?:19|20)\d\d")


def data_like(r):
    """제목이 아니라 값이 든 줄인가. 숫자 칸이 셋을 넘고 찬 칸의 4분의 1 이상이면 그렇다(연도와 1, 2, 3 같은 차례는 제목일 수 있다)."""
    full = [str(c).strip() for c in r if str(c).strip()]
    n = [c for c in full if _NUM.fullmatch(c) and not _YEAR.fullmatch(c)]
    return len(n) >= 3 and len(n) * 4 >= len(full) and n != [str(i) for i in range(int(n[0]) if n[0].isdigit() else 0, (int(n[0]) if n[0].isdigit() else 0) + len(n))]


def stack(heads):
    """여러 줄로 된 제목을 칸마다 한 줄로: ['학생수', '', ''] 과 ['계', '남', '여'] → '학생수 > 계', '학생수 > 남', '학생수 > 여'. 가로로 합친 칸은 오른쪽으로 채운다."""
    w = max(len(r) for r in heads)
    heads = [[re.sub(r"\s+", " ", str(c)).strip() for c in r] + [""] * (w - len(r)) for r in heads]
    out = [[] for _ in range(w)]
    for i, r in enumerate(heads):
        last = ""
        for j, c in enumerate(r):
            if c:
                last = c
            elif any(x[j] for x in heads[:i]) or not any(x[j] for x in heads[i + 1:]):   # 위에서 새 제목이 시작했거나 아래에 제목이 없으면 합친 칸이 아니다
                last = ""
            if (c or last) and (c or last) not in out[j]:
                out[j].append(c or last)
    return [" > ".join(x) for x in out]


def covers(above, low):
    """고른 제목 줄의 앞 칸들이 비었고 윗줄에 그 제목이 있는가."""
    gap = [j for j, c in enumerate(low) if not str(c).strip()]
    return bool(gap) and gap[0] == 0 and all(any(j < len(r) and str(r[j]).strip() for r in above) for j in gap[:2])


def under(top, low, more=False):
    """low 가 top 의 합친 칸 아래에 놓인 둘째 제목 줄인가. 글자뿐이고, 앞 칸이 비었고, top 의 빈칸이나 그 바로 앞 칸 아래에만 있다.
    둘째 제목 줄을 이미 찾았으면(more) 셋째부터는 자리를 덜 따진다."""
    cell = lambda r, j: str(r[j]).strip() if j < len(r) else ""  # noqa: E731
    on = [j for j in range(len(low)) if cell(low, j)]
    return (len(on) >= 2 and not cell(low, 0) and not any(_NUM.fullmatch(cell(low, j)) for j in on)
            and any(not cell(top, j) for j in on) and (more or all(not cell(top, j) or not cell(top, j + 1) for j in on)))


def to_dicts(t):
    """제목 줄(앞 6줄 가운데 가장 많이 찬 첫 줄)을 찾아 줄마다 사전으로. 고른 줄이 값이면 그 위의 여러 줄 제목을 합쳐 쓴다."""
    if len(t) < 2:
        return []
    fill = [sum(1 for c in r if str(c).strip()) for r in t[:6]]
    h = next(i for i, f in enumerate(fill) if f >= max(fill) * 0.8)
    head, body = t[h], h + 1
    above = [r for r, f in zip(t[:h], fill) if f > 1 and not any(_NOTE.match(str(c).strip()) for c in r)]   # 한 칸만 찬 줄은 표 이름이다
    if any(data_like(r) for r in above):
        above = []
    if above and data_like(t[h]):
        names = stack(above)
        if sum(map(bool, names)) >= fill[h] * 0.8:   # 값이 든 칸의 이름이 거의 다 위에 있을 때만
            head, body = names, h
    elif not data_like(t[h]):
        heads = above + [t[h]] if above and covers(above, t[h]) else [t[h]]   # 마지막 제목 줄만 골라 윗줄의 '학생수' 를 잃는 꼴
        low = 0
        for k in range(h + 1, min(h + 6, len(t) - 1)):   # 첫 줄이 다 찬 것처럼 보여도 '학생변동' 아래에 '전출', '전입' 이 한 줄 더 있는 꼴
            if not any(str(c).strip() for c in t[k]):
                continue
            if not under(t[h], t[k], low > 0):
                break
            heads.append(t[k])
            low += 1
            body = k + 1
        if len(heads) > 1:
            head = stack(heads)
    if sum(1 for c in head if str(c).strip()) == 1:   # 표 이름 줄이 뽑혔으면 아래 줄의 칸을 버리지 않는다
        head = list(head) + [""] * (max(map(len, t)) - len(head))
    cols, seen = [], {}
    for j, c in enumerate(head):
        c = re.sub(r"\s+", " ", str(c)).strip().lstrip("\ufeff") or f"칸{j + 1}"
        seen[c] = seen.get(c, 0) + 1
        cols.append(c if seen[c] == 1 else f"{c}_{seen[c]}")
    return [dict(zip(cols, r + [""] * (len(cols) - len(r)))) for r in t[body:] if any(str(c).strip() for c in r)]


def rehead(rows):
    """이미 올린 표(줄 사전)의 첫 몇 줄이 나머지 제목이면 제목을 합쳐 다시 읽는다. 아니면 그대로 돌려준다."""
    if len(rows) < 2:
        return rows
    cols = list(rows[0])
    top = ["" if re.fullmatch(r"칸\d+", c) else re.sub(r"_\d+$", "", c) for c in cols]
    new = to_dicts([top] + [[r.get(c) or "" for c in cols] for r in rows])
    return new if new and len(new) < len(rows) and any(" > " in c for c in set(new[0]) - set(cols)) else rows


def unquote(t):
    """줄 전체가 따옴표로 묶여 한 칸으로 읽힌 CSV 를 줄마다 한 번 더 푼다. 풀어도 칸 수가 맞지 않으면 그대로 둔다."""
    if len(t) < 2 or len(t[0]) != 1 or t[0][0].count(",") < 2 or sum(len(r) == 1 for r in t) < len(t) * 0.9:
        return t
    got = [next(csv.reader(io.StringIO(r[0], newline="")), []) if len(r) == 1 else r for r in t]
    n = len(got[0])
    return got if sum(abs(len(r) - n) <= 1 for r in got) >= len(got) * 0.8 else t


def is_text(b):
    """이름표는 xlsx 인데 속은 CSV 인 파일이 있다. 0 바이트가 없고 글자로 풀리면 글이다."""
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return True
    if not b.strip() or b"\0" in b or b.lstrip()[:1] in (b"<", b"{", b"["):
        return False
    for enc in ("utf-8-sig", "cp949"):
        try:
            b.decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


def delimiter(t):
    """쉼표인지 탭인지. 따옴표 안의 글(탭으로 들여 쓴 본문)은 세지 않는다."""
    t = re.sub(r'"[^"]*(?:"|$)', "", t[:20000])[:2000]
    return "\t" if t.count("\t") > t.count(",") else ","


def zip_name(i):
    """압축 속 파일 이름. 옛 압축은 cp949 로 적혀 있다. 파이썬 판에 따라 이미 풀려서 오기도 한다."""
    return i.filename if i.flag_bits & 0x800 or re.search(r"[가-힣]", i.filename) else i.filename.encode("cp437", "replace").decode("cp949", "replace")


def read(b, ext="", pick=None):
    """[(이름, [줄 사전])], 비고. 표로 못 풀면 빈 목록. pick 이 있으면 압축 속에서 그 규칙에 맞는 파일만 푼다."""
    if b[:4] == b"%PDF":
        return [], "pdf"
    if b[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return [], "옛 xls 또는 hwp"
    if b[:2] != b"PK":
        if ext and ext not in ("csv", "txt", "tsv") and not (ext in ("xlsx", "xls") and is_text(b)):
            return [], ext
        t = decode(b)
        rows = to_dicts(unquote(list(csv.reader(io.StringIO(t, newline=""), delimiter=delimiter(t)))))
        return ([("표", rows)] if rows else []), "" if rows else "줄 없음"
    z = zipfile.ZipFile(io.BytesIO(b))
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIP:
        return [], "압축을 풀면 너무 큼"
    if "xl/workbook.xml" in z.namelist():
        got = [(n, rehead(to_dicts(t))) for n, t in _xlsx(z)]   # 제목 위에 안내 글과 빈 줄이 길면 한 번으로는 제목을 못 찾는다
    else:
        got = []
        for i in z.infolist():
            name = zip_name(i)
            if re.search(r"\.(csv|xlsx)$", name, re.I) and len(got) < 30 and (not pick or pick.match(name.rsplit("/", 1)[-1])):
                sub, _ = read(z.read(i), name.rsplit(".", 1)[-1].lower())
                got += [(f"{name.rsplit('/', 1)[-1]} {n}", r) for n, r in sub]
    got = [(n, r) for n, r in got if r]
    return got, "" if got else "압축 속에 표 없음"
