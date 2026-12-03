"""Playing a playlist as a mixed set: average BPM, harmonic and BPM flow, a suggested order and the set time.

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


def suggest_order(tracks):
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
