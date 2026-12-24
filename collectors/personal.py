# 가져온 곳: gov-lib-data collectors/personal.py (같은 소유자, 2026-12-23 판). 사람 이름과 개인 줄을 거르는 규칙을 쓰고, 2026-12-24 에 '괄호 속 이름 지울 칸' 을 더했다.
"""개인정보 거르기(2026-12-23 사용자 결정: 개인정보는 비공개 자료에만 두고 공개 저장소에는 두지 않는다).

culture_api 의 칸 이름 규칙(연락처·사람 이름)만으로는 새는 것이 있어 셋을 더한다.
- 이름으로 아는 칸(COLS): 예약자명·요청자·대표·지도자·위원명·사용자아이디·회원번호처럼 개인이나 개인의 계정을 가리키는 칸. 늘 뺀다.
- 값을 봐야 아는 칸(MAYBE): 관리자·기증자·입수처·발행인처럼 기관일 수도 사람일 수도 있는 칸. 사람 이름 모양의 값이 있으면 칸을 뺀다.
- 사람마다 한 줄인 표(person_rows): 성별과 나이가 줄마다 있고 세는 칸이 없으면 이용 기록·신청 기록으로 보고 정리본을 공개하지 않는다.
자료마다 정한 것은 catalog/personal_private.json 에 적는다(통째로 비공개, 뺄 칸, 이름만 지울 칸 등). 여기에는 칸 이름과 까닭만 적고 값은 적지 않는다.
온전한 원본은 늘 비공개 culture-research Release 에 있다. 이름이 이미 가려진 값(홍○○, 홍**)은 사람 이름으로 보지 않는다.
"""
import json
import os
import re

RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "personal_private.json")
WHY = "개인정보: 온전한 자료는 비공개 저장소에만 둠"

# 칸 이름은 빈칸을 지우고 본다('대 표 자', '소 유 자'). 끝에 붙은 괄호 설명은 있어도 된다.
_TAIL = r"(?:\([^)]*\)|\[[^\]]*\])?$"
COLS = re.compile(
    r"^(?:"
    r"대표(?:자|명|이름|자명)?|소유(?:자|권자)(?:명)?|보유자(?:명)?|담당자(?:명)?|강사(?:명)?|성명|지도자(?:명|이름)?|(?:심사|운영|자문)?위원(?:명|이름)|(?:문화관광)?해설사(?:이름)?|"
    r"기증자명|기증인(?:명)?|예약자(?:명)?|요청자(?:명)?|신청인(?:명)?|신청팀|사용자(?:명|이름)|수강(?:생|자)(?:명)?|참가자명|회원(?:명|이름)|"
    r"건축주(?:명)?|교수(?:명)?|교사명|작성이름|관리자아이디|센터장(?:명)?|(?:개인정보(?:관리|보호)?)?책임자(?:명)?|자원관리자(?:명)?|연구자(?:명)?|"
    r"주지(?:명|스님|스님명)?|법명|권리주체명|중도매인(?:명)?|최종수정자(?:명)?|"
    r"(?:유저|사용자|회원|고객|이용자|신청자|예약자|작성자|요청자)아이디|(?:회원|이용자|고객|가상고객|수첩|예약자)번호|"
    r"(?:수정자|수정지|확정|(?:입소|퇴소)?승인자)아이디|(?:최종|최초)?(?:수정자|등록자)ID|(?:최초)?처리직원번호|"
    r"(?:접속|답변|등록|작성|수정|방문)?(?:자)?(?:아이피|IP)(?:주소)?|(?:최종|최초)?(?:수정|등록|승인|작성|생성)자?(?:ID|아이디|식별자)|비밀번호|차(?:량)?번호\d*|"   # 2026-12-24 gov-lib-data 와 맞춤
    r"(?:.*_)?user_?id|(?:lec_)?tch_name|owNm|FNDR_NM|(?:rsvt?|rsrvt?|mber|mbr|usr)_?(?:nm|name|id)"
    r")" + _TAIL, re.I)
MAYBE = re.compile(r"^(?:관리(?:자|처|인|단체|의무자|주체|책임자)|기증(?:자|처)|입수처|수집처|발행인|생산자|운영자|소장자|점유자|제공자|대관(?:사|기업명|자))" + _TAIL)

SURNAME = "김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국"
_NAME = re.compile(rf"(?:[{SURNAME}][가-힣]{{2}}|(?:남궁|황보|제갈|사공|선우|독고)[가-힣]{{1,2}})")
# 기관·장소·역할로 보이는 세 글자는 이름으로 보지 않는다. 이름에도 흔한 끝 글자(정·재·성·원·동 …)는 낱말로만 가른다(애매하면 이름으로 본다)
_NOT_NAME = re.compile(
    r"(?:시|군|읍|면|청|사|암|당|실|과|팀|부|처|회|단|계|점|집|교|각|루|궁|릉|묘|탑|씨|체|층)$|"
    r"^(?:강남|강동|강북|강서|구로|금천|남동|노원|도봉|마포|서초|성동|성북|송파|양천|연수|용산|유성)구$|^(?:강원|제주|전라|경상|충청)도$|"
    r"(?:문화|연수|수련|유치|수목|의료|공공|연구|교육|박물|한의|동물|식물)원$|(?:도서|미술|전시|문화|체육|수련|홍보|복지|주민|공연|민속|천문|한옥|생활|과학|국악|향토|교육)관$|"
    r"^(?:시|군|구|면|읍|동)장|(?:문중|종중|주지|위원|주민|기증|구입|기탁|위탁|수집|유산|문화|공원|마을|시장|군수|도지사|전시|행사)$")
_SPLIT = re.compile(r"[,/·・･;、.\n()\[\]:&]|\s+")
GONE = "[이름 지움]"   # 글 속 전화를 [전화 지움] 으로 바꾸는 것과 같은 꼴(culture_api.scrub)


def norm(col):
    return re.sub(r"[\s\ufeff]+", "", str(col or ""))


def is_person_col(col):
    return bool(COLS.search(norm(col)))


def is_name(w):
    """낱말 하나가 사람 이름 모양(성 + 두 글자)인가. 가려진 이름(홍○○·홍*동)과 '전주이씨' 같은 집안 이름은 아니다."""
    w = re.sub(r"(?<=[가-힣]{3})(?:님|선생|교수|관장|대표|스님)$", "", w)
    if len(w) == 4 and w.endswith("씨") and w[2] not in SURNAME:
        w = w[:3]
    return bool(_NAME.fullmatch(w)) and not _NOT_NAME.search(w)


_ORG = re.compile(r"(?:\((?:주|사|재|유|합)\)|㈜|주식회사|(?:사단|재단)법인)\s*[^\s,(]+")   # (주)뒤의 상호는 이름이 아니다
_PLACE = re.compile(r"(?<=[시군구읍면]\s)[가-힣]{2,3}[동리](?=\s|$)|(?<![가-힣])[가-힣]{3}(?=\s+(?:\S+\s+)*\S*(?:센터|도서관|교회|보존회|위원회|사업회|아파트|주민자치|문중)(?:\s|$|\())")   # 신풍동, 신장동 행정복지센터


def _hold(s):
    """이름으로 보면 안 되는 낱말(상호·동네·'○○○ 도서관')을 같은 길이의 빈 표시로 바꾼다(자리는 그대로)."""
    return _PLACE.sub(lambda m: "□" * len(m[0]), _ORG.sub(lambda m: "□" * len(m[0]), s))


def name_like(v):
    s = _hold(str(v or "")).strip()
    return is_name(re.sub(r"\s+", "", s)) if re.fullmatch(r"[가-힣](?:\s+[가-힣]){2}", s) else any(is_name(w) for w in _SPLIT.split(s))


def hide_names(v):
    """칸 값에서 사람 이름 모양의 낱말만 지우고 기관 이름은 남긴다."""
    s = str(v or "")
    if not name_like(s):
        return v
    if is_name(re.sub(r"\s+", "", s)):
        return ""
    held, out, i = _hold(s), [], 0
    for w in re.split("(" + _SPLIT.pattern + ")", held):
        out.append(GONE if is_name(w) else s[i:i + len(w)])
        i += len(w)
    return "".join(out)


_IN_TEXT = re.compile(rf"(?:(?<=[)\]_\-\s/.(*]))(?:[{SURNAME}][가-힣]{{2}})(?=$|[)\s,/&(]|강사|선생)")
_WORD_END = re.compile(r"(?:반|생|초|터|핏|트|발|사|기는|와|의|는|를|을)$")   # 신기초·마스터·연습생처럼 강좌 이름에 흔한 낱말


def hide_in_title(v):
    """강좌 이름 끝에 붙은 강사 이름을 지운다('요가(월수)홍길동')."""
    return _IN_TEXT.sub(lambda m: m[0] if _WORD_END.search(m[0]) or _NOT_NAME.search(m[0]) else GONE, str(v)) if v else v


# 괄호 안에 흔한 말 가운데 성씨로 시작하는 세 글자. 이름으로 보지 않는다
_PAREN_WORD = re.compile(r".{2}[편론]|위반자|인건비|고도화|강원권|전남권|전북권|제주권|연구소|장아찌|남양주|지사장|강사명|공익형|공공형|공산품|장애인|신입생|이론편|이해편|전통주|하반기|인문학|마케팅|배송업|임가공|조각장|문화재|성희롱|성폭력|반복문|조건문|공문서|조리사|"
                         r"오미자|구기자|왕대추|손뜨개|이러닝|유튜브|서비스|정보화|전공자|전문가|지원금|신청서|고위직|고위급|방과후|기록물|기록관|원어민|전문직|공사립|국공립|권역별|배수로|소규모|공무원|기간제|"
                         r"이야기|기업가|마인드|인터넷|우울증|신메뉴|제조업|마카롱|남부권|하우징|고구마|한국의|"
                         r"전기관|기관장|성교육|노트북|공작물|공연장|주무대|신풍역|전교생|위센터|위원장|장학금|기여금|양궁장|이메일|전년도|국장님|서부권|전라권|마감일|금요일|신호등|기본급|기본형|강사비|모바일|국가직|추가분|현장편|"
                         r"(?:조선|고려|연세|남부|서울|전남|전북|한남)대|변경후|최종값|장호원|송정서|남부서|금정구|"
                         r"(?:우산|금호|소촌|주월|석교|연수|신창|유촌|신가|진월|도산|송정|신촌|노대|장덕|백운|방림|마륵|소태|금촌|김포)동|.{2}[초중고반]")   # '하남중' 같은 학교 줄임말도 이름이 아니다
_PAREN = re.compile(r"[(（]([^()（）]{2,40})[)）]")


def paren_names(values):
    """괄호 안이 사람 이름뿐인 것('(홍길동)', '(홍길동, 김철수)')에 나온 이름들."""
    out = set()
    for v in values:
        for m in _PAREN.finditer(str(v or "")):
            w = [x for x in re.split(r"[\s,/·:]+", m[1]) if x and x != "강사명"]
            if w and all(is_name(x) and not _PAREN_WORD.fullmatch(x) for x in w):
                out.update(re.sub(r"(?<=^[가-힣]{3})(?:님|선생|교수|관장|대표|스님)$", "", x) for x in w)
    return out


def hide_known(v, names):
    """그 칸의 괄호에서 찾은 이름을 글 어디에 있든 지운다. 더 긴 낱말의 한 토막은 두고, 뒤에 직책이나 조사가 붙은 것은 지운다."""
    if not v or not names:
        return v
    return re.sub(r"(?<![가-힣])([가-힣]{3})(?=$|[^가-힣]|(?:님|선생|대표|이사|지사장|교수|관장|장학사|장학관|주무관|팀장|과장|교장|교감|교사|강사|씨|이|가|은|는|을|를|의|와|과)(?![가-힣]))",
                  lambda m: GONE if m[1] in names else m[0], str(v))


def split_mixed(rows):
    """MAYBE 칸을 둘로 나눈다: (사람 이름이 많아 칸째 뺄 것, 이름 낱말만 지울 것)."""
    cols = []
    for r in rows:
        for k in r:
            if k not in cols and MAYBE.search(norm(k)):
                cols.append(k)
    drop, mask = [], []
    for c in cols:
        vals = {str(r.get(c) or "").strip() for r in rows} - {""}
        n = sum(name_like(v) for v in vals)
        if n >= 3 or (n >= 2 and n >= len(vals) * 0.2):
            drop.append(c)
        elif n:
            mask.append(c)
    return drop, mask


_SEX = re.compile(r"^(?:성별|성별구분|남녀구분)$")
_AGE = re.compile(r"^(?:생년|생년월일|출생년도|출생연도|태어난해|나이|연령|연령대|대출연령)$")
_COUNT = re.compile(r"(?:수|건수|인원|인원\(명\)|명|비율|율|점수|매수|횟수|합계|계|값|금액|평균|천회\)|열량|\d+대이상|\d+세이상)$|조회|발급|키워드")


def person_rows(cols):
    """성별과 나이가 줄마다 있고 세는 칸이 없으면 사람(또는 이용 한 건)마다 한 줄인 표로 본다."""
    n = [norm(c) for c in cols]
    return any(_SEX.search(c) for c in n) and any(_AGE.search(c) for c in n) and not any(_COUNT.search(c) for c in n)


_MOBILE = re.compile(r"(?<![0-9])010[2-9][0-9]{7}(?![0-9])")   # 누리집 주소 속에 붙여 쓴 휴대전화
_cache = {}


def rules(section, key, path=None):
    """catalog/personal_private.json 의 자료별 규칙."""
    path = path or RULES
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as f:
                _cache[path] = json.load(f)
        except (OSError, ValueError):
            _cache[path] = {}
    r = ((_cache[path].get("자료") or {}).get(section) or {}).get(str(key)) or {}
    return {"통째": r.get("통째로 비공개", ""), "뺄 칸": r.get("뺄 칸", []), "이름만": r.get("이름만 지울 칸", []),
            "제목": r.get("제목 속 이름 지울 칸", []), "번호": r.get("휴대전화 지울 칸", []), "괄호": r.get("괄호 속 이름 지울 칸", []), "사람 표 아님": bool(r.get("사람 표 아님"))}


def whole_reason(section, key, cols, path=None):
    """정리본을 공개하지 않을 까닭. 공개해도 되면 빈 글."""
    r = rules(section, key, path)
    return r["통째"] or ("" if r["사람 표 아님"] or not person_rows(cols) else "사람마다 한 줄이고 성별·나이가 함께 있음")


def worth_reading(section, key, cols, path=None):
    """표를 열어 볼 까닭이 있는가(칸 이름과 자료별 규칙만으로)."""
    r = rules(section, key, path)
    listed = {norm(c) for k in ("뺄 칸", "이름만", "제목", "번호", "괄호") for c in r[k]}
    return any(norm(c) in listed or is_person_col(c) or MAYBE.search(norm(c)) for c in cols)


def apply(section, key, rows, path=None):
    """정리한 줄에 개인정보 규칙을 더한다. (남긴 줄, 뺀 칸, 통째로 비공개인 까닭)"""
    cols = list(dict.fromkeys(k for x in rows for k in x))
    why = whole_reason(section, key, cols, path)
    if why:
        return [], cols, why
    r = rules(section, key, path)
    want, only, title, phone, paren = ({norm(c) for c in r[k]} for k in ("뺄 칸", "이름만", "제목", "번호", "괄호"))
    auto_drop, auto_mask = split_mixed(rows)
    drop = {c for c in cols if norm(c) in want or ((is_person_col(c) or c in auto_drop) and norm(c) not in only)}
    mask = {c for c in cols if c not in drop and (norm(c) in only or c in auto_mask)}
    text = {c for c in cols if c not in drop and norm(c) in title}
    tel = {c for c in cols if c not in drop and norm(c) in phone}
    known = {c: paren_names(x.get(c) for x in rows) for c in cols if c not in drop and norm(c) in paren}
    if not (drop or mask or text or tel or known):
        return rows, [], ""

    def fix(k, v):
        if k in tel and v:
            v = _MOBILE.sub("[전화 지움]", str(v))
        if k in known:
            v = hide_known(v, known[k])
        return hide_names(v) if k in mask else hide_in_title(v) if k in text else v
    return [{k: fix(k, v) for k, v in x.items() if k not in drop} for x in rows], [c for c in cols if c in drop], ""


def private_meta(meta, why, where="culture-research(비공개) Release files-날짜"):
    """정리본을 공개하지 않는 자료의 meta. 색인(index_cols)이 '비공개로 옮김' 을 읽는다."""
    for k in ("남긴 칸", "뺀 칸", "정리본 크기", "정리본 sha256", "좌표 남긴 줄"):
        meta.pop(k, None)
    meta.update({"정리본": "공개 안 함", "정리본 안 둔 이유": f"{WHY}({why})",
                 "비공개로 옮김": {"곳": where, "파일": str(meta.get("원본", "")).replace("Release 첨부 ", ""), "까닭": f"개인정보(2026-12-23 사용자 결정): {why}"}})
    return meta
