"""npm test: keys and set maths (no library or audio needed)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
import keys, setlist

# keys
for name, cam in [("Am", "8A"), ("8A", "8A"), ("08a", "8A"), ("C", "8B"), ("F#m", "11A"), ("Gbm", "11A"), ("C#m", "12A"),
                  ("Dbm", "12A"), ("Abm", "1A"), ("G#m", "1A"), ("B", "1B"), ("Gb", "2B"), ("E", "12B"), ("A minor", "8A"),
                  ("", None), (None, None), ("X", None), ("13A", None)]:
    assert keys.camelot(name) == cam, (name, keys.camelot(name), cam)
assert keys.musical("8A") == "Am" and keys.musical("3B") == "Db"
assert keys.compatible("8A", "8A") and keys.compatible("8A", "9A") and keys.compatible("8A", "7A")
assert keys.compatible("12A", "1A") and keys.compatible("8A", "8B")
assert not keys.compatible("8A", "9B") and not keys.compatible("8A", "10A") and not keys.compatible("1B", "7B")
assert keys.compatible(None, "8A")
assert all(keys.colour(f"{n}{l}").startswith("#") for n in range(1, 13) for l in "AB")
assert keys.colour("8A") != keys.colour("8B") != keys.colour("9B")

# set time: worked by hand, (260-0)*1 + (364-74)*0.96 + (240-80)*1.04 = 704.8
t = [{"bpm": 125, "length": 300, "cues": {"A": 0, "B": 60, "C": 200, "D": 260}},
     {"bpm": 120, "length": 400, "cues": {"A": 10, "B": 74, "C": 300, "D": 364}},
     {"bpm": 130, "length": 300, "cues": {"A": 20, "B": 80, "C": 180, "D": 240}}]
assert setlist.average_bpm(t) == 125
s = setlist.set_time(t, 125)
close = lambda a, b: abs(a - b) < 1e-6
assert close(s["total"], 704.8), s
assert [(round(x["mixIn"], 2), round(x["drop"], 2)) for x in s["tracks"]] == [(0, 60), (198.56, 260), (476.0, 538.4)], s
assert close(setlist.set_time(t, 125, "end")["total"], 767.2)
assert close(setlist.set_time(t[:1], 125)["total"], 260)
assert setlist.set_time([*t[:2], {**t[2], "cues": {"A": 20, "B": 80, "C": None, "D": None}}], 125) is None

# flow and order
f = setlist.flow([{"bpm": 125, "camelot": "8A"}, {"bpm": 126, "camelot": "9A"}, {"bpm": 140, "camelot": "3B"}], 4)
assert f[0] is None and f[1] == {"keyClash": False, "bpmJumpPct": 0.8, "bpmJump": False}
assert f[2]["keyClash"] and f[2]["bpmJump"]
o = [{"bpm": 124, "camelot": "8A"}, {"bpm": 140, "camelot": "3B"}, {"bpm": 126, "camelot": "9A"}, {"bpm": 125, "camelot": "8B"}]
assert setlist.suggest_order(o) == [0, 3, 2, 1], setlist.suggest_order(o)
# cue points: E is 32 bars (128 beats) after D, and left out when that is past the end of the grid
from cues import points
grid = lambda n: {"beat": [i % 4 + 1 for i in range(n)], "time": [i * 0.5 for i in range(n)]}
res = {"mixIn": 160, "mixOut": 300, "conf": {"mixIn": 1.0, "mixOut": 1.0}}
cues, warns, conf = points.build(res, grid(500))
assert [(c["letter"], c["beat"]) for c in cues] == [("A", 32), ("B", 160), ("C", 172), ("D", 300), ("E", 428)], cues
assert cues[-1]["slot"] == 4 and cues[-1]["bar"] == 108 and not warns and conf == 1.0
cues, warns, _ = points.build(res, grid(428))
assert [c["letter"] for c in cues] == list("ABCD") and warns == ["E: 32 bars after D is past the end of the track"], (cues, warns)
print("ok")
