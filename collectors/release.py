"""저장소 본문에 두기 큰 파일을 이 저장소의 Release 에 올린다(gh 명령, Actions 의 GITHUB_TOKEN). 같은 이름은 덮어쓴다."""
import os
import subprocess
import tempfile
import threading
import time

REPO = os.environ.get("GITHUB_REPOSITORY", "altarry-prog/edu-data")
NOTE = "저장소 본문에 두기 큰 정리본입니다. 원천, 이용조건, 수집일은 data/ 아래 catalog.csv 나 meta.json 에 있습니다."
_made, _lock = set(), threading.Lock()


def _gh(*a, run=subprocess.run):
    return run(["gh", *a, "-R", REPO], capture_output=True, text=True, timeout=900)


def put(tag, name, data, gh=_gh, sleep=time.sleep):
    """올리고 내려받는 주소를 돌려준다. 세 번 안 되면 오류를 올린다(부른 쪽이 그 건만 실패로 적는다)."""
    with _lock:
        if tag not in _made:
            if gh("release", "view", tag).returncode:
                r = gh("release", "create", tag, "--title", tag, "--notes", NOTE, "--latest=false")
                if r.returncode:
                    raise RuntimeError(f"Release 못 만듦: {r.stderr[:80]}")
            _made.add(tag)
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
