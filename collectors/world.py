"""해외 교육 통계를 국제기구와 나라별 공식 공개 자료에서 받는다(모두 키 없음).

- 원천: 아래 SOURCES. 원천마다 목록을 전부 catalog.csv 로 남기고, 열린 이용조건의 표를 받는다.
- 결과: data/world/<원천>/ 에 <표>.csv.gz, catalog.csv(목록과 받은 상태), meta.json. 전체는 data/world/meta.json
- 묶은 크기가 1MB 를 넘는 표는 이 저장소의 Release `world-<원천>` 에 두고, catalog.csv '자리' 칸에 주소를 적는다(저장소가 커지지 않게).
- 올리기 전에 표마다 줄 하나가 무엇인지 본다(world_unit.py). 사람이거나 무엇인지 모르면 올리지 않는다.
- 연락처, 좌표, 사람 이름 칸은 뺀다. 값 속의 신분증 번호, 계좌번호, 지도 좌표도 지운다. 학교 단위 자료가 섞인 원천(기관=True)과 학교 칸이 있는 표는 학생 수 10명 미만도 가린다.
- 원천끼리는 함께, 한 원천 안에서는 하나씩 쉬어 가며 받는다. 표 하나, 원천 하나가 실패해도 나머지는 끝까지 간다.
- 이어받기: 원천 갱신일이 같으면 다시 받지 않는다. 실패는 7일 뒤 다시(원천이 아니라 Release 에 못 올린 것은 다음 실행에 바로).
사용: python3 collectors/world.py [--only uis,oecd] [--minutes 80] [--max 0]
"""
import argparse
import collections
import concurrent.futures
import csv
import datetime as dt
import gzip
import io
import itertools
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean  # noqa: E402
import release  # noqa: E402
import shares  # noqa: E402
import unit  # noqa: E402
import world_unit  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SMALL = 100 * 1024              # 묶은 뒤 이보다 크면 Release 로
SOURCE_FULL = 5 * 1024 * 1024   # 원천 하나가 저장소 본문에 쓰는 자리. 차면 그 뒤는 모두 Release 로
RAW_MAX = 500 * 1024 * 1024
RETRY_DAYS = 7
NOTICE = gzip.compress("안내\n공개 기준에 맞지 않아 내린 표이거나 자리를 옮긴 표입니다\n".encode("utf-8-sig"), mtime=0)
csv.field_size_limit(1 << 30)     # 지도 도형이 든 칸은 13만 글자를 넘는다
CAT = ["id", "제목", "갱신일", "이용조건", "주소", "상태", "줄", "크기", "자리", "뺀 칸", "가린 칸", "비고", "수집일", "줄 하나"]
EDU = re.compile(r"educat|school|pupil|student|teacher|kindergarten|early childhood|childcare|literacy|apprentic|universit|tertiary|"
                 r"vocational|lifelong|adult learning|\bPISA\b|\bTALIS\b|\bPIAAC\b", re.I)
DROP = re.compile(r"t[ée]l[ée]?phone|\btel\b|(?<![a-z])fax(?![a-z])|e-?mail|courriel|latitude|longitude|coordonn|coordinates|coord_?[xy]|g[ée]o_?(?:point|loc|shape)|^position$|^lat$|^lon$|^lng$|"
                  r"principal_?name|head_?(?:teacher|name)|contact|nom_(?:du_)?(?:chef|directeur|responsable)|telefoon|^x$|^y$|"
                  r"pr[ée]nom|^nom$|^nom_(?:de_famille|naissance|usage)|nom_pr[ée]|first_?name|last_?name|surname|full_?name|orcid|idref|auteur|laur[ée]at|"
                  r"charg[ée]_de|voornaam|achternaam|校長|校长|負責人|聯絡|電話|傳真|經度|緯度|supervisor|chairman|"
                  r"(?<![a-z])phone|faxnumm|^mail(?:_|$)|_mail$|传真|电话|联络|联系(?:人|电话)|负责人|经度|纬度|姓名|主持人|供應商名稱|^latlng$|^long$|"
                  r"name_of_(?:school_)?principal|personne_referente|^porteur$|^(?:id|lien_scanr)_porteur$|officer\s*/\s*member|作者$|得獎者|獲獎者|受獎人|指導(?:教師|老師)$|開課老師|教師名稱|董事長|總機|手機|^equip_prop_nom$|"
                  r"(?<![a-z])vp_name|專線|市話|local ?call|信箱|得獎同學|獲獎人員|團隊名單|課程教師|指導教授|填表人|出席委員|^主席$|同等職位人員職稱|"
                  r"^nir$|num[ée]ro_(?:de_)?s[ée]curit[ée]_sociale|burgerservice|^bsn(?:_?nummer)?$|passport_?(?:no|num)|national_?(?:insurance_?)?(?:id|number)$|^nric|身[分份][證证]|護照號|护照号|^iban$|bank_?account|account_?number|rekeningnummer|銀行帳號|銀行賬號|"
                  r"^telnum$|^easting$|^northing$|^座標|^坐標|^坐标|[xy]座標$|^名字$|name of officer", re.I)
FAMILY = re.compile(r"^(?:father|mother|p[èe]re|m[èe]re|vader|moeder|父親|母親)(?:['_ ]?s?[_ ]?name)?$", re.I)   # 부모 이름 칸이 있으면 사람마다 한 줄인 자료
# 칸 이름이 그냥 name 이어도 값이 사람 이름 꼴이면 뺀다: 'Mr. PANG Chor-fu', 'Abbott, Arthur', 'HO Yin-ping', 'Nelly DUPONT'
PERSON = re.compile(r"^(?:(?:The )?(?:Hon|Dr|Mr|Mrs|Ms|Miss|Prof|Professor|Rev|Sir|Mme|Mlle)\b\.? ?\S+.{0,40}|[A-Z][A-Za-z'-]+, (?:[A-Z][a-z]+|[A-Z]\.?)(?: [A-Z][a-z.]*)*(?:\|.*)?|"
                    r"[A-Z]{2,}(?: [A-Z]{2,})? [A-Z][a-z]+-[a-z]+.{0,20}|[A-Z][a-zéèëïöü'-]+ [A-ZÉÈ'-]{3,})$")
KID = re.compile(r"pupil|student|enrol|headcount|[ée]l[èe]ves?|effectif|[ée]tudiant|apprenti|candidat|leerling|studenten|inschrij|gediplom|aantal|"
                 r"admis|pr[ée]sents|inscrits", re.I)
KID_NOT = re.compile(r"taux|pour_?cent|percent|rate|ratio|pct|code|year|ann[ée]e|teacher|enseignant|libell|name|naam|nom_|type|indice|ips|moyen|average|class(?:e|es)$|valeur_ajout", re.I)
# 대만과 홍콩의 학생 수 칸. 학생이라는 말이 든 칸은 늘 보고, '人數' 처럼 누구인지 안 적힌 칸은 표에 학교나 학생 칸이 있을 때만 본다
ZH_KID = re.compile(r"[學学]生|[男女]生計|港澳生|先修生|[學学][員员]|僑生|(?:學位|延修|交換|建教|外加|新|舊|畢業|毕业|應屆)生|生人?[數数]|年級.*[男女]生?$|[男女]生(?:人?[數数])?$|畢業|修[課讀].*人|[休退]學.*人")
ZH_COUNT = re.compile(r"人[數数次]")
ZH_KID_NOT = re.compile(r"教師|助教(?!保)|(?:核定|招生)(?!.*實際註冊)|招收|教师|職員|教職|老師|教授|講師|志工|外賓|報考|錄取|率|%|％|比|平均|名額(?!之實際)|班級|班[數数]|代[碼码號]|編號|名[稱称]|[說説]明|[備备][註注]|類[別型]|类[别型]|性別|性别|有無|床|金額|經費|費用|元|面積|校數|校数|連線|年度$|日期|網址")
ZH_SCHOOL = re.compile(r"學校(?:名稱|代碼|編號|別)|学校(?:名称|编号)|^學校$|校名|校別|系所|科系|科別|學生|学生|畢業生|僑生")
# 원천이 '기관 단위' 가 아니어도 학교 칸이 있는 표가 있다(영국 학교별 성적과 진로, 싱가포르 폴리테크닉). 그런 표에서는 학교가 적힌 줄의 학생 수를 본다
SCHOOL = re.compile(r"^(?:school|institution|university|establishment|provider|college)(?:[_ ]?(?:name|code|id|urn|laestab|number|no))?$|^trust_name$|course_code$|^instellings(?:code|naam)$", re.I)
NO_SCHOOL = {"", "z", "x", "c", "total", "all schools"}   # 나라나 시도 합계 줄의 학교 칸
SCHOOL_KID = re.compile(r"pupil|student|cohort_count|entries_count|number_achieving|inscope_count|eligible_(?:boys|girls)|enrol|intake|(?:_9[1457]|_entering|_engmath|_slotfill)_total$|"
                        r"^(?:dip)?(?:man|vrouw)_?\d{4}$|^jaar_\d{4}$|^(?:bbl|bolvt|boldt|ex|entree|bovensectoraal)$|^sectorkamer_|^niet_gespecificeerd|^instroom (?:mbo|opleiding)$|^totaal mbo$|(?:^|\W)(?:fte|headcount)$|(?:census|attendance)\W+(?:fte|headcount)", re.I)   # 끝의 둘은 호주 태즈메이니아의 학년별 학생 수
SCHOOL_NOT = re.compile(r"percent|staff|ratio|teacher|average|_sum$|code|name|naam|institution|school_count|description|status|score|level$|year_group$", re.I)
_WORD = re.compile(r"count|percent(?:age)?|total|number|students?|pupils?|eligible|published|_")   # '12명' 칸과 '40%' 칸의 이름을 견줄 때 떼는 말
_TWIN = ((re.compile(r"boys"), "girls"), (re.compile(r"withenglishasfirstlanguage"), "witheal"), (re.compile(r"not(?=disadv)"), ""))


def small(v):
    """학교 단위 학생 수 칸의 값. 전일제로 환산한 수('8.4')도 센다."""
    n = clean.number(v)
    return n if n is not None else float(v) if re.fullmatch(r"\d+\.\d+", v.strip()) else None


def twins(cols, kid):
    """학생 수 칸마다 함께 가릴 칸: (비율과 합계 칸, 빼면 드러나는 짝 칸). 비율은 분모와 곱하면 학생 수가 되고, 여학생 수는 남학생 수와 짝이다."""
    stem = {n: _WORD.sub("", c.strip().lower()) for n, c in enumerate(cols)}
    rate = {n: [m for m, c in enumerate(cols) if m not in kid and "percent" in c.lower() and stem[m] == stem[n]] for n in kid}
    for n in kid:
        if not stem[n]:   # 줄 전체의 학생 수: 합계를 평균으로 나누면 다시 나온다
            rate[n] += [m for m, c in enumerate(cols) if c.lower().endswith("_sum")]
    pair = {n: [] for n in kid}
    for n in kid:
        for a, b in _TWIN:
            if a.search(stem[n]):
                for m in kid:
                    if stem[m] == a.sub(b, stem[n]):
                        pair[n].append(m)
                        pair[m].append(n)
    return rate, pair


ZH_TEL = re.compile(r"((?:電話|傳真|电话|传真|手機)\s*[:：]?\s*)[(（+]?\d[\d()（） -]{6,}\d(?:\s*(?:#|轉|分機)\s*\d+)?")   # 비고 글 속의 전화


# 성씨 한 자와 이름 한두 자. 高雄市, 高中職 같은 지명과 학교급은 끝 글자로 가른다
ZH_NAME = re.compile(r"[陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾彭游詹胡施沈余盧梁趙顏柯翁魏孫戴][\u4e00-\u9fff○Ｏ*]{1,2}(?<![市縣區鄉鎮校部會院所系科班職中小學社館處局府園])")
# 보조금과 지급 내역의 '받은 곳' 칸: 기관이 훨씬 많아 40% 규칙에 안 걸리고, 사람은 두세 글자나 '○○協會王小明' 꼴로 섞여 있다. 원천이 이미 가린 이름(王○明)은 둔다
ZH_PAYEE = re.compile(r"受款(?:人|單位)|受補\s*[(（]?捐?\s*[)）]?\s*助\s*(?:單位|對象)(?!所)")
_ZH_SUR = ("陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾彭游詹胡施沈余盧梁趙顏柯翁魏孫戴范方宋鄧杜傅侯曹薛丁卓馬阮董溫唐藍石蔣古紀姚連馮歐程湯田康姜汪白鄒尤"
           "巫鐘黎涂龔嚴韓袁金童陸夏柳凃邵")
_ZH_ORG = "市縣區鄉鎮校部會院所系科班職小學社館處局府園署司室團黨店行廠隊場"
ZH_SOLO = re.compile(rf"(?:[\u4e00-\u9fff]{{2,3}}|(?:歐陽|張簡|范姜|司馬|諸葛|上官)[\u4e00-\u9fff]{{1,2}})(?<![{_ZH_ORG}])")
ZH_TAIL = re.compile(rf"(?<=[會社校院所部心學館團司])[{_ZH_SUR}][\u4e00-\u9fff]{{2}}(?<![{_ZH_ORG}])$")
ZH_TEXT = re.compile(rf"[{_ZH_SUR}][\u4e00-\u9fff]{{2}}(?=老師|教授|等\d+名|[上中少]校(?!區|園|舍|務|長|內|外))|(?<=教師)[{_ZH_SUR}][\u4e00-\u9fff]{{2}}(?=[)）至經支、\d]|$)")   # 같은 표의 적요 칸: '商借王小明老師至本署'
ZH_TEXT_NOT = re.compile(r"[國高][中小職]|輔導|學校|補救|兼任|代[理課]|鐘點")
AT_LEAST = 8
# 프랑스 전화: '01 23 45 67 89', '01.23.45.67.89', '0123456789', '+33 1 23 45 67 89'. 띄운 꼴이 넷 다 같아야 전화다(날짜 '08/07/23-22/07/23' 는 섞여 있다)
_GAP = r"[ \u00a0\u2009\u202f]"
_ANY = r"[ \u00a0\u2009\u202f.\u2010\u2013-]*"
FR_PHONE = re.compile(rf"(?<!\d)(?:(?:\+|(?<![\w.,])00){_GAP}?33{_ANY}(?:\(0\))?{_ANY}(?:\([1-9]\)|0?[1-9])(?:{_ANY}\d\d){{4}}|"
                      rf"0[1-9](?:(?:{_GAP}{{1,3}}\d\d){{4}}|(?P<s>{_GAP}{{0,3}}[./_-]?{_GAP}{{0,3}})\d\d(?:(?P=s)\d\d){{3}})|0[67](?:[ .]\d\d){{4}}|"
                      rf"0[1-9](?:\d\d(?:{_GAP}\d\d){{3}}|{_GAP}\d{{4}}{_GAP}\d{{4}}))(?!\d)")
FR_TEL = re.compile(rf"((?:T[ée]l(?:[ée](?:phone|copie(?:ur)?))?|Fax|Phone)[\s:.]*)\(?\+?33\)?{_ANY}(?:\(0\))?{_ANY}[1-9](?:{_ANY}\d){{8}}(?!\d)", re.I)
FR_INTL = re.compile(r"(?<![\w+])\+\s?(?:33|262|59[046])(?!\.\d{3})(?:[\s()./_\u2010\u2013-]*\d){8,10}(?!\d)")   # '+33-1/44-32-34-34' 처럼 끊는 자리가 제각각인 국제 번호
FR_LOOSE = re.compile(r"(?<!\d)0[1-9](?:[\s./_,-]{0,3}\d){8}(?!\d)")   # 신청 방법 칸: 전화, 메일, 주소만 적는 칸이라 띄운 꼴을 따지지 않는다
FR_CONTACT = re.compile(r"^(?:outils|lien)_d_inscription$")
_FR_MAYBE = re.compile(r"0[1-9]|33|262|59[046]")
FR_DROP = re.compile(r"^(?:coordinateur_du_projet|contributeur_nom|animateurs|referent_?scientifique|lom_lifecycle_contribute_entity_f?n|personne_en_charge|portable|"
                     r"titre_du_responsable|leaders|(?:inst|equip)_obs|query_text)$", re.I)   # 사람 이름이나 이용자가 친 글이 그대로 든 칸
PAIR = re.compile(r"\s*-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}\s*")   # 칸 이름이 geo, geocode 여도 값이 위도와 경도면 좌표다
TAX_ID = re.compile(r"統編|統一編號")   # 대만 급식 재료 공급자의 사업자번호 칸에 전화를 적어 둔 줄이 있다(휴대전화 포함)
ZH_PHONE = re.compile(r"(?<![\d第])(?:09\d{8}|\(?0\d{1,3}\)?[-)\s]{1,2}\d{2,4}[-\s]?\d{3,5}|0\d{4,5}[-\s]\d{4}|0\s\d{8}|09\d{2}-?\d{3}-?\d{3})(?!\d)(?:#\d+)?")
# 농민이 납품하면 사업자번호 칸에 신분증 번호(영문 한 자와 숫자 아홉)를 적는다. 한 자리 모자라거나 남는 것, 영문이 빠진 것, 원천이 반쯤 가린 것도 함께 지운다.
# 앞에 '第' 가 붙은 것은 등기와 인증 번호라 둔다
TAX_PERSON = re.compile(r"(?<![A-Za-z\d])[A-Za-zＡ-Ｚａ-ｚ]-?\d{8,10}(?!\d)|(?<![A-Za-z\d])[A-Za-z]\d{3,}\*+\d*|(?<![\d第.-])\d{9,10}(?![\d-])")
ZH_ID = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][1289]\d{8}(?!\d)")   # 다른 칸의 대만 신분증 번호: 검산이 맞는 것만
_ID_HEAD = {c: i for i, c in enumerate("ABCDEFGHJKLMNPQRSTUVXYWZIO", 10)}
NO_ID = "[번호 지움]"
ZH_CALL = re.compile(r"((?:電話|專線|洽詢|諮詢|洽|聯絡|連絡|手機|來電|\[전화 지움\])[^\d]{0,12})\(?0[2-9]\d{0,2}\)?[-\s]?\d{3,4}-?\d{3,4}(?!\d)(?:\s*(?:#|\*|轉|分機)\s*\d+)?")   # 소개 글 속의 둘째 전화
# 네덜란드 과정 소개 글: '이름 - 도시 - 06-12345678' 꼴 강사 명단과 문의 전화
NL_PHONE = re.compile(r"(?<![\w/=.+-])(?:(?:\+|00)3[12][\s.()-]{0,3}\d(?:[\s.()-]{0,2}\d){7,9}|06[\s-]{0,3}\d(?:[\s-]?\d){7}|\(0\d{1,3}\)\s?\d(?:[\s-]?\d){5,7}|0\d{1,3}\s?-\s?\d{6,7}|0\d{1,3}\s\d{6,7})(?![\w-])")
_NL_NAME = r"[A-Z][\w'’-]+(?:\s(?:van|de|der|den|ten|ter|het|'t))*(?:\s[A-Z][\w'’-]+)+"
NL_LIST = re.compile(rf"{_NL_NAME}(?= - [^-\n]{{2,40}} - \[전화 지움\])")
NL_ASK = re.compile(rf"((?:cursusleider|docent|trainer|met)\s){_NL_NAME}(?=\s(?:bellen|via|op)\b[^.]{{0,20}}\[전화 지움\])|((?:cursusleider|docent|trainer|met)\s){_NL_NAME}(?=\s(?:bellen of appen )?via\s\[전화 지움\])")


# 값 속의 신분증 번호와 계좌번호. 꼴만 보면 코드와 헷갈려 검산이 맞는 것만 지운다. 네덜란드 BSN, 프랑스 NIR 은 숫자뿐이라 칸 이름(DROP)으로만 거른다
ID_LIKE = re.compile(r"(?<![A-Za-z0-9])(?:(?P<iban>[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)|(?P<hk>[A-Z]{1,2}\d{6} ?\([0-9A]\))|(?P<sg>[STFG]\d{7}[A-Z])|(?P<cn>[1-6]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])[0-3]\d{4}[0-9X]))(?![A-Za-z0-9])")
IBAN_LEN = dict(zip("AT BE BG CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU LV MC MT NL NO PL PT RO SE SI SK".split(),
                    (20, 16, 22, 21, 28, 24, 22, 18, 20, 24, 18, 27, 22, 27, 21, 28, 22, 26, 27, 21, 20, 20, 21, 27, 31, 18, 15, 28, 25, 24, 24, 19, 24)))
ACCOUNT = re.compile(r"((?:帳號|賬號|账号|帳戶號碼|\baccount (?:no\.?|number)|\bIBAN|\brekeningnummer|\bBSB)\s*[:：#]?\s*)\d[\d -]{6,}\d", re.I)
MAP_AT = re.compile(r"(?<=@)-?\d{1,3}\.\d{4,},-?\d{1,3}\.\d{4,}(?:,[\d.]+[a-z])?|(?<=[?&]q=)-?\d{1,3}\.\d{4,},-?\d{1,3}\.\d{4,}")
MAP_POINT = re.compile(r"""\{[^{}]*["']type["']\s*:\s*["']Point["'][^{}]*\}|\bPOINT ?Z? ?\(\s*-?\d{1,3}\.\d{3,}\s+-?\d{1,3}\.\d{3,}[^()]*\)""", re.I)

MAP_KEY = re.compile(r"""(["'](?:lat|lon|lng|latitude|longitude)["']\s*:\s*)["']?-?\d{1,3}(?:\.\d+)?["']?""", re.I)   # 주소 칸의 JSON 속: "gps": {"lat": 54.89, "lon": 23.9}
MAP_TEXT = re.compile(r"((?:座標|坐标|\bGPS)[^\d\n]{0,20}?)-?\d{1,3}\.\d{4,}(?:[^\d\n]{1,12}-?\d{1,3}\.\d{4,})?", re.I)   # 주소 글 속: 'GOOGLE座標位置:22.752706, 120.363934'
MAP_SHAPE = re.compile(r"""(["']coordinates["']\s*:\s*)\[[-+\d\s.,\[\]eE]*\]""")   # 구역의 도형


def is_id(m):
    """검산이 맞는 번호인가: IBAN, 홍콩과 싱가포르 신분증, 중국 신분증."""
    v = re.sub(r"[ ()]", "", m[0])
    if m["iban"]:
        return IBAN_LEN.get(v[:2]) == len(v) and int("".join(str(int(c, 36)) for c in v[4:] + v[:4])) % 97 == 1
    if m["hk"]:
        w = [36] * (9 - len(v)) + [int(c, 36) for c in v[:-1]]
        return (sum(a * b for a, b in zip(w, range(9, 1, -1))) + int(v[-1], 16)) % 11 == 0
    if m["sg"]:
        n = (sum(int(a) * b for a, b in zip(v[1:8], (2, 7, 6, 5, 4, 3, 2))) + (4 if v[0] in "TG" else 0)) % 11
        return v[-1] == ("JZIHGFEDCBA" if v[0] in "ST" else "XWUTRQPNMLK")[n]
    return "10X98765432"[sum(int(a) * b for a, b in zip(v, (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2))) % 11] == v[-1]


def scrub_value(v):
    """어느 원천이든 값 속에서 지울 것: 전자우편, 신분증 번호, 계좌번호, 지도 좌표."""
    v = clean.scrub_mail(v)
    if len(v) < 9:
        return v
    if v[:1] != "-" and not v.replace(".", "", 1).isdigit():   # 수만 든 칸은 건너뛴다
        v = ACCOUNT.sub(r"\1[계좌 지움]", v)
        if "@" in v or "q=" in v:
            v = MAP_AT.sub("[좌표 지움]", v)
        if "oint" in v or "OINT" in v:
            v = MAP_POINT.sub("[좌표 지움]", v)
        if "{" in v:
            v = MAP_KEY.sub(r"\1null", v)
        if "座標" in v or "坐标" in v or "GPS" in v.upper():
            v = MAP_TEXT.sub(r"\1[좌표 지움]", v)
        if "coordinates" in v:
            v = MAP_SHAPE.sub(r"\1[]", v)
        if "=" in v:
            v = clean.URL_COORD.sub(r"\1=", v)
    return ID_LIKE.sub(lambda m: m[0] if not is_id(m) else "[계좌 지움]" if m["iban"] else NO_ID, v)


def zh_id(m):
    """검산이 맞는 대만 신분증 번호만 지운다."""
    v = m[0].upper()
    d = [*divmod(_ID_HEAD[v[0]], 10), *map(int, v[1:])]
    return NO_ID if sum(a * b for a, b in zip(d, (1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1))) % 10 == 0 else m[0]


def zh_call(v):
    """소개 글에 이어 적은 전화들. 하나를 지우면 그 자리가 다음 전화의 앞말이 되므로 더 지울 것이 없을 때까지 본다."""
    while (w := ZH_CALL.sub(r"\1[전화 지움]", v)) != v:
        v = w
    return v


def zh_tax(v):
    """사업자번호 칸의 값에서 전화와 사람의 번호를 지운다. 사업자번호는 여덟 자리라 걸리지 않는다."""
    return v if len(v) == 8 and v.isdigit() else TAX_PERSON.sub(NO_ID, ZH_PHONE.sub("[전화 지움]", v))


def nl_text(v):
    if len(v) < 10 or "0" not in v:
        return v
    w = NL_PHONE.sub("[전화 지움]", v)
    return v if w == v else NL_ASK.sub(lambda m: (m[1] or m[2]) + clean.personal.GONE, NL_LIST.sub(clean.personal.GONE, w))


def fr_phone(v, col=""):
    """글 속 프랑스 전화를 지운다. 01-02-03-04-05 처럼 차례로 느는 번호(건물 번호)와 주소, 식별 번호 속 숫자는 둔다."""
    if len(v) < 10 or not _FR_MAYBE.search(v):
        return v

    def sub(m):
        d, before, after = re.sub(r"\D", "", m[0]), v[max(0, m.start() - 80):m.start()], v[m.end():m.end() + 14]
        two = [int(d[i:i + 2]) for i in range(0, 10, 2)] if len(d) == 10 else []
        if two and all(b - a == 1 for a, b in zip(two, two[1:])):
            return m[0]
        gap = m["s"]
        if gap == "":   # 붙여 쓴 열 자리: 주소, 식별 번호, 16진수와 헷갈린다
            if re.search(r"(?:https?:\S*|\w[/.-]|[%=_])\Z", before) and not re.search(r"(?<!\d)0[1-9]\d{8}/\Z", before):
                return m[0]
            if re.search(r"[A-Z]{3,}:\Z", before) and not re.search(r"(?:TEL|FAX|PORT|MOB)\w*:\Z", before):
                return m[0]
            if re.search(r"[A-Za-z0-9]\Z", before) and not re.search(r"(?=[a-zé]*[g-zé])[a-zé]{4,}\Z", before) or re.match(r"[a-z]|_\w|[A-Z][A-Z0-9]|-\w|\.\w", after):
                return m[0]
        elif gap and gap.strip() and (re.search(rf"\d{re.escape(gap)}\Z", before) or re.match(rf"{re.escape(gap)}\d", after)):   # 더 긴 번호나 날짜 줄의 한 토막
            return m[0]
        return "[전화 지움]"
    if FR_CONTACT.match(col):
        v = ", ".join(x if "http" in x else FR_LOOSE.sub("[전화 지움]", x) for x in FR_LOOSE.sub(lambda m: "[전화 지움]" if "," in m[0] else m[0], v).split(", "))
    return FR_PHONE.sub(sub, FR_INTL.sub("[전화 지움]", FR_TEL.sub(r"\1[전화 지움]", v)))


def private(name, i, path=None):
    """이 표를 통째로 올리지 않는 까닭. catalog/personal_private.json 의 자료 > world > "원천/표 id"."""
    try:
        with open(path or clean.personal.RULES, encoding="utf-8") as f:
            return ((json.load(f).get("자료") or {}).get("world") or {}).get(f"{name}/{i}", {}).get("통째로 비공개", "")
    except OSError:
        return ""


def listed(name, i, path=None):
    """표를 열어 보고 적은 학생 수 칸과 덧셈 묶음. catalog/kid_cols.json 의 world > "원천/표 id"."""
    try:
        with open(path or os.path.join(ROOT, "catalog", "kid_cols.json"), encoding="utf-8") as f:
            return (json.load(f).get("world") or {}).get(f"{name}/{i}") or {}
    except OSError:
        return {}


class Skip(Exception):
    """받지 않는 까닭(실패가 아님)."""


def get(url, timeout=120, tries=3, wait=5, accept="*/*", opener=urllib.request.urlopen):
    url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")   # 한글, 한자 주소
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (edu-data collector)", "Accept": accept, "Accept-Language": "en"})
            with opener(req, timeout=timeout) as r:
                b, t0 = io.BytesIO(), time.monotonic()
                while True:
                    part = r.read(1 << 20)
                    if not part:
                        break
                    b.write(part)
                    if b.tell() > RAW_MAX:
                        raise Skip("원본이 500MB 넘음")
                    if time.monotonic() - t0 > 420:
                        raise Skip("받는 데 7분 넘음")
            v = b.getvalue()
            return gzip.decompress(v) if v[:2] == b"\x1f\x8b" else v
        except Skip:
            raise
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            if i == tries - 1 or (code and code < 500 and code != 429):
                raise
            time.sleep(wait * (i + 1) * (6 if code == 429 else 1))


def js(url, http, **k):
    return json.loads(http(url, **k))


def unzip(b, want):
    z = zipfile.ZipFile(io.BytesIO(b))
    names = [n for n in z.namelist() if want(n)]
    if not names:
        raise Skip("압축 안에 표 없음")
    if z.getinfo(names[0]).file_size > 3 * RAW_MAX:
        raise Skip("푼 크기가 1.5GB 넘음")
    return z.read(names[0])


def item(i, title, updated="", url="", load=None, lic="", sep=","):
    return {"id": str(i), "제목": str(title or "").strip(), "갱신일": str(updated or "")[:19], "주소": url, "이용조건": lic, "load": load, "sep": sep}


# ---- 원천마다 목록 만들기(표 → 받는 법) ----

def uis(http):
    base, now = "https://download.uis.unesco.org/bdds/", dt.date.today()
    for back in range(0, 20):
        y, m = divmod(now.year * 12 + now.month - 1 - back, 12)
        ym = f"{y}{m + 1:02d}"
        try:
            packs = {p: http(f"{base}{ym}/{p}.zip", tries=1) for p in ("SDG", "OPRI")}
            break
        except Skip:
            raise
        except Exception:  # noqa: BLE001  그달 판이 없으면 앞달
            continue
    else:
        raise RuntimeError("최근 20달에 묶음 파일을 못 찾음")
    out = []
    for p, b in packs.items():
        for n in zipfile.ZipFile(io.BytesIO(b)).namelist():
            if n.lower().endswith(".csv"):
                out.append(item(os.path.basename(n)[:-4], f"UNESCO UIS {p}: {os.path.basename(n)}", ym, f"{base}{ym}/{p}.zip",
                                lambda b=b, n=n: unzip(b, lambda x: x == n)))
    return sorted(out, key=lambda x: "METADATA" in x["id"])


def worldbank(http):
    d = js("https://api.worldbank.org/v2/topic/4/indicator?format=json&per_page=20000", http)[1]

    def load(i):
        rows, page, pages = [["지표", "나라", "나라이름", "연도", "값"]], 1, 1
        while page <= pages:
            h, r = (js(f"https://api.worldbank.org/v2/country/all/indicator/{i}?format=json&per_page=20000&page={page}", http) + [None])[:2]
            pages, page = int(h.get("pages") or 1), page + 1
            rows += [[i, x.get("countryiso3code") or x["country"]["id"], x["country"]["value"], x["date"], x["value"]] for x in r or [] if x.get("value") is not None]
        s = io.StringIO()
        csv.writer(s).writerows(rows)
        return s.getvalue().encode()
    return [item(x["id"], x["name"], "", f"https://data.worldbank.org/indicator/{x['id']}", lambda i=x["id"]: load(i))
            for x in d if (x.get("source") or {}).get("id") == "2"]


def eurostat(http):
    toc = http("https://ec.europa.eu/eurostat/api/dissemination/catalogue/toc/txt?lang=en").decode("utf-8", "replace")
    out, seen = [], set()
    for r in csv.reader(io.StringIO(toc), delimiter="\t"):
        r = [c.strip() for c in r]
        if len(r) < 4 or r[2] not in ("table", "dataset") or r[1] in seen or not re.match(r"educ_|trng_|edat_|sdg_04_|tps00\d+$|ilc_ca|isoc_sk", r[1], re.I):
            continue
        if r[1].lower().startswith("tps00") and not EDU.search(r[0]):
            continue
        seen.add(r[1])

        def load(c=r[1]):
            t = http(f"https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/{c}?format=TSV&compressed=true").decode("utf-8", "replace")
            s = io.StringIO()
            w = csv.writer(s)
            for n, line in enumerate(t.splitlines()):
                a = line.split("\t")
                w.writerow((a[0].split("\\")[0] if n == 0 else a[0]).split(",") + [x.strip() for x in a[1:]])
            return s.getvalue().encode()
        out.append(item(r[1], r[0], r[3], f"https://ec.europa.eu/eurostat/databrowser/view/{r[1]}", load))
    return out


def first(http, urls, **k):
    """주소 여럿 가운데 먼저 열리는 것(원천이 주소를 바꾼 때)."""
    for i, u in enumerate(urls):
        try:
            return u, http(u, **k)
        except Exception:  # noqa: BLE001
            if i == len(urls) - 1:
                raise


def sdmx(bases, flows, pick, fmt, page, top=""):
    """SDMX 자료흐름 목록에서 교육 것만. top 으로 시작하는 기관 것을 먼저 받고, 나머지는 이름표 없는 작은 꼴로 받는다."""
    def make(http):
        u, x = first(http, [b + f for b in bases for f in flows], accept="application/vnd.sdmx.structure+xml, application/xml;q=0.9, */*;q=0.5")
        base, x = next(b for b in bases if u.startswith(b)), x.decode("utf-8", "replace")
        out = []
        for m in re.finditer(r"<(?:\w+:)?Dataflow\s([^>]*[^/])>(.*?)</(?:\w+:)?Dataflow>", x, re.S):
            a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
            names = re.findall(r'<(?:\w+:)?Name(?:\s+xml:lang="(\w+)")?[^>]*>([^<]*)<', m.group(2))
            name = next((n for g, n in names if g in ("en", "")), names[0][1] if names else "")
            if a.get("id") and pick(a.get("agencyID", ""), a["id"], name):
                u = f"{base}data/{a.get('agencyID')},{a['id']},{a.get('version', '1.0')}/all?{fmt if a.get('agencyID', '').startswith(top) else fmt.replace('withlabels', '')}"
                out.append(item(f"{a['id']}_{a.get('version', '')}", name, a.get("version", ""), page.format(**{"id": a["id"]}),
                                lambda u=u: http(u, accept="application/vnd.sdmx.data+csv;labels=both, application/vnd.sdmx.data+csv;q=0.9, text/csv;q=0.8, */*;q=0.5")))
                out[-1]["먼저"] = a.get("agencyID", "").startswith(top)
        return sorted(out, key=lambda o: not o["먼저"])
    return make


def uk_ees(http):
    api, out, page, pages = "https://api.education.gov.uk/statistics/v1", [], 1, 1
    while page <= pages:
        d = js(f"{api}/publications?page={page}&pageSize=40", http)
        pages, page = d["paging"]["totalPages"], page + 1
        for p in d["results"]:
            q, n = 1, 1
            while q <= n:
                s = js(f"{api}/publications/{p['id']}/data-sets?page={q}&pageSize=20", http)
                n, q = s["paging"]["totalPages"], q + 1
                for t in s["results"]:
                    v = t.get("latestVersion") or {}
                    out.append(item(t["id"], f"{p['title']}: {t['title']}", f"{v.get('version', '')} {v.get('published', '')}",
                                    f"https://explore-education-statistics.service.gov.uk/find-statistics/{p.get('slug', '')}",
                                    lambda i=t["id"]: http(f"{api}/data-sets/{i}/csv")))
    return out


def statcan(http):
    api = "https://www150.statcan.gc.ca/t1/wds/rest/"
    d = js(api + "getAllCubesListLite", http)

    def load(p):
        u = js(f"{api}getFullTableDownloadCSV/{p}/en", http)["object"]
        return unzip(http(u), lambda n: n.endswith(".csv") and "MetaData" not in n)
    pick = [c for c in d if any(str(s).startswith("37") for s in c.get("subjectCode") or [])]
    return [item(c["productId"], c["cubeTitleEn"], c.get("releaseTime"), f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={c['productId']}01",
                 lambda p=c["productId"]: load(p)) for c in sorted(pick, key=lambda c: c.get("releaseTime") or "", reverse=True)]


def ods(base, skip=r"agenda|annuaire-des-agents|personnel-de-direction|paris-?20?24|laur[ée]at|prix-"):
    def make(http):
        out, off, total, seen = [], 0, 1, set()
        while off < total:
            d = js(f"{base}/api/explore/v2.1/catalog/datasets?limit=100&offset={off}&order_by=dataset_id", http)   # 순서를 안 정하면 쪽마다 섞여 같은 것이 두 번 오고 다른 것이 빠진다
            total, off = d["total_count"], off + 100
            for x in d["results"]:
                m = (x.get("metas") or {}).get("default") or {}
                i = x["dataset_id"]
                if i in seen:
                    continue
                seen.add(i)

                def load(i=i, n=m.get("records_count") or 0):
                    if n > 400000:
                        raise Skip(f"줄이 많음({n})")
                    return http(f"{base}/api/explore/v2.1/catalog/datasets/{i}/exports/csv?delimiter=%2C")
                if not re.search(skip, i):
                    out.append(item(i, m.get("title"), m.get("modified"), f"{base}/explore/dataset/{i}/", load, m.get("license") or ""))
            if not d["results"]:
                break
        return out
    return make


def ckan(base, query="", pick=None):
    def make(http):
        out, d = [], js(f"{base}/api/3/action/package_search?rows=1000{query}", http)["result"]
        for p in d["results"]:
            if pick and not pick(p):
                continue
            for r in p.get("resources") or []:
                if (r.get("format") or "").upper() == "CSV" or str(r.get("url")).lower().endswith(".csv"):
                    out.append(item(r["id"], f"{p.get('title')}: {r.get('name')}", r.get("last_modified") or p.get("metadata_modified"), f"{base}/dataset/{p.get('name')}",
                                    lambda u=r["url"]: http(u), p.get("license_title") or "", None))
        return out
    return make


def taiwan(http):
    """대만 정부 자료 목록에서 교육부 것. 칸 이름은 목록 첫 줄을 따른다."""
    _, b = first(http, ["https://data.gov.tw/api/front/dataset/export?format=csv", "https://data.gov.tw/datasets/export/csv"], timeout=300)
    out = []
    for r in csv.DictReader(io.StringIO(b.decode("utf-8-sig", "replace"))):
        if not str(r.get("提供機關") or "").startswith("教育部"):
            continue
        kinds, urls = re.split(r"[;,]", r.get("檔案格式") or ""), re.split(r"[;,](?=https?:)", r.get("資料下載網址") or r.get("檔案下載網址") or "")
        i = r.get("資料集識別碼") or r.get("資料集編號") or ""
        for n, (k, u) in enumerate(zip(kinds, urls)):
            if k.strip().upper() == "CSV":
                out.append(item(f"{i}_{n}", r.get("資料集名稱"), r.get("詮釋資料更新時間"), f"https://data.gov.tw/dataset/{i}", lambda u=u: http(u.strip()), r.get("授權方式") or "", None))
    return out


def pxweb(base, subject, limit, view):
    """PxWebApi 2판. 칸 수가 한도를 넘는 표는 목록만."""
    def make(http):
        out, page, pages = [], 1, 1
        while page <= pages:
            d = js(f"{base}/tables?lang=en&pageSize=1000&pageNumber={page}", http)
            pages, page = (d.get("page") or {}).get("totalPages", 1), page + 1
            for t in d["tables"]:
                top = {str((p[0] or {}).get("id", "")).lower() for p in t.get("paths") or [] if p} | {str(t.get("subjectCode") or "").lower()}
                if subject.lower() not in top:
                    continue

                def load(i=t["id"]):
                    m = js(f"{base}/tables/{i}/metadata?lang=en", http)
                    n = 1
                    for s in m["size"]:
                        n *= s
                    if n > limit:
                        raise Skip(f"칸이 한도보다 많음({n})")
                    q = "&".join(f"valueCodes[{urllib.parse.quote(v)}]=*" for v in m["id"])
                    return http(f"{base}/tables/{i}/data?lang=en&outputFormat=csv&{q}")
                out.append(item(t["id"], t.get("label"), t.get("updated"), view.format(id=t["id"]), load))
        return out
    return make


def denmark(http):
    api = "https://api.statbank.dk/v1"

    def load(i):
        v = js(f"{api}/tableinfo/{i}?lang=en&format=JSON", http)["variables"]
        n = 1
        for x in v:
            n *= len(x.get("values") or [1])
        if n > 8_000_000:
            raise Skip(f"칸이 많음({n})")
        return http(f"{api}/data/{i}/BULK?lang=en&" + "&".join(f"{urllib.parse.quote(x['id'])}=*" for x in v), timeout=300)
    return [item(t["id"], t["text"], t.get("updated"), f"https://www.statbank.dk/{t['id']}", lambda i=t["id"]: load(i), sep=";")
            for t in js(f"{api}/tables?lang=en&format=JSON", http) if EDU.search(t.get("text", ""))]


def ireland(http):
    api = "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API."
    d = js(api + "ReadCollection", http)
    out = []
    for x in d["link"]["item"]:
        code = (x.get("extension") or {}).get("matrix") or ""
        if code and EDU.search(x.get("label", "")):
            out.append(item(code, x["label"], x.get("updated"), f"https://data.cso.ie/table/{code}", lambda c=code: http(f"{api}ReadDataset/{c}/CSV/1.0/en")))
    return out


def singapore(http):
    out, page, pages = [], 1, 1
    while page <= pages:
        d = js(f"https://api-production.data.gov.sg/v2/public/api/datasets?page={page}", http)["data"]
        pages, page = d.get("pages", 1), page + 1
        time.sleep(0.3)
        for x in d["datasets"]:
            if (x.get("format") or "").upper() == "CSV" and (re.search("Ministry of Education", x.get("managedByAgencyName", "")) or EDU.search(x.get("name", ""))):
                def load(i=x["datasetId"]):
                    for _ in range(5):
                        u = (js(f"https://api-open.data.gov.sg/v1/public/api/datasets/{i}/poll-download", http).get("data") or {}).get("url")
                        if u:
                            return http(u)
                        time.sleep(4)
                    raise RuntimeError("내려받기 주소를 안 줌")
                out.append(item(x["datasetId"], x["name"], x.get("lastUpdatedAt"), f"https://data.gov.sg/datasets/{x['datasetId']}/view", load))
    return out


def uk_docs(http):
    """영국 교육부 연구, 통계, 평가 문서 목록(제목, 날짜, 주소). 본문은 받지 않는다."""
    def load():
        s, n, total = io.StringIO(), 0, 1
        w = csv.writer(s)
        w.writerow(["제목", "종류", "날짜", "주소"])
        while n < total:
            d = js("https://www.gov.uk/api/search.json?filter_organisations=department-for-education&filter_content_purpose_supergroup=research_and_statistics"
                   f"&count=500&start={n}&order=-public_timestamp&fields=title,link,public_timestamp,format", http)
            total, n = d["total"], n + 500
            for x in d["results"]:
                w.writerow([x.get("title"), x.get("format"), (x.get("public_timestamp") or "")[:10], "https://www.gov.uk" + x["link"]])
            if not d["results"]:
                break
        return s.getvalue().encode()
    return [item("dfe_research_and_statistics", "영국 교육부 연구와 통계 문서 목록", dt.date.today().strftime("%Y-%m"), "https://www.gov.uk/search/research-and-statistics", load)]


def urban(http):
    d = js("https://educationdata.urban.org/api/v1/api-endpoints/", http)["results"]
    s = io.StringIO()
    keys = sorted({k for x in d for k, v in x.items() if not isinstance(v, (list, dict))})
    w = csv.DictWriter(s, keys, extrasaction="ignore")
    w.writeheader()
    w.writerows(d)
    return [item("endpoints", "미국 학교, 교육구, 대학 자료(CCD, CRDC, IPEDS 등) 받을 수 있는 것 목록", dt.date.today().strftime("%Y-%m"),
                 "https://educationdata.urban.org/documentation/", lambda: s.getvalue().encode())]


XML = "?detail=allstubs&references=none"
OECD = sdmx(["https://sdmx.oecd.org/public/rest/"], ["dataflow/all/all/latest" + XML], lambda a, i, n: a.startswith("OECD.EDU") or bool(EDU.search(n)),
            "format=csvfilewithlabels", "https://data-explorer.oecd.org/?tm={id}", "OECD.EDU")
ABS = sdmx(["https://data.api.abs.gov.au/rest/"], ["dataflow/ABS", "dataflow/all", "dataflow/ABS/all/latest"], lambda a, i, n: bool(EDU.search(n)),
           "format=csvfilewithlabels", "https://dataexplorer.abs.gov.au/?tm={id}")
UNICEF = sdmx(["https://sdmx.data.unicef.org/ws/public/sdmxapi/rest/"], ["dataflow/all/all/latest" + XML],
              lambda a, i, n: bool(EDU.search(n + " " + i) or re.search(r"\bECD\b|learning", n, re.I)), "format=csv", "https://data.unicef.org/topic/education/")
HK = ckan("https://data.gov.hk/en-data", "&q=hk-edb", lambda p: str(p.get("name")).startswith("hk-edb"))
AU = ckan("https://data.gov.au/data", "&q=education%20school&fq=res_format:CSV", lambda p: EDU.search(p.get("title") or ""))
NZ = ckan("https://catalogue.data.govt.nz", "&fq=groups:education", None)

# 이름: (자료, 누리집, 이용조건, 목록 만들기, 쉬는 초, 기관 단위 자료가 섞였나)
SOURCES = {
    "uis": ("UNESCO 통계연구소 교육 지표(SDG4, 그 밖의 정책 지표)", "https://databrowser.uis.unesco.org", "UNESCO UIS, CC BY-SA 3.0 IGO", uis, 0, False),
    "worldbank": ("세계은행 교육 지표(WDI 교육 주제)", "https://data.worldbank.org/topic/education", "World Bank, CC BY 4.0", worldbank, 0.3, False),
    "oecd": ("OECD 교육 통계", "https://data-explorer.oecd.org", "OECD 이용약관(출처 표시, 2024-07부터 공개 이용)", OECD, 62, False),
    "eurostat": ("유럽연합 Eurostat 교육과 훈련", "https://ec.europa.eu/eurostat/web/education-and-training", "Eurostat, 출처 표시 뒤 재사용", eurostat, 0.5, False),
    "unicef": ("UNICEF 교육과 배움 지표", "https://data.unicef.org/topic/education/", "UNICEF, CC BY 3.0 IGO", UNICEF, 1, False),
    "uk": ("영국 교육부 교육 통계(Explore education statistics)", "https://explore-education-statistics.service.gov.uk", "Open Government Licence v3.0", uk_ees, 0.5, False),
    "uk_docs": ("영국 교육부 연구와 통계 문서 목록", "https://www.gov.uk", "Open Government Licence v3.0(목록만)", uk_docs, 1, False),
    "us_urban": ("미국 교육 자료 목록(Urban Institute)", "https://educationdata.urban.org", "미확인(목록만 둠)", urban, 1, False),
    "canada": ("캐나다 통계청 교육 표", "https://www150.statcan.gc.ca/n1/en/subjects/education_training_and_learning", "Statistics Canada Open Licence", statcan, 0.5, False),
    "australia": ("호주 통계청 교육 표", "https://www.abs.gov.au", "CC BY 4.0", ABS, 1, False),
    "australia_gov": ("호주 정부 공개 자료 가운데 교육", "https://data.gov.au", "자료마다 catalog.csv", AU, 0.5, True),
    "newzealand": ("뉴질랜드 정부 공개 자료 가운데 교육", "https://catalogue.data.govt.nz", "자료마다 catalog.csv", NZ, 0.5, True),
    "hongkong": ("홍콩 교육국 공개 자료", "https://data.gov.hk/en-datasets/provider/hk-edb", "data.gov.hk 이용약관(출처 표시)", HK, 0.5, True),
    "taiwan": ("대만 교육부 공개 자료", "https://data.gov.tw", "자료마다 catalog.csv", taiwan, 0.5, True),
    "france": ("프랑스 교육부 공개 자료", "https://data.education.gouv.fr", "Licence Ouverte 2.0(자료마다 catalog.csv)", ods("https://data.education.gouv.fr"), 0.5, True),
    "france_sup": ("프랑스 고등교육연구부 공개 자료", "https://data.enseignementsup-recherche.gouv.fr", "Licence Ouverte 2.0(자료마다 catalog.csv)",
                   ods("https://data.enseignementsup-recherche.gouv.fr"), 0.5, True),
    "netherlands": ("네덜란드 교육집행청(DUO) 공개 자료", "https://onderwijsdata.duo.nl", "자료마다 catalog.csv", ckan("https://onderwijsdata.duo.nl"), 0.5, True),
    "norway": ("노르웨이 통계청 교육 표", "https://www.ssb.no/en/utdanning", "CC BY 4.0", pxweb("https://data.ssb.no/api/pxwebapi/v2", "ud", 800000, "https://www.ssb.no/en/statbank/table/{id}"), 4.5, False),
    "sweden": ("스웨덴 통계청 교육 표", "https://www.scb.se/uf-en", "CC0", pxweb("https://statistikdatabasen.scb.se/api/v2", "UF", 150000, "https://www.statistikdatabasen.scb.se/goto/en/ssd/{id}"), 1.5, False),
    "denmark": ("덴마크 통계청 교육 표", "https://www.statbank.dk", "CC BY 4.0", denmark, 0.5, False),
    "ireland": ("아일랜드 통계청 교육 표", "https://data.cso.ie", "CC BY 4.0", ireland, 0.5, False),
    "singapore": ("싱가포르 교육부와 통계청 교육 표", "https://data.gov.sg", "Singapore Open Data Licence v1.0", singapore, 2, False),
}
OPEN = re.compile(r"ouverte|open|cc[ -]?by|cc[ -]?0|cc zero|creative commons (?:attribution|naamsvermelding|zero|cc)|政府資料開放授權|public domain|publiek|naamsvermelding|odbl|odc", re.I)
CLOSED = re.compile(r"\bnc\b|\bnd\b|non-?commercial|no ?deriv|not open|other \(not", re.I)


NAMEISH = re.compile(r"name|\bnom|person|member|winner|awardee|teacher|author|staff|porteur|r[ée]f[ée]rent", re.I)   # 지명("Carlingford, Co Louth")과 헷갈려 이런 칸만 값을 본다


def people_cols(cols, rows):
    """값의 절반 넘게 사람 이름 꼴인 칸 번호(서로 다른 값 8개부터 본다)."""
    out = set()
    for i in (i for i, c in enumerate(cols) if NAMEISH.search(c)):
        v = {r[i].strip() for r in rows if i < len(r) and r[i].strip()}
        if len(v) >= AT_LEAST and sum(bool(PERSON.match(x)) for x in v) > len(v) / 2:
            out.add(i)
    return out


def zh_people(cols, rows):
    """값의 40% 넘게 중국어 사람 이름 꼴인 칸 번호. 기관과 사람이 섞여 있어 칸을 빼지 않고 이름만 지운다."""
    out = set()
    for i in range(len(cols)):
        v = {re.sub(r"\s+", "", r[i]) for r in rows if i < len(r) and r[i].strip()}
        if len(v) >= AT_LEAST and sum(bool(ZH_NAME.fullmatch(x)) for x in v) > len(v) * 0.4:
            out.add(i)
    return out


def encoding(b, alt=()):
    """앞 20만 바이트로 글자 틀을 고른다. alt 는 그 원천이 쓰는 옛 틀(대만과 홍콩의 big5 등)."""
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    for enc in ("utf-8-sig", *alt):
        try:
            b[:200000].decode(enc, "strict")
            return enc
        except UnicodeDecodeError as e:
            if len(b) > 200000 and e.start > 199990:
                return enc
    return "cp1252"


CHINESE = {"hongkong": ("big5hkscs", "gb18030"), "taiwan": ("big5hkscs", "gb18030")}


FRENCH = ("france", "france_sup")
FR_LEGAL = re.compile(r"^(?:code_de_categorie_juridique|legalcategory)$")   # 프랑스 법인 분류 코드 칸(INSEE 네 자리)
FR_SOLO = re.compile(r'^(?:\{"code": ")?(?:1\d{3}|2110|2210|2310|2385)(?!\d)')   # 개인사업자(1로 시작)와 사람끼리 만든 모임. 상호가 사람 이름이고 주소가 집일 수 있다

FR_BY_ID = ("fr-esr-cir-et-cii-organismes-et-bureaux-de-style-agrees", "organismes-experts-bureaux-2-style-stylistes-agrees-credit-d-impot-recherche-cir",
            "organismes-prives-agrees-credit-dimpot-innovation-cii")   # 분류 코드 칸이 없어 사업자번호로 개인사업자를 가리는 표
FR_BOOK = ("https://data.enseignementsup-recherche.gouv.fr/api/explore/v2.1/catalog/datasets/fr-esr-etablissements-publics-prives-impliques-recherche-developpement"
           "/exports/csv?delimiter=%2C&select=siren%2Ccode_de_categorie_juridique")


def solo_ids(name, i, http):
    """같은 원천의 기관 명부에서 개인사업자로 적힌 사업자번호들. 명부를 못 읽으면 오류를 낸다(거르지 않은 채 올리지 않는다)."""
    if name != "france_sup" or i not in FR_BY_ID:
        return frozenset()
    b = http(FR_BOOK)
    rows = csv.DictReader(io.StringIO((gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8-sig"), newline=""))
    out = frozenset(r["siren"].strip() for r in rows if FR_SOLO.match((r.get("code_de_categorie_juridique") or "").strip()) and (r.get("siren") or "").strip())
    if not out:
        raise RuntimeError("프랑스 기관 명부에서 개인사업자를 하나도 못 찾음")
    return out


def zh_payee(v):
    """'받은 곳' 칸의 값 하나: 기관은 두고 사람 이름만 지운다."""
    w = re.sub(r"\s+", "", v)
    if w == "無":
        return v
    if ZH_SOLO.fullmatch(w):
        return clean.personal.GONE
    return ZH_TAIL.sub(clean.personal.GONE, v.rstrip()) if ZH_TAIL.search(w) else v


def zh_text(v):
    return ZH_TEXT.sub(lambda m: m[0] if ZH_TEXT_NOT.search(m[0]) else clean.personal.GONE, v)


def coord_cols(cols, rows):
    """값의 절반 넘게 '위도, 경도' 꼴인 칸 번호."""
    out = set()
    for i in range(len(cols)):
        v = [r[i] for r in rows if i < len(r) and r[i].strip()]
        if v and sum(bool(PAIR.fullmatch(x)) for x in v) > len(v) / 2:
            out.add(i)
    return out


# 프랑스 학교 표의 학생 수 칸: '3eme_filles', '0105_..._garcons' 처럼 성별만 적혔거나 합격 등급별 수. effectif 라는 말이 없어 KID 가 놓친다(2026-12-30 수집 점검)
FR_KID = re.compile(r"(?:^|_)(?:filles?|gar[cç]ons?)(?:_|$)|^dont_(?:femmes|hommes)$|^(?:nb|nombre_de)_mentions_|^nombre_soutenances", re.I)
# 학년, 외국어, 특수학급(ulis, segpa)마다의 학생 수: '2ndes_gt_lv1_allemand', 'nombre_de_6emes_ulis', 'eff_2nde', 'nb6esegpa', 과목 묶음 '02_hist_geo_...'. 학생이라는 말도 성별도 없다(2026-12-31 수집 점검)
FR_LEVEL = re.compile(r"^(?:nombre_(?:total_)?de_)?(?:[3-6]emes?|2n?des?|1i?[eè]res?|terminales?|cap|bma)(?:_|$)|^eff_(?:2nde|1ere|term)|^nb[2-6]e(?!tab)|^nb(?:dima|capoubacpro|segpa)$|^\d\d_[a-z]+_[a-z]+_|^participants(?:_di[a-z]+)?$|^certifies$|^certified_learner_count$", re.I)
FR_SCHOOL = re.compile(r"etab|[ée]tablissement|(?:^|_)uai(?:_|$)|lyc[ée]e|coll[èe]ge|[ée]cole|patronyme", re.I)   # 나라와 시도 표는 둔다
FR_KID_NOT = re.compile(r"taux|pour_?cent|pct|^part_|moyen|code|places?_|_lits_|valeur|^va_", re.I)
_SEXES = (re.compile(r"fille|femme|女|girls|_f$", re.I), re.compile(r"gar[cç]on|homme|男|boys|_[gh]$", re.I))
NOT_PART = re.compile(r"variation|^va_|valeur|gemiddeld|aandeel|categorie|percent|pour_?cent|taux|pct|moyen|average|率|%|時數|时数|學分數", re.I)   # 우연히 더해 맞아도 사람 수가 아닌 칸
YEAR = re.compile(r"year|ann[ée]e|年度", re.I)   # 해를 적은 칸. 'cap_1ere_annee_filles'(1학년 여학생)나 '人數(107學年度新增)' 처럼 사람 수인 칸도 있어 값까지 본다(2026-12-31 수집 점검)
WIDE = 260


def is_year(col, vals):
    """해를 적은 칸인가: 이름에 해가 있고 값이 모두 서기(1900~2100, 202526)나 대만 연호(80~130)."""
    v = {x for x in vals if x}
    return bool(YEAR.search(col)) and all(80 <= x <= 130 or 1900 <= x <= 2100 or 190000 <= x <= 210099 for x in v)


def links(cols, rows, watch):
    """학생 수 칸(watch)이 든 덧셈 묶음을 값에서 찾는다: 두 칸의 합, 이어진 칸들의 합, 한 성별 칸들의 합. [[칸 번호..., 합계 칸 번호]]
    합계와 나머지가 보이면 '<10' 이 한 값으로 나온다(남 '<10', 여 18, 계 19). 이름은 나라마다 달라서 다 보이는 줄에서 열에 아홉이 맞는지로 정한다."""
    if not watch:
        return []
    read = lambda v: None if v in (clean.LOW, clean.HID) else clean.number(v) if re.search(r"\d", v) else 0  # noqa: E731  빈칸과 '...' 은 0 으로 본다
    vals = [[read(v) for v in r] for r in rows if len(r) == len(cols)]
    use = [i for i in range(len(cols)) if not NOT_PART.search(cols[i]) and not is_year(cols[i], (v[i] for v in vals)) and (i in watch or sum(v[i] is not None for v in vals) > len(vals) * 0.3 and any(v[i] for v in vals))]
    if not 3 <= len(use) <= WIDE:
        return []
    at = {t: [v for v in vals if v[t]] for t in use}
    at = {t: v[::len(v) // 400 + 1] for t, v in at.items()}   # 앞줄이 옛 해뿐인 표가 있어 고르게 뽑는다

    def true(part, t):
        """다 보이는 줄에서 덧셈이 맞는 비율. 열에 아홉이 안 되면 0."""
        n = good = 0
        for v in at[t]:
            x = [v[i] for i in part]
            if None in x or sum(map(bool, x)) < 2:
                continue
            n, good = n + 1, good + (sum(x) == v[t])
            if n >= 20 and good < n * 0.7:
                return 0
        return good / n if n >= 5 and good >= n * 0.9 else 0

    has = {a: [v for v in vals if v[a]] for a in use if a in watch and any(v[a] is None for v in vals)}   # 가린 적이 있는 칸마다 그 값이 보이는 줄

    def rare(a, b, t):
        """a, b, 합계가 함께 보이는 줄이 드문 표(영국 특수교육 학생 수: 만 6천 줄에 99줄)는 뽑지 않고 그런 줄을 모두 찾아 본다."""
        n = good = 0
        for v in has[a]:
            if v[b] and v[t] is not None:
                n, good = n + 1, good + (v[a] + v[b] == v[t])
                if n >= 6 and good < n * 0.7 or n >= 400:
                    break
        return good / n if n >= 5 and good >= n * 0.9 else 0

    got = {}
    for t in use:
        for a in has:   # 가린 칸이 든 두 칸의 합은 그 칸이 보이는 줄에서 따로 찾는다. 아래의 앞 열여섯 줄에는 없을 수 있다
            if a == t:
                continue
            pairs = set()
            for v in itertools.islice((v for v in has[a] if v[t] and v[t] > v[a]), 6):
                pairs |= {b for b in use if b != a and b != t and v[b] == v[t] - v[a]}
            for b in pairs:
                if (frozenset((a, b)), t) not in got and (ok := rare(a, b, t)):
                    got[frozenset((a, b)), t] = ok
        order, tried = sorted(at[t], key=lambda v: (sum(v[i] is None for i in use), -sum(bool(v[i]) for i in use))), set()   # 가린 칸이 적고 값이 많은 줄에서 후보를 찾는다
        seen = order[:16] + order[16::max(len(order) // 24, 1)]   # 값이 가장 많은 줄은 원천의 덧셈이 어긋난 큰 학교일 수 있어(프랑스 외국어별 학생 수) 고르게도 뽑는다
        for v in seen:   # 두 칸의 합
            by = {}
            for i in use:
                if i != t and v[i]:
                    by.setdefault(v[i], []).append(i)
            for a in use:
                if a != t and v[a]:
                    for b in by.get(v[t] - v[a], []):
                        if a < b and (a, b) not in tried and watch & {a, b, t}:
                            tried.add((a, b))
                            if ok := true((a, b), t):
                                got[frozenset((a, b)), t] = ok
        for only in (None, *_SEXES):   # 이어진 칸들의 합. 값이 0 인 칸이 끝에 붙으면 어디까지인지 모르므로 가장 긴 것과 짧은 것을 본다
            line = [i for i in use if i != t and (only is None or only.search(cols[i]))]
            for v in seen:
                x = [v[i] for i in line]
                for s in range(len(line)):
                    if not x[s]:
                        continue
                    total, e = 0, s
                    while e < len(line) and total < v[t] and x[e] is not None:
                        total, e = total + x[e], e + 1
                    if total != v[t]:
                        continue
                    far = e
                    while far < len(line) and far - e < 5 and x[far] == 0:
                        far += 1
                    near = s
                    while near and s - near < 5 and x[near - 1] == 0:
                        near -= 1
                    for a in range(near, s + 1):   # 0 이 붙은 끝은 다 대어 보고 아래에서 잘 맞는 것만 둔다('독일어 9, 영어 136, 0, 0' 은 네 외국어의 합)
                        for b in range(e, far + 1):
                            part = tuple(line[a:b])
                            if len(part) > 2 and part not in tried and watch & {*part, t}:
                                tried.add(part)
                                if ok := true(part, t):
                                    got[frozenset(part), t] = ok
    keep = [(p, t) for (p, t), ok in got.items()   # 칸이 더 붙어도 더 잘 맞지 않으면 짧은 것만, 더 잘 맞으면 긴 것만 둔다
            if not any(u == t and (q < p and more >= ok or q > p and more > ok) for (q, u), more in got.items())]
    return [[*sorted(p), t] for p, t in keep]


def tidy(b, sep=",", org=False, alt=(), french=False, dutch=False, gate=None, solos=(), told=None):
    """CSV 바이트 → (묶은 바이트, 줄 수, 뺀 칸, 가린 칸 수). 큰 표도 줄마다 흘려 처리한다. told 는 listed() 가 준 것.
    gate(칸, 줄, 뺀 칸) 는 줄 하나가 무엇인지 보고, 올리면 안 되는 표면 Skip 을 낸다."""
    head = b[:4000].lstrip().lower()
    if head.startswith((b"<!doctype", b"<html", b"<?xml", b"%pdf", b"pk\x03\x04")):
        raise RuntimeError("표가 아닌 것이 옴")
    enc = encoding(b, alt)
    if sep is None:
        line = b[:20000].decode(enc, "replace").split("\n")[0]
        sep = max(",;\t|", key=line.count)
    rd = csv.reader(io.TextIOWrapper(io.BytesIO(b), encoding=enc, errors="replace", newline=""), delimiter=sep)
    cols = next(rd, [])
    if len(cols) < 2:
        raise RuntimeError("칸이 하나뿐")
    first = list(itertools.islice(rd, 2000))
    at = world_unit.title_rows(cols, first)
    if at >= 0:   # 머리글 앞에 제목 줄이 있는 표. 제목 줄을 머리글로 보면 이름과 전화 칸을 못 알아본다
        cols, first = first[at], first[at + 1:]
    if any(FAMILY.match(c.strip()) for c in cols):
        raise Skip("사람마다 한 줄인 자료로 보임")
    names = people_cols(cols, first) | coord_cols(cols, first) | {i for i, c in enumerate(cols) if french and FR_DROP.match(c.strip())}
    solo = next((i for i, c in enumerate(cols) if french and c.strip() == "org_pers"), None)   # 기관과 개인이 섞인 명부: 개인 줄은 뺀다
    legal = next((i for i, c in enumerate(cols) if french and FR_LEGAL.match(c.strip())), None)
    siren = next((i for i, c in enumerate(cols) if solos and c.strip() == "siren"), None)
    if solos and siren is None:
        raise RuntimeError("사업자번호 칸이 없어 개인사업자를 못 가림")
    keep = [i for i, c in enumerate(cols) if i not in names and not DROP.search(re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", c.strip()))]   # '姓    名' 도 뺀다
    told = told or {}
    lost = [c for c in [*told.get("칸", []), *told.get("함께", []), *(c for g in told.get("묶음", []) for c in g if c[0] not in "?!")] if c not in [cols[i] for i in keep]]
    if lost:   # 원천이 칸 이름을 바꾸면 가릴 칸을 못 찾은 채 올라간다
        raise RuntimeError(f"적어 둔 칸이 없음: {', '.join(lost[:3])}")
    keep = [i for i in keep if cols[i] not in told.get("뺄 칸", [])]
    if any(re.search(r"reason for travel", c, re.I) for c in cols):   # 직원 출장 내역: 줄마다 직원 이름
        keep = [i for i in keep if cols[i].strip().lower() != "name"]
    if gate:
        gate([cols[i] for i in keep], [[r[i] if i < len(r) else "" for i in keep] for r in first if r], [c for i, c in enumerate(cols) if i not in keep])
    who = {n for n, i in enumerate(keep) if i in zh_people(cols, first)} if alt else set()
    pay = [n for n, i in enumerate(keep) if alt and ZH_PAYEE.search(cols[i])]
    memo = [n for n, i in enumerate(keep) if alt and "摘要" in cols[i]]   # 받은 곳 칸이 없는 보조금 표의 적요: '…教官王小明上校等'
    tax = [n for n, i in enumerate(keep) if alt and TAX_ID.search(cols[i])]
    kid = [n for n, i in enumerate(keep) if org and KID.search(cols[i]) and not KID_NOT.search(cols[i])]
    if org and alt:
        near = any(ZH_SCHOOL.search(c) for c in cols)
        kid += [n for n, i in enumerate(keep) if n not in kid and (ZH_KID.search(cols[i]) or near and ZH_COUNT.search(cols[i])) and not ZH_KID_NOT.search(cols[i])]
    if org and french and any(FR_SCHOOL.search(c) for c in cols):
        kid += [n for n, i in enumerate(keep) if n not in kid and (FR_KID.search(cols[i].strip()) or FR_LEVEL.search(cols[i].strip())) and not FR_KID_NOT.search(cols[i])]
    kid += [n for n, i in enumerate(keep) if n not in kid and cols[i] in told.get("칸", [])]
    home = [n for n, i in enumerate(keep) if SCHOOL.search(cols[i].strip())]
    more = [n for n, i in enumerate(keep) if home and n not in kid and SCHOOL_KID.search(cols[i].strip()) and not SCHOOL_NOT.search(cols[i])]
    if home and org:   # 칸 이름이 해(2009, 2010)뿐인 학교별 표: 100을 훌쩍 넘는 값이 있으면 출석률이 아니라 학생 수다
        years = [n for n, i in enumerate(keep) if re.fullmatch(r"(?:19|20)\d\d", cols[i].strip())]
        if any((small(r[keep[n]]) or 0) > 150 for r in first for n in years if keep[n] < len(r)):
            more += [n for n in years if n not in more]
    rate, pair = twins([cols[i] for i in keep], more)
    shown = [cols[i] for i in keep]
    after = list(itertools.islice(rd, 6000)) if kid or more else []   # 이미 가린 표를 다시 거를 때는 다 보이는 줄이 드물어 더 본다
    watch, seen = set(kid) | set(more), [[r[i] if i < len(r) else "" for i in keep] for r in first + after if r]
    sums = links(shown, seen, watch)
    count = small if home else clean.number
    rels = shares.find(shown, seen, watch, count, lambda n: is_year(shown[n], (clean.number(r[n]) for r in seen)))
    for g in told.get("묶음", []):   # '!' 로 시작하는 이름은 표에 없지만 빼면 나오는 사람 수
        g = [c if c[0] in "?!" else shown.index(c) for c in g]
        sums += [g] if g not in sums else []
    ghost = any(n[0] == "!" for g in sums for n in g if isinstance(n, str))
    also_hide = [shown.index(c) for c in told.get("함께", [])]
    spot = {f"c{n}": n for g in sums for n in g if isinstance(n, int)}   # 같은 이름의 칸이 둘일 수 있어 번호로 부른다
    rule = {"칸": list(spot), "묶음": [[f"c{n}" if isinstance(n, int) else n for n in g] for g in sums]}
    out, lines, hid = io.BytesIO(), 0, 0
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=9 if len(b) < 5e7 else 6) as g, io.TextIOWrapper(g, encoding="utf-8", newline="") as t:
        w = csv.writer(t)
        w.writerow([cols[i] for i in keep])
        for r in itertools.chain(first, after, rd):
            if not r or (solo is not None and solo < len(r) and r[solo] == "Personne"):
                continue
            if legal is not None and legal < len(r) and FR_SOLO.match(r[legal].strip()):
                continue
            if siren is not None and siren < len(r) and r[siren].strip() in solos:
                continue
            r = [scrub_value(r[i]) if i < len(r) else "" for i in keep]
            if french:
                r = [fr_phone(v, cols[i]) for v, i in zip(r, keep)]
            if dutch:
                r = [nl_text(v) for v in r]
            if alt:
                r = [zh_call(ZH_ID.sub(zh_id, ZH_TEL.sub(r"\1[전화 지움]", v))) if len(v) > 8 else v for v in r]
            for n in who:
                if ZH_NAME.fullmatch(re.sub(r"\s+", "", r[n])):
                    r[n] = clean.personal.GONE
            if pay:
                r = [zh_payee(v) if n in pay else zh_text(v) for n, v in enumerate(r)]
            elif memo:
                for n in memo:
                    r[n] = zh_text(r[n])
            for n in tax:
                r[n] = zh_tax(r[n])
            if kid:
                num = {n: (small if home else clean.number)(r[n]) for n in kid}
                low = [n for n, v in num.items() if v and v < 10]
                rest = [(v, n) for n, v in num.items() if v and v >= 10]
                for n in low:
                    r[n] = clean.LOW
                hid += len(low)
                if len(low) == 1 and len(rest) >= 2:   # 합계에서 빼면 알 수 있는 꼴
                    r[min(rest)[1]] = clean.HID
                    hid += 1
            if more and (org or any(r[n].strip().lower() not in NO_SCHOOL for n in home)):
                num = {n: small(r[n]) for n in more}
                low = [n for n in more if num[n] and num[n] < 10]
                for n in low:
                    r[n] = clean.LOW
                also = {m for n in low for m in rate[n]}
                for m in {m for n in low for m in pair[n] if num[m] and num[m] >= 10}:
                    also |= {m, *rate[m]}
                also = [m for m in also if any(x.isdigit() for x in r[m]) and r[m] != clean.LOW]
                for m in also:
                    r[m] = clean.HID
                hid += len(low) + len(also)
            if sums and (ghost or any(r[n] == clean.LOW or r[n] == clean.HID for n in spot.values())):
                (got,), m = clean.mask_listed([{c: r[n] for c, n in spot.items()}], rule)
                for c, n in spot.items():
                    r[n] = got[c]
                hid += m
                for *part, t in sums:   # 합계가 9 이하인데 '<10' 이 아홉 칸이면 모두 1 이다. 더 가릴 칸이 없어 합계를 덮는다
                    if r[t] == clean.LOW and sum(r[n] == clean.LOW for n in part if isinstance(n, int)) >= 9:
                        r[t] = clean.HID
            for n in also_hide if any(r[m] in (clean.LOW, clean.HID) for m in watch) else []:
                if shares.figure(r[n]):
                    r[n], hid = clean.HID, hid + 1
            if rels:
                hid += shares.mask(r, rels, watch, count)
            w.writerow(r)
            lines += 1
    if not lines:
        raise RuntimeError("0줄")
    return out.getvalue(), lines, [cols[i] for i in range(len(cols)) if i not in keep], hid


def gate(name, r, path=None):
    """tidy 에 넘길 문지기. 본 것을 상태표 줄(r)의 '줄 하나' 에 적는다."""
    def look(cols, rows, gone):
        gone = [*gone, *(c for c in (r.get("뺀 칸") or "").split(" | ") if c)]   # 앞서 거를 때 뺀 이름 칸도 본다
        r["줄 하나"], why = world_unit.gate(name, r["id"], cols, rows, r.get("제목", ""), gone, path)
        if why:
            raise Skip(why)
    return look


def again(root, name):
    """(날짜, 표 id 들): catalog/recheck.json "다시 받기" 의 world. 그 날짜보다 앞서 본 표만 한 번 다시 받는다."""
    try:
        with open(os.path.join(root, "catalog", "recheck.json"), encoding="utf-8") as f:
            d = (json.load(f).get("다시 받기") or {}).get("world") or {}
    except (OSError, ValueError):
        d = {}
    return d.get("날짜", ""), set(d.get(name, []))


def read_cat(p):
    try:
        with open(p, encoding="utf-8-sig", newline="") as f:
            return {r["id"]: r for r in csv.DictReader(f)}
    except OSError:
        return {}


def collect(name, root=ROOT, http=get, minutes=80, max_n=0, today=None, log=print, sleep=time.sleep, clock=time.monotonic, sources=None, put=release.put):
    """원천 하나. 무슨 일이 있어도 meta 를 남기고 돌아온다."""
    title, home, lic, make, pause, org = (sources or SOURCES)[name]
    today = today or dt.date.today().isoformat()
    out = os.path.join(root, "data", "world", name)
    os.makedirs(out, exist_ok=True)
    old, t0 = read_cat(os.path.join(out, "catalog.csv")), clock()
    meta = {"자료": title, "원천": home, "수집일": today, "기준일": "표마다 갱신일(catalog.csv)", "이용조건": lic}
    try:
        items = make(http)
        if not items:
            raise RuntimeError("목록이 비어 있음")
    except Exception as e:  # noqa: BLE001
        cnt = collections.Counter(r["상태"] for r in old.values())   # 앞서 받은 것은 그대로 있으므로 수도 그대로 적는다
        meta.update({"상태": "일부" if cnt["성공"] else "접속 안 됨", "건수": sum(int(r["줄"] or 0) for r in old.values() if r["상태"] == "성공"),
                     "목록": len(old), "상태별": dict(cnt), "비고": f"목록 못 받음: {type(e).__name__}: {str(e)[:160]}"})
        with open(os.path.join(out, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        log(f"[{name}] {meta['상태']} {meta['비고']}")
        return meta
    rows, size, done, bad, note, redo = [], 0, 0, 0, "", again(root, name)

    def lower(was, r):
        """Release 에 있던 표가 본문으로 옮겨 가거나 내려가면 옛 파일을 안내 한 줄로 덮는다. 두면 옛 규칙으로 거른 표가 계속 공개된다."""
        if not was.startswith("http") or r["자리"] == was:
            return
        try:
            put(*was.split("/")[-2:], NOTICE)
        except Exception as e:  # noqa: BLE001  받은 표는 그대로 두고 적기만 한다
            r["비고"] = f"Release 옛 파일 못 덮음: {str(e)[:60]}"
    for x in items:
        r = {k: old.get(x["id"], {}).get(k, "") for k in CAT}
        same = r["갱신일"] == x["갱신일"]
        r.update({k: x[k] for k in ("id", "제목", "갱신일", "주소")}, 이용조건=x["이용조건"] or lic)
        f = os.path.join(out, re.sub(r"[^\w.-]", "_", x["id"])[:120] + ".csv.gz")
        rows.append(r)
        if r["상태"] == "성공" and r["자리"] == "본문" and os.path.exists(f) and (int(r["크기"] or 0) > SMALL or size + int(r["크기"] or 0) > SOURCE_FULL):
            try:   # 앞서 본문에 둔 큰 표는 다시 받지 않고 그대로 Release 로 옮긴다
                with open(f, "rb") as h:
                    r["자리"] = put(f"world-{name}", os.path.basename(f), h.read())
                os.remove(f)
            except Exception as e:  # noqa: BLE001  다음 실행에 다시
                log(f"[{name}] 못 옮김 {x['id'][:40]} {str(e)[:80]}")
        size += int(r["크기"] or 0) if r["상태"] == "성공" and r["자리"] == "본문" else 0
        recent = r["수집일"] and "Release 못" not in r["비고"] and (dt.date.fromisoformat(today) - dt.date.fromisoformat(r["수집일"])).days < RETRY_DAYS
        told = r["상태"] == "목록만" and r["비고"].startswith("줄 하나가 무엇인지 모름") and unit.seen(f"world/{name}", x["id"])   # 사람이 보고 적어 준 뒤
        if told or (x["id"] in redo[1] and r["수집일"] < redo[0]):
            pass
        elif (same and r["상태"] == "성공" and (os.path.exists(f) or r["자리"].startswith("http"))) or (same and r["상태"] == "목록만") or (same and r["상태"] == "실패" and recent):
            continue
        if note or (max_n and done >= max_n):
            r["상태"] = r["상태"] or "대기"
            continue
        if clock() - t0 > minutes * 60:
            note = "시간 다 씀"
        elif bad >= (40 if org else 12):   # 자료마다 서버가 다른 모음은 더 해 본다
            note = f"연달아 {bad}건 실패, 원천이 막힌 것으로 보고 멈춤"
        if note:
            r["상태"] = r["상태"] or "대기"
            continue
        done += 1
        r["수집일"], was = today, r["자리"]
        try:
            if x["이용조건"] and (CLOSED.search(x["이용조건"]) or not OPEN.search(x["이용조건"])):
                raise Skip("이용조건이 열려 있지 않음")
            why = private(name, x["id"])
            if why:
                raise Skip(why)
            z, lines, gone, hid = tidy(x["load"](), x["sep"], org, CHINESE.get(name, ()), name in FRENCH, name == "netherlands", gate(name, r), solo_ids(name, x["id"], http), listed(name, x["id"]))
            if len(z) > SMALL or size + len(z) > SOURCE_FULL:
                where = put(f"world-{name}", os.path.basename(f), z)
                if os.path.exists(f):
                    os.remove(f)
            else:
                where = "본문"
                with open(f, "wb") as h:
                    h.write(z)
                size += len(z)
            r.update({"상태": "성공", "자리": where, "줄": lines, "크기": len(z), "뺀 칸": " | ".join(gone)[:200], "가린 칸": hid, "비고": ""})
            lower(was, r)
            bad = 0
        except Skip as e:
            r.update({"상태": "목록만", "자리": "", "비고": str(e)})
            if os.path.exists(f):   # 앞서 본문에 둔 것도 내린다
                os.remove(f)
            lower(was, r)
        except Exception as e:  # noqa: BLE001  표 하나 실패는 적고 넘어간다. 앞서 받은 파일은 둔다
            r.update({"상태": "실패", "비고": f"{type(e).__name__}: {str(e)[:110]}"})
            bad += 1
        log(f"[{name}] {r['상태']} {r['줄']} {x['id'][:40]} {x['제목'][:60]} {r['비고'][:90]}")
        sleep(pause)
    now = {x["id"] for x in items}
    for i, r in old.items():   # 원천이 목록에서 뺀 표. 파일은 공개돼 있으므로 줄을 지켜 다음 거르기에도 걸리게 한다
        if i not in now and r["상태"] == "성공":
            r["비고"] = r["비고"] or f"원천 목록에서 빠짐({today})"
            size += int(r["크기"] or 0) if r["자리"] == "본문" else 0
            rows.append(r)
    with open(os.path.join(out, "catalog.csv"), "w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, CAT, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    cnt = collections.Counter(r["상태"] for r in rows)
    left = cnt["대기"] + cnt["실패"]
    meta.update({"상태": "일부" if left else "성공", "건수": sum(int(r["줄"] or 0) for r in rows if r["상태"] == "성공"), "목록": len(rows), "상태별": dict(cnt),
                 "본문 MB": round(size / 1048576, 1), "Release 표": sum(r["자리"].startswith("http") for r in rows), "가린 칸": sum(int(r["가린 칸"] or 0) for r in rows), "비고": note})
    with open(os.path.join(out, "meta.json"), "w", encoding="utf-8") as h:
        json.dump(meta, h, ensure_ascii=False, indent=1)
    log(f"[{name}] 끝 {json.dumps(meta, ensure_ascii=False)}")
    return meta


def main(only=None, **k):
    names = [n for n in SOURCES if not only or n in only]
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda n: collect(n, **k), names))
    base = os.path.join(k.get("root", ROOT), "data", "world")
    al = {n: json.load(open(os.path.join(base, n, "meta.json"), encoding="utf-8")) for n in SOURCES if os.path.exists(os.path.join(base, n, "meta.json"))}
    meta = {"자료": "해외 교육 통계 모음", "원천": "원천마다 meta.json", "수집일": dt.date.today().isoformat(), "기준일": "표마다 catalog.csv", "이용조건": "원천마다 meta.json",
            "상태": "성공" if all(m["상태"] == "성공" for m in al.values()) else "일부", "건수": sum(m.get("건수") or 0 for m in al.values()),
            "이어 달리기": any(m.get("비고") == "시간 다 씀" for m in al.values()),
            "원천별": {n: {"상태": m["상태"], "표": (m.get("상태별") or {}).get("성공", 0), "목록": m.get("목록", 0), "줄": m.get("건수"), "비고": m.get("비고", "")} for n, m in al.items()}}
    with open(os.path.join(base, "meta.json"), "w", encoding="utf-8") as h:
        json.dump(meta, h, ensure_ascii=False, indent=1)
    print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--minutes", type=int, default=80)
    ap.add_argument("--max", type=int, default=0)
    a = ap.parse_args()
    main(only=[x for x in a.only.split(",") if x], minutes=a.minutes, max_n=a.max)
