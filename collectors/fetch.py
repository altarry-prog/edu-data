"""망 요청과 공공데이터포털 파일 받기(키 없음). gov-lib-data research.fetch_file 과 같은 순서."""
import json
import re
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (edu-data collector)"}
EXTERNAL = "외부 링크(바로가기): 포털에 파일 없음"
DOWN = re.compile(r"fn_fileDataDown\(\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'")
GET_FILE = "https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={a}&fileDetailSn={s}&dataNm={n}"


def http(url, data=None, timeout=90, tries=3, wait=4, opener=urllib.request.urlopen):
    """GET/POST. 5xx, 429, 끊김은 쉬었다가 다시. 4xx 는 바로 올린다."""
    body = urllib.parse.urlencode(data).encode() if data else None
    head = {**UA, **({"X-Requested-With": "XMLHttpRequest"} if data else {})}
    for i in range(tries):
        try:
            with opener(urllib.request.Request(url, data=body, headers=head), timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            if i == tries - 1 or (code and code < 500 and code != 429):
                raise
            time.sleep(wait * (i + 1))


def portal_file(page_url, http=http, raw=None):
    """파일데이터 화면 → (내용, 받은 주소) 또는 (None, 까닭)."""
    raw = raw if raw is not None else http(page_url).decode("utf-8", "replace")
    args = DOWN.findall(raw)
    if not args:
        return None, EXTERNAL if "fn_fileDataGoLink" in raw else "내려받기 단추 못 찾음"
    last = ""
    for pk, dpk, atch, sn in args[:2]:
        try:
            js = json.loads(http("https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
                                 {"publicDataDetailPk": dpk, "publicDataPk": pk, "atchFileId": atch, "fileDetailSn": sn,
                                  "publicDataTyCode": "PR0051"}).decode("utf-8", "replace"))
            if not js.get("status"):
                last = "내려받기 거절"
                continue
            info = js.get("dataSetFileDetailInfo") or {}
            u = GET_FILE.format(a=js.get("atchFileId"), s=js.get("fileDetailSn"), n=urllib.parse.quote(info.get("dataNm") or "data"))
            b = http(u)
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {str(e)[:80]}"
            continue
        if b[:300].lstrip().lower().startswith((b"<!doctype", b"<html", b"<script")):
            last = "HTML 이 옴"
            continue
        return b, u.split("&dataNm=")[0]
    return None, last
