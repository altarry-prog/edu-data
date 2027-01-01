"""공개 저장소에 올리기 전 정리: 연락처, 좌표, 사람 이름 칸 빼기와 학생 수 10명 미만 가리기.

- 칸 이름 규칙은 gov-lib-data culture_api 와 personal.py 를 따른다. 좌표는 시설 종류와 관계없이 늘 뺀다(edu-data 규칙).
- 학생 수 칸의 1~9 는 '<10' 으로 바꾼다. 같은 줄이나 합계 줄에서 빼기로 알아낼 수 있으면 그다음으로 작은 칸도 '가림' 으로 바꾼다.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import personal  # noqa: E402

CONTACT = r"tel|tlphn|tlno|phone|fax|전화|팩스|연락처|contact|e-?mail|이메일|메일주소"
COORD = r"위도|경도|좌표|^lat|^lon|^lng|latitude|longitude|mapx|mapy|crdnt|wgs84|^x$|^y$|_x$|_y$|_lat$|_lon$"
PERSON = r"대표자|설립자(명|성명)|담당자|관리자명|성명|작성자|등록자|신청자|원장명|교장명|학교장|관장명|강사|instrctr|교수명|학생명|학번|수험번호|저자명|rprsv|charger|owner|책임자|게시자|질문자|답변자|신청인$|신청자"
POST = r"게시(?:물|글)?\s*내용|본문|댓글|답변"   # 게시글 본문에는 담당자 이름과 전화가 섞여 있다
DROP = re.compile(f"{CONTACT}|{COORD}|{PERSON}|{POST}", re.I)
PEOPLE = re.compile(r"묻고\s*답하기|질의\s*응답|민원|댓글|이용자별|회원\s*정보|신청자|신청\s*정보|참여자\s*(?:명단|정보)|상담\s*(?:신청|내역|글)|익명\s*신고")
# 숫자(교장 수)일 수도 이름일 수도 있는 칸: 값이 사람 이름 꼴일 때만 뺀다. 책의 저자 칸은 둔다
ROLE_COL = re.compile(r"교장|교감|원장|원감|행정실장|총장|이사장|설립자|운영자|감독(?:명|자|관)?$|연구원$|수상자|대학장|예금주|예약자|구연자|구술자|채록자|발표자")
SHORT_PHONE = re.compile(r"\s*(?!1\d{3}-(?:1\d|20)\d\d|(?:19|20)\d\d-(?:19|20)\d\d)\d{3,4}-\d{4}\s*")   # 지역번호 없는 전화. 2025-2026 같은 학년도나 1567-1608 같은 생몰년은 아니다
LONG = 300   # 글자 수 평균이 이보다 길면 게시글 본문으로 보고 뺀다
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MAIL_WIDE = re.compile(r"[\w.%+-]+@[\w\u0300-\u036f-]+(?:\.[\w\u0300-\u036f-]+)*\.[^\W\d_]+")   # 영문이 아닌 글자나 밑줄이 든 주소: 'a@sorbonne-université.fr'
PHONE = re.compile(r"(?<![0-9])(?:0[0-9]{1,2}-[0-9]{3,4}-[0-9]{4}|0(?:2|[3-6][1-5]|1[016789]|70|50[0-9]?)[-.)\s]{0,2}[0-9]{3,4}[-.\s][0-9]{4}(?![0-9])|1[568][0-9]{2}-[0-9]{4}(?![0-9])|010[2-9][0-9]{7}(?![0-9]))")
YEARS = re.compile(r"(1[568]\d\d)-(1[5-9]\d\d|20[0-3]\d)")   # 생몰년과 기간: '1567-1608', '1894-1910'
HOTLINE = {1522, 1533, 1544, 1566, 1577, 1588, 1599, 1600, 1644, 1660, 1661, 1666, 1668, 1670, 1688, 1800, 1811, 1833, 1855, 1877, 1899}
CALL = re.compile(r"(?:(?<![가-힣])문\s*의|전화|연락|상담|콜\s*센터|고객\s*센터|예약|번호|접수|☎|☏|\btel|\bt[.:]|\bcall)[^\d]{0,12}$", re.I)
CODE_HEAD = re.compile(r"(?<![A-Za-z가-힣])(?!(?:T|F|M|P|H|HP|TEL|FAX)$)[A-Z]{1,3}$")   # 'G' 뒤에 붙은 열한 자리는 분류 번호다
UUID = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
PHONE_WIDE = re.compile(r"(?<![0-9./-])0(?:2|[3-6][1-5]|1[016789]|70|50[0-9]?)(?: ?[-/·] ?[0-9]{3,4} ?[-·] ?\.?[0-9]{4}|-[0-9]{3,4}-\.[0-9]{4})(?![0-9])")   # '042 -716 -1234', '031/481-1234', '031·8030·1234'
WIDE_MAIL = re.compile(r"[A-Za-z0-9._%+-]+ ?[@＠] ?[A-Za-z0-9.-]+\.[A-Za-z]{2,}")   # 골뱅이 앞뒤를 띄우거나 전각으로 쓴 주소
# 강좌 안내 글에 강사 개인 계좌와 예금주 이름이 적혀 있다(2026-12-28 수집 점검). 은행이나 계좌라는 말 뒤의 번호만 지운다
_BANK = r"(?:은행|농협|축협|신협|수협|국민|신한|우리|하나|기업|카카오(?:뱅크)?|새마을(?:금고)?|우체국|토스|케이뱅크|예금주|계좌(?:번호)?)"
# 원천이 끝자리를 별표로 가린 번호('111-22-333***')도 예금주 이름과 함께 있어 지운다(2026-12-31)
_ACCT = r"(?:[\d*＊]{2,6}(?: ?[-–―‐] ?[\d*＊]{1,8}){2,4}|(?=[*＊]*\d{3})[\d*＊]{10,16})(?![\d*＊_-])"
ACCOUNT = re.compile(rf"(?P<a>{_BANK}(?:\([^()\d]{{1,20}}\))?[^\n\d]{{0,12}}?)(?P<n>(?<![\d-]){_ACCT})(?P<b>(?:\s*[(]?\s*(?:예금주\s*[:：]?\s*)?[가-힣]{{3}}(?![가-힣]))?)")
HOLDER = re.compile(r"(?<![가-힣])[가-힣]{3}(?![가-힣])")
BANK_WORD = re.compile(r"예금주|입금|계좌|은행|농협|국민|번호|우리|신한|하나|기업")
GEOM = re.compile(r"MDSYS\.SDO_GEOMETRY\(.*\)|(?:MULTI)?(?:POINT|LINESTRING|POLYGON)\s*Z?\s*\([-\d\s.,()]+\)", re.S)   # 칸 이름이 '위치', 'geometry' 여도 값이 좌표다
URL_COORD = re.compile(r"(?<=[?&])(lat|lng|lon|latitude|longitude|mapx|mapy)=-?\d{1,3}\.\d+", re.I)
COORD_PAIR = re.compile(r"\s*(?:12[4-9]|13[0-2]|3[3-9])\.\d{4,}\s*,\s*(?:12[4-9]|13[0-2]|3[3-9])\.\d{4,}\s*")

LOW, HID = "<10", "가림"
_KID = r"학생|원아|유아|아동|재학|재적|입학|졸업|진학|취학|신입생|학업중단|전입|전출|휴학|자퇴|퇴학|중퇴|중도탈락|수강|다문화|장애|남자아이|여자아이"
SURE = re.compile(rf"(?:{_KID}).*(?:수|인원|명|자|생|아|계|남|여)(?:\(.*\))?$|^(?:{_KID})")
GENERIC = re.compile(r"^(?:남|여|남자|여자|계|합계|총계|소계|전체|인원|인원수|총인원|명수|현원|지원건수|정원[내외]_?변동)(?:\(명\))?$|^(?:만\s*)?\d\s*(?:학년|세)|"
                     r"_(?:남|여|계)$|(?:학생|장애)$|(?:참여|현재|재실)\s*인원(?:\s*계)?$")
NOT = re.compile(r"학급\s*수|학교\s*수|교실|교원|교사|교직원|직원|(?<!지원)건수|개소|면적|금액|비용|단가|예산|비율|(?<!자)율|률|번호|코드|연도|년도|일자|날짜|기간|시간|평균|당\s|정원(?![내외](?:_|변동|$))|순위|점수|구분|주소|기관수|시설수|개수|모집|지원자|결원|수용(?!\s*(?:\(?예정\)?\s*)?(?:학생|원아|유아|아동))")
CTX = re.compile(rf"{_KID}|학년|학급|대학\(원\)생|장학[금생]|장학사업")
AID = re.compile(r"(?:대출|수혜|누적관리)인원수?(?:\(명\))?$|지원인원\(건수\)$|^(?:멘티|선발자)\s*수$")   # 장학금과 학자금 대출을 받은 학생 수. 입시의 지원 인원은 아니다
VALUE = re.compile(r"^(?:값|수|수치|수치값|데이터|데이터값|통계값|인원|인원수|명|data|value)(?:\(명\))?$", re.I)
KID_ITEM = re.compile(r"(?:학생|원아|유아|아동|재학생|졸업|입학|학업중단).*(?:수|인원|자|생)|^(?:학생|원아)$")
# 학교나 어린이집마다 한 줄인 표의 '신청인원', '참가인원', '현원수' 는 아이들 수다(2026-12-29 검증)
SEAT = re.compile(r"^(?:.*\s)?(?:신청|참가|참여|재실|이용)\s*인원(?:\s*수)?(?:\(명\))?$|^현원\s*수?(?:\(명\))?$|^인원\s*수?(?:\(명\))?$")
INST = re.compile(r"학교\s*명?$|^(?:유치원|어린이집)\s*명?$")
TOTAL = re.compile(r"^\s*(?:합\s*계|총\s*계|소\s*계|계|전\s*체)\s*$")


def scrub_phone(v):
    """전화번호를 지운다. 연도 범위, 분류 번호, 파일 이름 속 식별 번호는 둔다. 안내 말('문의', '☎')이 앞에 있으면 연도처럼 보여도 전화로 본다."""
    ids = [m.span() for m in UUID.finditer(v)] if "-" in v else []

    def sub(m):
        before = v[max(0, m.start() - 20):m.start()]
        y = YEARS.fullmatch(m[0])
        if y and not CALL.search(before):
            a, b = int(y[1]), int(y[2])
            if a <= b and (a not in HOTLINE or b - a <= 150):
                return m[0]
        if any(a <= m.start() and m.end() <= b for a, b in ids) or re.fullmatch(r"\d{11}|1\d{3}-\d{4}", m[0]) and CODE_HEAD.search(before):
            return m[0]
        return "[전화 지움]"
    return PHONE.sub(sub, v)


def scrub(v):
    if not isinstance(v, str) or not v:
        return v
    if COORD_PAIR.fullmatch(v):
        return ""
    if "(" in v:
        v = GEOM.sub("[좌표 지움]", v)
    if "=" in v:
        v = URL_COORD.sub(r"\1=", v)
    if "@" in v or "＠" in v:
        v = WIDE_MAIL.sub("[메일 지움]", EMAIL.sub("[메일 지움]", v))
    return scrub_account(PHONE_WIDE.sub("[전화 지움]", scrub_phone(v)))

# 글 속의 지역번호 없는 전화('문의 : 111-2222', '행정실(111-2222)'). 책 번호와 지번, 범위(500-1500)와 꼴이 같아 안내 말이 앞에 있거나 글 칸일 때만 본다(2027-01-01 수집 점검)
_NEAR_NUM = r"(?!(?:19|20)\d\d-)[2-9]\d{2,3}-\d{4}"
LOCAL = re.compile(rf"(?<![\dA-Za-z./~_-]){_NEAR_NUM}(?![\d×-]| ?(?:번지|호|점|명|원|권|년|rpm|mm))", re.I)
LOCAL_CALL = re.compile(r"(?:문\s*의(?:처|사항)?|전화|연락처?|연락 ?바랍니다|☎|☏|\bTEL|\bFAX|팩스|(?:교장|교무|행정|어린이)실|[가-힣]팀|담당자?|주무관)[^\d가-힣]{0,8}(?:\d{3,4}-\d{4}[^\d가-힣]{1,4})*$", re.I)
LOCAL_COL = re.compile(r"내용|문의|유의|코멘트|검색어|키워드|^담당$|행정실|교무실|공지|안내|사유|비고|설명|협조|정보$|게시글")
LOCAL_SKIP = re.compile(r"청구|서명|도서|저자|주소|지번|소재지|ADDR|ISSN|ISBN|페이지|규격|모델|권호|term|목차|초록|주제|출처|참고|교재|직무", re.I)
BLANK_HEAD = re.compile(r"칸\d+$")   # 머리글이 비어 우리가 붙인 이름


def scrub_local(v, col=""):
    if not isinstance(v, str) or "-" not in v or LOCAL_SKIP.search(str(col)) and not re.search("[☎☏]", v):
        return v
    wide = LOCAL_COL.search(str(col)) or BLANK_HEAD.match(str(col)) and SHORT_PHONE.fullmatch(v)
    return LOCAL.sub(lambda m: "[전화 지움]" if wide or LOCAL_CALL.search(v[max(0, m.start() - 60):m.start()]) else m[0], v)



def scrub_account(v):
    """은행 이름이나 '계좌' 뒤의 계좌번호와, 그 앞뒤에 붙은 예금주 이름을 지운다. 날짜와 사업자번호는 계좌가 아니다."""
    def sub(m):
        d = re.sub(r"[^\d*＊]", "", m["n"])
        if len(re.sub(r"\D", "", d)) < 5:   # 별표뿐이거나 거의 다 가린 것
            return m[0]
        far = d == m["n"] and not re.search(r"(?:은행|농협|계좌|계좌번호)[ :：(]{0,3}$", m["a"])   # 붙여 쓴 번호는 은행 바로 뒤일 때만
        if not 10 <= len(d) <= 16 or far or re.match(r"(?:1[5-9]|20)\d\d(?:0\d|1[0-2])[0-3]\d|97[89]", d) or re.fullmatch(r"[\d*＊]{3}-[\d*＊]{2}-[\d*＊]{5}", m["n"]):
            return m[0]
        who = lambda t: HOLDER.sub(lambda w: personal.GONE if personal.is_name(w[0]) and not BANK_WORD.search(w[0]) else w[0], t)  # noqa: E731
        return who(m["a"]) + "[계좌 지움]" + who(m["b"])
    return ACCOUNT.sub(sub, v) if re.search(_BANK, v) else v


_ROLE = r"(?:교장|교감)\s*선생님|주무관님|교장|교감|원장|원감|이사장|설립자|교육장|교육감|관장|센터장|소장|회장|강사|교사|교수|장학사|장학관|주무관|팀장|과장|담당자?|선생님?|훈장"
ROLE_NAME = re.compile(rf"(?P<a>(?:{_ROLE})(?:\s*[:：(]\s*|\s+))(?P<n>[가-힣]{{3}})(?![가-힣])|(?<![가-힣])(?P<m>[가-힣]{{3}})(?P<b>\s*[(]?\s*(?:{_ROLE})(?![가-힣]))")
MOVE = re.compile(r"취임|부임|이임|퇴임|정년|승진|전보|발령|(?:초대|제?\s*\d+\s*대).{0,12}(?:교장|원장|이사장|관장)")
NOT_NAME = re.compile(r"선생님|선생의|(?:으로|에게|에서|부터|까지|이다|하는|하기|연수|대상|모집|안내|과정|교육|문의|추천|연락|회의|공모|협의|직무|신규|학교|학년)$|^(?:전문|담임|보건|상담|영양|사서|초등|중등|유아|기간|시간|외부|내부|원어|방과|학부|현직|신임|주임)")
# 끊어 읽기가 틀린 것: '고등학교장' 은 '고등학' + '교장' 이 아니고 '한국불교사' 는 '한국불' + '교사' 가 아니다. '정보화교육장' 은 자리 이름이다
WRONG_CUT = re.compile(r"고등학|국민학|소속학|우리학|(?:한국|조선)[불유선외종]|정치외|정보화")
_LEAVE = r"취임|부임|이임|퇴임|정년|승진|전보|발령|퇴직"
SCHOOL_COL = re.compile(r"학교\s*명|폐교\s*명|기관\s*명|주소|소재지|SCHUL|SCHOOL_NM|CLS_CO_NM|ROAD_?NM|ADDR", re.I)
BRANCH_AFTER = re.compile(r"\s*(?:\d+\s*학급|학급|본교|병설|개교|인가|설립|설치|신설|폐교|폐지|통합|통폐합|편입|편성|승격|격하|분리|학생|학교급식|운동장|화장실|포함|방과후|입학|\S{2,4}(?:국민|초등)학교로)")
BUILDING = re.compile(r"\s*\(?(?:신축|증축|증개축|개축|철거|설치|리모델링|대수선|개보수|\d\s*동)")


# 지운 전화 바로 앞의 담당자 이름: '박○○ 사회복지사 ☎ [전화 지움]', '신○○([전화 지움])'. 책과 역사 자료는 생몰년이 전화로 지워진 것이 있어 뺀다
NEAR = re.compile(r"(?:(?<![가-힣])|(?<=협의회)|(?<=센터))(?P<n>[가-힣]{3})(?P<r>(?: ?(?:사회복지사|주임|선임|책임|대리|사원|연구원|연구관|연구사|장학사|매니저|간사|사서|주사|주무관|실장|부장|팀장|과장|팀원|조교|코디네이터|님))? ?[☎☏(,:：/]? ?\[전화 지움\])")
NEAR_NOT = re.compile(r"(?:관|원|터|과|처|호|화|의|은|는|일|지|대|표|교|주|장|학|용|시|팀|실|인|상|기|로|안|요)$")
NEAR_SKIP = re.compile(r"도서|소장|장서|논문|서지|연표|메타데이터|한국사(?!학|회)|역사")


def scrub_near(v):
    if not isinstance(v, str) or "[전화 지움]" not in v:
        return v
    # 직책이 뒤에 붙었으면 끝 글자를 가리지 않는다
    hit = lambda m: personal.is_name(m["n"]) and not NOT_NAME.search(m["n"]) and (re.match(r" ?[가-힣]", m["r"]) or not NEAR_NOT.search(m["n"]))  # noqa: E731
    return NEAR.sub(lambda m: personal.GONE + m["r"] if hit(m) else m[0], v)


def not_person(v, m, col=""):
    """이름 꼴 세 글자가 뒤의 직책과 이어져 다른 낱말이 되는가: '송정분교장'(분교), '고등학교장', '○○초 교사 신축'(건물).
    '이순분교장 취임' 처럼 사람일 수 있으면 이름으로 본다(애매하면 지운다)."""
    w, b, after = m["m"], m["b"], v[m.end():m.end() + 15]
    if not w:
        return False
    if b.strip(" (") == "교사" and BUILDING.match(after):
        return True
    if w == "정보화" and b.strip() == "교육장":
        return True
    if b[0] in " (\n\r\t":
        return False
    if WRONG_CUT.fullmatch(w):
        return True
    if not w.endswith("분") or b != "교장":
        return False
    before = v[max(0, m.start() - 15):m.start()]
    if re.search(r"(?:초대|\d\s*대|교장|교감)\s*$", before) or re.match(rf"[\s(]*(?:선생|님|{_LEAVE})", after) or re.match(rf"\([^)]*\)\s*(?:{_LEAVE})", after):
        return False
    return bool(SCHOOL_COL.search(str(col)) or BRANCH_AFTER.match(after) or re.search(r"(?:(?:국민|초등)학교[\s(\[]*|(?<![가-힣])구\)?\s*)$", before) and not re.match(r"\s*,", after))


TITLE = re.compile(r"도서명|책\s*제목|서명|저작|작품|자료명")


# 직책 뒤에 조사가 붙은 이름: '홍길동 교장은', '홍길동 작가와 함께'. 책 제목 속 저자와 역사 인물이 훨씬 많아서 강좌, 행사, 보도자료, 게시글 표에서만 지운다(2026-12-24 팀장 결정)
JOSA_TABLE = re.compile(r"강좌|행사|보도\s*자료|게시(?:글|물|판)|프로그램")
JOSA_SKIP = re.compile(r"도서\s*(?:현황|목록|정보|대출)|소장|전자책|한국사|역사|합성\)?\s*데이터|학습데이터|폐교|연혁")
JOSA_COL = re.compile(r"도서|교재|서명|저자|연혁|저작|작품")
_JOSA_ROLE = rf"(?:{_ROLE}|작가|박사|대표|감독|화백|시인|기자|아나운서|명인|명장|변호사|셰프|씨)"
_JOSA = r"(?:으로|에게서|에게|께서|께|이랑|이라|이신|이자|이며|이|가|을|를|은|는|의|과|와|도|로|랑|만|님)"
JOSA_NAME = re.compile(rf"(?<![가-힣])(?P<n>[가-힣]{{3}})(?P<r>\s*{_JOSA_ROLE}(?:님)?{_JOSA})(?![가-힣]{{2}})")
# 조사 없이 '홍길동 작가', '작가 홍길동' 으로 끝나는 강좌 이름(2026-12-30)
_CALL = r"(?:작가|시인|박사|화백|아나운서|기자|변호사|셰프)"
CALL_NAME = re.compile(rf"(?<![가-힣])(?P<n>[가-힣]{{3}})(?P<r>\s*{_CALL})(?![가-힣])|(?P<a>(?<![가-힣]){_CALL}\s+)(?P<m>[가-힣]{{3}})(?![가-힣])")
JOSA_NOT = re.compile(r"[된한의인는할던년적을를와과대째로해하]$|^(?:고등학|초등학|유치원|지역|현장|방문|여성|남성|선배|주민|우리)|^(?:한국어|지구촌|심리학|이야기|최연소|전자책|방과후|하반기|상반기|공모전|그림책)$|"
                      r"^(?:윤동주|김홍도|신윤복|조광조|정약용|이순신|안중근|유관순|방정환|김소월|한용운|이육사|정지용|강세황|박병선|신사임|이상화|김유정|박경리|이중섭|박수근|백남준|안창호|이승만|장영실|허난설|김정희|이효석|현진건|정몽주|이성계)$")   # 돌아가신 분


def josa_table(name):
    return bool(JOSA_TABLE.search(name) and not JOSA_SKIP.search(name))


def scrub_josa(v, col=""):
    """고른 표에서만 부른다(josa_table). 책과 교재 칸은 둔다."""
    if not isinstance(v, str) or len(v) < 6 or JOSA_COL.search(str(col)):
        return v

    def sub(m):
        w = m["n"]
        if not personal.is_name(w) or NOT_NAME.search(w) or JOSA_NOT.search(w) or WRONG_CUT.fullmatch(w) or (w.endswith("분") and m["r"].startswith("교장")):
            return m[0]
        return personal.GONE + m["r"]

    def call(m):
        w = m["n"] or m["m"]
        if not personal.is_name(w) or NOT_NAME.search(w) or JOSA_NOT.search(w) or WRONG_CUT.fullmatch(w):
            return m[0]
        return (m["a"] or "") + personal.GONE + (m["r"] or "")
    return CALL_NAME.sub(call, JOSA_NAME.sub(sub, v))


# 신청 이름 적는 법의 보기: '홍길동(매화초/5학년)', '홍길동/매화초/1학년', '매화초/4학년/홍길동'(2027-01-01). 지어낸 이름인지 알 수 없어 지운다
_CLASS = r"[가-힣]{1,10}(?:초|중|고|유|초등학교|중학교|고등학교|유치원)"
SAMPLE_NAME = re.compile(rf"(?P<a>{_CLASS}\s*/\s*\d\s*학년\s*/\s*)(?P<m>[가-힣]{{3}})(?![가-힣])|(?<![가-힣])(?P<n>[가-힣]{{3}})(?=\s*[(（/]\s*(?:{_CLASS}\s*/\s*)?\d\s*학년)")


def scrub_sample(v):
    """강좌 표의 글에서 학교나 학년과 붙여 적은 이름을 지운다."""
    if not isinstance(v, str) or "학년" not in v:
        return v

    def sub(m):
        w = m["n"] or m["m"]
        return m[0] if w in ("홍길동", "김철수") or not personal.is_name(w) or NOT_NAME.search(w) else (m["a"] or "") + personal.GONE
    return SAMPLE_NAME.sub(sub, v)


def scrub_names(v, col=""):
    """글 속 '교장 홍길동', '강사: 홍길동' 과 취임, 부임 줄의 사람 이름을 지운다. 책 제목 칸은 두고, 애매하면 이름으로 본다."""
    if not isinstance(v, str) or not v or TITLE.search(str(col)):
        return v
    hit = lambda w: personal.is_name(w) and not NOT_NAME.search(w)  # noqa: E731
    if MOVE.search(v):
        v = re.sub(r"(?<![가-힣])[가-힣]{3}(?![가-힣])", lambda m: personal.GONE if hit(m[0]) else m[0], v)

    def sub(m):
        w = m["n"] or m["m"]
        return (m["a"] or "") + personal.GONE + (m["b"] or "") if hit(w) and not not_person(v, m, col) else m[0]
    return ROLE_NAME.sub(sub, v)


def scrub_mail(v):
    """해외 표: 전자우편만 지운다(국내 전화 꼴은 코드 값과 헷갈린다)."""
    return MAIL_WIDE.sub("[메일 지움]", EMAIL.sub("[메일 지움]", v)) if "@" in v else v


def number(v):
    m = re.fullmatch(r"\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.0+)?\s*(?:명|인)?\s*", str(v or ""))
    return int(m.group(1).replace(",", "")) if m else None


LEVEL = " > "   # 여러 줄 제목을 합친 칸 이름(tables.stack)
HEADS = re.compile(r"^(?:교원|직원|교직원)\s*수$|별\s*교원\s*수$")


def _deep(c):
    """여러 줄 제목을 합친 칸이 사람 수인가. 가장 아래 제목부터 보아 먼저 나오는 말로 정한다('학년별 학급수 > 학생수 > 1학년 > 남' 은 학생 수)."""
    levels = c.split(LEVEL)
    for x in reversed(levels):
        if HEADS.search(x):
            return bool(GENERIC.search(re.sub(r"_\d+$", "", levels[-1])))
        if NOT.search(x):
            return False
        if re.search(_KID, x):
            return True
    return False


GAP = re.compile(r"결원(?:\s*수)?(?:\(명\))?$")   # 결원은 빈자리이지 학생이 아니라 1~9 도 둔다. 다만 정원에서 빼면 현원이 나온다


def hide_gap(r, cc):
    """현원을 가린 학년의 결원을 가린다(정원 27, 현원 '<10', 결원 18 이면 9 가 나온다). '1학년 결원' 과 앞말이 같은 학생 수 칸을 짝으로 본다. 더 가린 수를 돌려준다."""
    n = 0
    for c in r:
        m = GAP.search(str(c))
        if m and str(r[c] or "").strip() not in ("", HID):
            head = str(c)[:m.start()].strip()
            if any(str(k).startswith(head) and r.get(k) in (LOW, HID) for k in cc):
                r[c] = HID
                n += 1
    return n


def count_cols(cols, name=""):
    ctx = CTX.search(name) or any(CTX.search(str(c)) for c in cols)
    inst = any(INST.search(str(c).strip()) for c in cols)
    out = []
    for c in cols:
        if LEVEL in str(c):
            if _deep(str(c)):
                out.append(c)
            continue
        k = re.sub(r"_\d+$", "", re.sub(r"\s+", "", str(c)))   # 같은 이름이 되풀이되면 뒤에 _2 가 붙는다
        if ctx and AID.search(k) or inst and SEAT.search(str(c).strip()) and not NOT.search(str(c)) or not NOT.search(str(c)) and (SURE.search(k) or (ctx and GENERIC.search(k))):
            out.append(c)
    return out


def _second(cells):
    """가릴 다음 칸: 아직 안 가린, 0보다 큰 것 중 가장 작은 것."""
    left = [(n, k) for k, n in cells if n]
    return min(left, key=lambda x: x[0])[1] if left else None


ALL = re.compile(r"^(?:합\s*계|총\s*계|소\s*계|계|전\s*체)$")


SEX = re.compile(r"^(?:남|여)(?:자|성|학생)?$")
MEAN = re.compile(r"(?:학급|교실|교원|교사|\d\s*인)\s*당")


def sums(cols):
    """여러 줄 제목에서 더하면 맞는 칸 묶음: 한 층만 다른 칸들과 그 합계. [칸 이름 목록]"""
    at = {c: c.split(LEVEL) for c in map(str, cols) if not MEAN.search(c)}
    out = {}
    for c, x in at.items():
        for i in range(len(x)):
            out.setdefault((i, *x[:i], None, *x[i + 1:]), []).append(c)
    got = []
    for key, m in out.items():
        rest = [v for v in key[1:] if v is not None]
        whole = [c for c in m if ALL.match(at[c][key[0]])]
        if not whole and len(m) > 1:   # '일반학급 > 학생수 > 계' 와 '특수학급 > 학생수 > 계' 의 합은 '학생수 > 계'
            whole = [c for c, x in at.items() if c not in m and len(x) > 1 and set(x) <= set(rest)][:1]
        if whole and len(set(m + whole)) > 2:
            got.append([c for c in dict.fromkeys(m) if c not in whole] + whole)   # 합계가 맨 뒤(pinned 가 그렇게 읽는다)
    return got


def flat_sums(rows, cols):
    """제목이 한 줄인 표에서 합계 칸('계')과 그것을 나눈 칸들. 남과 여, 그리고 남은 칸 전부가 정말 더하면 맞는지 다 보이는 줄로 확인한다. [칸 이름 목록(마지막이 합계)]"""
    got = []
    for t in [c for c in cols if ALL.match(str(c).strip())]:
        two = [c for c in cols if SEX.match(str(c).strip())]
        rest = [c for c in cols if c not in two and not ALL.match(str(c).strip())]
        for part in (two, rest):
            seen = [[number(r.get(c)) for c in part + [t]] for r in rows]
            seen = [v for v in seen if None not in v and v[-1]]
            if len(part) > 1 and len(seen) > 2 and sum(sum(v[:-1]) == v[-1] for v in seen) >= len(seen) * 0.9:
                got.append(part + [t])
    return got


def hide_sums(r, groups, pairs):
    """묶음마다 가린 칸이 하나뿐이면 다음으로 작은 칸도 가린다. 가린 칸이 더 안 늘 때까지 한다. 더 가린 수를 돌려준다."""
    n, more = 0, True
    for a, b in pairs:   # 계와 여만 있으면 남은 뺄셈으로 나온다
        x, y = number(r.get(a)), number(r.get(b))
        if x is not None and y is not None and 0 < x - y < 10:
            r[b] = HID
            n += 1
    while more:
        more = False
        for g in groups:
            if sum(r.get(c) in (LOW, HID) for c in g) == 1:
                c = _second([(c, number(r.get(c))) for c in g if r.get(c) not in (LOW, HID)])
                if c is not None:
                    r[c], more = HID, True
                    n += 1
    if any(ALL.match(c.split(LEVEL)[-1]) and r.get(c) in (LOW, HID) for g in groups for c in g):   # 학급 수를 곱하면 가린 합계가 나온다
        for c in r:
            if LEVEL in str(c) and MEAN.search(str(c)) and re.search(_KID, str(c)) and re.fullmatch(r"\s*\d*[.,]?\d+\s*", str(r[c] or "")) and re.search(r"[1-9]", str(r[c])):   # 2.2999999 같은 소수도
                r[c] = HID
                n += 1
    return n


def mask_small(rows, name=""):
    """(줄들, 가린 칸 수). 학생 수 1~9 와, 빼기로 알 수 있는 칸을 가린다. 0 은 그대로 둔다."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    cc = count_cols(cols, name)
    vals = [c for c in cols if VALUE.search(re.sub(r"\s+", "", str(c)))]
    rows, n = [dict(r) for r in rows], 0
    deep = [c for c in cc if LEVEL in str(c)]
    groups = sums(deep)
    pairs = [(c, c[:-1] + "여") for c in deep if c.endswith(LEVEL + "계") and c[:-1] + "여" in deep and c[:-1] + "남" not in deep]
    for r in rows:
        if any(isinstance(v, str) and KID_ITEM.search(v) and len(v) < 40 for k, v in r.items() if k not in vals):
            for c in vals:
                if 0 < (number(r.get(c)) or 0) < 10:
                    r[c] = LOW
                    n += 1
        num = {c: number(r.get(c)) for c in cc}
        num = {c: v for c, v in num.items() if v is not None}
        low = [c for c, v in num.items() if 0 < v < 10]
        for c in low:
            r[c] = LOW
        n += len(low)
        rest = [(c, v) for c, v in num.items() if c not in low]
        if len(low) == 1 and len([1 for _, v in rest if v]) >= 2:   # 합계와 다른 칸이 남아 빼기로 알 수 있는 꼴
            c = _second(rest)
            r[c] = HID
            n += 1
        if deep:
            n += hide_sums(r, groups, pairs)
    tot = [i for i, r in enumerate(rows) if any(TOTAL.match(str(v or "")) for k, v in r.items() if k not in cc)]
    if tot:
        body = [r for i, r in enumerate(rows) if i not in set(tot)]
        for c in cc:
            if sum(str(r.get(c)) in (LOW, HID) for r in body) == 1:
                i = _second([(i, number(r.get(c))) for i, r in enumerate(body)])
                if i is not None:
                    body[i][c] = HID
                    n += 1
    near = groups + [[a, "!" + a, b] for b, a in pairs] + flat_sums(rows, [c for c in cc if LEVEL not in str(c)])
    if near:   # 가린 칸이 둘이어도 '가림' 은 10 이상이라 계 11 이면 다른 하나가 1 로 나온다
        rule = {"칸": list(dict.fromkeys(c for g in near for c in g if c in cc)), "묶음": near}
        for i, r in enumerate(rows):
            if any(r.get(c) == LOW for c in rule["칸"]):
                (rows[i],), m = mask_listed([r], rule)
                n += m
    if any(GAP.search(str(c)) for c in cols):
        n += sum(hide_gap(r, cc) for r in rows)
    return rows, n


def listed():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "kid_cols.json")
    with open(path, encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if isinstance(v, dict) and k != "world"}   # world 는 world.listed 가 본다


def pinned(sets, span):
    """덧셈 묶음들로 가린 칸의 범위를 좁혀, 1~9 가운데 한 값으로 정해지는 칸을 찾는다. (그런 칸들, 값이 정해진 모든 칸들). sets 는 [칸 열쇠들(마지막이 합계)], span 은 {칸 열쇠: (작아도, 커도)}."""
    span, more, turn = dict(span), True, 0
    while more and turn < 50:   # 원천의 덧셈이 안 맞으면 범위가 1씩 끝없이 밀린다
        more, turn = False, turn + 1
        for g in sets:
            *part, t = g
            lo, hi = sum(span[k][0] for k in part), sum(span[k][1] for k in part)
            if lo > span[t][1] or hi < span[t][0]:   # 원천의 덧셈이 안 맞는 줄
                continue
            new = {t: (max(span[t][0], lo), min(span[t][1], hi))}
            for k in part:
                a, b = span[k]
                new[k] = (max(a, new[t][0] - (hi - b)), min(b, new[t][1] - (lo - a)))
            for k, (a, b) in new.items():
                if a <= b and (a, b) != span[k]:
                    span[k], more = (a, b), True
    fixed = {k for k, (a, b) in span.items() if a == b}
    return {k for k in fixed if 0 < span[k][0] < 10}, fixed


def mask_listed(rows, rule):
    """catalog/kid_cols.json 에 적은 표를 가린다. (줄들, 가린 칸 수). 가로 묶음과 세로 묶음에서 가린 칸이 되짚어지지 않을 때까지 되풀이한다."""
    if "세로" not in rule and len(rows) > 1:   # 묶음이 모두 한 줄 안이면 줄마다 따로 본다(큰 표에서 빠르고 결과는 같다)
        got = [mask_listed([r], rule) for r in rows]
        return [g[0][0] for g in got], sum(g[1] for g in got)
    rows = [dict(r) for r in rows]
    cols = [c for c in rule["칸"] if any(c in r for r in rows)]
    was = [{c: number(r.get(c)) for c in cols} for r in rows]
    n = sum(r.get(c) in (LOW, HID) for r in rows for c in cols)
    for r, w in zip(rows, was):
        for c in cols:
            if 0 < (w[c] or 0) < 10:
                r[c] = LOW
    ghost = {c for g in rule.get("묶음", []) for c in g if c[0] in "?!"}   # 표에 없는 칸: '?' 는 표에 안 적힌 합계, '!' 는 빼면 나오는 사람 수(계와 여만 있는 표의 남)
    sets = [[(i, c) for c in g if c in cols or c in ghost] for g in rule.get("묶음", []) if g[-1] in cols or g[-1] in ghost and sum(c in cols for c in g) > 1 for i in range(len(rows))]
    if "세로" in rule:
        by = {}
        for i, r in enumerate(rows):
            by.setdefault(tuple(r.get(k) for k in rule["세로"]["열쇠"]), []).append(i)
        for g in by.values():
            g.sort(key=lambda i: bool(TOTAL.match(str(rows[i].get(rule["세로"]["나눔"]) or ""))))   # 합계 줄이 맨 뒤
            if len(g) > 2 and TOTAL.match(str(rows[g[-1]].get(rule["세로"]["나눔"]) or "")):
                sets += [[(i, c) for i in g] for c in cols]
    has = {}
    for g in sets:
        for k in g:
            has.setdefault(k, []).append(g)

    def look():
        """(가린 칸들, 되짚히는 1~9, 값이 정해진 칸들). '가림' 은 10 이상인 것이 표만 봐도 보인다(1~9 는 모두 '<10')."""
        span = {}
        for i, r in enumerate(rows):
            for c in cols:
                v = number(r.get(c)) or 0
                span[i, c] = (1, 9) if r.get(c) == LOW else (10, 10 ** 9) if r.get(c) == HID else (v, v)
            span.update({(i, c): (0, 10 ** 9) for c in ghost})
        low, fixed = pinned(sets, span)
        for g in sets:   # 우연히 맞아 덧셈으로 잘못 찾은 묶음이 서로 어긋나면 함께 본 셈이 멈추므로 하나씩도 본다
            if any(span[k][0] != span[k][1] for k in g):
                a, b = pinned([g], span)
                low, fixed = low | a, fixed | b
        return {k for k, (a, b) in span.items() if a != b}, {k for k in low if k[1][0] != "?"}, fixed
    more, added = True, []
    while more:
        more = False
        hid, low, fixed = look()
        for k in sorted(low & hid):
            at, seen = {k}, {k}
            while at:   # 그 칸이 든 묶음부터, 보이는 칸이 없으면 되짚히는 이웃 칸의 묶음으로
                near = {x for y in at for g in has.get(y, []) for x in g} - seen
                left = [(number(rows[x[0]].get(x[1])), x) for x in near if x not in hid and number(rows[x[0]].get(x[1]))]
                if left:
                    i, c = min(left)[1]
                    added.append((i, c, rows[i][c]))
                    rows[i][c], more = HID, True
                    break
                seen |= near
                at = near & hid & fixed
    if len(added) > 1 and len(rows) * len(cols) <= 3000 and not look()[1]:   # 여러 칸을 가렸으면 도로 보여도 되는 것을 큰 것부터 되돌린다(세로로 얽힌 큰 표는 오래 걸려 뺀다)
        for i, c, v in sorted(added, key=lambda x: -number(x[2])):
            rows[i][c] = v
            if look()[1]:
                rows[i][c] = HID
    for r in rows:
        if any(r.get(c) in (LOW, HID) for c in cols):
            for c in rule.get("함께", []):
                if r.get(c):
                    r[c] = HID
    return rows, sum(r.get(c) in (LOW, HID) for r in rows for c in cols) - n


def hide_rate(old, new, rule):
    """비율에서 분모를 되짚을 수 있는 줄의 비율을 가린다. 분모 칸을 빼고 올리는 표에서, 비율과 분자로 셈한 분모가 앞뒤로 1 넘게 열려 있을 때만 둔다. 더 가린 수를 돌려준다."""
    rate, top, base = rule["비율"], rule["분자"], rule["분모"]
    n = 0
    for o, r in zip(old, new):
        v = str(o.get(rate) or "").strip()
        k, t = number(o.get(top)), number(o.get(base))
        if base not in o or not k or not re.fullmatch(r"\d+(?:\.\d+)?", v):   # 분모를 이미 뺀 표는 그때 본 것
            continue
        half = 0.5 * 10 ** -len(v.partition(".")[2])
        x = float(v)
        if t is None or 100 * k / (x + half) > t - 1 or x > half and 100 * k / (x - half) < t + 1:
            n += r[rate] != HID
            r[rate] = HID
    return n


RAW = re.compile(r"raw\s*data|원\s*자료|원시\s*(?:자료|데이터)|마이크로\s*데이터|표본\s*조사", re.I)
HISTORY = re.compile(r"한국사(?!학|회)|국사편찬|독립운동|역사")
_COUNT = re.compile(r"(?:학생|인원|응답자|검사|교원|직원|대상자|명)\s*수|인원|합계|비율|평균")


def people_table(cols, name=""):
    """학생, 교직원, 설문 응답자마다 한 줄인 표인가. 이름이 없어도 올리지 않는다. 역사 인물 자료는 본다."""
    if HISTORY.search(name):
        return False
    c = [re.sub(r"[\s\ufeff]+", "", str(x)) for x in cols]
    has = lambda p: any(re.search(p, x, re.I) for x in c)  # noqa: E731
    if has(r"^생년월일|^고유식별번호|^응답자(?:번호|ID|아이디)|^학생(?:ID|아이디|번호)$"):
        return True
    if sum(bool(re.match(r"(?:s?q|문|문항)_?\d", x, re.I)) for x in c) >= 5:
        return True
    if sum(bool(re.match(r"\s*\d+(?:-\d+)+\s+[가-힣]", str(x))) for x in cols) >= 5 and has(r"^성별$"):   # '1-4 집에 함께 …' 꼴 설문
        return True
    if has(r"^참여자정보순번$|비식별아이디$|^예약자식별자$|^(?:아동|유아|보호자|보육교사)_?성별$") or (has(r"^성별$") and has(r"^지원당시나이$")):
        return True
    if any(_COUNT.search(x) for x in c):
        return False
    if has(r"^성별$") and has(r"^국적") and not has(r"(?:수|건|인원)$"):   # 유학생 한 명이 한 줄
        return True
    return (has(r"^성별$|^gen(?:der)?$") and has(r"^(?:키|신장|몸무게|체중)")) or (has(r"^직종") and has(r"^근무연수|^근속")) or \
        bool(RAW.search(name) and has(r"^성별$|^gen(?:der)?$|^연령$|^나이$"))


def wordy(rows, c):
    v = [len(str(r.get(c))) for r in rows[:500] if r.get(c)]
    return bool(v) and sum(v) / len(v) > LONG


def hidden_people(rows):
    """값을 봐야 아는 칸: 사람 이름이 든 직책 칸, 지역번호 없는 전화 칸(머리줄이 없어 칸 이름이 전화번호인 표 포함)."""
    out = []
    for c in dict.fromkeys(k for r in rows for k in r):
        v = {str(r.get(c) or "").strip() for r in rows} - {""}
        role = ROLE_COL.search(str(c)) and sum(personal.name_like(x) for x in v) > len(v) * 0.2
        tel = 0 if re.search(r"ISSN|표준", str(c), re.I) else sum(bool(SHORT_PHONE.fullmatch(x)) for x in v)
        full = [str(r.get(c) or "").strip() for r in rows]
        gone = sum(x == "[전화 지움]" for x in full) > max(2, sum(map(bool, full)) / 2)   # 전화 칸인데 이름이 달라 남은 것
        if role or gone or (tel >= 3 and tel > len(v) / 2) or SHORT_PHONE.fullmatch(re.sub(r"_\d+$", "", str(c))):
            out.append(c)
    return out


SCHOOL_AS_HEAD = re.compile(r"(?<!^)(?:초등학교|중학교|고등학교|유치원)(?:_\d+)?$")
NUM_AS_HEAD = re.compile(r"\d+(?:\.\d+)?(?:_\d+)?$")


def lost_head(cols):
    """머리글이 없어 첫 학교의 줄이 칸 이름이 된 표인가. 어느 칸이 학생 수인지 몰라 1~9 를 가릴 수 없다."""
    n = [c for c in cols if NUM_AS_HEAD.match(str(c)) and not re.match(r"(?:19|20)\d\d(?:_\d+)?$", str(c))]
    return len(n) >= 3 and any(SCHOOL_AS_HEAD.search(str(c)) and not re.match(r"(?:일반|특성화|자율|특수목적|방송통신|병설|단설|공립|사립)", str(c)) for c in cols)


TEACHER = re.compile(r"강사|instrctr", re.I)


def looked(pk):
    """표를 직접 보고 사람 표가 아니라고 적어 둔 자료인가(catalog/row_unit.json '본 것'). 자료 이름만 보는 규칙보다 앞선다."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "row_unit.json"), encoding="utf-8") as f:
            return (json.load(f).get("본 것") or {}).get(str(pk), "사람") not in ("사람", "")
    except (OSError, ValueError):
        return False


def scrub_teacher(rows, out):
    """강사 칸을 빼고 올릴 때, 같은 줄의 강좌 이름 같은 글에 그 이름이 또 있으면 함께 지운다('홍길동의 요가')."""
    cols = [c for c in dict.fromkeys(k for r in rows for k in r) if TEACHER.search(str(c))]
    for r, o in zip(rows, out):
        for w in {x for c in cols for x in re.findall(r"[가-힣]{3,4}", str(r.get(c) or "")) if personal.is_name(x)}:
            for k, v in o.items():
                if isinstance(v, str) and w in v:
                    o[k] = re.sub(rf"(?<![가-힣]){w}", personal.GONE, v)
    return out


def clean(rows, pk, name=""):
    """원천 줄 → (올릴 줄, 뺀 칸, 가린 칸 수, 통째로 안 올리는 까닭)."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    if (PEOPLE.search(name) and not looked(pk) or people_table(cols, name)) and "합성데이터" not in name:
        return [], cols, 0, "사람마다 한 줄인 자료로 보임"
    if lost_head(cols):
        return [], cols, 0, "머리글이 없어 학생 수 칸을 가릴 수 없음"
    keep = [c for c in cols if not DROP.search(str(c)) and not wordy(rows, c)]
    out = [{k: scrub_names(scrub_local(scrub(r.get(k, "")), k), k) for k in keep} for r in rows]
    if not NEAR_SKIP.search(name):
        out = [{k: scrub_near(v) for k, v in r.items()} for r in out]
    out = [{k: MAIL_WIDE.sub("[메일 지움]", v) if isinstance(v, str) and "@" in v and "홈페이지" in str(k) else v for k, v in r.items()} for r in out]
    if josa_table(name):
        out = [{k: scrub_sample(scrub_josa(v, k)) for k, v in r.items()} for r in out]
        out = scrub_teacher(rows, out)
    out, gone, why = personal.apply("portal_files", pk, out)
    if why:
        return [], cols, 0, why
    hide = hidden_people(out)
    if hide:
        gone, out = gone + hide, [{k: v for k, v in r.items() if k not in hide} for r in out]
    rule = listed().get(str(pk))
    was = out
    out, n = mask_listed(out, rule) if rule else mask_small(out, name)
    if rule and "되짚는 비율" in rule:
        n += hide_rate(was, out, rule["되짚는 비율"])
    drop = [c for c in (rule or {}).get("뺄 칸", []) if c in keep]
    if drop:
        gone, out = gone + drop, [{k: v for k, v in r.items() if k not in drop} for r in out]
    return out, [c for c in cols if c not in keep or c in gone], n, ""


SIDO = {"전남광주": "전남광주통합특별시", "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시", "대전": "대전광역시",
        "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도",
        "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도"}
SIDO_COL = re.compile(r"^(?:시도|시도명|광역시도|ctprvnnm|ctpv_?nm|시도교육청명?)$", re.I)
SGG_COL = re.compile(r"^(?:시군구|시군구명|시군|시군명|구군|signgunm|sgg_?nm)$", re.I)
ADDR_COL = re.compile(r"주소|소재지|rdnmadr|lnmadr", re.I)


def region(row):
    """(시도, 시군구). 모르면 빈 글."""
    get = lambda p: next((str(v).strip() for k, v in row.items() if p.search(str(k).replace(" ", "")) and v), "")  # noqa: E731
    sido, sgg = get(SIDO_COL), get(SGG_COL)
    if not (sido and sgg):
        t = re.sub(r"^\s*[\[(]?\d{5}[\])]?\s*", "", get(ADDR_COL)).split()
        if t and any(t[0].startswith(s) or t[0] == f for s, f in SIDO.items()):
            sido = sido or t[0]
            sgg = sgg or (t[1] if len(t) > 1 and re.search(r"[시군구]$", t[1]) else "")
    return next((f for s, f in SIDO.items() if sido.startswith(s)), sido), sgg
