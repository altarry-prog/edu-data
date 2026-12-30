"""교육 데이터 사이트(docs/)가 읽는 자료를 만든다. 키 없음, 새로 수집하지 않음(이미 받은 공개 자료만 읽음).

- 읽는 것: 이 저장소 data/, catalog/ 와 문화 쪽 공개 저장소(gov-lib-data)의 정리본
- 학교 위치, 평생교육시설, 평생학습 강좌, 폐교 표준데이터는 이 저장소가 포털에서 직접 받은 것(data/portal/<번호>)을 읽는다
- 만드는 것: docs/data/
    regions.json        시군구, 시도, 전국의 숫자(인구, 학교, 사서교사, 평생학습, 폐교)
    schools/<시도>.json  학교 목록(이름, 학교급, 설립, 시군구, 교육지원청)과 폐교 목록
    index.json          자료 색인
    status.json         수집 현황
- 학생 수와 개인 자료는 싣지 않는다. 전화, 좌표, 주소도 싣지 않는다.
- 한 원천을 못 읽으면 앞 판의 파일을 그대로 두고 나머지는 만든다. 내용이 같으면 파일을 다시 쓰지 않는다.
사용: python3 tools/build_site.py [--local <저장소들이 있는 폴더>]
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RAW = "https://raw.githubusercontent.com/altarry-prog/"
GOV, STD = "gov-lib-data", "culture-standard"
# 표준데이터 번호 → 문화 쪽 폴더. culture-standard 가 비공개라 이 저장소가 직접 받는다(2026-12-29 팀장 결정)
SCHOOL, FACILITY, LECTURE, CLOSED = "15021148", "15107727", "15013110", "15107729"
OWN = {SCHOOL: "school-location", FACILITY: "lifelong-facility", LECTURE: "lifelong-lecture", CLOSED: "closed-school"}
POP = [("2022-12", "by_sigungu_202212.csv"), ("2023-12", "by_sigungu_202312.csv"), ("2024-12", "by_sigungu_202412.csv"), ("2025-12", "by_sigungu_202512.csv")]
MERGED = {"광주광역시": "전남광주통합특별시", "전라남도": "전남광주통합특별시", "강원도": "강원특별자치도", "전라북도": "전북특별자치도"}
MOVED = {("경상북도", "군위군"): ("대구광역시", "군위군")}   # 2023년 7월 편입
SEJONG = "세종특별자치시"
LEVELS, OWNERS = ["초등학교", "중학교", "고등학교"], ["공립", "사립", "국립"]
# '둘 다 0' 항목은 시도끼리 견주지 말라는 원자료 안내가 있어 싣지 않는다(gov-lib-data data/schoollib-teachers/README.md)
LIB = {"공립 초중고 학교 수": "공립", "사서교사 직위 있는 학교 수": "직위", "사서교사 자격 교원 있는 학교 수": "자격"}

EDU = re.compile(r"교육|학교|학생|유치원|학원|교습소|평생학습|학습관|늘봄|방과후|교원|장학|대학|문해|학급|통학|학군")
NOISE = re.compile(r"농림수산식품교육문화정보원|한국문화예술교육진흥원|교육문화회관|과학원|기상|학습데이터|학습용|기계학습|대학교?병원")
AXES = [("유치원과 돌봄", r"유치원|늘봄|돌봄교실|방과후|어린이집"),
        ("교육 재정", r"교육비|교육경비|교육재정|학교회계|학교발전기금|등록금|장학"),
        ("독서와 학교도서관", r"학교 ?도서관|독서교육|학교.*독서|교육청.*(도서관|도서)|사서교사"),
        ("평생교육", r"평생학습|평생교육|문해|학점은행|강좌|학습관|교육 ?프로그램|교육과정|K-MOOC|시민대학"),
        ("학원", r"(?<!과)(?<!대)학원|교습소"),
        ("학교 기본", r"학교|학생|학급|교원|통학|학군|교육지원청|교육청|폐교"),
        ("대학", r"대학")]
# 앞으로 받을 원천. '받음'은 data/ 의 meta.json 에 그 주소가 있는지로 저절로 가린다.
PLAN = [("공공데이터포털 교육 파일과 표준데이터", "전체", "https://www.data.go.kr"),
        ("학교알리미 공시(학생, 학급, 교원, 방과후, 시설 개방)", "학교 기본", "https://www.schoolinfo.go.kr"),
        ("나이스 교육정보 개방 포털(학교 기본정보, 학사 일정)", "학교 기본", "https://open.neis.go.kr"),
        ("유치원알리미", "유치원과 돌봄", "https://e-childschoolinfo.moe.go.kr"),
        ("교육통계서비스", "통계", "https://kess.kedi.re.kr"),
        ("KOSIS 교육 분야 표", "통계", "https://kosis.kr"),
        ("지방교육재정알리미", "교육 재정", "https://www.eduinfo.go.kr"),
        ("국가법령정보(교육 조례)", "제도", "https://open.law.go.kr")]


def fetch(repo, path, local=None, tries=4, wait=5):
    url = path if path.startswith("https://") else RAW + repo + "/main/" + urllib.parse.quote(path)
    if local and url != path:
        with open(os.path.join(local, repo, path), "rb") as f:
            return f.read()
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(wait * (i + 1))


def table(b):
    b = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
    return list(csv.DictReader(io.StringIO(b.decode("utf-8-sig"), newline="")))


def standard(root, pk, get):
    """표준데이터 하나: (줄들, meta, 정리본 주소). 아직 안 받았으면 문화 쪽 사본을 읽는다(--local 로 볼 때만 열린다). 덜 받은 판은 쓰지 않는다."""
    m = load_json(os.path.join(root, "data", "portal", pk, "meta.json"))
    if not m:
        d = "data/" + OWN[pk]
        return table(get(STD, d + "/latest.csv.gz")), json.loads(get(STD, d + "/meta.json")), here(STD, d)
    if m["상태"] != "성공":
        raise ValueError(f"{pk} 상태가 {m['상태']}")
    f = m["표"][0]["파일"]
    if f.startswith("https://"):   # 큰 표는 Release 에 있다
        b = get("edu-data", f)
    else:
        with open(os.path.join(root, "data", "portal", pk, f), "rb") as h:
            b = h.read()
    return table(b), m, here("edu-data", "data/portal/" + pk)


def num(v):
    try:
        return int(float(str(v).replace(",", "")))
    except ValueError:
        return 0


def place(sido, sgg, known=None):
    """(시도, 시군구)를 지금 이름으로. 일반구는 시로 모은다. 모르는 시군구는 빈칸."""
    sido = MERGED.get(sido.strip(), sido.strip())
    if sido == SEJONG:
        return SEJONG, SEJONG
    sgg = (sgg.split() or [""])[0]
    sido, sgg = MOVED.get((sido, sgg), (sido, sgg))
    return sido, sgg if known is None or (sido, sgg) in known else ""


def current(rows, key=()):
    """이름이 바뀐 시도의 기관이 옛 이름과 새 이름으로 함께 올린 자료에서 옛 줄을 뺀다(더하면 두 번 센다). 돌려주는 것: (남긴 줄, 뺀 수)
    key 가 없으면 새 이름의 기관이 있는 옛 기관의 줄을 모두 빼고, 있으면 그 칸들이 같은 줄이 새 이름에도 있을 때만 뺀다."""
    def new(r):
        a, _, b = (r.get("INSTT_NM") or "").strip().partition(" ")
        old = next((k for k in MERGED if a.startswith(k)), "")
        return f"{MERGED[old]}{a[len(old):]} {b}".strip() if old else ""
    sig = lambda name, r: (name, *(str(r.get(k) or "").strip() for k in key))  # noqa: E731
    have = {sig((r.get("INSTT_NM") or "").strip(), r) for r in rows if not new(r)}
    kept = [r for r in rows if not new(r) or sig(new(r), r) not in have]
    return kept, len(rows) - len(kept)


def by_address(row, cols, known):
    for c in cols:
        t = (row.get(c) or "").split()
        if len(t) > 1:
            p = place(t[0], t[1], known)
            if p[1]:
                return p
    return "", ""


def blank():
    return {"학교": {a: {b: 0 for b in OWNERS} for a in LEVELS}, "분교": 0, "인구": {}, "사서": {k: 0 for k in LIB.values()},
            "평생시설": {}, "시설 상태 모름": 0, "강좌": 0, "폐교": {}}


def regions(get, root=ROOT):
    """시군구 숫자. 돌려주는 것: (regions.json 내용, 시도별 학교 목록)"""
    now = table(get(GOV, "data/population/by_sigungu.csv"))
    ym = now[0]["statsYm"]
    series = [(d, table(get(GOV, "data/population/" + f))) for d, f in POP] + [(f"{ym[:4]}-{ym[4:]}", now)]
    known = {place(r["시도"], r["시군구"]) for r in now}
    out = {k: blank() for k in sorted(known)}
    sidos = sorted({k[0] for k in known})
    total = {s: blank() for s in sidos + ["전국"]}
    lost = collections.Counter()

    def add(where, name, fn):
        """시군구, 시도, 전국에 같이 더한다. 시군구를 모르면 시도와 전국에만."""
        if where[1]:
            fn(out[where])
        else:
            lost[name] += 1
        if where[0] in total:
            fn(total[where[0]])
        fn(total["전국"])

    for day, rows in series:
        for r in rows:
            if " " in r["시군구"].strip():   # 일반구는 시에 이미 들어 있다
                continue
            v = [num(r["총인구"]), num(r["male0AgeNmprCnt"]) + num(r["feml0AgeNmprCnt"]), num(r["male10AgeNmprCnt"]) + num(r["feml10AgeNmprCnt"])]
            p = place(r["시도"], r["시군구"])
            for box in ([out[p]] if p in out else []) + [total[p[0]], total["전국"]]:   # 나뉘거나 합친 옛 구는 시도 합에만
                box["인구"][day] = [a + b for a, b in zip(box["인구"].get(day, [0, 0, 0]), v)]

    lists = {s: {"학교": [], "폐교": []} for s in sidos}
    std = {pk: standard(root, pk, get) for pk in OWN}
    sch = std[SCHOOL][0]
    for r in sch:
        p = by_address(r, ("RDNMADR", "LNMADR"), known)
        if r["OPER_STTUS"] != "운영" or r["SCHOOL_SE"] not in LEVELS or r["FOND_TYPE"] not in OWNERS:
            lost["학교 갈래 밖"] += 1
            continue

        def school(b, r=r):
            b["학교"][r["SCHOOL_SE"]][r["FOND_TYPE"]] += 1
            b["분교"] += r["BNHH_SE"] == "분교"
        add(p, "학교", school)
        if p[1]:
            lists[p[0]]["학교"].append([p[1], r["SCHOOL_NM"], r["SCHOOL_SE"], r["FOND_TYPE"], r["EDC_SPORT_NM"]])

    teach = table(get(GOV, "data/schoollib-teachers/by_sigungu.csv"))
    for r in teach:
        if r["항목"] in LIB:
            p, k, v = place(r["시도"], r["시군구"], known), LIB[r["항목"]], num(r["값"])
            boxes = ([out[p]] if p[1] else []) + ([total[p[0]]] if p[0] in total else []) + [total["전국"]]
            for b in boxes:
                b["사서"][k] += v

    twice = {}
    fac, twice["평생교육시설"] = current(std[FACILITY][0])
    fac = [r for r in fac if r["REG_STTS_SE_NM"].strip() not in ("폐원", "휴원")]
    for r in fac:
        p = by_address(r, ("LCTN_ROAD_NM_ADDR", "LCTN_LOTNO_ADDR"), known)
        if not p[1]:
            p = place(r["CTPV_NM"], r["SGG_NM"], known)
        kind = r["FLCT_SE_NM"].strip() or "표시 없음"
        unsure = not r["REG_STTS_SE_NM"].strip()   # 문을 닫았는지 원자료에 안 적힌 곳

        def facility(b, k=kind, u=unsure):
            b["평생시설"][k] = b["평생시설"].get(k, 0) + 1
            b["시설 상태 모름"] += u
        add(p, "평생교육시설", facility)

    lec, _ = current(std[LECTURE][0], ("LCTRE_NM", "EDC_START_DAY", "EDC_START_TIME"))
    year = collections.Counter(r["EDC_START_DAY"][:4] for r in lec).most_common(1)[0][0]   # 신고가 가장 많은 해(해가 바뀐 직후 0이 되지 않게)
    lec = [r for r in lec if r["EDC_START_DAY"][:4] == year]
    for r in lec:
        p = by_address(r, ("EDC_RDNMADR", "INSTT_NM"), known)
        add(p, "평생학습 강좌", lambda b: b.update({"강좌": b["강좌"] + 1}))

    closed, twice["폐교"] = current(std[CLOSED][0])
    for r in closed:
        p = by_address(r, ("RDNMADR", "LNMADR"), known)
        if not p[1]:
            p = place(r["CTPV_NM"], r["SGG_NM"], known)
        use = r["PRCUSE_STUS_SE_NM"].strip() or "표시 없음"
        add(p, "폐교", lambda b, u=use: b["폐교"].update({u: b["폐교"].get(u, 0) + 1}))
        if p[1]:
            lists[p[0]]["폐교"].append([p[1], r["CLS_CO_NM"], r["SCHL_RK_SE_NM"], r["CLS_CO_YR"], use])
    for x in lists.values():
        x["학교"].sort(key=lambda r: (r[0], LEVELS.index(r[2]), r[1]))
        x["폐교"].sort(key=lambda r: (r[0], -num(r[3]), r[1]))

    src = []
    for d, what in [("population", "인구"), (SCHOOL, "학교 수와 학교 목록"), ("schoollib-teachers", "사서교사"), (FACILITY, "평생교육시설"), (LECTURE, "평생학습 강좌"), (CLOSED, "폐교")]:
        m, at = std[d][1:] if d in std else (json.loads(get(GOV, f"data/{d}/meta.json")), here(GOV, "data/" + d))
        url = m.get("원천주소") or m.get("원천", "")
        src.append({"쓴 곳": what, "자료": m.get("자료", ""), "원천": url, "수집일": m.get("수집일", ""), "이용조건": m.get("이용조건", ""),
                    "정리본": at})
    days = {"학교": max(r["REFERENCE_DATE"] for r in sch), "평생시설": [min(r["CRTR_YMD"] for r in fac), max(r["CRTR_YMD"] for r in fac)],
            "강좌": year, "폐교": [min(r["CRTR_YMD"] for r in closed), max(r["CRTR_YMD"] for r in closed)], "사서": teach[0]["기준일"]}
    data = {"기준일": days, "인구 시점": [d for d, _ in series], "원천": src, "지역을 정하지 못한 줄": dict(lost), "옛 이름으로 또 올라와 뺀 줄": twice,
            "시군구": [{"시도": a, "시군구": b, **v} for (a, b), v in out.items()], "합": total}
    return data, lists


def axis(name):
    return next((n for n, p in AXES if re.search(p, name)), "교육 일반")


def is_edu(name):
    return bool(EDU.search(NOISE.sub(" ", name)))


def link(v):
    m = re.search(r"https?://[^\s)]+", str(v or ""))
    return m.group(0) if m else ""


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_csv(path):
    try:
        with open(path, "rb") as f:
            return table(f.read())
    except OSError:
        return []


COLS = ["자료", "기관", "갈래", "상태", "건수", "기준일", "이용조건", "원천", "폴더"]


def here(repo, folder):
    return f"https://github.com/altarry-prog/{repo}/tree/main/{urllib.parse.quote(folder)}"


def once(rows):
    """포털의 같은 자료가 두 저장소에 있으면 한 저장소 것만 남긴다. 다 받은 쪽을 먼저, 같으면 이 저장소(edu-data)를 남긴다."""
    rank = {"받음": 0, "일부 받음": 1}
    best, marks = {}, []
    for r in rows:
        m = re.search(r"data\.go\.kr/data/(\d+)", r[7] or "")
        repo = (re.search(r"altarry-prog/([^/]+)", r[8]) or [0, "edu-data"])[1]
        at = (rank.get(r[3], 2), repo != "edu-data", repo)
        if m:
            best[m[1]] = min(best.get(m[1], at), at)
        marks.append((m[1] if m else "", repo))
    return [r for r, (pk, repo) in zip(rows, marks) if not pk or best[pk][2] == repo]


def index(get, root):
    """자료 색인: 이 저장소가 받은 것 + 문화 쪽이 이미 받은 교육 자료 + 포털 목록에 있으나 아직 안 받은 것."""
    rows, seen = [], set()
    data = os.path.join(root, "data")
    state = {s["pk"]: s for s in load_csv(os.path.join(data, "portal", "_state.csv"))}
    for pk, s in state.items():
        got = os.path.exists(os.path.join(data, "portal", pk, "meta.json"))
        st = s["상태"] if s["상태"] in ("성공", "일부", "주소만", "실패", "바깥 링크") else "일부" if got else "실패"
        rows.append([s["자료"], s["기관"], s["갈래"], {"성공": "받음", "일부": "일부 받음", "실패": "못 받음", "바깥 링크": "주소만"}.get(st, st),
                     num(s["건수"]) or "", s["수정일"], s["이용조건"], s["원천"], here("edu-data", "data/portal/" + pk) if got else ""])
    for p in sorted(glob.glob(os.path.join(data, "world", "*", "catalog.csv"))):
        name = os.path.basename(os.path.dirname(p))
        org = load_json(os.path.join(os.path.dirname(p), "meta.json")).get("자료", name)
        for r in load_csv(p):
            st = {"성공": "받음", "목록만": "주소만", "실패": "못 받음"}.get(r["상태"], "아직 안 받음")
            rows.append([r["제목"], org, "해외 교육 통계", st, num(r["줄"]) or "", r["갱신일"][:10], r["이용조건"], r["주소"], here("edu-data", "data/world/" + name)])
    for p in sorted(glob.glob(os.path.join(data, "*", "meta.json"))):
        name = os.path.basename(os.path.dirname(p))
        if name not in ("portal", "world"):
            m = load_json(p)
            t = str(m.get("자료") or name)
            rows.append([t, str(m.get("제공기관", "")), axis(t), {"성공": "받음", "완료": "받음"}.get(m.get("상태"), "일부 받음"), m.get("건수") if isinstance(m.get("건수"), int) else "",
                         str(m.get("기준일", "")), str(m.get("이용조건", "")), link(m.get("원천주소") or m.get("원천")), here("edu-data", "data/" + name)])
    d = json.loads(get(GOV, "docs/index_data.json"))
    for r in (dict(zip(d["칸"], x)) for x in d["줄"]):
        if not is_edu(r["자료"]) and r["폴더"] not in ("data/schoollib", "data/schoollib-teachers"):
            continue
        m = re.search(r"data\.go\.kr/data/(\d+)", str(r["원천"]))
        if m:
            seen.add(m.group(1))
        org, _, rest = r["자료"].partition("_")
        rows.append([r["자료"], org if rest else "", axis(r["자료"]), "받음" if str(r["상태"]).startswith(("성공", "완료")) else "일부 받음", r["건수"], r["기준일"],
                     re.sub(r"^공공데이터포털 이용허락범위: ", "", str(r["이용조건"])), link(r["원천"]), here(r["저장소"], "data/" + r["폴더"] if r["폴더"].startswith("dg/") else r["폴더"])])
    for c in load_csv(os.path.join(root, "catalog", "edu_catalog.csv")):
        if c["pk"] not in state and c["pk"] not in seen:
            rows.append([c["자료"], c["기관"], c["갈래"], "아직 안 받음", "", c["수정일"], c["이용허락범위"], c["원천"], ""])
    rows = once(rows)
    rows.sort(key=lambda r: ("부천" not in f"{r[0]}{r[1]}", "경기" not in f"{r[0]}{r[1]}", r[3] == "아직 안 받음", r[0]))
    return {"칸": COLS, "줄": rows}


def abroad(root, name, v):
    """해외 원천 하나의 현황. 표와 줄은 표 목록에서 지금 올라가 있는 것만 다시 센다(원천 요약에는 뒤에 내린 표가 남아 있음)."""
    at = os.path.join(root, "data", "world", name)
    rows = load_csv(os.path.join(at, "catalog.csv"))
    up = [r for r in rows if r["상태"] == "성공"]
    return {"자료": load_json(os.path.join(at, "meta.json")).get("자료", name), **v,
            **({"표": len(up), "목록": len(rows), "줄": sum(num(r["줄"]) for r in up)} if rows else {})}


def status(root, idx):
    c = lambda i: dict(collections.Counter(r[i] for r in idx["줄"]).most_common())  # noqa: E731
    axes = collections.defaultdict(collections.Counter)
    for r in idx["줄"]:
        axes[r[2]][r[3]] += 1
    urls = " ".join(json.dumps(load_json(p), ensure_ascii=False) for p in glob.glob(os.path.join(root, "data", "**", "meta.json"), recursive=True))
    portal, world = (load_json(os.path.join(root, "data", n, "meta.json")) for n in ("portal", "world"))
    return {"상태별": c(3), "갈래별": {k: dict(v) for k, v in sorted(axes.items(), key=lambda x: -sum(x[1].values()))},
            "줄 수": sum(num(r[4]) for r in idx["줄"] if r[4] != ""),
            "포털": {k: portal[k] for k in ("후보", "본 자료", "남은 것", "수집일") if k in portal},
            "해외": {k: abroad(root, k, v) for k, v in (world.get("원천별") or {}).items()},
            "원천": [{"이름": n, "갈래": a, "주소": u, "받음": urllib.parse.urlparse(u).netloc.removeprefix("www.") in urls} for n, a, u in PLAN]}


def save(path, data, today):
    """내용이 그대로면 쓰지 않는다(날마다 헛 커밋이 쌓이지 않게)."""
    old = load_json(path)
    old_day = old.pop("만든 날", None) if isinstance(old, dict) else None
    if old_day and old == json.loads(json.dumps(data)):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"만든 날": today, **data}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    return True


def build(root=ROOT, get=fetch, today=None, log=print):
    today = today or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date().isoformat()
    out, bad, wrote = os.path.join(root, "docs", "data"), [], []

    def step(name, fn):
        try:
            for path, data in fn():
                if save(os.path.join(out, path), data, today):
                    wrote.append(path)
        except Exception as e:  # noqa: BLE001  한쪽이 실패해도 앞 판을 두고 계속한다
            bad.append(name)
            log(f"::warning::{name} 못 만듦, 앞 판을 그대로 둠: {type(e).__name__}: {str(e)[:200]}")

    def area():
        data, lists = regions(get, root)
        yield "regions.json", data
        for s, v in lists.items():
            yield f"schools/{s}.json", v
        log("지역을 정하지 못한 줄", data["지역을 정하지 못한 줄"])

    def catalog():
        idx = index(get, root)
        yield "index.json", idx
        yield "status.json", status(root, idx)
        log("색인", len(idx["줄"]))

    step("지역", area)
    step("색인", catalog)
    log("다시 쓴 파일", len(wrote), "못 만든 것", bad)
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", default="")
    a = ap.parse_args()
    raise SystemExit(1 if len(build(get=lambda r, p: fetch(r, p, a.local or None))) == 2 else 0)
