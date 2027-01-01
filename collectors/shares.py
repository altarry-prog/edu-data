"""수를 가린 줄에서 그 수를 되짚게 하는 비율과 평균 칸을 찾아 가린다(해외 표, 2027-01-01).

- '<10' 으로 가린 합격자도 응시자 40명과 합격률 17.5% 가 보이면 7명으로 나온다. 덧셈은 world.links 가, 곱셈과 나눗셈은 여기서 본다.
- 칸 이름은 나라마다 달라서 다 보이는 줄의 값으로 짝을 정한다: 수 ÷ 수 = 비율(열에 아홉). 분자가 표에 없으면 비율에 분모를 곱한 값이 늘 정수인지 본다.
- 보통 비율은 그대로 둔다. 가린 수가 한 값으로 정해지는 줄의 비율만 '가림' 으로 바꾼다.
- 분모가 다른 표에 있는 비율은 값으로 찾을 수 없다. 그런 것은 catalog/kid_cols.json 의 world 에 '함께' 로 적는다.
"""
import bisect
import math
import re

import clean

RATE = re.compile(r"percent|pct|pour_?cent|taux|(?:^|_)part_|(?<![a-z])rate|ratio|aandeel|gemiddeld|moyen|average|率|比|%|％|^groupe_\d|^p_", re.I)
NOT_BASE = re.compile(r"code|(?:^|_)id$|insee|(?:^|_)uai|代[碼码]|[編编][號号]|lamb93|lat|lon|postc|urn|laestab|ukprn", re.I)
SCALES = (100, 1, 1000)
FIT, LEAST = 0.9, 8


def figure(v):
    """비율 칸의 값 → (수, 마지막 자리의 크기). '83,90%', '0.0459', '17 '. 수가 아니면 None."""
    m = re.fullmatch(r"\s*(\d+)(?:([.,])(\d+))?\s*[%％]?\s*", v)
    if not m or (m[2] == "," and len(m[3]) == 3):
        return None
    return float(f"{m[1]}.{m[3] or 0}"), 10.0 ** -len(m[3] or "")


def _room(x, u, d, s):
    """비율이 x(마지막 자리 u)일 때 분모 d 에 맞는 분자의 범위. 반올림으로 보고, 소수 꼬리의 오차를 조금 준다."""
    h = max(u * 0.51, 2e-7 * s)
    return (x - h) * d / s, (x + h) * d / s


def _whole(lo, hi):
    return math.ceil(lo - 1e-9), math.floor(hi + 1e-9)


def find(cols, rows, watch, number, year=lambda i: False):
    """[(비율 칸, 분자 칸들 또는 None, 분모 칸들, 크기)]. watch 는 학생 수 칸 번호, number 는 값을 수로 읽는 함수."""
    rows = [r for r in rows if len(r) == len(cols)]
    if not watch or len(rows) < LEAST:
        return []
    vals = [[None if v in (clean.LOW, clean.HID) else number(v) for v in r] for r in rows]
    order = sorted(watch)
    rates = {}
    for i, c in enumerate(cols):
        if i in watch or NOT_BASE.search(c):
            continue
        f = [figure(r[i]) for r in rows]
        seen = [x for x in f if x and x[0]]
        if len(seen) >= LEAST and not year(i) and (RATE.search(c) or sum(x[0] % 1 != 0 for x in seen) > len(seen) * 0.3):
            rates[i] = f
    base = [i for i, c in enumerate(cols) if i in watch or not RATE.search(c) and not NOT_BASE.search(c) and not year(i) and sum((v[i] or 0) >= 10 for v in vals) >= LEAST]
    groups = [(i,) for i in base] + [(a, b) for a, b in zip(order, order[1:]) if b - a == 1]   # 합계 없이 남녀만 있는 표는 둘을 더한 것이 분모다

    def total(v, g):
        x = [v[i] for i in g]
        return None if None in x else sum(x)
    sums = [[total(v, g) for g in groups] for v in vals]
    kid = [bool(set(g) & watch) for g in groups]
    out = []
    for i, f in rates.items():
        top = max((x[0] for x in f if x), default=0)
        for s in SCALES:
            if s != 1 and top <= 1:
                continue
            live = [k for k, x in enumerate(f) if x and x[0] and x[0] != s]
            if len(live) < LEAST:
                continue
            votes, probe = {}, sorted(live, key=lambda k: sum(x is None for x in sums[k]))[:400]
            for k in probe[::max(1, len(probe) // 24)]:
                x, u = f[k]
                u = max(u, 1e-6 * s)
                near = sorted((b, j) for j, b in enumerate(sums[k]) if b)
                key = [b for b, _ in near]
                for j, d in enumerate(sums[k]):
                    if d and d >= 5:
                        for q in range(bisect.bisect_left(key, (x - u) * d / s), bisect.bisect_right(key, (x + u) * d / s)):
                            a = near[q][1]
                            if a != j and (kid[a] or kid[j]) and i not in groups[a] + groups[j] and not set(groups[a]) & set(groups[j]):
                                votes[a, j] = votes.get((a, j), 0) + 1
            pairs = []
            for (a, j), n in sorted(votes.items(), key=lambda z: -z[1])[:60]:
                if n >= 3 and _true(f, sums, live, a, j, s):
                    pairs.append((i, groups[a], groups[j], s))
            out += pairs
            if pairs or s == 1 and top > 1:
                continue
            for j, g in enumerate(groups):   # 분자가 표에 없는 비율
                if not kid[j] or not _integral(f, sums, live, j, s):
                    continue
                out.append((i, None, g, s))
                out += [(i, p, g, s) for p in _parts(f, vals, sums, live, order, j, s) if not set(p) & set(g)]
    return out


def _true(f, sums, live, a, j, s):
    n = good = 0
    for k in live[::len(live) // 1500 + 1]:
        t, d = sums[k][a], sums[k][j]
        if t and d and d >= 5:
            n, good = n + 1, good + (abs(t * s / d - f[k][0]) <= max(f[k][1], 1e-6 * s))
            if n >= 20 and good < n * 0.6:
                return False
    return n >= LEAST and good >= n * FIT


def _integral(f, sums, live, j, s):
    """비율에 분모를 곱하면 늘 정수인가. 우연히 정수가 들 만큼 넓은 줄은 세지 않는다."""
    n = good = 0
    for k in live:
        d = sums[k][j]
        if not d or d < 10 or d % 1:
            continue
        lo, hi = _room(*f[k], d, s)
        if hi - lo > 0.25:
            continue
        a, b = _whole(lo, hi)
        n, good = n + 1, good + (1 <= a <= b)
        if n >= 20 and good < n * 0.6 or n >= 1500:
            break
    return n >= 12 and good >= n * 0.93


def _parts(f, vals, sums, live, order, j, s):
    """분자가 나란한 학생 수 칸 여럿의 합인 것(언급률 × 응시자 = 등급별 합격자의 합)."""
    rows = []
    for k in live:
        d = sums[k][j]
        if d and d >= 10:
            a, b = _whole(*_room(*f[k], d, s))
            if a == b:
                rows.append((a, vals[k]))
    rows, out = rows[::len(rows) // 400 + 1], []
    for x in range(len(order)):
        for y in range(x + 3, min(x + 9, len(order) + 1)):
            p, n, good = tuple(order[x:y]), 0, 0
            if p[-1] - p[0] != len(p) - 1:
                break
            for t, v in rows:
                w = [v[i] for i in p]
                if None not in w and sum(map(bool, w)) > 1:
                    n, good = n + 1, good + (sum(w) == t)
                    if n >= 6 and good < n * 0.6:
                        break
            if n >= LEAST and good >= n * FIT:
                out.append(p)
    return out


def _span(r, g, number):
    """칸들의 합의 (작아도, 커도, 가린 칸이 있는가). 읽을 수 없는 칸이 있으면 None."""
    lo = hi = 0
    hid = False
    for i in g:
        if r[i] == clean.LOW:
            a, b, hid = 1, 9, True
        elif r[i] == clean.HID:
            a, b, hid = 10, math.inf, True
        else:
            a = b = number(r[i])
            if a is None:
                return None
        lo, hi = lo + a, hi + b
    return lo, hi, hid


def mask(r, rels, watch, number):
    """한 줄에서 가린 수가 한 값으로 정해지는 비율을 가린다(r 을 고친다). 가린 칸 수를 돌려준다."""
    if not any(r[i] in (clean.LOW, clean.HID) for i in watch):
        return 0
    bad, by = set(), {}
    for i, a, b, s in rels:
        x = figure(r[i])
        d = _span(r, b, number)
        t = _span(r, a, number) if a else None
        if not x or not x[0] or not d or (a and not t):
            continue
        if a and len(a) > 1 and t[2] and not d[2]:   # 합만 나오므로 그 안의 한 칸이 정해지는지 본다
            lo, hi = _whole(*_room(*x, d[0], s))
            if lo <= hi:
                span = {n: _span(r, (n,), number)[:2] for n in a}
                low, _ = clean.pinned([[*a, "합"]], {**span, "합": (lo, hi)})
                if any(r[n] == clean.LOW for n in low if n != "합"):
                    bad.add(i)
        elif t and t[2] and not d[2]:
            lo, hi = _whole(*_room(*x, d[0], s))
            if t[1] == math.inf or min(hi, t[1]) - max(lo, t[0]) < 1:
                bad.add(i)
        elif d[2] and t and not t[2] and d[1] == math.inf:
            bad.add(i)
        elif d[2]:
            by.setdefault(b, []).append((i, x, t, s))
    for b, got in by.items():
        lo, hi, _ = _span(r, b, number)
        far = hi == math.inf
        fit = []   # 비율마다 맞는 (분모, 분자) 들
        for i, x, t, s in got:
            if far and not (t and t[1] < math.inf):   # 둘 다 끝이 없으면 정해지지 않는다
                continue
            pairs, h = set(), max(x[1] * 0.51, 2e-7 * s)
            for d in range(int(lo), int(t[1] * s / max(x[0] - h, 1e-9)) + 1 if far else int(hi) + 1):
                p, q = _room(*x, d, s)
                p, q = _whole(p, q)
                p, q = max(p, t[0] if t else 1), min(q, t[1] if t else d if s != 1 or x[0] <= 1 else math.inf)
                if p <= q:
                    pairs.add((d, p if p == q else None))
                if len(pairs) > 400:
                    break
            fit.append((i, pairs, t))
        if not fit:
            continue
        ds = set.intersection(*({d for d, _ in p} for _, p, _ in fit))   # 같은 분모를 쓰는 비율 여럿을 겹쳐 본다(12.5% 와 25% 면 8명)
        if len(ds) <= 1:
            bad |= {i for i, *_ in fit}
        for i, p, t in fit:
            if t and t[2] and len({n for d, n in p if d in ds}) <= 1 and None not in {n for d, n in p if d in ds}:
                bad.add(i)
    for i in bad:
        r[i] = clean.HID
    return len(bad)
