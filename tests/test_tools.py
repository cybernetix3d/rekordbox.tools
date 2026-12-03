"""npm test: keys, set maths, intensity rating, ordering, comments and file matching (no library or audio needed)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
import comments, fix, keys, setlist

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
assert setlist.harmonic_order(o) == [0, 3, 2, 1], setlist.harmonic_order(o)
assert setlist.suggest_order(o) == {"order": [0, 3, 2, 1], "unrated": []}  # nothing rated: keys and BPM only

# intensity: every category agrees (melody falling), BPM level, so the ratings run 1..5 in track order
feat = lambda v: {"kick": v, "hats": v, "perc": v, "melody": -v, "roll": v}
r = setlist.rate([{"bpm": 125, "features": feat(v)} for v in range(5)] + [{"bpm": 125, "features": None}])
assert [t["intensity"] for t in r] == [1, 2, 3, 4, 5, None], r
assert r[0]["scores"] == {"kick": 1, "hats": 1, "perc": 1, "melody": 1, "roll": 1, "bpm": 3} and r[4]["intensityRaw"] == 5
assert setlist.rate([{"bpm": 125, "features": feat(1)}] * 2)[0]["intensity"] is None  # too few to compare
assert all(t["intensity"] == 3 for t in setlist.rate([{"bpm": 125, "features": feat(1)} for _ in range(4)]))  # all alike

# arc 1, 2.07, 3.13, 4.2 (75% falls between 4 and 5), 4.6, 3. After the peak, p4 takes the rating nearest 4.6 (5),
# p5 the one nearest 3; the climb gets the rest in order
a = [round(x, 2) for x in setlist.arc(6, 1, 5, 3)]
assert a == [1, 2.07, 3.13, 4.2, 4.6, 3], a
assert setlist.targets([1, 2, 3, 3, 4, 5]) == [1, 2, 3, 4, 5, 3]
assert setlist.targets([1, 1, 1, 1, 2.6, 5]) == [1, 1, 1, 1, 5, 2.6]  # mostly soft: a long warm-up, still ending mid
assert setlist.targets([1, 1, 1, 1, 1, 5]) == [1, 1, 1, 1, 5, 1]  # nothing near 3 to end on: the nearest it has
# same key and BPM, so intensity alone decides
t = [{"bpm": 125, "camelot": "8A", "intensityRaw": v} for v in (5, 1, 3, 4, 3, 2)] + [{"bpm": 125, "camelot": "8A", "intensityRaw": None}]
s = setlist.suggest_order(t)
assert [t[i]["intensityRaw"] for i in s["order"]] == [1, 2, 3, 4, 5, 3] and s["unrated"] == [6], s
# a tie on intensity goes to the harmonic track: 8A -> 8A (not the clashing 3B) -> 8A, the clash pushed to the end
t = [{"bpm": 125, "camelot": k, "intensityRaw": v} for k, v in (("8A", 1), ("8A", 3), ("3B", 3), ("8A", 5))]
assert setlist.suggest_order(t)["order"] == [0, 1, 3, 2], setlist.suggest_order(t)
# same key at most 3 in a row: five 8A and two 9A at one intensity would otherwise play in list order (five 8A first)
t = [{"bpm": 125, "camelot": k, "intensityRaw": 3} for k in ["8A"] * 5 + ["9A"] * 2]
keys_in_order = [t[i]["camelot"] for i in setlist.suggest_order(t)["order"]]
assert max(setlist.same_key_run(list(range(p + 1)), [{"camelot": k} for k in keys_in_order], keys_in_order[p]) for p in range(7)) <= 3, keys_in_order
assert setlist.same_key_run([0, 1, 2], [{"camelot": "8A"}, {"camelot": "9A"}, {"camelot": "9A"}], "9A") == 2
# intensity in comments: one rating per playlist name; foreign text is dropped when a rating is written
assert comments.parse('"Psytech": 3, "Psytrance": 1') == {"Psytech": 3, "Psytrance": 1}
assert comments.parse("https://example.com promo") == {} and comments.parse(None) == {}
assert comments.merged("For Promotional Use Only!", "Psytech", 3) == '"Psytech": 3'
assert comments.merged('"Psytech": 3, "Psytrance": 1', "Melodic", 5) == '"Psytech": 3, "Psytrance": 1, "Melodic": 5'
assert comments.merged('"Psytech": 3', "Psytech", 4) == '"Psytech": 4'
odd = 'Say "hi" \\ now'
assert comments.parse(comments.merged("", odd, 2)) == {odd: 2}
# missing files: matched by name without the playlist index
assert fix.name_key("/a/Psytech 03/05 - Aaron King - Funky Fresh.m4a") == fix.name_key("/a/Psytech/77 - Aaron King - Funky Fresh.m4a") == "aaron king - funky fresh"
assert fix.name_key("1. Lampe - Lifestyle.mp3") == fix.name_key("Lampe  -  Lifestyle.mp3".replace("  ", " ")) == "lampe - lifestyle"
assert fix.name_key("Tom Baker - Feeling Unfamiliar.mp3") == "tom baker - feeling unfamiliar"  # no index at all
assert fix.name_key("2000 - Artist - Title.mp3") == "2000 - artist - title"  # 4 digits: part of the name, not an index
assert fix.tag_key("Miles From Mars, Suspect One", "Sicka (Suspect One Remix)") == fix.tag_key("Miles from Mars", "Sicka - Suspect One Remix") == "milesfrommars|sickasuspectoneremix"
assert fix.file_key("116 - Perfect Stranger, Luis M - Prata Da Casa - Luis M Remix.mp3") == fix.tag_key("Perfect Stranger", "Prata Da Casa (Luis M Remix)")
assert fix.tag_key("Artist feat. Singer", "Song") == fix.tag_key("Artist & Other", "Song") == "artist|song"
assert fix.tag_key("", "Song") is None and fix.file_key("Just A Name.mp3") is None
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
