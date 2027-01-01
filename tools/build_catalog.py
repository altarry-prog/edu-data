"""자료 색인(catalog/)을 만든다. 키 없음, 망 접속 없음: 옆에 받아 둔 저장소의 정리본만 읽는다.

만드는 것
- catalog/index.csv          받은 자료 색인(이 저장소 + 문화 쪽에 이미 있는 교육 자료). 해외는 원천마다 한 줄, 표 목록은 data/world/*/catalog.csv
- catalog/compare.csv        포털 후보와 색인의 대조표(후보, 연 날짜, 받음 여부, 안 받은 까닭)
- catalog/school_region.csv.gz  학교와 행정구역 코드를 잇는 표(지금 문을 연 초중고)
- catalog/school_closed.csv.gz  문을 닫은 학교와 합쳐진 학교(폐교 자료 여러 개를 합침)
- catalog/office_region.csv  교육지원청과 시군구가 하나씩 맞는지
- catalog/index.meta.json    센 것(빈칸 수, 갈래별, 건수가 20% 넘게 준 자료)
--private <파일> 을 주면 학교알리미 학교 코드를 붙인 표를 따로 쓴다. 이용조건 표시가 원천마다 달라 공개 저장소에는 두지 않는다.
사용: python3 tools/build_catalog.py --repos <저장소들이 있는 폴더> [--private <파일>]
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import gzip
import io
import json
import multiprocessing
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "collectors"))
import build_site as S  # noqa: E402
import clean  # noqa: E402
import unit as row_unit  # noqa: E402
from spans import CODE, YEAR, coded, flat, year_cols, year_values, years  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LISTED = ("gov-lib-data", "culture-standard", "culture-files")   # 색인에 올리는 문화 쪽 저장소. 정책연구 원문 같은 처음부터 비공개인 저장소는 올리지 않는다
# 공공데이터포털의 공개 자료를 담지만 저장소는 비공개로 바뀐 곳(2026-12-29 읽음). 원천 주소로는 누구나 볼 수 있어 줄은 남기고, 정리층이 읽지 않게 '예' 로 두지 않는다. 다시 공개되면 여기서 뺀다
SHUT_REPOS = ("culture-standard", "culture-files")
# 이름에 교육 낱말이 없지만 교육 일에 바탕이 되는 문화 쪽 자료
BASE = {"data/population": "바탕(인구)", "data/ordinance": "제도와 연구", "data/council_minutes": "제도와 연구", "data/lofin": "교육 재정", "data/kosis": "평생교육",
        "data/schoollib": "독서와 학교도서관", "data/schoollib-teachers": "독서와 학교도서관", "data/schoolinfo": "학교 기본", "data/closed-school": "학교 기본",
        "data/facility-open": "학교 기본", "data/school-location": "학교 기본", "data/lifelong-facility": "평생교육", "data/lifelong-lecture": "평생교육"}
COLS = ["이름", "기관", "갈래", "원천", "저장소", "저장소 공개", "폴더", "상태", "수집일", "기준일", "건수", "줄 하나", "공간 단위", "연도 범위", "코드가 붙은 줄", "시군구를 아는 줄", "이용조건", "공개 가능 여부", "같은 자료", "두 번 세는 줄"]
MUST = ["원천", "기준일", "건수", "줄 하나", "공간 단위", "연도 범위", "코드가 붙은 줄", "이용조건", "공개 가능 여부"]
ONE_TIME, NO_PLACE, UNREAD = "한 시점(연도 칸 없음)", "지역 칸 없음", "안 올린 표라 안 읽음"
EMPTY, NO_TABLE, NOT_READ = "빈 표", "표로 안 풀림", "안 읽음"

SCHOOL = re.compile(r"^(?:(?:초등|중|고등)?학교(?:명|이름|코드|명칭|ID)?|유치원(?:명|코드)?|정보공시학교코드|표준학교코드|폐교명|CLS_CO_NM|SCHOOL_(?:ID|NM)|SCHUL_(?:CODE|NM))$", re.I)
UNITS = [("읍면동", re.compile(r"^(?:읍면동(?:명|코드)?|행정동(?:명|코드)?|법정동(?:명|코드)?)$")),
         ("시설", re.compile(r"^(?:학원(?:명|주소)|교습소(?:명|주소)|(?:교육|운영|공시|사용|관리)?기관(?:명|주소)|(?:교육)?시설(?:명칭?|주소)|(?:전수|평생학습|문해교육|양성|운영교육)기관명|교육기관|도서관(?:명|명국문|이름)|센터명|FLCT_NM|(?:단체|대표|운영|교육|교육장)주소|(?:EDC_)?(?:RDNMADR|LNMADR)|.*(?:도로명|지번)주소|(?:시설|소재지)?주소\d?(?:\((?:도로명|지번|도로명주소|국외)\))?|소재지|상세주소)$")),
         ("시군구", re.compile(r"^(?:시군구(?:명|코드)?|SGG_(?:CD|NM)|자치구(?:명)?)$", re.I)),
         ("교육지원청", re.compile(r"^(?:교육지원청(?:명|코드)?|지역교육(?:지원)?청(?:명)?|관할교육(?:지원)?청(?:명)?)$")),
         ("시도", re.compile(r"^(?:시도(?:명|코드)?|시도교육청(?:명|코드)?|교육청(?:명)?|광역시도)$"))]
SIDO = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시",
        "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "경북": "경상북도", "경남": "경상남도",
        "제주": "제주특별자치도", "전남": "전남광주통합특별시", "광주": "전남광주통합특별시"}
LEVEL = {"초": "초등학교", "중": "중학교", "고": "고등학교"}


def read(path):
    with open(path, "rb") as f:
        return S.table(f.read())


def year_of(v):
    """해. 엑셀 날짜 번호(43160 = 2018-03-01)로 적힌 것도 푼다."""
    v = str(v or "").strip()
    if re.fullmatch(r"[1-5]\d{4}(?:\.\d+)?", v) and 16438 <= float(v) <= 50000:   # 1945년부터
        return str((dt.date(1899, 12, 30) + dt.timedelta(days=int(float(v)))).year)
    return years([v])


def can_open(lic, state="", closed=False):
    """이용조건 글로 공개 가능 여부를 정한다. 글이 여럿이면 가장 좁은 조건을 따른다. 정리층은 '예' 로 시작하는 것만 읽는다."""
    t = str(lic or "")
    if closed:
        return "아니오(비공개 저장소로 옮긴 자료)"
    if state in ("정리본 없음", "정리본 일부만"):
        return "아니오(사람 단위 자료)"
    if "변경금지" in t.replace(" ", ""):
        return "아니오(변경금지)"
    if t.startswith("자료마다"):
        return "자료마다 다름(catalog.csv)"
    if not t or "미확인" in t or "학교알리미 공시정보 OpenAPI" in t or "각 원천" in t or "원천마다" in t or "표마다" in t:
        return "미확인"
    if re.search(r"상업적 ?이용 ?금지|비영리|NC\b|NonCommercial", t):
        return "예(비상업만)"
    if re.search(r"제한 ?없음|출처 ?표시|제 ?[01] ?유형|자유 ?이용|공공저작물|CC ?BY|CC0|Open Government|Licen[cs]e|Lizenz|Licence Ouverte|이용약관|이용규약", t, re.I):
        return "예"
    return "미확인"


def small_counts(tables):
    """올리지 않은 표 가운데 사람 한 줄이 아니라 작은 학생 수를 못 가려 내린 것이 있나. 표마다 적힌 까닭으로 본다."""
    return any(not t.get("파일") and re.search(r"학생 ?수 ?1~9", str(t.get("정리본") or "")) for t in tables)


def unit(cols, rows, subject, places):
    """표의 칸 이름으로 이을 수 있는 가장 작은 지역 단위를 정하고, 없으면 앞쪽 칸의 값이 지역 이름인지 본다."""
    names = [flat(c) for c in cols]
    if any(SCHOOL.match(n) for n in names):
        return "대학" if "대학" in subject else "학교"
    for u, p in UNITS:
        if any(p.match(n) for n in names):
            return u
    for c in cols:   # '위치', '모임장소' 는 값이 거의 주소일 때만 이을 수 있다('다목적실', '홈 > 공지사항' 은 아니다)
        v = [str(r.get(c) or "").strip() for r in rows] if re.search(r"(?:위치|장소)$", flat(c)) else []
        v = [x for x in v if x]
        if len(v) > 1 and sum(bool(re.search(r"[시군구읍면]\s+\S+(?:로|길|동|리)\s*\d", x)) for x in v) * 2 > len(v):
            return "시설"
    for c in cols[:6]:
        v = [str(r.get(c) or "").strip() for r in rows]
        v = [x for x in v if x and x not in ("합계", "계", "총계", "소계")]
        if len(v) > 1:
            for u, known in places:
                if sum(x in known for x in v) * 2 > len(v):
                    return u
    return NO_PLACE


def look(tables, subject, places):
    """[(칸, 줄들 | 받을 때 적어 둔 것(spans.measure) | None)] 에서 공간 단위, 연도 범위, 코드가 붙은 줄을 읽는다.
    Release 표는 줄을 읽지 않고 meta.json 에 적힌 값을 쓴다. 적힌 값도 없으면(None) 연도와 코드는 빈칸."""
    if not tables:
        return "", "", ""
    order = ["학교", "대학", "읍면동", "시설", "시군구", "교육지원청", "시도", NO_PLACE]
    u = min((unit(c, r if isinstance(r, list) else [], subject, places) for c, r in tables), key=order.index)
    seen = [(c, r) for c, r in tables if isinstance(r, list)]
    noted = [r for _, r in tables if isinstance(r, dict)]
    title = years(re.findall(r"(?<!\d)(?:19|20)\d\d(?=년|학년|_|\)|$)", subject))
    vals = [v for c, rows in seen for v in year_values(c, rows)] + [v for r in noted for v in r["연도 범위"].split("~")]
    y = years(vals) or years(v for c, _ in tables for v in year_cols(c)) or title
    n = sum(coded(c, r) for c, r in seen) + sum(r["코드가 붙은 줄"] for r in noted)
    if len(seen) + len(noted) < len(tables):
        return u, y, "" if any(CODE.match(flat(k)) for c, r in tables if r is None for k in c) else n
    return u, y or ONE_TIME, n


def one_row(name, rows, pk="", i=0, noted=""):
    """줄 하나가 무엇인지(collectors/unit.py 와 같은 규칙). 받을 때 적은 것, 사람이 보고 적은 것, 표를 읽은 것 차례. 못 읽은 표는 빈칸."""
    if noted or not isinstance(rows, list):
        return noted
    if not rows:
        return EMPTY
    return (row_unit.seen(pk, i) if pk else "") or row_unit.look(list(rows[0]), rows, name, clean.people_table)[0]


COURSE = re.compile(r"(?:강좌|강의|과정|교육|프로그램|행사|과목|연수|체험|훈련|차수|일정|수강상세)(?:명|이름|제목)$|(?:교육과정|교육프로그램|강좌|프로그램)$|^LCTRE_NM$")
WHEN = re.compile(r"시작|개강|종강|기간|일시|교육일|강의일|차수|기수|회차|정원|모집|접수|^EDC_START_DAY$")
STARTS = re.compile(r"(?:시작|개강|종료|종강)(?:일|일자|일시|날짜)$|^(?:교육|강의|강좌|행사|운영|연수|훈련)일시$")   # 접수와 신청의 때는 아래에서 뺀다
LESSON_ID = re.compile(r"(?:강좌|강의)(?:아이디|ID|번호|코드)$", re.I)
CLUB = re.compile(r"^(?:학습)?동아리(?:명|이름|명칭)$")
PLACE = re.compile(r"^(?:시설|교육관|기관|수련관|도서관|학교|센터|박물관)명$")


def refine(kind, cols, rows=None):
    """규칙(unit.py)이 정한 갈래를 표의 칸으로 한 번 더 본다. 사람과 모름은 건드리지 않는다.
    강좌 이름과 때가 함께 있으면 정원이나 시간을 잰 칸이 있어도 한 줄은 강좌 하나다. 시설 이름이 있고 과정 이름이 없으면('종목명' 뿐) 시설이다."""
    names = {flat(c): c for c in cols}
    says = lambda c: not rows or sum(bool(re.search(r"[가-힣A-Za-z]", str(r.get(c) or ""))) for r in rows[:300]) * 2 > len(rows[:300])  # noqa: E731
    course = any(COURSE.search(n) and says(c) for n, c in names.items())
    place = any(PLACE.match(n) for n in names)
    if kind in ("집계", "과정과 행사") and CLUB.search(next((n for n in names if not row_unit.ID.search(n)), "")) and not any(re.search("수상|대회", n) for n in names):
        return "기관과 시설"   # 동아리 하나가 한 줄. 회원 수가 있어도 센 표가 아니다
    if kind == "집계" and course and (any(STARTS.search(n) and not re.search("접수|신청", n) for n in names) or LESSON_ID.search(next(iter(names)))):
        return "과정과 행사"   # 첫 칸이 기관 이름이어도 강좌마다 여는 날이 있거나 강좌 번호로 시작하면 한 줄이 강좌 하나
    if kind in ("집계", "기관과 시설") and course and any(WHEN.search(n) for n in names) and (kind == "집계" or "LCTRE_NM" in names) and not PLACE.match(next(iter(names))):
        return "과정과 행사"
    if kind == "과정과 행사" and place and not course and not any(re.search(r"강좌|강의|과정|교육(?!관)|프로그램|행사|수강|과목|연수|체험|시험|자격|훈련|공연|전시|대회|학습|동아리|축제|캠프", n) for n in names):
        return "기관과 시설"
    return kind


TWICE = (("LCTRE_NM", "EDC_START_DAY"), ("CLS_CO_NM", "CLS_CO_YR"), ("OPEN_FCLTY_NM", "OPEN_LC_NM"), ("FLCT_NM",))   # 표준데이터에서 한 줄을 알아보는 칸


def twice(rows):
    """이름이 바뀐 시도(광주광역시, 전라남도 → 전남광주통합특별시 등)의 같은 줄이 옛 이름과 새 이름으로 함께 든 수. 더하면 두 번 센다."""
    key = next((k for k in TWICE if rows and all(c in rows[0] for c in k)), None)
    if not key:
        return 0
    names = re.compile(r"(%s)(?=\s|$)" % "|".join(sorted({*S.MERGED, *S.MERGED.values()})))
    old, new = [], set()
    for r in rows:
        m = next((m for m in (names.match(str(v or "")) for v in r.values()) if m), None)
        if m:
            k = (S.MERGED.get(m.group(1), m.group(1)), *(re.sub(r"\s", "", str(r[c] or "")) for c in key))
            old.append(k) if m.group(1) in S.MERGED else new.add(k)
    return sum(k in new for k in old)


def kinds(found):
    """표마다의 '줄 하나' 를 많은 것부터 한 칸에. 못 읽은 표가 하나라도 있으면 빈칸으로 두어 센다."""
    return "" if not found or "" in found else " · ".join(k for k, _ in collections.Counter(found).most_common())


def known_rows(folder):
    try:
        return sum(S.num(r["값"]) for r in read(os.path.join(folder, "by_sigungu.csv")) if r.get("시군구") and r.get("항목") in ("줄 수", "건수", "개수"))
    except (OSError, KeyError):
        return ""


def portal_rows(root, places):
    ps = sorted(glob.glob(os.path.join(root, "data", "portal", "*", "meta.json")))
    return [r for r in spread(portal_row, [(p, places) for p in ps]) if r]


def spread(fn, jobs):
    """표가 많아 여러 갈래로 나눠 읽는다. 순서는 그대로."""
    if len(jobs) < 50:
        return [fn(j) for j in jobs]
    with multiprocessing.Pool() as pool:
        return pool.map(fn, jobs, chunksize=16)


def base_day(m, path=None):
    """기준일. 포털 목록의 날짜(수정일)와 표의 날짜가 다른 것은 catalog/row_unit.json '기준일 본 것' 을 따른다. 원본이 바뀌면(sha256) 따르지 않는다."""
    told = (S.load_json(path or row_unit.RULES).get("기준일 본 것") or {}).get(m["번호"]) or {}
    return told["기준일"] if told and told["원본 sha256"] == m.get("원본 sha256") else m["기준일"]


def portal_row(job):
    p, places = job
    m, d = S.load_json(p), os.path.dirname(p)
    if m.get("상태") in ("주소만", "표 아님"):   # 받은 것이 아니므로 대조표에만
        return None
    tabs, found, lost, held, both = [], [], 0, 0, 0
    for i, t in enumerate(m.get("표", []), 1):
        if t.get("파일") and row_unit.seen(m["번호"], i) == row_unit.PERSON:   # 내리기로 적은 표. 다시 거르기(reclean.py)가 아직 안 돌았어도 내린 것으로 센다
            found.append(row_unit.PERSON)
            held += 1
        elif t.get("파일"):
            f = os.path.join(d, str(t["파일"]))
            rows = read(f) if not str(t["파일"]).startswith("http") and os.path.exists(f) else t if "연도 범위" in t and "코드가 붙은 줄" in t else None
            tabs.append((t.get("칸") or [], rows))
            told = row_unit.seen(m["번호"], i)   # 표를 보고 적은 것이 받을 때 규칙이 적은 것보다 앞선다
            k = one_row(m["자료"], rows, m["번호"], i, "" if rows == [] else told or t.get("줄 하나", ""))
            found.append(k if told else refine(k, t.get("칸") or [], rows if isinstance(rows, list) else None))
            both += twice(rows) if isinstance(rows, list) else 0
            lost += S.num(t.get("건수")) if rows == [] else 0   # 받은 줄이 있다고 적혔는데 올라간 표가 비었다
        else:
            found.append(t.get("줄 하나") or ("집계" if small_counts([t]) else row_unit.PERSON))   # 안 올린 표. '줄 하나' 를 적기 전에 내린 것은 모두 사람 단위라 내렸다
    u, y, c = look(tabs, m["자료"], places)
    state = m["상태"] if not held else "정리본 일부만" if tabs else "정리본 없음"
    closed = state in ("정리본 없음", "정리본 일부만")
    if closed and not y:
        y = UNREAD
    can = can_open(m["이용조건"], state)
    if closed and row_unit.PERSON not in found:
        can = "아니오(줄 하나가 무엇인지 모름)" if row_unit.UNKNOWN in found else "아니오(작은 학생 수를 못 가림)"
    return {"이름": m["자료"], "기관": m["제공기관"], "갈래": m["갈래"], "원천": m["원천"], "저장소": "edu-data", "폴더": "data/portal/" + m["번호"],
                "상태": state, "수집일": m["수집일"], "기준일": base_day(m), "건수": S.num(m["건수"]) - lost, "줄 하나": kinds(found), "공간 단위": u or (("사람" if row_unit.PERSON in found else UNREAD) if closed else ""), "연도 범위": y,
                "코드가 붙은 줄": 0 if closed and c == "" else c, "시군구를 아는 줄": known_rows(d), "이용조건": m["이용조건"], "공개 가능 여부": can, "두 번 세는 줄": both or ""}


def world_rows(root):
    """해외는 원천마다 한 줄. 사람 단위라 내리기로 한 표(personal_private.json)는 상태표가 바뀌기 전이라도 세지 않는다."""
    out = []
    held = {k for k, v in ((S.load_json(os.path.join(root, "catalog", "personal_private.json")).get("자료") or {}).get("world") or {}).items() if v.get("통째로 비공개")}
    for p in sorted(glob.glob(os.path.join(root, "data", "world", "*", "meta.json"))):
        m, d = S.load_json(p), os.path.dirname(p)
        items = [r for r in S.load_csv(os.path.join(d, "catalog.csv")) if r["상태"] == "성공" and f"{os.path.basename(d)}/{r['id']}" not in held]
        if not items:
            continue
        days = [x.group(0) for r in items for x in [re.search(r"(?:19|20)\d\d-\d\d-\d\d", r["갱신일"])] if x]
        out.append({"이름": m["자료"], "기관": "", "갈래": "해외 교육 통계", "원천": S.link(m["원천"]), "저장소": "edu-data", "폴더": "data/world/" + os.path.basename(d),
                    "상태": m["상태"], "수집일": m["수집일"], "기준일": max(days) if days else "원천에 갱신일 없음", "건수": sum(S.num(r["줄"]) for r in items), "줄 하나": "표마다 다름", "공간 단위": "표마다 다름", "연도 범위": "표마다 다름",
                    "코드가 붙은 줄": 0, "시군구를 아는 줄": "", "이용조건": m["이용조건"], "공개 가능 여부": can_open(m["이용조건"]), "두 번 세는 줄": ""})
    return out


def culture_rows(repos, places):
    """문화 쪽에 이미 있는 교육 자료. 다시 받지 않고 저장소와 폴더로 가리킨다."""
    rows = [r for r in S.load_json(os.path.join(repos, S.GOV, "catalog", "all_index.json")).get("자료", [])
            if r["저장소"] in LISTED and (S.is_edu(r["자료"]) or r["폴더"] in BASE) and not str(r["상태"]).startswith("실패")]
    return spread(culture_row, [(r, repos, places) for r in rows])


def culture_seen(folder, path=None):
    """문화 쪽 자료를 직접 보고 적은 '줄 하나'(catalog/row_unit.json 의 '문화 쪽 본 것'). 없으면 이 저장소의 같은 포털 자료를 보고 적은 것. 그것도 없으면 빈칸."""
    d, pk = S.load_json(path or row_unit.RULES), re.fullmatch(r"data/(\d+)", folder)
    return (d.get("문화 쪽 본 것") or {}).get(folder, "") or (pk and (d.get("본 것") or {}).get(pk.group(1))) or ""


def culture_row(job):
    r, repos, places = job
    d = os.path.join(repos, r["저장소"], r["폴더"] if r["폴더"].startswith("data/") else "data/" + r["폴더"])
    lic = re.sub(r"^공공데이터포털 이용허락범위: ", "", str(r["이용조건"]))
    u, y, c = "", str(r["연도 범위"] or ""), r["코드 붙은 줄"]
    meta = S.load_json(os.path.join(d, "meta.json"))
    names = ("latest.csv.gz", "list.csv", "index.csv", "items.csv") + (("by_sigungu.csv",) if r["폴더"] == "data/population" else ())
    f = next((x for x in (os.path.join(d, n) for n in names) if os.path.exists(x)), "")
    kind = row_unit.PERSON if "개인정보" in str(meta.get("정리본 안 둔 이유")) else culture_seen(r["폴더"])
    both = ""
    if f:
        rows = read(f)
        kind = kind or refine(one_row(r["자료"], rows), list(rows[0]) if rows else [], rows)
        both = twice(rows) or ""
        if "EDC_START_DAY" in (rows[0] if rows else {}):   # 강좌 표준데이터는 해를 시작일로 안다
            y = years([x["EDC_START_DAY"] for x in rows]) or y
        lu, ly, lc = look([(list(rows[0]) if rows else [], rows)], r["자료"], places)
        if f.endswith("items.csv") or r["폴더"] == "data/population":   # 회의일 칸, 달마다 쌓은 파일 이름과 기준 달
            ly = years([x.get("회의일") for x in rows] if f.endswith("items.csv") else re.findall(r"by_sigungu_(\d{4})", " ".join(os.listdir(d))) + [r["기준일"]]) or ly
        u, y, c = lu, y or ly, max(S.num(c), lc)
    else:   # 표를 안 올린 자료는 meta.json 에 적힌 칸 이름으로만 본다
        cols = meta.get("남긴칸") or meta.get("남긴 칸") or []
        u = unit(cols, [], r["자료"], places) if cols else ""
        y = y or years(year_cols(cols)) or (ONE_TIME if cols and not any(YEAR.match(flat(k)) for k in cols) else "")
    old = {"미확인": "", "해당 없음": NO_PLACE}.get(r["공간 단위"], r["공간 단위"])
    if r["폴더"] in ("data/schoollib", "data/schoolinfo", "data/school-location", "data/closed-school"):
        old = "학교"
    n = r["건수"] if isinstance(r["건수"], int) else sum(v for v in r["건수"].values() if isinstance(v, int)) if isinstance(r["건수"], dict) else ""
    if r["폴더"] == "data/schoollib":   # 세 표(자료보유, 운영, 이용)의 줄을 모두 더한 수
        n = sum(S.load_json(os.path.join(d, "meta.json")).get("줄 수", {}).values())
    if "원본만" in str(r["상태"]):
        old, y, kind = old or NO_TABLE, y or NO_TABLE, kind or NO_TABLE
        n = NO_TABLE if n == "" else n
    elif r["비공개로 옮김"] and not u:
        old, y = old or "비공개라 안 읽음", y or "비공개라 안 읽음"
    if not f and not u and not old:
        old = UNREAD
    if not f:
        y = y or UNREAD
    if f and old == "시설" and u == NO_PLACE and r["폴더"] not in BASE:   # 문화 쪽 색인은 '위치', '교육장소', '바로가기 주소' 칸도 시설로 본다. 표를 읽었으면 이 저장소와 같은 규칙을 따른다
        old = NO_PLACE
    can = can_open(lic, closed=bool(r["비공개로 옮김"]))
    if can.startswith("예") and kind in (row_unit.PERSON, row_unit.UNKNOWN, ""):   # 정리층이 사람 단위 자료를 읽지 않게. 못 가린 것과 못 읽은 것도 '예' 로 두지 않는다
        can = "아니오(사람 단위 자료)" if kind == row_unit.PERSON else "미확인(줄 하나가 무엇인지 모름)" if kind else "미확인(표를 안 읽음)"
    return {"이름": r["자료"], "기관": r["자료"].partition("_")[0] if "_" in r["자료"] else "", "갈래": BASE.get(r["폴더"]) or S.axis(r["자료"]), "원천": S.link(r["원천"]) or r["원천"],
                "저장소": r["저장소"], "폴더": r["폴더"], "상태": r["상태"], "수집일": r["수집일"], "기준일": r["기준일"], "건수": n, "줄 하나": kind or NOT_READ,
                "공간 단위": old if old and u in ("", NO_PLACE) or r["폴더"] in BASE else u, "연도 범위": y, "코드가 붙은 줄": c, "시군구를 아는 줄": known_rows(d), "이용조건": lic,
                "공개 가능 여부": can, "두 번 세는 줄": both}


def copies(index, notes):
    """포털의 같은 자료가 이 저장소와 문화 쪽에 다 있으면 '같은 자료' 에 서로의 자리를 적는다(둘을 더하면 두 번 센다).
    한쪽이 사람 단위거나 무엇인지 몰라 닫혔으면 다른 쪽도 '예' 로 두지 않는다. 표를 직접 보고 적은 것(문화 쪽 본 것)과 합성 자료는 그대로 둔다.
    '가공에 안 쓰는 것' 은 사람을 가리키는 칸은 없으나 한 줄이 한 사람의 기록 한 건인 표."""
    same = collections.defaultdict(list)
    for r in index:
        r["같은 자료"] = ""
        m = re.search(r"data\.go\.kr/data/(\d+)", r["원천"])
        if m:
            same[m.group(1)].append(r)
        if r["폴더"] in (notes.get("가공에 안 쓰는 것") or {}) and r["공개 가능 여부"].startswith("예"):
            r["공개 가능 여부"] = "아니오(사람 단위 자료)"
    seen = notes.get("문화 쪽 본 것") or {}
    for rs in same.values():   # 큰 표는 Release 에 있어 줄을 안 읽는다. 줄 수까지 같은 사본을 읽었으면 거기서 센 것을 옮긴다
        for r in rs:
            twin = next((x for x in rs if x["저장소"] != r["저장소"] and r["건수"] and str(x["건수"]) == str(r["건수"])), None)
            if twin and r["저장소"] == "edu-data" and r["상태"] == "성공":
                r["두 번 세는 줄"] = r["두 번 세는 줄"] or twin["두 번 세는 줄"]
                if r["연도 범위"] == ONE_TIME and re.match(r"(?:19|20)\d\d", twin["연도 범위"]):
                    r["연도 범위"] = twin["연도 범위"]
    for rs in same.values():
        if len({r["저장소"] for r in rs}) < 2:
            continue
        shut = [r for r in rs if re.search("사람 단위|줄 하나가 무엇인지", r["공개 가능 여부"])]
        for r in rs:
            r["같은 자료"] = " · ".join(f"{x['저장소']} {x['폴더']}" for x in rs if x["저장소"] != r["저장소"])
            if shut and r not in shut and r["공개 가능 여부"].startswith("예") and r["폴더"] not in seen and r["줄 하나"] != "합성 자료":
                r["공개 가능 여부"] = "아니오(같은 자료가 사람 단위)" if any("사람" in x["공개 가능 여부"] for x in shut) else "미확인(같은 자료의 줄 하나를 모름)"
    return index


def carry(index, old):
    """줄을 안 읽는 큰 표(Release)는 '연도 범위' 와 '두 번 세는 줄' 을 문화 쪽 사본에서 옮긴다(copies). 사본만 새로 받아져 줄 수가 달라지면 옮길 데가 없어지므로,
    우리 표가 그대로면(받은 날과 건수가 같음) 앞 판의 값을 지킨다. 우리 표가 새로 받아졌으면 지키지 않는다."""
    was = {(r["저장소"], r["폴더"]): r for r in old}
    for r in index:
        o = was.get((r["저장소"], r["폴더"]))
        if not o or r["저장소"] != "edu-data" or r["상태"] != "성공" or any(str(o.get(c)) != str(r[c]) for c in ("상태", "수집일", "건수")):
            continue
        if r["연도 범위"] == ONE_TIME and re.match(r"(?:19|20)\d\d", o.get("연도 범위") or ""):
            r["연도 범위"] = o["연도 범위"]
        r["두 번 세는 줄"] = r["두 번 세는 줄"] or o.get("두 번 세는 줄") or ""
    return index


def shut_repos(index):
    """저장소가 비공개인 자료는 원천 조건이 '예' 여도 '예' 로 두지 않는다. 다른 판정(사람 단위 등)은 그대로. copies 뒤에 부른다."""
    for r in index:
        shut = r["저장소"] in SHUT_REPOS
        r["저장소 공개"] = "비공개" if shut else "공개"
        if shut and r["공개 가능 여부"].startswith("예"):
            r["공개 가능 여부"] = "안에서만(저장소 비공개, 원천 조건은 %s)" % r["공개 가능 여부"]
    return index


def compare(root, index):
    """후보(포털 교육 목록)마다 받았는지, 어디 있는지, 안 받았으면 왜인지."""
    state = {s["pk"]: s for s in S.load_csv(os.path.join(root, "data", "portal", "_state.csv"))}
    empty = {os.path.basename(r["폴더"]) for r in index if r["저장소"] == "edu-data" and r["줄 하나"] == EMPTY}
    have, down = collections.defaultdict(list), {}   # down: 받은 뒤에 사람 단위로 보고 내린 자료(_state.csv 에는 '성공' 으로 남음)
    for r in index:
        if r["저장소"] == "edu-data" and r["상태"] == "정리본 없음":
            down[os.path.basename(r["폴더"])] = r["공개 가능 여부"].partition("(")[2].rstrip(")")
        m = re.search(r"data\.go\.kr/data/(\d+)", r["원천"])
        if m and r["저장소"] != "edu-data":
            have[m.group(1)].append(f"{r['저장소']} {r['폴더']}")
    out = []
    for c in S.load_csv(os.path.join(root, "catalog", "edu_catalog.csv")):
        s, day, why, at = state.get(c["pk"]), "", "", ""
        if s:
            day = s["수집일"]
            got = {"성공": "받음", "바깥 링크": "안 받음", "주소만": "안 받음", "표 아님": "안 받음"}.get(s["상태"], "실패" if s["상태"] == "실패" else "받았으나 안 올림")
            at, why = ("edu-data data/portal/" + c["pk"], "") if got == "받음" else ("", s["비고"] or s["상태"])
            if got == "받음" and c["pk"] in down:
                got, at, why = "받았으나 안 올림", "", "올리지 않음: " + down[c["pk"]]
            elif got == "받음" and c["pk"] in empty:
                got, at, why = "받았으나 안 올림", "", "올라간 표가 비어 있음(다시 받을 것)"
        elif c["pk"] in have:
            got, at = "문화 쪽에 있음", " · ".join(have[c["pk"]])
        elif c["이미 있음"]:
            got, why = "문화 쪽에 있음", "문화 쪽 색인에서 폴더를 못 찾음"
        elif c["유형"] == "API":
            got, why = "아직", "키 필요: " + c["신청 구분"]
        else:
            got, why = "아직", "차례 기다림"
        out.append({"번호": c["pk"], "유형": c["유형"], "갈래": c["갈래"], "후보": c["자료"], "연 날짜": day, "받음 여부": got, "안 받은 까닭": why, "있는 곳": at})
    return out


def locate(addr, codes):
    """주소에서 (시도, 시군구)를 행정구역 코드표의 이름으로. 일반구까지 있으면 일반구로."""
    t = str(addr or "").split()
    if not t:
        return None
    sido = SIDO.get(t[0]) or S.MERGED.get(t[0], t[0])
    if sido == S.SEJONG:
        return S.SEJONG, S.SEJONG
    for n in (3, 2):
        k = (sido, " ".join(t[1:n]))
        k = S.MOVED.get(k, k)
        if len(t) >= n and k in codes:
            return k
    return None


def city(k):
    return (k[0], k[1].split()[0]) if k else None


def school_region(rows, codes):
    out = []
    for r in rows:
        k = locate(r["RDNMADR"], codes) or locate(r["LNMADR"], codes)
        out.append({"학교ID": r["SCHOOL_ID"], "학교명": r["SCHOOL_NM"], "학교급": r["SCHOOL_SE"], "설립": r["FOND_TYPE"], "본교분교": r["BNHH_SE"], "운영상태": r["OPER_STTUS"], "설립일": r["FOND_DATE"],
                    "시도": k[0] if k else "", "시군구": k[1] if k else "", "시군구코드": codes.get(k, ""), "시 단위 코드": codes.get(city(k), ""),
                    "시도교육청코드": r["CDDC_CODE"], "시도교육청": r["CDDC_NM"], "교육지원청코드": r["EDC_SPORT"], "교육지원청": r["EDC_SPORT_NM"], "학교알리미 코드": "", "기준일": r["REFERENCE_DATE"]})
    return sorted(out, key=lambda r: (r["시군구코드"], r["학교급"], r["학교명"], r["학교ID"]))


def add_disclosure_code(schools, rows, codes):
    """학교알리미 코드를 붙인다. 원천은 공공누리 1유형으로 공개된 급식 실시 현황(15048978, 2021년도)이라 그 뒤에 문 연 학교는 빈칸.
    이름, 학교급, 시군구가 같고 하나뿐이면 잇고, 시군구가 나뉘거나 이름이 바뀐 곳은 시도 안에서 양쪽 모두 하나뿐일 때만 잇는다."""
    kind = {"2": "초등학교", "3": "중학교", "4": "고등학교"}
    near, wide, mine = collections.defaultdict(set), collections.defaultdict(set), collections.Counter()
    for r in rows:
        k, t = locate(r["지역"], codes), (r["지역"].split() or [""])[0]
        a = key_name(r["학교명"]), kind.get(r["학교급코드"], ""), k[0] if k else S.MERGED.get(t, t)
        wide[a].add(r["정보공시 학교코드"])
        near[a + (city(k)[1] if k else "",)].add(r["정보공시 학교코드"])
    keys = [(key_name(s["학교명"]), s["학교급"], s["시도"]) for s in schools]
    mine.update(keys)
    for s, a in zip(schools, keys):
        hit = near.get(a + ((s["시군구"].split() or [""])[0],), set()) or (wide.get(a, set()) if mine[a] == 1 else set())
        s["학교알리미 코드"] = next(iter(hit)) if len(hit) == 1 else ""
    twice = collections.Counter(s["학교알리미 코드"] for s in schools)
    for s in schools:   # 한 코드가 두 학교에 붙으면 둘 다 비운다
        if twice[s["학교알리미 코드"]] > 1:
            s["학교알리미 코드"] = ""
    return schools


def office_region(schools):
    off, sgg = collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for r in schools:
        if r["시군구"]:
            o, c = (r["교육지원청코드"], r["교육지원청"], r["시도"]), r["시군구"].split()[0]
            off[o][c, r["시 단위 코드"]] += 1
            sgg[r["시도"], c].add(o)
    out = []
    for (code, name, sido), cs in sorted(off.items()):
        many = any(len(sgg[sido, c]) > 1 for c, _ in cs)
        note = "시군구 여럿을 맡음" if len(cs) > 1 else "한 시군구를 여럿이 나눠 맡음" if many else "하나씩 맞음"
        out += [{"교육지원청코드": code, "교육지원청": name, "시도": sido, "시군구": c, "시군구코드": k, "학교 수": n, "맞음": note} for (c, k), n in sorted(cs.items())]
    return out


def key_name(v):
    """'하양초등학교 화성분교장' 과 '하양초 화성분교' 를 같게."""
    v = re.sub(r"\([^)]*\)|\s|^구\.|[·ㆍ.]", "", str(v or ""))
    return re.sub(r"분교장$", "분교", v.replace("초등학교", "초").replace("고등학교", "고").replace("중학교", "중"))


def level(name, given=""):
    m = re.match(r"초|중|고", str(given or ""))
    if m:
        return LEVEL[m.group(0)]
    m = re.search(r"초(?:등학교)?(?=$|.*분교|\()|(?:여|상|농|공|종합|)고(?:등학교)?$|중(?:학교)?(?=$|.*분교|\()", str(name))
    return "" if not m else "초등학교" if m.group(0).startswith("초") else "중학교" if m.group(0).startswith("중") else "고등학교"


BLOTTED = collections.Counter()
C_NAME = re.compile(r"^(?:학교명|폐교명|폐지학교명|구분\(폐교명\)|CLS_CO_NM)$")
C_YEAR = re.compile(r"^(?:폐교(?:연도|년도|일자|년월일)|폐지일자|CLS_CO_YR)$")
C_LEVEL = re.compile(r"^(?:학교급명|학교급구분명|급별|SCHL_RK_SE_NM)$")
C_ADDR = re.compile(r"^(?:주소|소재지(?:도로명주소|지번주소)?|RDNMADR|LNMADR)$")
C_INTO = re.compile(r"^통합학교(?:명)?$")


def closed_source(rows, org, src, codes):
    """폐교 표 하나를 같은 칸으로. 이름과 해가 없는 줄은 뺀다."""
    if not rows:
        return []
    pick = lambda p: [c for c in rows[0] if p.match(re.sub(r"\s", "", c))]  # noqa: E731
    cn, cy, cl, ca, ci = (pick(p) for p in (C_NAME, C_YEAR, C_LEVEL, C_ADDR, C_INTO))
    if not cn or not cy:
        return []
    org = org.split()[0] if org else ""
    home = next((s for s in sorted(set(SIDO.values())) if org.startswith(s)), "")
    by_city = collections.defaultdict(set)
    for s, g in codes:
        by_city[s, g.split()[0]].add(g)
    out = []
    for r in rows:
        name, y = str(r[cn[0]] or "").strip(), year_of(r[cy[0]])
        if "지움]" in name:   # 이름 거르기가 '○○분교장' 을 사람 이름으로 잘못 지운 줄. 어느 분교인지 알 수 없다
            BLOTTED[src] += 1
            continue
        if not name or not y or re.search(r"대학|유치원$|^엑셀등록\d+번$", name):
            continue
        sido = home or SIDO.get(str(r.get("지역") or "").strip(), "")
        where = None
        for a in [r[c] for c in ca]:
            where = locate(a, codes) or locate(f"{sido} {a}", codes)
            if where:
                break
        if not where and sido:   # 교육지원청 이름이 시군구 하나인 곳(경북 경주 등)
            g = [x for x in re.split(r"[\s_]", str(r.get("교육청") or r.get("SGG_NM") or "")) if x]
            hit = [(sido, g[0] + e) for e in ("", "시", "군") if g and (sido, g[0] + e) in by_city]
            where = hit[0] if len(hit) == 1 else None
        k = city(where)
        out.append({"학교명": name, "학교급": level(name, r[cl[0]] if cl else ""), "해": y, "시도": k[0] if k else sido, "시군구": k[1] if k else "", "통합": str(r[ci[0]] or "").strip() if ci else "", "출처": src})
    return out


def school_closed(items, codes):
    """여러 폐교 표를 학교마다 한 줄로. 시군구를 모르는 줄은 같은 시도에 같은 이름이 한 곳뿐일 때만 합친다."""
    place = collections.defaultdict(set)
    for r in items:
        if r["시군구"]:
            place[r["시도"], key_name(r["학교명"])].add(r["시군구"])
    box = collections.defaultdict(list)
    for r in items:
        k = r["시도"], key_name(r["학교명"])
        g = r["시군구"] or (next(iter(place[k])) if len(place[k]) == 1 else "")
        box[k[0], g, k[1]].append(r)
    out = []
    for (sido, g, _), rs in sorted(box.items()):
        ys = collections.Counter(r["해"] for r in rs)
        first = lambda c: next((r[c] for r in rs if r[c]), "")  # noqa: E731
        out.append({"학교명": max((r["학교명"] for r in rs), key=len), "학교급": first("학교급"), "시도": sido, "시군구": g, "시 단위 코드": codes.get((sido, g), ""),
                    "문 닫은 해": ys.most_common(1)[0][0], "출처마다 다른 해": "·".join(sorted(ys)) if len(ys) > 1 else "", "합쳐진 학교": first("통합"), "출처": " · ".join(sorted({r["출처"] for r in rs}))})
    return out


def disclosure(repos, schools, closed):
    """학교알리미 학교 코드 표(비공개용). 이름, 학교급, 시군구가 모두 같고 하나뿐일 때만 잇는다."""
    seen = {}
    for p in sorted(glob.glob(os.path.join(repos, S.GOV, "data", "schoollib", "*", "*_운영현황.csv"))):
        y, kind = os.path.basename(os.path.dirname(p)), os.path.basename(p).split("_")[0]
        for r in read(p):
            seen.setdefault(r["SCHUL_CODE"], {})[y] = (r, kind)
    last = max((y for v in seen.values() for y in v), default="")
    want, shut = collections.defaultdict(list), collections.defaultdict(list)
    for s in schools:
        want[key_name(s["학교명"]), s["학교급"], s["시도"], s["시군구"].split()[0] if s["시군구"] else ""].append(s["학교ID"])
    for c in closed:
        shut[key_name(c["학교명"]), c["시도"]].append(c)
    out = []
    for code, v in sorted(seen.items()):
        y = max(v)
        r, kind = v[y]
        t = r["ADRCD_NM"].split()
        sido = t[0] if t else ""
        g = S.SEJONG if sido == S.SEJONG else t[1] if len(t) > 1 else ""
        lv = {"초등": "초등학교"}.get(kind, kind)
        hit = want.get((key_name(r["SCHUL_NM"]), lv, sido, g), [])
        gone = [c for c in shut.get((key_name(r["SCHUL_NM"]), sido), []) if c["시군구"] in ("", g) and c["문 닫은 해"] >= y] if y < last else []
        how = "이름·학교급·시군구 같음" if len(hit) == 1 else "같은 이름이 여럿" if hit else "표준데이터에 없는 갈래" if kind in ("특수", "각종") else "못 이음"
        out.append({"학교알리미 코드": code, "학교명": r["SCHUL_NM"], "갈래": kind, "시군구": r["ADRCD_NM"].strip(), "시군구코드": r["ADRCD_CD"][:5], "교육지원청": r["JU_ORG_NM"], "분교": r["BNHH_YN"],
                    "첫 공시": min(v), "마지막 공시": y, "학교ID": hit[0] if len(hit) == 1 else "", "잇기": how, "문 닫은 해": gone[0]["문 닫은 해"] if len(gone) == 1 else "",
                    "합쳐진 학교": gone[0]["합쳐진 학교"] if len(gone) == 1 else ""})
    return out


def write(path, rows, cols=None):
    b = io.StringIO()
    w = csv.DictWriter(b, cols or list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    data = b.getvalue().encode("utf-8-sig")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(gzip.compress(data, mtime=0) if path.endswith(".gz") else data)


def fallen(old, new):
    """앞 판보다 건수가 20% 넘게 준 자료와 사라진 자료."""
    key = lambda r: (r["저장소"], r["폴더"], r["이름"])  # noqa: E731
    now, out = {key(r): r for r in new}, []
    where = {key(r)[:2]: r for r in new}   # 이름만 바뀐 자료는 폴더로 찾는다
    for r in old:
        a, n = S.num(r["건수"]), now.get(key(r)) or where.get(key(r)[:2])
        if n is None:
            out.append({"이름": r["이름"], "폴더": r["폴더"], "앞": a, "뒤": "없음"})
        elif a and S.num(n["건수"]) < a * 0.8:
            out.append({"이름": r["이름"], "폴더": r["폴더"], "앞": a, "뒤": S.num(n["건수"])})
    return out


def build(root, repos, private="", today=None, log=print):
    today = today or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date().isoformat()
    cat = os.path.join(root, "catalog")
    local = lambda repo, path: S.fetch(repo, path, repos)  # noqa: E731
    codes = {(r["시도"], r["시군구"]): r["시군구코드"] for r in read(os.path.join(repos, S.GOV, "data", "codes", "sigungu.csv"))}
    short = set(SIDO) | set(SIDO.values()) | {k[0] for k in codes}
    places = [("시군구", {k[1] for k in codes} | {k[1].split()[-1] for k in codes}), ("시도", short)]
    BLOTTED.clear()
    old = S.load_csv(os.path.join(cat, "index.csv"))
    index = portal_rows(root, places) + world_rows(root) + culture_rows(repos, places)
    shut_repos(carry(copies(index, S.load_json(row_unit.RULES)), old))
    cmp_ = compare(root, index)
    schools = school_region(S.standard(root, S.SCHOOL, local)[0], codes)
    meal = [r for f in sorted(glob.glob(os.path.join(root, "data", "portal", "15048978", "[0-9]*.csv.gz"))) for r in read(f)]
    add_disclosure_code(schools, meal, codes)
    items = closed_source(S.standard(root, S.CLOSED, local)[0], "", "전국폐교재산 표준데이터 15107729", codes)
    for r in index:
        if r["저장소"] == "edu-data" and re.search("폐교", r["이름"]) and "대학" not in r["이름"] and not r["폴더"].endswith(S.CLOSED):   # 폐교 표준데이터는 위에서 읽었다
            for f in sorted(glob.glob(os.path.join(root, r["폴더"], "[0-9]*.csv.gz"))):
                items += closed_source(read(f), r["기관"], f"{r['기관'].split()[-1]} {os.path.basename(r['폴더'])}", codes)
    closed, offices = school_closed(items, codes), office_region(schools)
    write(os.path.join(cat, "index.csv"), index, COLS)
    write(os.path.join(cat, "compare.csv"), cmp_)
    write(os.path.join(cat, "school_region.csv.gz"), schools)
    write(os.path.join(cat, "school_closed.csv.gz"), closed)
    write(os.path.join(cat, "office_region.csv"), offices)
    count = lambda rows, k: dict(collections.Counter(r[k] for r in rows).most_common())  # noqa: E731
    meta = {"자료": "교육 자료 색인과 학교·행정구역 코드표", "만든 날": today, "만든 것": "tools/build_catalog.py",
            "색인": {"건수": len(index), "저장소별": count(index, "저장소"), "저장소 공개별": count(index, "저장소 공개"), "갈래별": count(index, "갈래"), "줄 하나별": count(index, "줄 하나"), "공간 단위별": count(index, "공간 단위"), "공개 가능 여부별": count(index, "공개 가능 여부"),
                   "빈칸": {c: sum(r[c] in ("", None) for r in index) for c in MUST}, "미확인": {c: sum(str(r[c]).startswith("미확인") for r in index) for c in MUST}},
            "옛 이름과 새 이름의 같은 줄이 함께 있는 자료": {r["저장소"] + " " + r["폴더"]: r["두 번 세는 줄"] for r in index if r["두 번 세는 줄"]},
            "두 저장소에 다 있는 자료": sum(r["저장소"] == "edu-data" and r["같은 자료"] != "" for r in index),
            "대조표": {"건수": len(cmp_), "받음 여부별": count(cmp_, "받음 여부")},
            "학교표": {"학교": len(schools), "시군구코드 붙음": sum(r["시군구코드"] != "" for r in schools), "학교알리미 코드 붙음": sum(r["학교알리미 코드"] != "" for r in schools),
                    "원천": ["https://www.data.go.kr/data/15021148/standard.do", "https://www.data.go.kr/data/15048978/fileData.do (학교알리미 코드, 2021년도)"],
                    "이용조건": "공공데이터포털 표준데이터(출처: 한국교육시설안전원), 공공누리 1유형(출처: 교육부)",
                    "교육지원청": len({r["교육지원청코드"] for r in offices}), "교육지원청별 맞음": dict(collections.Counter({r["교육지원청코드"]: r["맞음"] for r in offices}.values()))},
            "폐교표": {"학교": len(closed), "시군구 앎": sum(r["시군구"] != "" for r in closed), "합쳐진 학교 앎": sum(r["합쳐진 학교"] != "" for r in closed), "출처마다 해가 다름": sum(r["출처마다 다른 해"] != "" for r in closed),
                    "학교 이름이 지워져 뺀 줄": dict(BLOTTED), "한계": "원천 폐교 자료를 합친 것. 교육청마다 싣는 범위가 달라 전체 폐교 수가 아님. 원천마다 이름을 달리 적은 학교(덕산초 대장분교장, 부천덕산초대장분교장)는 두 줄로 남음"},
            "올라간 표가 빈 자료": [r["폴더"] for r in index if EMPTY in r["줄 하나"]],
            "건수가 20% 넘게 줄거나 사라진 자료": fallen(old, index)}
    with open(os.path.join(cat, "index.meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    if private:
        rows = disclosure(repos, schools, closed)
        write(private, rows)
        log("학교알리미 코드", len(rows), count(rows, "잇기"), "마지막 공시", count(rows, "마지막 공시"), "문 닫은 해 앎", sum(r["문 닫은 해"] != "" for r in rows))
    log(json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", required=True)
    ap.add_argument("--private", default="")
    a = ap.parse_args()
    build(ROOT, a.repos, a.private)
