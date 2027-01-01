"""이미 올린 표를 지금의 규칙으로 다시 거른다(원천에서 다시 받지 않는다).

- 대상: catalog/recheck.json 에 적은 자료만. {"판": "...", "portal": [번호], "world": {원천: [표 id]}}
- 저장소 본문의 표는 새로 쓰고, Release 의 표는 같은 이름으로 덮어쓴다. 통째로 내리는 표는 안내 한 줄로 덮는다.
- 끝낸 것은 catalog/recheck_done.json 에 적어 다음 실행에서 건너뛴다. 한 건이 실패하면 적지 않고 다음에 다시 한다.
사용: python3 collectors/reclean.py [--body]   (--body: 본문 표만 고치고 상태표와 끝낸 목록은 건드리지 않는다)
"""
import argparse
import collections
import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean  # noqa: E402
import portal_files as pf  # noqa: E402
import release  # noqa: E402
import tables  # noqa: E402
import unit  # noqa: E402
import world  # noqa: E402

NOTICE = world.NOTICE


def plain(b):
    """압축을 푼 바이트. 내려받는 쪽(world.get)이 이미 풀어서 주기도 한다."""
    return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b


def same(z, raw):
    """묶은 z 를 풀면 raw 와 같은가. 3GB 넘는 표를 통째로 두 벌 들지 않게 조금씩 견준다."""
    n = 0
    with gzip.GzipFile(fileobj=io.BytesIO(z)) as g:
        while part := g.read(1 << 22):
            if raw[n:n + len(part)] != part:
                return False
            n += len(part)
    return n == len(raw)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return default


def save(path, d):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def portal(d, pk, http, put, body):
    """자료 하나. 본문 표만 볼 때(body)는 Release 표를 그대로 둔다. 돌려주는 값은 새 meta."""
    meta = load(os.path.join(d, "meta.json"), None)
    if not meta:
        return None
    area = collections.Counter()
    for i, p in enumerate(meta["표"], 1):
        u = p.get("파일") or ""
        far = u.startswith("http")
        if not u or (far and body):
            continue
        if far:
            old = http(u)
        else:
            with open(os.path.join(d, u), "rb") as f:
                old = f.read()
        was = list(csv.DictReader(io.StringIO(plain(old).decode("utf-8-sig"), newline="")))
        rows = tables.rehead(was)
        good, gone, n, why = clean.clean(rows, pk, meta["자료"])
        p["줄 하나"], why = unit.gate(pk, i, good, gone + p.get("뺀 칸", []), meta["자료"], why)
        if why:
            if far:
                put(*u.split("/")[-2:], NOTICE)
            else:
                os.remove(os.path.join(d, u))
            for k in ("파일", "칸"):
                p.pop(k, None)
            p.update({"정리본": "올리지 않음: " + why, "뺀 칸": p.get("뺀 칸", []) + [c for c in gone if c not in p.get("뺀 칸", [])]})
            continue
        area.update(clean.region(r) for r in rows)
        if good == rows and not gone and rows is was:
            continue
        cols = [c for c in (p["칸"] if rows is was else rows[0]) if c not in gone]
        if rows is not was:   # 둘째 제목 줄이 자료 줄로 세어져 있었음
            p["건수"] = len(rows)
        tmp = os.path.join(d, ".new.csv.gz")
        pf.write_csv(tmp, good, cols, gz=True)
        if far:
            with open(tmp, "rb") as f:
                put(*u.split("/")[-2:], f.read())
            os.remove(tmp)
        else:
            os.replace(tmp, os.path.join(d, u))
        p.update({"칸": cols, "뺀 칸": p.get("뺀 칸", []) + gone, "가린 칸": int(p.get("가린 칸") or 0) + n})
    kept = [p for p in meta["표"] if "파일" in p]
    near = os.path.join(d, "by_sigungu.csv")
    if len(kept) < len(meta["표"]) and os.path.exists(near) and not (body and any(p["파일"].startswith("http") for p in kept)):   # 내린 표의 줄까지 센 시군구 집계를 고친다
        pf.areas(near, area, meta.get("기준일", ""))
    if meta["상태"] in ("성공", "정리본 일부만", "정리본 없음") and meta["표"]:
        meta["상태"] = "성공" if len(kept) == len(meta["표"]) else "정리본 일부만" if kept else "정리본 없음"
        meta["비고"] = next((p["정리본"] for p in meta["표"] if "정리본" in p), "")
    save(os.path.join(d, "meta.json"), meta)
    return meta


def foreign(d, name, r, http, put, body):
    """해외 표 하나. r 은 catalog.csv 의 줄이고 고친 값을 바로 적는다."""
    f = os.path.join(d, re.sub(r"[^\w.-]", "_", r["id"])[:120] + ".csv.gz")
    far = r["자리"].startswith("http")
    if r["상태"] != "성공" or (far and body):
        return
    if far:
        old = http(r["자리"])
    else:
        with open(f, "rb") as h:
            old = h.read()
    raw = plain(old)
    try:
        why = world.private(name, r["id"])
        if why:
            raise world.Skip(why)
        z, lines, gone, n = world.tidy(raw, ",", world.SOURCES[name][5], world.CHINESE.get(name, ()), name in world.FRENCH, name == "netherlands", world.gate(name, r), world.solo_ids(name, r["id"], http), world.listed(name, r["id"]))
    except world.Skip as e:   # 통째로 내릴 표
        if far:
            put(*r["자리"].split("/")[-2:], NOTICE)
        else:
            os.remove(f)
        r.update({"상태": "목록만", "자리": "", "줄": "", "크기": "", "비고": str(e)})
        return
    if same(z, raw):
        return
    if far:
        put(*r["자리"].split("/")[-2:], z)
    else:
        with open(f, "wb") as h:
            h.write(z)
    r.update({"줄": lines, "크기": len(z), "뺀 칸": " | ".join(x for x in [r["뺀 칸"], *gone] if x)[:200], "가린 칸": int(r["가린 칸"] or 0) + n})


def run(root=world.ROOT, http=world.get, put=release.replace, body=False, today=None, log=print):
    want = load(os.path.join(root, "catalog", "recheck.json"), {})
    path = os.path.join(root, "catalog", "recheck_done.json")
    done = load(path, {})
    if done.get("판") != want.get("판"):
        done = {"판": want.get("판"), "끝낸 것": [], "실패": {}}
    seen, bad = set() if body else set(done["끝낸 것"]), {}
    base = os.path.join(root, "data", "portal")
    state = {s["pk"]: s for s in pf.load(os.path.join(base, "_state.csv"))}
    for pk in want.get("portal", []):
        if f"portal/{pk}" in seen:
            continue
        try:
            d = os.path.join(base, pk)
            m = portal(d, pk, http, put, body)
            if m and pk in state:
                state[pk].update({"상태": m["상태"], "비고": m["비고"], "가린 칸": sum(int(p.get("가린 칸") or 0) for p in m["표"]),
                                  "크기": sum(os.path.getsize(os.path.join(d, p["파일"])) for p in m["표"] if p.get("파일") and not p["파일"].startswith("http"))})
            seen.add(f"portal/{pk}")
        except Exception as e:  # noqa: BLE001  한 건 실패는 적고 넘어간다. 다음 실행에 다시
            bad[f"portal/{pk}"] = f"{type(e).__name__}: {str(e)[:100]}"
        log(f"portal/{pk} {bad.get(f'portal/{pk}', '끝')}")
    for name, ids in want.get("world", {}).items():
        d = os.path.join(root, "data", "world", name)
        cat = world.read_cat(os.path.join(d, "catalog.csv"))
        for i in ids:
            k = f"world/{name}/{i}"
            if k in seen or i not in cat:
                continue
            try:
                foreign(d, name, cat[i], http, put, body)
                seen.add(k)
            except Exception as e:  # noqa: BLE001
                bad[k] = f"{type(e).__name__}: {str(e)[:100]}"
            log(f"{k} {bad.get(k, '끝')}")
        if cat:
            with open(os.path.join(d, "catalog.csv"), "w", encoding="utf-8-sig", newline="") as h:
                w = csv.DictWriter(h, world.CAT, extrasaction="ignore")
                w.writeheader()
                w.writerows(cat.values())
    if not body:   # 본문으로 옮겨 간 뒤 Release 에 남은 옛 파일. 지금 쓰는 주소면 건드리지 않는다
        j, live = os.path.join(root, "data", "world"), set()
        for name in os.listdir(j) if want.get("남은 Release") and os.path.isdir(j) else []:
            live |= {"/".join(r["자리"].split("/")[-2:]) for r in world.read_cat(os.path.join(j, name, "catalog.csv")).values() if r["자리"].startswith("http")}
        for u in want.get("남은 Release", []):
            k = f"release/{u}"
            if k in seen or u in live:
                continue
            try:
                put(*u.split("/"), NOTICE)
                seen.add(k)
            except Exception as e:  # noqa: BLE001
                bad[k] = f"{type(e).__name__}: {str(e)[:100]}"
            log(f"{k} {bad.get(k, '끝')}")
    if not body and want:
        if state:
            pf.write_csv(os.path.join(base, "_state.csv"), sorted(state.values(), key=lambda s: s["pk"]), pf.STATE)
        save(path, {"판": want.get("판"), "날짜": today or dt.date.today().isoformat(), "끝낸 것": sorted(seen), "실패": bad})
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--body", action="store_true")
    run(body=ap.parse_args().body)
