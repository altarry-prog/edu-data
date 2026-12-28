"""해외 표를 올리기 전에 '줄 하나가 무엇인지' 본다(2026-12-28 팀장 일감). 사람이거나 못 가리면 올리지 않는다.

국내 표의 규칙(unit.py)은 한국어 칸 이름이라 해외 표에 못 쓴다. 여기서는 영어, 프랑스어, 네덜란드어, 중국어 칸 이름과 값을 함께 본다.
- 사람: 한 줄이 학생, 교직원, 응답자, 수상자 한 명이거나 한 사람의 일 한 건(출장, 사건).
- 무엇인지 찾은 것: 집계, 기관, 과정, 책과 글, 사업, 코드 ….
- 모름: 까닭을 못 찾은 것. 사람이 표를 보고 catalog/row_unit.json '본 것' 에 "world/<원천>/<표 id>" 로 적으면 다음 받기에 올라간다.
"""
import re

import unit

PERSON, UNKNOWN, LOOK = unit.PERSON, unit.UNKNOWN, 3000
I = re.I
# 사람에게만 있는 칸
TRAITS = {
    "성별": re.compile(r"^(?:sex|gender|student_?(?:sex|gender)|sexe|genre|geslacht|性別|性别)$", I),
    "나이": re.compile(r"^(?:age|age_?(?:years|group|at_\w+)?|date_?of_?birth|dob|birth_?(?:date|year|place)|year_?of_?birth|[âa]ge|date_(?:de_)?naissance|ann[ée]e_(?:de_)?naissance|leeftijd|geboorte\w*|年齡|年龄|出生.*|生日)$", I),
    "일자리": re.compile(r"^(?:position|position_?title|job_?title|occupation|rank|grade_?level_?title|employment_?(?:type|status)|fonction|corps|functie|職稱|职称|職務|職級|職別|職位|現職|服務單位|任職單位)$", I),
    "국적": re.compile(r"^(?:nationality|citizenship|country_?of_?birth|nationalit[ée]|nationaliteit|國籍|国籍)$", I),
    "배경": re.compile(r"^(?:.*(?:indigenous|aboriginal|\batsi\b).*(?:status|flag|indicator)?|language_?background|lbote|disability|marital_?status|ethnicity|原住民(?:身分|族別)?|族別|身分別)$", I),
    "입사": re.compile(r"^(?:date_?(?:appointed|of_appointment)|appointment_?date|start_?date_?of_?employment|years_?of_?(?:service|experience)|到職日(?:期)?|聘期|任期|就職日期)$", I),
    "학력": re.compile(r"^(?:highest_?qualification|qualifications?|dipl[ôo]me_obtenu|學歷|学历|最高學歷|畢業學校|經歷|學經歷|專長)$", I),
    "개인번호": re.compile(r"^(?:(?:student|pupil|person|staff|employee|teacher|respondent|participant|learner|applicant)_?(?:id|no|number|key|code)|学号|學號|員工編號|准考證號碼?|身分證.*)$", I),
}
# 원천에 있던 사람 이름 칸(뺀 칸에서 찾는다). 학교장, 대표, 담당자 이름은 기관 표에도 있으므로 넣지 않는다
WHO = re.compile(r"^(?:full_?name|first_?names?|last_?name|surname|given_?names?|family_?name|(?:student|pupil|staff|employee|teacher|member|winner|awardee|recipient|participant)s?(?:'s)?_?names?|"
                 r"nom|pr[ée]noms?|nom_(?:de_famille|naissance|usage|et_pr[ée]nom)|nom_pr[ée]noms?|laur[ée]ats?|voornaam|achternaam|姓名|名字|學生姓名|教師姓名|得獎者|獲獎者|受獎人|得獎同學|獲獎人員)$", I)
# 이 칸이 있으면 잰 값이 함께 있어도 한 줄이 한 사람이다('Member's name', 'Approved Fees $')
WHO_SURE = re.compile(r"^(?:(?:student|pupil|staff|employee|teacher|member|winner|awardee|recipient|participant)s?(?:['’]s?)?_?names?|surname|family_?name|first_?names?|pr[ée]noms?|voornaam|achternaam|學生姓名|教師姓名|得獎者|獲獎者|受獎人|name_of_(?:member|teacher|student|awardee|winner)s?)$", I)
# 사람을 갈래로만 적은 칸: 이름이 빠지면 이 칸만 남는다
ROLE = re.compile(r"^(?:member_?type|role|委員類別|委员类别|角色)$", I)
TRIP = re.compile(r"(?:reason|purpose)_(?:for|of)_(?:travel|trip|visit)|motif_du_(?:d[ée]placement|voyage)|出國事由|出差事由", I)
# 이름만으로 한 줄이 사람이나 사람의 일 하나인 자료
EACH_SURE = re.compile(r"incident reports?|overseas travel|travel expenses|unit record|student[- ]level data|membership (?:of|list)|list of members|remuneration information|委員(?:會)?成員|委员(?:会)?成员|liste des (?:membres|personnes)", I)
EACH = re.compile(r"得獎名單|獲獎名單|得獎者|獲獎者|受獎名單|錄取名單|委員名單|委員名冊|教師名單|師資名單|人員名冊|\baward (?:winners|recipients)\b|scholarship recipients|"
                  r"list of (?:teachers|students)|laur[ée]ats", I)
SURVEY_COL = re.compile(r"\?$|？$|^q_?\d+(?:[a-z_.]\w*)?$|^question_?\d+", I)

BLANK = r"(?:<10|가림|[-–—.…*xzcuknps:/]{1,3}|n/?a|nan|null|low|supp|np|\[[a-z]\]|無|－|—)"
NUM = re.compile(rf"\s*(?:[<>≤≥~≈$€£]?\s*[-+−]?\s*[$€£]?\d[\d,  '’]*(?:[.,]\d+)?(?:[eE][-+]?\d+)?\s*(?:%|％|人|元|名|[a-z]{{1,3}})?|:\s?[a-z]{{0,3}}|{BLANK})\s*", I)
VALUE = re.compile(r"^(?:obs_?value|observation_value|value|valeur|waarde|值|數值|indicator_?value|estimate)$", I)
SERIES = re.compile(r"^\D{0,12}(?:1[89]|20)\d\d\D{0,12}$|^(?:1[89]|20)\d\d[-/_QTMqtm]\d{1,4}$|^(?:學年度?)?\d{2,3}(?:學年度?|年度?)?$|^(?:JAAR|MAN|VROUW)_?\d{4}$", I)   # 해마다 한 칸인 표
COUNT = re.compile(r"^(?:no|nb|num|number|count|total|percentage|pct|aantal|nombre)_(?:of|de|d|van)?_?[a-z]{3,}|_(?:count|percent|percentage|pct|total|rate|sum|average|avg)$", I)   # 'no_of_teachers' 의 no 는 번호가 아니다
NOT_COUNT = re.compile(r"(?:^|[_\s(])(?:id|ids|no|nr|num[ée]ro|code|codes|key|year|ann[ée]e|jaar|date|month|day|time|postcode|post_?code|edition|identifiant|zip|phone|fax|age|urn|ukprn|uai|siren|siret|rne|insee|cycle|version|order|sort|rang|"
                       r"lat|lon|lng|latitude|longitude|x|y|page|session|rentree|rentr[ée]e|millesime|brin|vestigingsnummer|isbn|issn|abn|acara_id|course_?no)(?:$|[_\s)])|"
                       r"代[碼码號号]|編號|编号|序號|序号|項次|項目次|年度$|學年度?$|年月|日期|時間|電話|統編|統一編號|郵遞區號|學期|月份|^月$|^年$|^日$|年齡|分機|版本|流水號|nummer$|postcode|_id$|^id_|code$|^code|^num_", I)
FLAG = {"0", "1", "0.0", "1.0", ""}

# 무엇인지 가리키는 칸. 앞이 뒤보다 또렷하다
KINDS = [
    ("기관과 시설", re.compile(r"school|college|universit|institut|campus|establishment|\bcentre\b|\bcenter\b|provider|organi[sz]ation|agency|[ée]cole|[ée]tablissement|\buai\b|acad[ée]mie|coll[èe]ge|lyc[ée]e|laborato|structure|"
                         r"instelling|bevoegd|vestiging|\bbrin\b|學校|学校|校名|幼[兒稚稚]?[園园]|機構|机构|單位|单位|圖書館|中心|館名|館別|基金會|協會|社團|公司|廠商|班名|学院|onderwijsaanbieder|onderwijsbestuur|餐廳|宿舍|場地|場館|地址|address|adresse|premises|library|trust|council|nursery|kindergarten", I)),
    ("책과 글", re.compile(r"isbn|issn|\btitle|titre|titel|書名|题名|題名|標題|主題|publication|publisher|[ée]diteur|doi|journal|document|\blink\b|\burl\b|href|website|site_?web|lien|網址|連結|网址|homepage|hyperlink|檔名|檔案|文件|新聞|公告|內容|content|summary|abstract|r[ée]sum[ée]|詞|字|注音|成語|作品|影片|歌|教材|資料|問題|答案|question|法規|條文|書|刊|terme|\bword\b|definition|omschrijving", I)),
    ("과정과 행사", re.compile(r"course|programme|program\b|subject|qualification|curriculum|training|event|activity|exam|formation|dipl[ôo]me|discipline|sp[ée]cialit|sectie|opleiding|\bvak\b|課程|课程|计划|科目|活動|計畫|計劃|研習|競賽|比賽|考試|班級|科系|系所|學系|學程|學門|學類|領域|領隊|場次|講座|展覽|演出|證照|檢定|項目|行程", I)),
    ("사업과 계약", re.compile(r"project|projet|grant|funding|contract|tender|budget|amount|montant|supplier|payment|expend|補助|經費|預算|決算|金額|採購|標案|契約|支出|收入|科目", I)),
    ("코드와 갈래", re.compile(r"code|categor|type|class|indicator|variable|label|libell|description|status|level|group|name$|naam$|nom_|代碼|類別|類型|分類|名稱|说明|說明|狀態|等級|種類|欄位", I)),
    ("지역과 때", re.compile(r"region|state|country|county|district|suburb|postcode|commune|d[ée]partement|gemeente|provincie|town|city|location|date|year|month|week|holiday|\bday\b|industry|行业|term|ann[ée]e|縣市|縣|市|鄉鎮|地區|國家|国家|洲|日期|年度|時間|星期", I)),
]


def norm(c):
    return re.sub(r"\s+", " ", str(c or "").strip().strip("\ufeff\"'")).strip()


def key(c):
    return re.sub(r"[\s-]+", "_", norm(c))


def title_rows(cols, rows):
    """머리글 앞에 제목 줄이 있으면 진짜 머리글이 rows 의 몇째인지. 없으면 -1. 첫 줄에 글이 하나뿐일 때만 본다."""
    fill = [sum(bool(x.strip()) for x in r) for r in rows[:8]]
    if len(cols) < 3 or sum(bool(c.strip()) for c in cols) > 1 or not fill or max(fill) < 2:
        return -1
    return next(i for i, f in enumerate(fill) if f >= max(2, max(fill) * 0.8))


def measures(cols, vals):
    """세거나 잰 값이 든 칸 번호. 번호, 연도, 0과 1뿐인 칸은 아니다."""
    out = []
    for i, c in enumerate(cols):
        v = [x for x in vals[i] if x.strip()]
        if VALUE.match(key(c)):   # 값이 거의 빈 표라도 값 칸이 있으면 집계다
            out.append(i)
            continue
        if not key(c) or not v or not any(re.search(r"\d", x) for x in v[:500]):
            continue
        k = key(c)
        if SERIES.match(k):
            ok = True
        else:
            ok = (not NOT_COUNT.search(k) or bool(COUNT.search(k) and not re.search(r"(?:id|code|year)$", k, I))) and not TRAITS["나이"].match(k) and (len(v) < 5 or bool(set(v) - FLAG))
        if ok and sum(bool(NUM.fullmatch(x)) for x in v) >= len(v) * 0.6:
            out.append(i)
    return out


def traits(cols, vals):
    out = {}
    for i, c in enumerate(cols):
        for k, p in TRAITS.items():
            if p.match(key(c)) and any(x.strip() for x in vals[i]):
                out.setdefault(k, i)
    return out


def repeats(cols, rows, m):
    """잰 값을 뺀 나머지 칸이 똑같이 되풀이되는 줄의 비율. 집계표는 갈래마다 한 줄이라 거의 0 이다."""
    m = [i for i in m if VALUE.match(key(cols[i]))] or [i for i in m if SERIES.match(key(cols[i]))] or m   # 값 칸이 따로 있으면 그 밖의 숫자 칸은 갈래의 코드다
    k = [tuple(r[i] for i in range(len(cols)) if i not in m and i < len(r)) for r in rows]
    return 1 - len(set(k)) / len(k) if k else 0


def look(cols, rows, name="", gone=()):
    """(줄 하나가 무엇인지, 까닭). rows 는 칸 순서의 목록, gone 은 거르며 뺀 칸 이름."""
    at = title_rows(cols, rows)
    if at >= 0:
        cols, rows = rows[at], rows[at + 1:]
    rows = rows[:LOOK]
    vals = [[r[i] if i < len(r) else "" for r in rows] for i in range(len(cols))]
    m, t = measures(cols, vals), traits(cols, vals)
    who = [c for c in gone if WHO.match(key(c))]
    if EACH_SURE.search(name) or EACH.search(name) and not m:
        return PERSON, "자료 이름이 사람마다 한 줄"
    sure = [c for c in [*gone, *cols] if WHO_SURE.match(key(c)) or TRIP.search(key(c))]
    if sure:
        return PERSON, "사람 한 명이나 그 사람의 일을 가리키는 칸: " + norm(sure[0])
    asked = [c for c in cols if SURVEY_COL.search(norm(c))]
    if len(asked) >= 5 and len(rows) > 1 and repeats(cols, [[r[i] if i < len(r) else "" for i in range(len(cols)) if cols[i] not in asked] for r in rows], ()) > 0.2:
        return PERSON, f"응답 한 건({len(asked)}개 문항)"
    if "개인번호" in t and len({x for x in vals[t["개인번호"]]}) > len(rows) * 0.5:
        return PERSON, "사람 번호 칸 " + norm(cols[t["개인번호"]])
    if len(t) >= 2 and (not m or len(rows) >= 20 and repeats(cols, rows, m) > 0.2):
        return PERSON, "사람 칸 " + ", ".join(norm(cols[i]) for i in t.values())
    if who and not m:
        return PERSON, "원천에 이름 칸이 있음: " + ", ".join(map(norm, who[:2]))
    if not m and any(ROLE.match(key(c)) for c in cols) and len(cols) <= 4:
        return PERSON, "위원 명단으로 보임"
    if m:
        return "집계", ", ".join(norm(cols[i]) for i in m[:3])
    if t:
        return UNKNOWN, "사람 칸이 있고 세는 칸이 없음: " + norm(cols[next(iter(t.values()))])
    for kind, p in KINDS:
        hit = [norm(c) for c in cols if p.search(key(c).replace("_", " "))]
        if hit:
            return kind, ", ".join(hit[:3])
    return UNKNOWN, "가리키는 칸이 없음"


def gate(source, i, cols, rows, name="", gone=(), path=None):
    """(줄 하나가 무엇인지, 안 올릴 까닭)."""
    mark = unit.seen(f"world/{source}", i, path)
    kind, why = (mark, "표를 직접 봄") if mark else look(cols, rows, name, gone)
    return kind, unit.why_not(kind, why)
