"""공공데이터포털 교육 파일데이터와 표준데이터를 모두 받는다(키 없음).

- 목록: catalog/edu_catalog.csv (collectors/catalog.py). 문화 쪽에 이미 있는 자료와 오픈API 는 뺀다. 부천, 경기, 교육 기관, 그 밖 순서.
- 결과: data/portal/<번호>/ 에 정리본(<순서>.csv.gz), 시군구별 줄 수(by_sigungu.csv, 올린 표만, 두 곳 이상일 때), meta.json
- 정리: 연락처, 좌표, 사람 이름 칸을 빼고 학생 수 10명 미만을 가린다(clean.py). 원본 파일은 저장하지 않는다(원천에서 다시 받을 수 있음).
- 올리기 전에 표마다 줄 하나가 무엇인지 본다(unit.py). 사람이거나 무엇인지 모르면 올리지 않는다.
- 이용조건이 변경금지(3, 4유형)이거나 비어 있으면 정리본을 올리지 않고 원천 주소만 적는다.
- 이어받기: data/portal/_state.csv. 원천 수정일이 같으면 다시 받지 않는다. 실패는 7일 뒤 다시.
- 세 건 이어 실패하면 포털 첫 화면을 열어 본다. 그것도 안 열리면 원천이 막힌 것이라 멈추고, 이어진 실패는 적지 않는다(다음 실행이 다시 받는다).
- 거르기가 멀쩡한 값을 지웠던 자료는 catalog/recheck.json 의 "다시 받기" 에 적으면 맨 먼저 한 번 다시 받는다(상태표의 판이 같으면 끝난 것).
사용: python3 collectors/portal_files.py [--minutes 100] [--max 0]
"""
import argparse
import collections
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import signal
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean  # noqa: E402
import fetch  # noqa: E402
import release  # noqa: E402
import spans  # noqa: E402
import tables  # noqa: E402
import unit  # noqa: E402
import yearbook  # noqa: E402

WAIT = 15   # 표준데이터를 다시 받기 전에 쉬는 초
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STATE = ["pk", "유형", "갈래", "자료", "기관", "수정일", "이용조건", "상태", "건수", "가린 칸", "크기", "비고", "수집일", "원천", "판"]
NO_DERIV = re.compile(r"제\s*[34]\s*유형|변경\s*금지")
LICENSE = re.compile(r"이용허락범위(?:</[^>]+>|<[^>]+>|\s)*([^<]{2,60})")
BIG = 100 * 1024              # 정리본이 이보다 크면 Release 에 둔다
FULL = 400 * 1024 * 1024       # data/ 가 이만큼 차면 멈춘다(저장소 한도 500MB)
RETRY_DAYS, ITEM_SEC = 7, 300
DOWNLOAD = "https://www.data.go.kr/download/"
HOME = "https://www.data.go.kr/"


class TooLong(BaseException):
    pass


class limit:
    """자료 하나에 쓰는 시간 한도. 큰 파일 하나가 실행 전체를 잡아먹지 않게."""
    def __init__(self, sec):
        self.sec = sec

    def __enter__(self):
        def stop(*_):
            raise TooLong(f"{self.sec}초 넘게 걸림")
        self.old = signal.signal(signal.SIGALRM, stop)
        signal.alarm(self.sec)

    def __exit__(self, *_):
        signal.alarm(0)
        signal.signal(signal.SIGALRM, self.old)
        return False


def standard_rows(pk, http, per=10000):
    """표준데이터를 끝까지. 포털이 때때로 0건이라고 하거나 도중에 끊어서(폐교 표, 2026-12-30), 모자라면 쉬었다가 처음부터 다시 받는다."""
    best = ([], 0)
    for i in range(3):
        if i:
            time.sleep(WAIT * i)
        got = standard_once(pk, http, per)
        best = max(best, got, key=lambda x: len(x[0]))
        if best[0] and len(best[0]) >= best[1]:
            break
    return best


def standard_once(pk, http, per):
    """화면의 '다운로드' 순서(칸 목록 → 쪽마다 줄)."""
    h = json.loads(http(f"{DOWNLOAD}columList.json?pk={pk}&ext=CSV"))
    tv, total = h.get("tableVO") or {}, int(h.get("totalCount") or 0)
    cols = tv.get("colNmList") or [c.get("columCode") for c in h.get("columList") or []]
    cols = [c for c in re.split(r"\s*,\s*", cols) if c] if isinstance(cols, str) else cols
    rows = []
    for page in range(1, -(-total // per) + 1):
        q = urllib.parse.urlencode([("publicDataPk", pk), ("totalCount", total), ("svcTableNm", tv.get("svcTableNm", "")), ("perPage", per), ("page", page)]
                                   + [("colNmList", c) for c in cols])
        try:
            d = json.loads(http(f"{DOWNLOAD}standard.json?{q}"))
        except Exception:  # noqa: BLE001  끊기면 받은 데까지(건수가 모자라면 '일부')
            break
        got = d if isinstance(d, list) else (d.get("data") or d.get("records") or [])
        rows += got
        if not got:
            break
    return rows, total


def write_csv(path, rows, cols, gz=False):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    b = buf.getvalue().encode("utf-8-sig")
    if gz:
        with open(path, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:   # 같은 내용이면 같은 파일
            g.write(b)
    else:
        with open(path, "wb") as f:
            f.write(b)


def areas(path, area, day):
    """시군구별 줄 수. 올린 표의 줄만 센다(내린 표의 줄 수는 사람 수라 작은 값이 드러난다). 두 곳이 안 되면 파일을 두지 않는다."""
    area = {k: v for k, v in area.items() if k != ("", "")}
    if len(area) > 1:
        write_csv(path, [{"시도": a, "시군구": s, "항목": "줄 수", "값": v, "기준일": day} for (a, s), v in sorted(area.items())], ["시도", "시군구", "항목", "값", "기준일"])
    elif os.path.exists(path):
        os.remove(path)


def had_table(final):
    """앞 판에 올린 표가 있는가."""
    try:
        with open(os.path.join(final, "meta.json"), encoding="utf-8") as f:
            return any(p.get("파일") for p in json.load(f).get("표", []))
    except (OSError, ValueError):
        return False


def withdraw(final, parts, put):
    """앞 판에서 Release 에 올렸는데 이번에는 올리지 않는 표가 있으면, 그 파일을 안내 한 줄로 덮어쓴다."""
    try:
        with open(os.path.join(final, "meta.json"), encoding="utf-8") as f:
            old = [p.get("파일") or "" for p in json.load(f).get("표", [])]
    except (OSError, ValueError):
        return
    now = {p.get("파일") for p in parts}
    for u in old:
        if u.startswith("http") and u not in now:
            put(*u.split("/")[-2:], gzip.compress("안내\n공개 기준에 맞지 않아 내린 표입니다\n".encode("utf-8-sig"), mtime=0))


def one(c, out, http, today, put=release.put):
    """자료 하나 → 상태 줄. 폴더는 새로 다 쓴 다음에 바꿔 끼운다(실패해도 앞 판이 남는다)."""
    st = {**{k: c.get(k, "") for k in STATE}, "이용조건": c.get("이용허락범위", ""), "수집일": today, "상태": "실패", "건수": "", "가린 칸": "", "크기": "", "비고": ""}
    page, total = None, None
    if c["유형"] == "FILE":
        page = http(c["원천"]).decode("utf-8", "replace")
        st["이용조건"] = st["이용조건"] or next((x.strip() for x in LICENSE.findall(page) if x.strip()), "")
        st["이용조건"] = re.sub(r"\s+", " ", st["이용조건"]).strip()
    elif not st["이용조건"]:
        st["이용조건"] = "공공데이터포털 표준데이터(공공누리 제1유형 원칙, 기관별 확인)"
    meta = {"자료": c["자료"], "제공기관": c["기관"], "번호": c["pk"], "갈래": c["갈래"], "원천": c["원천"], "수집일": today, "기준일": c["수정일"],
            "이용조건": st["이용조건"] or "미확인"}
    got, size, why, sha, hold, sealed = [], 0, "", "", {}, {}
    if not st["이용조건"] or NO_DERIV.search(st["이용조건"]):
        st.update({"상태": "주소만", "비고": "이용조건이 변경금지이거나 비어 있어 정리본을 올리지 않음"})
    else:
        if c["유형"] == "FILE":
            b, how = fetch.portal_file(c["원천"], http=http, raw=page)
            if b is None:
                st.update({"상태": "바깥 링크" if how == fetch.EXTERNAL else "실패", "비고": how})
                return st
            sha = hashlib.sha256(b).hexdigest()
            meta["원본 크기"] = len(b)
            got, note = tables.read(b, c.get("확장자", ""), yearbook.ONLY.get(c["pk"]))
            if not got:
                if had_table(os.path.join(out, c["pk"])):   # 앞 판은 표였다. 덮으면 줄을 잃으므로 앞 판을 두고 실패로 적는다
                    st["비고"] = f"앞 판은 표였는데 이번 파일은 못 풂({note}), 앞 판을 둠"
                    return st
                st.update({"상태": "표 아님", "비고": note})
            else:
                got, hold, sealed = yearbook.fix(c["pk"], b, got)
        else:
            rows, total = standard_rows(c["pk"], http)
            if not rows:
                st["비고"] = "원천 0건"
                return st
            if len(rows) < total and had_table(os.path.join(out, c["pk"])):   # 덜 받은 것으로 앞 판을 덮지 않는다
                st["비고"] = f"{total}줄 가운데 {len(rows)}줄만 받음, 앞 판을 둠"
                return st
            got = [("표", rows)]
    tmp, final = os.path.join(out, "." + c["pk"]), os.path.join(out, c["pk"])
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    lines, hid, parts, area = 0, 0, [], collections.Counter()
    for i, (name, rows) in enumerate(got, 1):
        good, gone, n, why = clean.clean(rows, c["pk"], c["자료"])
        kind, why = unit.gate(c["pk"], i, good, gone, c["자료"], why or hold.get(name, ""))
        n += sealed.get(name, 0)
        part = {"표": name, "건수": len(rows), "줄 하나": kind, "뺀 칸": gone, "가린 칸": n}
        if why:
            part["정리본"] = "올리지 않음: " + why
        else:
            area.update(clean.region(r) for r in rows)
            cols = list(dict.fromkeys(k for r in good for k in r))
            p = os.path.join(tmp, f"{i}.csv.gz")
            write_csv(p, good, cols, gz=True)
            part.update({"파일": f"{i}.csv.gz", "칸": cols, **spans.measure(cols, good)})
            if os.path.getsize(p) > BIG:
                with open(p, "rb") as h:   # Release 하나에 1,000개까지라 번호 끝자리로 열 묶음
                    part["파일"] = put(f"portal-{c['pk'][-1]}", f"{c['pk']}_{i}.csv.gz", h.read())
                os.remove(p)
            else:
                size += os.path.getsize(p)
        lines += len(rows)
        hid += n
        parts.append(part)
    if got:
        areas(os.path.join(tmp, "by_sigungu.csv"), area, c["수정일"])
        kept = [p for p in parts if "파일" in p]
        st.update({"상태": "일부" if total and lines < total else "성공" if len(kept) == len(parts) else "정리본 일부만" if kept else "정리본 없음",
                   "건수": lines, "가린 칸": hid, "크기": size, "비고": next((p["정리본"] for p in parts if "정리본" in p), "")})
    meta.update({"상태": st["상태"], "건수": lines, "비고": st["비고"], "표": parts})
    if sha:
        meta["원본 sha256"] = sha
    with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    withdraw(final, parts, put)
    shutil.rmtree(final, ignore_errors=True)
    os.rename(tmp, final)
    return st


def load(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def folder_size(d):
    return sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(d) for f in fs)


def again(root):
    """(판, 다시 받을 번호들). catalog/recheck.json 의 "다시 받기"."""
    try:
        with open(os.path.join(root, "catalog", "recheck.json"), encoding="utf-8") as f:
            d = json.load(f).get("다시 받기") or {}
    except (OSError, ValueError):
        d = {}
    return d.get("판", ""), set(d.get("portal", []))


def due(c, s, today, redo=("", ())):
    if not s or s.get("수정일") != c["수정일"] or (c["pk"] in redo[1] and s.get("판") != redo[0]):
        return True
    if s.get("상태") not in ("실패", "일부"):
        return False
    return (dt.date.fromisoformat(today) - dt.date.fromisoformat(s["수집일"])).days >= RETRY_DAYS


def opens(http):
    """포털 첫 화면이 열리나. 자료마다 난 고장과 원천이 통째로 막힌 것을 가른다."""
    try:
        with limit(ITEM_SEC):
            http(HOME)
        return True
    except (Exception, TooLong) as e:  # noqa: BLE001
        return bool(getattr(e, "code", None))   # 오류 화면이라도 답은 왔다. 막힌 것은 아니다


def run(root=ROOT, http=fetch.http, minutes=100, max_n=0, today=None, delay=0.5, log=print, clock=time.monotonic, full=FULL):
    today = today or dt.date.today().isoformat()
    out = os.path.join(root, "data", "portal")
    os.makedirs(out, exist_ok=True)
    cand = [c for c in load(os.path.join(root, "catalog", "edu_catalog.csv")) if c["유형"] in ("FILE", "STD") and not c["이미 있음"]]
    state = {s["pk"]: s for s in load(os.path.join(out, "_state.csv"))}
    redo = again(root)
    todo = sorted((c for c in cand if due(c, state.get(c["pk"]), today, redo)),
                  key=lambda c: (c["pk"] not in redo[1], c["pk"] in state))   # 다시 받을 것, 처음 받는 것, 고쳐진 것 순서. 그 안은 목록 그대로
    size, t0, done, row, note = folder_size(os.path.join(root, "data")), clock(), 0, 0, ""
    failed = []   # 이어진 실패: (번호, 앞 상태)
    log(f"후보 {len(cand)}, 이번에 볼 것 {len(todo)}, data {size // 1048576}MB")
    for c in todo[:max_n or None]:
        if clock() - t0 > minutes * 60:
            note = "시간 다 씀"
            break
        if size > full:
            note = "저장소 자리 다 씀(edu-files 필요)"
            break
        try:
            with limit(ITEM_SEC):
                st = one(c, out, http, today)
        except (Exception, TooLong) as e:  # noqa: BLE001  한 건 실패는 적고 넘어간다
            shutil.rmtree(os.path.join(out, "." + c["pk"]), ignore_errors=True)
            st = {**{k: c.get(k, "") for k in STATE}, "이용조건": c.get("이용허락범위", ""), "상태": "실패", "비고": f"{type(e).__name__}: {str(e)[:100]}", "수집일": today}
        size += int(st.get("크기") or 0)
        old = state.get(c["pk"])
        if c["pk"] in redo[1]:
            st["판"] = redo[0]
        if not (st["상태"] == "실패" and old and c["pk"] in redo[1] and old.get("수정일") == c["수정일"]):   # 다시 받기가 실패하면 앞 판을 그대로 두고 다음 실행에 또 한다
            state[c["pk"]] = st
        done += 1
        row = row + 1 if st["상태"] == "실패" else 0
        failed = failed + [(c["pk"], old)] if row else []
        log(f"{st['상태']:<6} {str(st.get('건수', '')):>7} {c['기관'][:12]} | {c['자료'][:44]} {st['비고'][:50]}")
        if row >= 25 or (row and row % 3 == 0 and not opens(http)):   # 포털이 통째로 안 열리는 때: 실패로 적지 않고 앞 상태로 되돌린 뒤 멈춘다
            for pk, was in failed:
                if was:
                    state[pk] = was
                else:
                    state.pop(pk, None)
            note = f"연달아 {row}건 실패, 원천이 막힌 것으로 보고 멈춤"
            done -= row
            break
        time.sleep(delay)
    rows = sorted(state.values(), key=lambda s: s["pk"])
    write_csv(os.path.join(out, "_state.csv"), rows, STATE)
    left = len(todo) - done
    cnt = dict(collections.Counter(s["상태"] for s in rows))
    meta = {"자료": "공공데이터포털 교육 파일데이터와 표준데이터", "원천": "https://www.data.go.kr", "수집일": today, "기준일": "자료마다 원천 수정일",
            "이용조건": "자료마다 meta.json", "상태": "일부" if left else "성공", "건수": sum(int(s.get("건수") or 0) for s in rows), "후보": len(cand), "본 자료": len(rows),
            "상태별": cnt, "가린 칸": sum(int(s.get("가린 칸") or 0) for s in rows), "이번에 본 것": done, "남은 것": left, "멈춘 까닭": note,
            "이어 달리기": bool(left and done and note in ("시간 다 씀", "")), "크기 MB": round(size / 1048576, 1)}
    with open(os.path.join(out, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    log(json.dumps(meta, ensure_ascii=False))
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=100)
    ap.add_argument("--max", type=int, default=0)
    a = ap.parse_args()
    run(minutes=a.minutes, max_n=a.max)
