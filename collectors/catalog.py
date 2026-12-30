"""공공데이터포털 전체 목록에서 교육 자료를 모두 고른다(키 없음).

원천: 공공데이터활용지원센터 '목록개방현황'(포털 15062804, 매월, 이용허락범위 제한 없음). 파일을 그대로 내려받는다.
결과: catalog/edu_catalog.csv (교육 자료 전부: 파일, 오픈API, 표준데이터), catalog/edu_catalog.meta.json
- 담당 부서와 전화번호 칸은 저장하지 않는다.
- 문화 쪽(gov-lib-data catalog/all_index.json)에 이미 있는 자료는 '이미 있음' 칸에 자리를 적는다(다시 받지 않는다).
사용: python3 collectors/catalog.py
"""
import collections
import csv
import datetime as dt
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SRC = "https://www.data.go.kr/data/15062804/fileData.do"
HAVE = "https://raw.githubusercontent.com/altarry-prog/gov-lib-data/main/catalog/all_index.json"
COLS = ["pk", "유형", "갈래", "순위", "자료", "기관", "분류체계", "확장자", "수정일", "내려받기수", "이용허락범위", "신청 구분", "심의", "이미 있음", "원천"]

# 문화 쪽에 있어도 직접 받는 것: 사이트가 쓰는 표준데이터 넷. 문화 쪽 저장소가 비공개라 사이트가 못 읽는다(2026-12-29 팀장 결정)
OWN = {"15021148", "15107727", "15013110", "15107729"}

# 갈래(위에서부터 먼저 걸리는 것)
AXES = [
    ("유치원과 돌봄", r"유치원|늘봄|돌봄교실|방과후|어린이집"),
    ("교육 재정", r"교육비|교육경비|교육재정|학교회계|학교발전기금|교육청.*(예산|결산|재정)|등록금|장학"),
    ("독서와 학교도서관", r"학교도서관|독서교육|학교.*독서|교육청.*(도서관|도서)"),
    ("평생교육", r"평생학습|평생교육|문해|학점은행|강좌|학습관|교육프로그램|교육과정|K-MOOC|시민대학"),
    ("학원", r"(?<!과)(?<!대)학원|교습소|과외"),
    ("학교 기본", r"학교|학생|학급|교원|초등|중학|고등|통학|학군|학구|급식|교육지원청|교육청|폐교|교육환경"),
    ("대학", r"대학"),
    ("제도와 연구", r"교육.*(정책|연구|통계|조례|계획)|교과|학습자료"),
]
# 기관 이름이나 다른 낱말 속에 든 '교육', '학원' 은 교육 자료가 아니다
NOISE = re.compile(r"농림수산식품교육문화정보원|한국문화예술교육진흥원|교육문화회관|과학원|기상|학습데이터|학습용|기계학습")
WORD = re.compile(r"교육|학교|학생|유치원|학원|교습소|평생학습|학습관|늘봄|방과후|교원|장학|대학|문해|학급|통학|학군")
DROP = re.compile(r"CCTV|주차장|가로등|채용|입찰|계약현황|계약 현황|수의계약|업무추진비|안전보건교육|안전교육기관|운전|예비군|민방위|요양보호사|"
                  r"학업성취|성취도|수능.*(점수|등급|성적)|성적 ?현황|시간표|대학교?병원|부설주차|홍보물|직원 ?현황|당직|관용차|차량등록")
FIRST = re.compile(r"교육부|한국교육개발원|한국교육학술정보원|국가평생교육진흥원|교육청|교육지원청")


def axis(text):
    return next((n for n, p in AXES if re.search(p, text)), "교육 일반")


def is_edu(name, cls):
    if DROP.search(name):
        return False
    return bool(WORD.search(NOISE.sub(" ", name))) or (cls.startswith("교육 -") and not NOISE.search(name))


def rank(org, name):
    """받는 순서: 부천 0, 경기 1, 교육 기관 2, 그 밖 3."""
    t = f"{org} {name}"
    return 0 if "부천" in t else 1 if "경기" in t else 2 if FIRST.search(t) else 3


def how_to_apply(kind, api_type, form, url):
    if kind != "API":
        return "신청 없음"
    return "바깥 누리집 키" if "LINK" in f"{api_type} {form}".upper() or "링크" in form else "포털 활용신청"


def pick(rows, have=None):
    have, out = have or {}, []
    for r in rows:
        g = lambda k: (r.get(k) or "").strip()  # noqa: E731
        name, cls, kind = g("목록명"), g("분류체계"), g("목록유형")
        if not is_edu(name, cls):
            continue
        m = re.search(r"/data/(\d+)/", g("목록 URL"))
        pk = m.group(1) if m else g("목록키")
        out.append({"pk": pk, "유형": kind, "갈래": axis(name), "순위": rank(g("제공기관"), name), "자료": name, "기관": g("제공기관"),
                    "분류체계": cls, "확장자": g("확장자(데이터포맷)").lower(), "수정일": g("수정일"),
                    "내려받기수": g("다운로드_활용신청건수") or "0", "이용허락범위": g("이용허락범위"),
                    "신청 구분": how_to_apply(kind, g("API 유형"), g("제공형태"), g("목록 URL")), "심의": g("심의 유형"),
                    "이미 있음": "" if pk in OWN else have.get(pk, ""), "원천": g("목록 URL")})
    out.sort(key=lambda x: (x["순위"], x["유형"], -int(x["내려받기수"]) if x["내려받기수"].isdigit() else 0, x["pk"]))
    return out


def read_rows(b):
    for enc in ("utf-8-sig", "cp949"):
        try:
            return list(csv.DictReader(io.StringIO(b.decode(enc), newline="")))
        except UnicodeDecodeError:
            continue
    return list(csv.DictReader(io.StringIO(b.decode("cp949", "replace"), newline="")))


def have_elsewhere(http=fetch.http, log=print):
    try:
        items = json.loads(http(HAVE))["자료"]
    except Exception as e:  # noqa: BLE001
        log("문화 쪽 색인 못 읽음:", type(e).__name__)
        return {}
    out = {}
    for x in items:
        m = re.search(r"data\.go\.kr/data/(\d+)/", str(x.get("원천", "")))
        if m and str(x.get("상태", "")).startswith(("성공", "완료")):
            out.setdefault(m.group(1), f"{x.get('저장소')} {x.get('폴더')}")
    return out


def run(root=ROOT, http=fetch.http, today=None, log=print):
    today = today or dt.date.today().isoformat()
    b, how = fetch.portal_file(SRC, http=http)
    if b is None:
        raise RuntimeError("전체 목록을 못 받음: " + how)
    rows = read_rows(b)
    got = pick(rows, have_elsewhere(http, log))
    if not got:
        raise RuntimeError(f"고른 것이 없음(전체 {len(rows)}줄). 앞 판을 지킨다")
    os.makedirs(os.path.join(root, "catalog"), exist_ok=True)
    with open(os.path.join(root, "catalog", "edu_catalog.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(got)
    cnt = lambda k: dict(collections.Counter(x[k] for x in got))  # noqa: E731
    meta = {"자료": "공공데이터포털 교육 자료 목록", "원천": SRC, "수집일": today, "기준일": today, "이용조건": "이용허락범위 제한 없음",
            "상태": "성공", "전체 목록": len(rows), "건수": len(got), "유형별": cnt("유형"), "갈래별": cnt("갈래"),
            "신청 구분별": cnt("신청 구분"), "문화 쪽에 이미 있음": sum(bool(x["이미 있음"]) for x in got), "뺀 칸": ["관리 부서명", "관리부서 전화번호"]}
    with open(os.path.join(root, "catalog", "edu_catalog.meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    log(json.dumps(meta, ensure_ascii=False))
    return got, meta


if __name__ == "__main__":
    run()
