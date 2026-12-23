"""저장소 본문에 두기 큰 파일을 이 저장소의 Release 에 올린다(gh 명령, Actions 의 GITHUB_TOKEN). 같은 이름은 덮어쓴다."""
import os
import subprocess
import tempfile
import threading
import time

REPO = os.environ.get("GITHUB_REPOSITORY", "altarry-prog/edu-data")
NOTE = "저장소 본문에 두기 큰 정리본입니다. 원천, 이용조건, 수집일은 data/ 아래 catalog.csv 나 meta.json 에 있습니다."
_files, _lock = {}, threading.Lock()   # 묶음 이름 → 올라간 파일 이름들


def _gh(*a, run=subprocess.run):
    return run(["gh", *a, "-R", REPO], capture_output=True, text=True, timeout=900)


FULL = 990   # Release 하나에 파일 1,000개까지만 올라간다


def _room(tag, name, gh):
    """이름이 이미 있는 묶음, 없으면 자리가 남은 묶음(world-taiwan, world-taiwan-2, …)."""
    n, free = 1, ""
    while True:
        t = tag if n == 1 else f"{tag}-{n}"
        if t not in _files:
            r = gh("release", "view", t, "--json", "assets", "--jq", ".assets[].name")
            if r.returncode:
                return free or t
            _files[t] = set((r.stdout or "").split("\n")) - {""}
        if name in _files[t]:
            return t
        if not free and len(_files[t]) < FULL:
            free = t
        n += 1


def put(tag, name, data, gh=_gh, sleep=time.sleep):
    """올리고 내려받는 주소를 돌려준다. 세 번 안 되면 오류를 올린다(부른 쪽이 그 건만 실패로 적는다)."""
    with _lock:
        tag = _room(tag, name, gh)
        if tag not in _files:
            r = gh("release", "create", tag, "--title", tag, "--notes", NOTE, "--latest=false")
            if r.returncode:
                raise RuntimeError(f"Release 못 만듦: {r.stderr[:80]}")
            _files[tag] = set()
        _files[tag].add(name)   # 올리는 동안 다른 줄기가 같은 자리를 세지 않게 먼저 적는다
    return _upload(tag, name, data, gh, sleep)


def _upload(tag, name, data, gh, sleep):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, name)
        with open(p, "wb") as f:
            f.write(data)
        for i in range(3):
            r = gh("release", "upload", tag, p, "--clobber")
            if not r.returncode:
                return f"https://github.com/{REPO}/releases/download/{tag}/{name}"
            sleep(5 * (i + 1))
    raise RuntimeError(f"Release 못 올림: {r.stderr[:80]}")


def replace(tag, name, data, gh=_gh, sleep=time.sleep):
    """이미 있는 파일을 그 자리에서 덮어쓴다(묶음을 새로 고르지 않는다)."""
    return _upload(tag, name, data, gh, sleep)
