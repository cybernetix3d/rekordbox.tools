"""Playing a playlist as a mixed set: average BPM, harmonic and BPM flow, intensity ratings, a suggested order and the set time.

Each mix is 32 bars: the outgoing track's C -> D plays over the incoming track's A -> B. So the first track plays
A -> D, every later track B -> D (its A -> B overlaps the previous track), and the last track ends at D or plays to
the end of the file. Every track is pitched to the rounded average BPM, so a stretch of t seconds in a track
lasts t * trackBPM / avgBPM in the set.
"""
import keys


def average_bpm(tracks):
    bpms = [t["bpm"] for t in tracks if t.get("bpm")]
    return round(sum(bpms) / len(bpms)) if bpms else None


def has_cues(t):
    return all(t["cues"].get(x) is not None for x in "ABCD")


def set_time(tracks, avg, last_end="D"):
    """tracks in play order, each {bpm, length (s), cues: {"A".."D": seconds}}. Returns {total, tracks: [{mixIn, drop, out}]}
    in set seconds: mixIn is when the track's A plays (it starts coming in), drop when its B plays, out when it has
    been mixed out (its D, or the end of the set).
    Returns None if any track lacks hot cues A-D or a BPM."""
    if not tracks or not avg or not all(has_cues(t) and t.get("bpm") for t in tracks):
        return None
    out, pos = [], 0.0  # pos: set time at which this track's reference point (A for the first, B after) plays
    for i, t in enumerate(tracks):
        c, r = t["cues"], t["bpm"] / avg
        ref = c["A"] if i == 0 else c["B"]
        out.append({"mixIn": pos + (c["A"] - ref) * r, "drop": pos + (c["B"] - ref) * r})
        last = i == len(tracks) - 1
        end = t["length"] if last and last_end == "end" and t.get("length") else c["D"]
        out[-1]["out"] = pos + (end - ref) * r
        if last:
            return {"total": out[-1]["out"], "tracks": out}
        pos += (c["D"] - ref) * r  # the next track's B plays when this one reaches D


def flow(tracks, max_jump_pct):
    """For each track after the first: does its key clash with the previous one, and how big is the BPM jump."""
    res = [None]
    for a, b in zip(tracks, tracks[1:]):
        jump = abs(b["bpm"] - a["bpm"]) / a["bpm"] * 100 if a.get("bpm") and b.get("bpm") else 0
        res.append({"keyClash": not keys.compatible(a.get("camelot"), b.get("camelot")),
                    "bpmJumpPct": round(jump, 1), "bpmJump": jump > max_jump_pct})
    return res


# ---- intensity

# weight of each category in a track's intensity; melody counts against it (less melody = more intense)
WEIGHTS = {"kick": 1.0, "hats": 1.0, "perc": 1.0, "melody": 1.0, "roll": 1.0, "bpm": 0.5}
INVERTED = {"melody"}


def _ranks(xs):
    """Each value's rank from 0 to 1 within xs (ties share the average rank)."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 / (len(xs) - 1)
        i = j + 1
    return r


def _pct(xs, q):
    """q-th percentile (0-100) of xs, linear between points."""
    xs = sorted(xs)
    pos = (len(xs) - 1) * q / 100
    lo = int(pos)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (pos - lo)


def rate(tracks):
    """Playlist-relative intensity. tracks: [{"features": {kick, hats, perc, melody, roll} or None, "bpm"}].
    Each category scores 1-5 by its rank in the playlist; a weighted average of those, stretched so the playlist's
    5th-95th percentile spans 1-5, is the intensity. Sets t["scores"], t["intensityRaw"] (unrounded) and
    t["intensity"] (1-5) on each rated track, None on the rest. Needs at least 3 rated tracks."""
    rated = [t for t in tracks if t.get("features")]
    for t in tracks:
        t["scores"] = t["intensityRaw"] = t["intensity"] = None
    if len(rated) < 3:
        return tracks
    scores = [{} for _ in rated]
    for cat in WEIGHTS:
        vals = [(t.get("bpm") or 0) if cat == "bpm" else t["features"][cat] for t in rated]
        for s, r in zip(scores, _ranks(vals)):
            s[cat] = round(1 + 4 * (1 - r if cat in INVERTED else r), 2)
    avg = [sum(WEIGHTS[c] * s[c] for c in WEIGHTS) / sum(WEIGHTS.values()) for s in scores]
    lo, hi = _pct(avg, 5), _pct(avg, 95)
    for t, s, a in zip(rated, scores, avg):
        raw = 3.0 if hi - lo < 1e-9 else min(5.0, max(1.0, 1 + 4 * (a - lo) / (hi - lo)))
        t["scores"], t["intensityRaw"], t["intensity"] = s, round(raw, 2), int(raw + 0.5)
    return tracks


# ---- suggested order

ARC_PEAK = 0.75  # where in the set the arc peaks (0-1)
ARC = (1, 5, 3)  # intensity at the start, the peak and the end
W_INT, W_KEY, W_BPM = 1.0, 0.6, 0.3  # cost of 1 intensity point off the arc, of a key clash, and of each 4% BPM jump
MAX_SAME_KEY, W_RUN = 3, 0.8  # more than 3 tracks in a row in one key sounds flat: each one past that costs W_RUN


def arc(n, lo, hi, end):
    """Target intensity for each of n positions: lo rising to hi at ARC_PEAK of the set, then easing to end."""
    out = []
    for p in range(n):
        x = p / (n - 1) if n > 1 else 0
        out.append(lo + (hi - lo) * x / ARC_PEAK if x <= ARC_PEAK else hi + (end - hi) * (x - ARC_PEAK) / (1 - ARC_PEAK))
    return out


def targets(vals):
    """The playlist's own ratings laid out along the 1 -> 5 -> 3 arc, one per position, so every target is a rating
    some track has. The positions after the peak come first: each takes the remaining rating nearest the arc there,
    so the set ends near 3 however the ratings are spread. The climb then gets everything left, softest first (a
    playlist of mostly soft tracks gets a longer warm-up rather than a soft ending)."""
    n = len(vals)
    ideal = arc(n, *ARC)
    left, out = sorted(vals), [0.0] * n
    for p in [p for p in range(n) if n > 1 and p / (n - 1) > ARC_PEAK]:
        v = min(left, key=lambda v: (abs(v - ideal[p]), -v))
        out[p] = v
        left.remove(v)
    for p, v in zip([p for p in range(n) if not (n > 1 and p / (n - 1) > ARC_PEAK)], left):
        out[p] = v
    return out


def key_cost(a, b):
    """0 for keys that mix, 0.5 when a key is unknown, 1 for a clash."""
    if not a or not b:
        return 0.5
    return 0.0 if keys.compatible(a, b) else 1.0


def transition_cost(a, b):
    jump = abs(b["bpm"] - a["bpm"]) / a["bpm"] * 100 if a.get("bpm") and b.get("bpm") else 0
    return W_KEY * key_cost(a.get("camelot"), b.get("camelot")) + W_BPM * jump / 4


def same_key_run(order, tracks, cam):
    """How many tracks at the end of order are in key cam (unknown keys never count)."""
    n = 0
    for i in reversed(order):
        if not cam or tracks[i].get("camelot") != cam:
            break
        n += 1
    return n


def _total(order, tracks, target):
    c = sum(W_INT * abs(tracks[i]["intensityRaw"] - target[p]) for p, i in enumerate(order))
    c += sum(W_RUN for p, i in enumerate(order) if same_key_run(order[:p], tracks, tracks[i].get("camelot")) >= MAX_SAME_KEY)
    return c + sum(transition_cost(tracks[a], tracks[b]) for a, b in zip(order, order[1:]))


def suggest_order(tracks):
    """Order the rated tracks (with intensityRaw) along an arc: build to the playlist's most intense tracks at
    ARC_PEAK, then ease off to about 3, keeping keys harmonic, BPM jumps small, and no more than MAX_SAME_KEY tracks
    in a row in one key (it moves to a neighbouring key when one fits).
    Greedy fill, then pairwise swaps while they lower the total cost. Returns {order, unrated} as indexes into
    tracks; without 3 rated tracks, falls back to harmonic_order."""
    rated = [i for i, t in enumerate(tracks) if t.get("intensityRaw") is not None]
    unrated = [i for i in range(len(tracks)) if i not in rated]
    if len(rated) < 3:
        return {"order": harmonic_order(tracks), "unrated": []}
    target = targets(sorted(tracks[i]["intensityRaw"] for i in rated))
    order, left = [], list(rated)
    for p in range(len(rated)):
        prev = tracks[order[-1]] if order else None
        cost = lambda i: (W_INT * abs(tracks[i]["intensityRaw"] - target[p]) + (transition_cost(prev, tracks[i]) if prev else 0)
                          + (W_RUN if same_key_run(order, tracks, tracks[i].get("camelot")) >= MAX_SAME_KEY else 0))
        nxt = min(left, key=cost)
        order.append(nxt)
        left.remove(nxt)
    best = _total(order, tracks, target)
    for _ in range(50):
        improved = False
        for a in range(len(order)):
            for b in range(a + 1, len(order)):
                order[a], order[b] = order[b], order[a]
                c = _total(order, tracks, target)
                if c < best - 1e-9:
                    best, improved = c, True
                else:
                    order[a], order[b] = order[b], order[a]
        if not improved:
            break
    return {"order": order, "unrated": unrated}


def harmonic_order(tracks):
    """Greedy: keep the first track; then repeatedly take the closest BPM among the harmonically compatible tracks,
    or the closest BPM overall if none is compatible. Returns indexes into tracks."""
    if not tracks:
        return []
    order, left = [0], list(range(1, len(tracks)))
    while left:
        cur = tracks[order[-1]]
        dist = lambda i: abs((tracks[i].get("bpm") or 0) - (cur.get("bpm") or 0))
        pool = [i for i in left if keys.compatible(cur.get("camelot"), tracks[i].get("camelot"))] or left
        nxt = min(pool, key=dist)
        order.append(nxt)
        left.remove(nxt)
    return order
