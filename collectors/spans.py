"""표 하나의 연도 범위와 코드가 붙은 줄 수를 센다. 받을 때 meta.json 에 적고(portal_files.py), 색인도 같은 규칙을 쓴다(tools/build_catalog.py)."""
import re

CODE = re.compile(r"^(?:(?:시군구|시도|법정동|행정동|행정구역|표준학교|정보공시학교|학교|교육지원청|시도교육청)코드|SGG_CD|CTPV_CD|SCHOOL_ID|SCHUL_CODE)$", re.I)
YEAR = re.compile(r"^(?:학|회계|회기|기준|조사|공시|접속|해당|사업|통계|실시|검색)?(?:연도|년도)$|^학년도$|^(?:데이터)?기준(?:일|일자|년월)$|^연월$|^년월$")


def flat(c):
    return re.sub(r"[\s·_]+(?![A-Za-z])", "", str(c or "").strip("\ufeff "))


def years(values):
    got = sorted({int(m.group(0)) for v in values for m in [re.match(r"(?:19|20)\d\d", str(v or "").strip())] if m and 1945 <= int(m.group(0)) <= 2035})
    return "" if not got else str(got[0]) if got[0] == got[-1] else f"{got[0]}~{got[-1]}"


def year_values(cols, rows):
    """연도 칸의 값들."""
    return [r.get(k) for k in cols if YEAR.match(flat(k)) for r in rows]


def year_cols(cols):
    """칸 이름이 해인 것('2019년', '2022학년도')."""
    return [m.group(0) for k in cols for m in [re.match(r"(?:19|20)\d\d(?=년|학년|$)", flat(k))] if m]


def coded(cols, rows):
    k = [c for c in cols if CODE.match(flat(c))]
    return sum(any(str(r.get(c) or "").strip() for c in k) for r in rows) if k else 0


def measure(cols, rows):
    """meta.json 의 표마다 적는 두 값. 연도 칸이 없으면 연도 범위는 빈 글."""
    return {"연도 범위": years(year_values(cols, rows)) or years(year_cols(cols)), "코드가 붙은 줄": coded(cols, rows)}
