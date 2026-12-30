"""원천이 Actions 에서 열리는지 본다(키 값은 찍지 않고 있는지만 본다). 사용: python3 collectors/probe.py [주소 파일]

공공데이터포털 파일데이터 주소는 파일까지 받아 생김새만 찍는다(첫 바이트, 압축 속 이름, 앞 두 줄의 꼴). 글자는 가려서 값은 로그에 남지 않는다.
표준데이터 주소(standard.do)는 끝까지 받아 줄 수와 칸 이름만 찍는다.
"""
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean  # noqa: E402
import fetch  # noqa: E402
import portal_files  # noqa: E402
import tables  # noqa: E402
import unit  # noqa: E402
import world  # noqa: E402
import yearbook  # noqa: E402

URLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "probe_urls.txt")
HEADS = ("15077326", "15077328", "3033532")   # 통계연보 꼴 자료
KEYS = ("DATA_GO_KR_KEY", "KOSIS_KEY", "SCHOOLINFO_KEY", "NEIS_KEY", "GG_KEY", "CHILDINFO_KEY")


def look(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (edu-data probe)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read(400000)
            t = b.decode("utf-8", "replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", t, re.S | re.I)
            return f"{r.status} {len(b)}B {(m.group(1).strip()[:60] if m else t[:300]).replace(chr(10), ' ')}"
    except Exception as e:  # noqa: BLE001
        return f"못 엶 {type(e).__name__}: {str(e)[:120]}"


def enc(b):
    """앞부분만 잘라 읽을 때의 글자 틀(글자 가운데서 잘려도 틀리지 않게)."""
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    try:
        b[:60000].decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError as e:
        return "utf-8" if e.start > 59990 else "cp949"


def shape(b, n=4):
    """앞 몇 줄의 꼴: 글자는 '가', 'a', 숫자는 '0' 으로 바꾼다(따옴표, 쉼표, 줄바꿈은 그대로)."""
    t = b[:60000].decode(enc(b), "replace")
    t = re.sub(r"[^\W\d_A-Za-z]+", "가", re.sub(r"\d+", "0", re.sub(r"[A-Za-z]+", "a", t)))
    return [x[:400] for x in t.splitlines()[:n]]


def heads(b, name="", want=re.compile(r"10-(?:1|3|4|5|6|12)[.]")):
    """통계연보 꼴 엑셀의 제목 줄: 첫 '총계' 나 '소계' 줄이 나오기 전까지. 압축 속 엑셀은 want 에 맞는 것만."""
    z, out = zipfile.ZipFile(io.BytesIO(b)), []
    if "xl/workbook.xml" not in z.namelist():
        for i in z.infolist():
            n = tables.zip_name(i)
            n = n.rsplit("/", 1)[-1]
            if n.endswith(".xlsx") and want.match(n):
                out += heads(z.read(i), n)
        return out
    for sheet, t in tables._xlsx(z):
        at = next((i for i, r in enumerate(t[:30]) if any(re.fullmatch(r"(?:총|소|합)\s*계", str(c).strip()) for c in r[:1])), 0)
        out.append(f"  제목 {name} {sheet} {len(t)}줄, 값은 {at + 1}째 줄부터")
        out += ["    " + " | ".join(f"{j}:{' '.join(str(c).split())}" for j, c in enumerate(r) if str(c).strip())[:3000] for r in t[:at]]
    return out


def look_file(url, get=fetch.portal_file):
    """공공데이터포털 파일의 생김새 한 줄씩."""
    try:
        b, how = get(url)
    except Exception as e:  # noqa: BLE001
        return [f"못 엶 {type(e).__name__}: {str(e)[:120]}"]
    if b is None:
        return [f"파일 없음: {how}"]
    out = [f"{len(b)}B 첫 바이트 {b[:16].hex(' ')}"]
    if b[:2] != b"PK":
        return out + shape(b)
    z = zipfile.ZipFile(io.BytesIO(b))
    pk = next((k for k in HEADS if f"/{k}/" in url), "")
    if pk:   # 풀어서 가려 보고 수만 찍는다. 못 풀면 제목 줄을 찍어 무엇이 바뀌었는지 본다
        got, hold, hid = yearbook.fix(pk, b, tables.read(b, "", yearbook.ONLY.get(pk))[0])
        return out + [f"  {n}: {len(r)}줄, 가린 칸 {hid.get(n, 0)}, {hold.get(n, '올릴 수 있음')}" for n, r in got] + (heads(b) if hold else [])
    if "xl/workbook.xml" in z.namelist():   # 제목 줄을 잘못 찾는 엑셀: 제목으로 고른 줄과 그 위만. 사람 이름이 들 수 있는 아래 줄은 안 찍는다
        for name, t in tables._xlsx(z):
            fill = [sum(1 for c in r if c) for r in t[:6]]
            h = next((i for i, f in enumerate(fill) if f >= max(fill) * 0.8), 0)
            out.append(f"  {name} 제목 {h + 1}째 줄, 칸 수 {fill}")
            out += ["    " + "|".join(r)[:700] for r in t[:h]]
            rows = tables.to_dicts(t)
            good, gone, n, why = clean.clean(rows, "", url)
            cols = list(good[0]) if good else []
            out.append(f"    → {len(rows)}줄, 가린 칸 {n}, 뺀 칸 {len(gone)}, {why or '사람 수 칸 ' + str(len(clean.count_cols(cols, '학생')))} | " + "|".join(cols)[:900])
        return out
    for i in z.infolist()[:12]:
        out.append(f"  {re.sub(r'[^A-Za-z0-9./_]', '?', i.filename)[-60:]} {i.file_size}B")
        if i.filename.lower().endswith(".csv") and len(out) < 20:
            out += ["    " + repr(x) for x in shape(z.read(i))]
    return out


def look_standard(url, http=fetch.http):
    """표준데이터: 끝까지 받아 줄 수, 올릴 칸과 뺀 칸만 찍는다. 값은 찍지 않는다."""
    pk = re.search(r"/data/(\d+)/", url)[1]
    try:
        with open(os.path.join(portal_files.ROOT, "catalog", "edu_catalog.csv"), encoding="utf-8-sig") as f:
            name = next((r["자료"] for r in portal_files.csv.DictReader(f) if r["pk"] == pk), "")
        rows, total = portal_files.standard_rows(pk, http)
        good, gone, n, why = clean.clean(rows, pk, name)
        kind, why = unit.gate(pk, 1, good, gone, name, why)
    except Exception as e:  # noqa: BLE001
        return f"못 받음 {type(e).__name__}: {str(e)[:120]}"
    gz = [sum("지움]" in str(r.get(c) or "") for r in good) for c in (good[0] if good else {})]
    return json.dumps({"자료": name, "원천 줄": total, "받은 줄": len(rows), "올릴 줄": len(good), "줄 하나": kind, "안 올릴 까닭": why, "가린 칸": n, "뺀 칸": gone,
                       "올릴 칸(지운 곳 수)": dict(zip(good[0] if good else {}, gz))}, ensure_ascii=False)


def main(path=URLS):
    for k in KEYS:
        print(f"키 {k}: {'있음' if os.environ.get(k) else '없음'}")
    try:   # 이 명부가 닫히면 프랑스 인증 기관 표 셋을 새로 못 거른다. 수만 찍는다
        print("프랑스 기관 명부의 개인사업자 번호", len(world.solo_ids("france_sup", world.FR_BY_ID[0], world.get)), "개", flush=True)
    except Exception as e:  # noqa: BLE001
        print("프랑스 기관 명부 못 엶", type(e).__name__, str(e)[:120], flush=True)
    for u in (x.strip() for x in open(path, encoding="utf-8")):
        if u and not u.startswith("#"):
            print(u, "→", look(u), flush=True)
            if "data.go.kr/data/" in u and u.endswith("standard.do"):
                print(look_standard(u), flush=True)
            if "data.go.kr/data/" in u and "fileData" in u:
                print("\n".join(look_file(u)), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])
