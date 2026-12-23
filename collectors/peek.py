"""(임시) 키 안내에 쓸 화면 보기"""
import html, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch
def show(u, enc="utf-8", n=4000, data=None, pat=None):
    try:
        t = fetch.http(u, data, timeout=30, tries=2).decode(enc, "replace")
    except Exception as e:
        print("##", u, "못 엶", type(e).__name__, str(e)[:100]); return
    if pat:
        print("##", u, len(t)); 
        for m in list(dict.fromkeys(re.findall(pat, t)))[:120]: print("  ", str(m)[:200])
        return
    t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t); t = html.unescape(re.sub(r"<[^>]+>", " ", t)); t = re.sub(r"\s+", " ", t)
    print("##", u, "|", t[:n])
show("https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do", "cp949", pat=r"(?s)(?:fn_\w+|go\w+|javascript:\w+)\([^)]{1,80}\)[^<]{0,5}[^>]*>\s*([^<]{2,60})")
show("https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do", "cp949", pat=r"apiType[^<\n]{0,120}")
show("https://www.schoolinfo.go.kr/ng/go/pnnggo_a01_l0.do", "cp949", n=6000)
show("https://open.neis.go.kr/portal/guide/actKeyPage.do", n=3000)
show("https://open.neis.go.kr/portal/guide/apiGuidePage.do", n=3000)
show("https://www.eduinfo.go.kr/portal/open/openData/openApiPage.do", n=5000)
show("https://www.eduinfo.go.kr/portal/open/openData/openApiPage.do", pat=r"requestType=\w+|infId=\w+|openApi\w+\.do[^\"']{0,60}")
show("https://kosis.kr/openapi/introduce/introduce_01List.do", n=3000)
show("https://e-childschoolinfo.moe.go.kr/openApi/openApiIntro.do", n=2500)
show("https://kess.kedi.re.kr/contents/dataset", n=3000)
show("https://kess.kedi.re.kr/contents/dataset", pat=r"(?:href|onclick)=\"[^\"]{5,160}\"")
show("https://www.career.go.kr/cnet/front/openapi/openApiUseGuideCenter.do", n=1800)
show("https://open.law.go.kr/LSO/information/guide.do", n=3000)
