"""npm test: compare detection with the hand-set cues in the "Truth" playlist (no rekordbox writes).

Each Truth track has four memory cues (or four hot cues): 1 and 2 are the mix-in window, 3 and 4 the mix-out window (32 bars each).
Cues 2 and 4 are the decisions; 1 and 3 follow from them. Read live from a copy of master.db.

Audio: the track's own file, or else another library entry with the same title whose file exists. The truth times
are mapped onto that copy's beat grid by nearest beat (an m4a copy of an aiff sits ~46 ms later, which is fine).

    npm test                       # the "Truth" playlist
    npm test -- --playlist Other   # another hand-set playlist
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import audio, cues, detect, library as L

args = sys.argv[1:]
name = args[args.index("--playlist") + 1] if "--playlist" in args else L.TRUTH_PLAYLIST
db = L.open_db()
from pyrekordbox.masterdb.models import DjmdContent
ids = L.playlist_content_ids(db, name)
if not ids:
    sys.exit(f'No tracks in a playlist called "{name}".')
by_title = {}
for c in db.query(DjmdContent).all():
    by_title.setdefault(c.Title, []).append(c)

rows, skipped = [], []
acc = {k: [0, 0, 0, 0] for k in (2, 4)}  # exact, within 1 bar, within 1 phrase, compared
for cid in sorted(ids, key=lambda i: db.get_content(ID=i).Title or ""):
    orig = db.get_content(ID=cid)
    label = f'{orig.Artist.Name if orig.Artist else ""} – {orig.Title}'
    mem = sorted(x.InMsec / 1000 for x in orig.Cues if not x.Kind and x.OutMsec in (-1, None))
    if len(mem) != 4:  # or four hot cues, if the truth was set that way (rekordbox's automatic A doesn't count)
        mem = sorted(x.InMsec / 1000 for x in orig.Cues if x.Kind and x.OutMsec == -1 and x.Comment != L.AUTO_A)
    if len(mem) != 4:
        skipped.append((label, f"{len(mem)} memory cues / hot cues, expected 4")); continue
    src = orig if os.path.exists(orig.FolderPath or "") else next(
        (c for c in by_title.get(orig.Title, []) if str(c.ID) != cid and os.path.exists(c.FolderPath or "")), None)
    if src is None:
        skipped.append((label, "audio file missing, no copy in the library")); continue
    grid = L.load_grid(src)
    if not grid:
        skipped.append((label, "no beat grid")); continue
    T = np.asarray(grid["time"])
    truth = [int(np.argmin(np.abs(T - s))) for s in mem]
    ph = L.load_phrases(src)
    r = detect.analyse(audio.decode(src.FolderPath), grid, ph)
    built, warns, conf = cues.build(r, grid)
    det = {c["num"]: c["beat"] for c in built}
    pstarts = sorted(p - 1 for p in ph)
    nph = lambda i: int(np.searchsorted(pstarts, i, side="right"))  # phrase number containing beat i
    ok = True
    for k in (2, 4):
        t, d = truth[k - 1], det.get(k)
        acc[k][3] += 1
        if d is None:
            ok = False; continue
        acc[k][0] += d == t; acc[k][1] += abs(d - t) <= 4; acc[k][2] += abs(nph(d) - nph(t)) <= 1
        ok &= d == t
    bb = lambda i: cues.barbeat(grid, i) or "–"
    rows.append((label, "PASS" if ok else "FAIL", " / ".join(bb(i) for i in truth),
                 " / ".join(bb(det.get(n)) for n in (1, 2, 3, 4)), conf, "; ".join(r["warnings"] + warns) or "–",
                 "" if src is orig else "copy"))
    print(f'{"PASS" if ok else "FAIL"} {label}: truth {rows[-1][2]}  detected {rows[-1][3]}', flush=True)

summary = [f"- cue {k}: exact {e}/{n}, within 1 bar {b}/{n}, within 1 phrase {p}/{n}" for k, (e, b, p, n) in acc.items()]
print("\n" + "\n".join(summary))
for s in skipped:
    print(f"skipped {s[0]}: {s[1]}")
fails = sum(r[1] == "FAIL" for r in rows)
os.makedirs(L.ROOT / "tests", exist_ok=True)
stamp = time.strftime("%Y-%m-%d_%H%M%S")
esc = lambda x: str(x).replace("|", "\\|")
md = ["# Detection test report", "", f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}  ", f'Ground truth: playlist "{name}"  ',
      f"Result: **{len(rows) - fails}/{len(rows)} pass** (cues 2 and 4 exact)", "", *summary, "",
      "| Track | Status | Truth 1 / 2 / 3 / 4 | Detected 1 / 2 / 3 / 4 | Conf | Warnings | Audio |",
      "| --- | --- | --- | --- | --- | --- | --- |"]
md += ["| " + " | ".join(esc(x) for x in r) + " |" for r in rows]
md += ["", *[f"- Skipped {esc(a)}: {b}" for a, b in skipped], "",
       "bar.beat uses rekordbox numbering. Audio `copy` = the playlist entry's file is missing, so a library copy "
       "of the same track was used."]
(L.ROOT / "tests" / f"{stamp}.md").write_text("\n".join(md) + "\n")
print(f"\nReport: tests/{stamp}.md")
sys.exit(1 if fails else 0)
