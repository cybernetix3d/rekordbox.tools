"""Build the cues from detection results (all positions are grid beat indices).

Unnamed cues on bar starts, cue 1 = 32 bars before cue 2 (mix in), cue 3 = 32 bars before cue 4 (mix out),
cue 5 = 32 bars after cue 4 (left out when that is past the end of the grid). They are written as hot cues A-E.
"""

MIX = 128  # beats (32 bars) between cue 1 and 2, between 3 and 4, and between 4 and 5
# cue number, detection key, beats before the key point (negative: after it)
SPEC = [
    (1, "mixIn",  MIX),
    (2, "mixIn",  0),
    (3, "mixOut", MIX),
    (4, "mixOut", 0),
    (5, "mixOut", -MIX),
]
LETTERS = "ABCDE"  # cue n goes in hot cue slot n - 1 (A-E)
LABEL = {"mixIn": "mix in", "mixOut": "mix out"}


def downbeat(grid):
    """Index of rekordbox's bar 1 beat 1: the first grid beat numbered 1 (the grid can start on beat 2-4)."""
    return next((i for i, b in enumerate(grid["beat"]) if b == 1), 0)


def barbeat(grid, i):
    """Grid index -> "bar.beat" as rekordbox's beat counter shows it (beats before bar 1 are bar 0)."""
    if i is None:
        return None
    n = i - downbeat(grid)
    return f"{n // 4 + 1}.{n % 4 + 1}"


def index(grid, v):
    """"bar.beat" (rekordbox numbering) or a 0-based grid index -> grid index; None stays None."""
    if v is None or isinstance(v, int):
        return v
    bar, beat = str(v).split(".")
    return downbeat(grid) + (int(bar) - 1) * 4 + int(beat) - 1


def build(result, grid, min_conf=0.6):
    """Return (cues, warnings, confidence).

    Cues come in pairs (1+2 for mix in, 3+4 for mix out). A pair is dropped when its point wasn't found,
    its confidence is below min_conf, or the earlier cue would fall before the start of the grid.
    Cue 5 goes with the mix-out pair and is left out on its own when it would fall past the end of the grid.
    confidence = the lowest confidence among the kept pairs (0 if none are kept).
    """
    times = grid["time"]
    conf = result["conf"]
    cues, warns, kept_conf = [], [], []
    db_ = downbeat(grid)
    for key in ("mixIn", "mixOut"):
        base, c = result.get(key), conf.get(key, 0.0)
        if base is None:
            warns.append(f"{LABEL[key]}: not detected"); continue
        if c < min_conf:
            warns.append(f"{LABEL[key]}: skipped, confidence {c:.2f} is below {min_conf}"); continue
        if base - MIX < 0:
            warns.append(f"{LABEL[key]}: 32 bars before it is before the start of the grid"); continue
        kept_conf.append(c)
        for num, k, minus in SPEC:
            if k != key:
                continue
            i = base - minus
            if i >= len(times):
                warns.append(f"E: 32 bars after D is past the end of the track"); continue
            n = i - db_
            cues.append({"num": num, "slot": num - 1, "letter": LETTERS[num - 1], "key": key, "beat": i, "time": times[i],
                         "bar": n // 4 + 1, "beatInBar": n % 4 + 1})
    return cues, warns, round(min(kept_conf), 2) if kept_conf else 0.0


def mmss(t):
    return f"{int(t // 60)}:{t % 60:06.3f}"
