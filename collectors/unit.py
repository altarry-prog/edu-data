"""올리기 전에 '줄 하나가 무엇인지'를 본다(2026-12-25 팀장 일감). 사람이면 올리지 않고, 무엇인지 모르면 올리지 않는다.

사람 한 줄 표는 이름을 지워도 성별, 나이, 소속을 맞춰 보면 누구인지 알 수 있다. 칸 이름과 값을 함께 보고 셋으로 가른다.
- 사람: 한 줄이 한 사람(학생, 응답자, 직원)이거나 한 사람의 신청, 대출, 이수 한 건.
- 무엇인지 찾은 것: 집계, 기관, 과정, 책, 글, 코드 …. 까닭이 된 칸 이름을 함께 돌려준다.
- 모름: 어느 쪽 까닭도 못 찾은 것. 사람이 표를 보고 catalog/row_unit.json 에 적으면 다음 받기에 올라간다.
meta.json 의 표마다 '줄 하나' 로 남는다.
"""
import json
import os
import re

RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "row_unit.json")
PERSON, UNKNOWN = "사람", "모름"
LOOK = 3000   # 값을 볼 줄 수
SYNTHETIC = re.compile(r"합성\)?\s*데이터|재현\s*데이터")
HISTORY = re.compile(r"한국사(?!학|회)|국사편찬|독립운동|역사|실록|조선(?!대|이공|간호)|고려(?!대|사이버)|과거\s*합격|유물")

# 사람에게만 있는 칸. 갈래가 둘 넘게 있고 세는 칸이 없으면 한 줄이 한 사람이다
TRAITS = {
    "성별": r"^(?:.{0,6}성별(?:구분|코드|명|코드명)?|남녀구분|gender|sex)$",
    "나이": r"^(?:.{0,6}(?:나이|연령|연령대|연령층|출생년도|출생연도|출생년|생년|생년월일)|age|birth.*)$",
    "일자리": r"^(?:직위|직급|직렬|직군|직종|직업|직책|신분|직위명|직급명|직급그룹|직업군|직원구분)$",
    "입사": r"^(?:입사(?:년도|연도|일|일자)?|근속(?:년수|연수|기간)?|근무연수|재직기간|교직경력|경력(?:년수|연수|기간)?|임용일자?|취득연도|취득년도)$",
    "학력": r"^(?:최종)?학력(?:구분)?$|^(?:출신학교|졸업학교|학적상태|학적구분)$",
    "거주": r"^거주.{0,6}$",
    "국적": r"^국적.{0,4}$|^내외국인.{0,4}$",
    "장애": r"^장애(?:등급|정도|여부)$",
    "가정": r"^(?:결혼여부|혼인상태|가구원수|소득분위|소득구간|보호구분|병력|혈액형)$",
    "개인번호": r"^(?:.{0,8}(?:고객|회원|교육생|수강생|신청자|이용자|학생|응답자|참여자|농업경영체|수험생|사용자)(?:일련|고유)?(?:번호|아이디|ID|식별자|키)|가명(?:아이디|ID|번호))$",
}
TRAITS = {k: re.compile(v, re.I) for k, v in TRAITS.items()}
SURVEY = re.compile(r"설문|실태\s*조사|만족도\s*조사|패널")
QUESTION = re.compile(r"습니까|[까요]\?$|\?$|^(?:s?q|dq|sq|문|문항)_?\d|^[a-h]\d+(?:[_-]\w+)*$", re.I)
EACH = re.compile(r"개인별|수료자\s*명단|(?:이수자|수료자|합격자|대상자|신청자|수강생|교육생|입주생|선발자|멘티|멘토|휴직|직원\s*교육\s*이수|교육\s*이수)\s*(?:특성별\s*)?(?:현황|명단|목록|내역)|학력별\s*선발현황|학자금\s*융자\s*지원\s*정보")

COUNT = re.compile(r"(?:수|인원|건수|횟수|명|합계|총계|소계|계|총합|비율|율|률|평균|금액|총액|예산|결산|단가|면적|점유|정원|현원|값|지수|점수평균|백분율|부수|대수|실적|수량|용량)(?:\([^)]*\)|\[[^\]]*\]|_\d+)*$"
                   r"|^(?:남|여|남자|여자|남성|여성|건|명|수치)(?:\([^)]*\)|_\d+)*$|\((?:명|건|원|천원|백만원|%|퍼센트|개|회|㎡|권|점|개소|시간)\)|total|count|amount|ratio|percent", re.I)
NOT_COUNT = re.compile(r"^(?:차수|기수|회차|횟차|.{0,6}차수|.{0,6}기수|진행횟수|조회수|읽은횟수|교육시간수?|교육일수|발신횟수|발급횟수)$|(?:번호|코드|여부|일자|일시|연수|학번|학점|전화|필수|교수|강사명|설계)$")
ID = re.compile(r"번호|코드|순번|연번|순서|ID$|아이디|KEY$|식별자|일련|^no\.?$|^구분$|연도|년도|일자|일시|날짜|^년$|^월$|^일$|전화|우편|기수|차수|회차|일련|시각|시간$|학년$|학기$", re.I)
YEARISH = re.compile(r"^(?:(?:19|20)\d\d(?:년|학년도|년도)?|\d{1,2}월|\d{1,2}학년|만?\d+세.*|\d+년.{0,4}|\d\d?시.*|.{1,8}교육지원청|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|초|중|고|초등(?:학교)?|중학교|고등학교|유치원)(?:\([^)]*\)|_\d+)*$")

# 무엇인지 가리키는 칸(차례대로 본다). 앞이 뒤보다 또렷하다
KINDS = [
    ("책과 자료", r"도서명|^서명|책제목|책이름|서지|ISBN|ISSN|청구기호|^저자|저작자|출판사|발행(?:자|처|년|연)|논문|학술지|간행물|자료명|자료제목|콘텐츠|컨텐츠|영상제목|동영상|음원|사진제목|교재|교과서|유물|작품|앨범|저널|수록지|초록|원문|악보|DVD|전자책|이북|오디오북"),
    ("과정과 행사", r"강좌|강의|과정(?:명|코드|구분|ID|아이디|번호|유형)?$|교육명|교육과정|교육제목|교육주제|프로그램|행사|과목|교습|수강|커리큘럼|차시|학습(?:주제|내용|목표|명|단원|제목)|캠프|체험(?:명|프로그램|학습|활동)|연수(?:명|과정|종류|구분)|대회|공연|전시|교육내용|교육일정|교육기간|교육훈련|훈련|교육코드|교육번호|교육구분|교육종류|교육분야|시험(?:명|일|종류|과목|구분|회차)|자격(?:명|증)|종목|모집|축제|동아리"),
    ("기관과 시설", r"(?:학교|기관|시설|센터|도서관|유치원|어린이집|학원|교습소|대학교?|대학원|법인|업체|회사|기업|단체|공부방|교육장|교육원|박물관|미술관|수련관|서점|서원|연구소|연구원|병원|건물|시장|공원|사업장|사업소|지점|지사|캠퍼스|공급자|협력사|상호|사업자|강의실|교실|실습실|객실|회의실|좌석|열람실)(?:명|이름|명칭|구분|코드|번호)?(?:\(.*\))?$|학교명|기관명|시설명|상호명|소재지|주소$|연수원명|본부$|개교|폐교|설립(?:일|구분|유형|년)|^명칭$|노선|정류장|통학구역|학구|학교군|"
                   r"^(?:UNIV|INSTT|INST|SCHUL|SCHL|ATNDSKL|EDC_SPORT)_"),
    ("사업과 계약", r"사업(?:명|코드|구분|내용|년도|번호|기간|유형|개요)|계약|공모|과제|입찰|용역|공사명|업무(?:명|내용|분장|구분|코드)?$|담당업무|협약|정책|제도|계획|예산|지출|수입|세출|세입|성과|지표|평가항목|추진|감사|처분"),
    ("글", r"제목|게시|공지|파일|첨부|메뉴|배너|팝업|링크|URL|질문|답변|검색어|검색키워드|키워드|기사|보도|뉴스|내용$|본문|설명$|문서|서식|규정|조례|법령|조문|규칙|지침|연혁|약관|URL주소|웹페이지|사이트|게시판|카테고리|태그|도메인|교훈|교가|템플릿|테마|홈페이지(?:명|이름)|"
           r"^(?:TITLE.*|question|instruction|json_path)$"),
    ("코드와 갈래", r"코드|분류|구분|종류|유형|항목|카테고리|단계|영역|분야|부서|조직|전공|학과|계열|학부|직무|역량|용어|단어|어휘|표제어|변수|메타|테이블|컬럼|칼럼"),
    ("물건", r"물품|품목|제품|장비|기자재|장난감|비품|모델|규격|상품|차량|교구|제조|식단|메뉴명|급식|식재료|나무|수종|동물|식물|곤충|종명|학명|표본|식사$|레시피|기기"),
    ("지역과 때", r"시도|시군구|읍면동|행정동|법정동|지역|구역|권역|기준일|연도|년도|날짜|일자|일시|월$|요일|시간|기간|학기|접속일|일정|휴일|휴관|불가일"),
]
KINDS = [(k, re.compile(v, re.I)) for k, v in KINDS]


def norm(c):
    return re.sub(r"_\d+$", "", re.sub(r"[\s\ufeff]+", "", str(c or "")))


def seen(pk, i, path=None):
    """사람이 표를 보고 적어 둔 것. '15000000' 은 자료 전체, '15000000/2' 는 둘째 표."""
    try:
        with open(path or RULES, encoding="utf-8") as f:
            d = json.load(f).get("본 것") or {}
    except (OSError, ValueError):
        d = {}
    return d.get(f"{pk}/{i}") or d.get(str(pk)) or ""


def _num(v):
    return bool(re.fullmatch(r"\s*[-+△▲]?\s*(?:\d[\d,]*(?:\.\d+)?|<10|가림|-)\s*%?\s*", v))


def measures(cols, rows):
    """세거나 잰 값이 든 칸. 줄마다 1 뿐인 칸은 세는 칸으로 보지 않는다(한 사람마다 '1명' 이라고 적은 표)."""
    out = []
    for c in cols:
        k = norm(c)
        if not (COUNT.search(k) and not NOT_COUNT.search(k) or YEARISH.search(k)):
            continue
        v = [x for x in (str(r.get(c) or "").strip() for r in rows) if x]
        if v and sum(map(_num, v)) >= len(v) * 0.6 and (len(v) < 5 or set(v) - {"1", "0", "1명"}):
            out.append(c)
    if not out:   # 칸 이름이 과정이나 기관 이름이어도 값이 거의 숫자인 교차표
        body = [c for c in cols if not ID.search(norm(c))]
        n = [c for c in body if len({str(r.get(c) or "").strip() for r in rows} - {"", "0", "1"}) > 1
             and not any(p.search(norm(c)) for p in TRAITS.values()) and all(_num(x) and len(x) < 12 for x in (str(r.get(c) or "").strip() for r in rows) if x)]
        out = n if len(n) >= 1 and len(n) >= len(body) * 0.4 and len(body) > 1 else []
    return out


def traits(cols, rows):
    """사람에게만 있는 칸의 갈래 → 칸 이름. 값이 비었거나 '전체', '공학' 처럼 사람 하나의 값이 아니면 세지 않는다."""
    out = {}
    for c in cols:
        for k, p in TRAITS.items():
            if not p.search(norm(c)):
                continue
            v = {str(r.get(c) or "").strip() for r in rows} - {""}
            if not v or (k in ("성별", "나이") and any(re.search(r"공학|혼성|전체|합계|합산|총계|^계$|구분\s*없|무관|누구나|대상", x) for x in v)):
                continue
            out.setdefault(k, c)
    return out


GRANT = re.compile(r"장학|학자금")
MONEY = re.compile(r"금액|액$|\((?:원|천원|백만원)\)")


def one_grant(cols, rows, m, name):
    """학교와 학년(계열)까지 적힌 장학금 줄에 잰 값이 돈뿐이고, 그 돈이 몇 가지뿐이면 한 사람이 받은 한 건이다."""
    keys = [norm(c) for c in cols]
    if not (GRANT.search(name) and m and all(MONEY.search(norm(c)) for c in m) and any(re.search(r"^(?:학교|대학)명?$", k) for k in keys)
            and any(re.search(r"^(?:학년|계열|학과)$", k) for k in keys)):
        return False
    return len(rows) >= 50 and any(len({str(r.get(c)) for r in rows}) < len(rows) * 0.1 for c in m)


def look(cols, rows, name="", people=None):
    """(줄 하나가 무엇인지, 까닭). people 은 (칸, 자료 이름) 을 받아 사람 표인지 답하는 앞선 규칙(clean.people_table)."""
    rows = rows[:LOOK]
    if SYNTHETIC.search(name):
        return "합성 자료", "이름에 합성데이터"
    if people and people(cols, name):
        return PERSON, "칸 이름 규칙"
    if HISTORY.search(name):
        return "역사 자료", "이름"
    keys = [norm(c) for c in cols]
    t, m = traits(cols, rows), measures(cols, rows)
    asked = [k for k in keys if QUESTION.search(k)]
    if len(asked) >= 5 and len(asked) >= len(keys) * 0.3 and len(rows) > 1 or (SURVEY.search(name) and len(asked) >= 5):
        return PERSON, f"응답 한 건({len(asked)}개 문항)"
    if not m:
        strong = [k for k in t if k not in ("일자리",)]
        if len(t) >= 2:
            return PERSON, "사람 칸 " + ", ".join(t.values())
        if EACH.search(name) and (t or not any(p.search(k) for _, p in KINDS[2:3] for k in keys)):
            return PERSON, "자료 이름이 사람마다 한 줄"
        if strong:
            return UNKNOWN, "사람 칸이 있고 세는 칸이 없음: " + t[strong[0]]
    if one_grant(cols, rows, m, name):
        return PERSON, "장학금 한 건: " + ", ".join(map(str, m[:2]))
    if m:
        return "집계", ", ".join(map(str, m[:3]))
    for kind, p in KINDS:
        hit = [k for k in keys if p.search(k)]
        if hit:
            return kind, ", ".join(hit[:3])
    return UNKNOWN, "가리키는 칸이 없음"


def why_not(kind, why):
    """올리지 않을 까닭. 올려도 되면 빈 글."""
    if kind == PERSON:
        return f"한 줄이 한 사람으로 보임({why})"
    return f"줄 하나가 무엇인지 모름({why}). 보고 catalog/row_unit.json 에 적으면 올림" if kind == UNKNOWN else ""


# 원천에 있던 사람 이름 칸. 이름을 빼고 올리면 남은 줄이 사람 한 줄인 것을 놓친다
WHO = re.compile(r"^(?:성명|이름|(?:학생|교육생|수강생|신청자|신청인|이수자|수료자|참가자|참여자|합격자|응시자|수상자|직원|교직원|교원|교사)(?:성?명|이름)?|학번|수험번호|사번)(?:\(.*\))?$")


def gate(pk, i, good, gone, name, why="", path=None):
    """(줄 하나가 무엇인지, 안 올릴 까닭). good 은 거르고 난 줄(실제로 올릴 칸), gone 은 뺀 칸 이름. why 는 앞선 규칙이 이미 정한 까닭."""
    if not why and gone and not any(good):   # 칸이 모두 빠져 빈 표만 남은 것을 '성공' 으로 적지 않는다
        why = "거르고 나니 남은 칸이 없음"
    if why:
        return PERSON if "사람" in why or "한 명" in why else "", why
    mark = seen(pk, i, path)
    if mark:
        return mark, why_not(mark, "표를 직접 봄")
    kind, hint = look(list(dict.fromkeys(k for r in good[:LOOK] for k in r)), good, name)
    who = [c for c in gone if WHO.match(norm(c))]
    if who and kind not in ("집계", "글", "역사 자료", "합성 자료"):
        kind, hint = PERSON, "원천에 이름 칸이 있음: " + ", ".join(who[:2])
    return kind, why_not(kind, hint)
