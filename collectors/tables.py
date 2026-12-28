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


def to_dicts(t):
    """제목 줄(앞 6줄 가운데 가장 많이 찬 첫 줄)을 찾아 줄마다 사전으로."""
    if len(t) < 2:
        return []
    fill = [sum(1 for c in r if str(c).strip()) for r in t[:6]]
    h = next(i for i, f in enumerate(fill) if f >= max(fill) * 0.8)
    cols, seen = [], {}
    for j, c in enumerate(t[h]):
        c = re.sub(r"\s+", " ", str(c)).strip().lstrip("\ufeff") or f"칸{j + 1}"
        seen[c] = seen.get(c, 0) + 1
        cols.append(c if seen[c] == 1 else f"{c}_{seen[c]}")
    return [dict(zip(cols, r + [""] * (len(cols) - len(r)))) for r in t[h + 1:] if any(str(c).strip() for c in r)]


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


def read(b, ext=""):
    """[(이름, [줄 사전])], 비고. 표로 못 풀면 빈 목록."""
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
        got = [(n, to_dicts(t)) for n, t in _xlsx(z)]
    else:
        got = []
        for i in z.infolist():
            name = i.filename if i.flag_bits & 0x800 else i.filename.encode("cp437", "replace").decode("cp949", "replace")
            if re.search(r"\.(csv|xlsx)$", name, re.I) and len(got) < 30:
                sub, _ = read(z.read(i), name.rsplit(".", 1)[-1].lower())
                got += [(f"{name.rsplit('/', 1)[-1]} {n}", r) for n, r in sub]
    got = [(n, r) for n, r in got if r]
    return got, "" if got else "압축 속에 표 없음"
