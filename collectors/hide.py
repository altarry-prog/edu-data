"""덧셈으로 얽힌 표에서 작은 사람 수(1~9)를 되짚을 수 없게 가린다(통계연보 꼴 표가 쓴다).

- cells: {칸 열쇠: 수}. sets: [[칸 열쇠, …, 합계 열쇠]] 앞의 것을 더하면 마지막이 된다. ghost: 표에는 없지만 빼면 나오는 칸(계와 여만 있는 표의 남).
- 1~9 는 '<10', 되짚기를 막으려고 더 가린 칸은 '가림'. 0 은 그대로 둔다. 1~9 는 모두 '<10' 이라 '가림' 이 10 이상인 것은 표만 봐도 안다.
- 되짚기는 두 가지로 본다. ① 칸마다 있을 수 있는 범위를 좁혀 한 값이 되는가 ② 보이는 수만으로 식을 더하고 빼서 한 칸만 남는가.
"""
import collections

LOW, HID = "<10", "가림"
TOP = 10 ** 9
P = (1 << 61) - 1   # ② 는 이 소수로 나눈 나머지로 푼다


def narrow(sets, has, span, start):
    """범위 좁히기. span 을 고친다. start 는 다시 볼 묶음 번호들."""
    todo, inq = collections.deque(start), set(start)
    while todo:
        g = todo.popleft()
        inq.discard(g)
        *part, t = sets[g]
        lo, hi = sum(span[k][0] for k in part), sum(span[k][1] for k in part)
        a, b = span[t]
        if lo > b or hi < a:   # 원천의 덧셈이 안 맞는 줄
            continue
        new = [(t, max(a, lo), min(b, hi))]
        for k in part:
            c, d = span[k]
            new.append((k, max(c, new[0][1] - (hi - d)), min(d, new[0][2] - (lo - c))))
        for k, c, d in new:
            if c <= d and (c, d) != span[k]:
                span[k] = (c, d)
                for x in has[k]:
                    if x not in inq:
                        inq.add(x)
                        todo.append(x)


def solved(sets, hidden):
    """보이는 수만으로 식을 풀어 값이 정해지는 가린 칸들(범위는 보지 않는다)."""
    rows, where = {}, collections.defaultdict(set)   # 풀이 줄: {대표 칸: {칸: 곱}}, where: 칸 → 그 칸이 든 줄의 대표
    for s in sets:
        r = collections.Counter()
        for k in s[:-1]:
            if k in hidden:
                r[k] += 1
        if s[-1] in hidden:
            r[s[-1]] -= 1
        r = {k: v % P for k, v in r.items() if v}
        for k in [k for k in r if k in rows]:
            m = r.get(k, 0)
            if m:
                for x, v in rows[k].items():
                    v = (r.get(x, 0) - m * v) % P
                    if v:
                        r[x] = v
                    else:
                        r.pop(x, None)
        if not r:
            continue
        lead = min(r, key=lambda k: len(where[k]))
        inv = pow(r[lead], P - 2, P)
        r = {k: v * inv % P for k, v in r.items()}
        for o in list(where[lead]):
            m = rows[o][lead]
            for x, v in r.items():
                v = (rows[o].get(x, 0) - m * v) % P
                if v:
                    rows[o][x] = v
                    where[x].add(o)
                else:
                    rows[o].pop(x, None)
                    where[x].discard(o)
        rows[lead] = r
        for x in r:
            where[x].add(lead)
    return {k for k, r in rows.items() if len(r) == 1}


def depth(k):
    """열쇠가 묶음이면 갈래 수. 많을수록 잘게 나뉜 칸이다."""
    return len(k) if isinstance(k, frozenset) else 0


def small(cells, sets, ghost=()):
    """(칸 열쇠 → '<10' 이나 '가림'). 가린 칸 가운데 1~9 가 한 값으로 정해지는 것이 없을 때까지 더 가린다."""
    ghost = {k for k in ghost if k not in cells}
    sets = [s for s in sets if all(k in cells or k in ghost for k in s) and len(s) > 1]
    has = collections.defaultdict(list)
    for i, s in enumerate(sets):
        for k in s:
            has[k].append(i)
    true = dict(cells)
    for _ in range(3):   # 유령 칸의 참값(고를 때와 확인에만 쓴다)
        for s in sets:
            miss = [k for k in s if k not in true]
            if len(miss) == 1:
                k = miss[0]
                true[k] = sum(true[x] for x in s[:-1]) if k == s[-1] else true[s[-1]] - sum(true[x] for x in s[:-1] if x != k)
    out = {k: LOW for k, v in cells.items() if 0 < v < 10}
    risky = set(out) | {k for k in ghost if 0 < true.get(k, 0) < 10}

    def first():
        span = {k: (v, v) for k, v in cells.items()}
        span.update({k: (1, 9) if s == LOW else (10, TOP) for k, s in out.items()})
        span.update({k: (0, TOP) for k in ghost})
        return span
    while True:
        span = first()
        narrow(sets, has, span, range(len(sets)))
        hidden = set(out) | ghost
        fixed = {k for k in hidden if span[k][0] == span[k][1]}
        bad = fixed & risky
        if not bad:
            fixed |= solved(sets, hidden)
            bad = fixed & risky
        if not bad:   # 더 가린 칸 가운데 어차피 셈으로 나오는 것은 도로 보인다(새로 알려 주는 것이 없다)
            return {k: v for k, v in out.items() if v == LOW or k not in fixed}
        more = set()
        for k in sorted(bad, key=lambda k: str(sorted(k)) if depth(k) else str(k)):   # frozenset 은 돌릴 때마다 차례가 다르다
            at, seen, done = {k}, {k}, False
            while at and not done:   # 그 칸이 든 묶음부터, 보이는 칸이 없으면 값이 정해진 이웃 칸의 묶음으로
                near = {x for y in at for g in has[y] for x in sets[g]} - seen
                if near & more:
                    break   # 방금 같은 묶음에서 하나를 가렸으니 다음 바퀴에 다시 본다
                left = [(-depth(x), cells[x], str(sorted(x)) if depth(x) else str(x), x) for x in near if x not in hidden and cells.get(x)]
                if left:
                    more.add(min(left)[3])   # 잘게 나뉜 칸부터(합계는 쓸모가 크고 다른 곳에도 나와 있기 쉽다), 그 가운데 작은 것부터
                    done = True
                seen |= near
                at = near & hidden
        if not more:
            raise ValueError(f"더 가릴 칸이 없는데 {len(bad)}칸이 되짚힘")
        out.update({k: HID for k in more})
