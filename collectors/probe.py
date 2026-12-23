"""원천이 Actions 에서 열리는지 본다(키 값은 찍지 않고 있는지만 본다). 사용: python3 collectors/probe.py [주소 파일]"""
import os
import re
import sys
import urllib.request

URLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "catalog", "probe_urls.txt")
KEYS = ("DATA_GO_KR_KEY", "KOSIS_KEY", "SCHOOLINFO_KEY", "NEIS_KEY", "GG_KEY", "CHILDINFO_KEY")


def look(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (edu-data probe)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read(400000)
            t = b.decode("utf-8", "replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", t, re.S | re.I)
            return f"{r.status} {len(b)}B {(m.group(1).strip()[:60] if m else t[:300]).replace(chr(10), ' ')}"
    except Exception as e:  # noqa: BLE001
        return f"못 엶 {type(e).__name__}: {str(e)[:120]}"


def main(path=URLS):
    for k in KEYS:
        print(f"키 {k}: {'있음' if os.environ.get(k) else '없음'}")
    for u in (x.strip() for x in open(path, encoding="utf-8")):
        if u and not u.startswith("#"):
            print(u, "→", look(u), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])
