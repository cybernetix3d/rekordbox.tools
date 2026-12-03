"""npm run colours -- "<track title>": learn the hot cue colours you want for cues 1-4 (optional).

Hot cues are written uncoloured until this has run. On any one track with exactly four hot cues (for example
one this tool has written), colour them the way you want in rekordbox, quit rekordbox, then run this script.
The colours in slot order become the colours of cue 1-4 (A-D) on every later write. Saved to
fixtures/hotcue-colours.json; rerun it to change them.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library as L

if len(sys.argv) < 2:
    sys.exit(__doc__)
kinds = L.hotcue_kinds()
if not kinds:
    sys.exit('Hot cue slot numbers not learned yet: run  npm run kinds -- "<track title>"  first.')
q = " ".join(sys.argv[1:]).lower()
db = L.open_db()
from pyrekordbox.masterdb.models import DjmdContent
hot = lambda c: sorted([x for x in c.Cues if x.Kind in kinds and x.OutMsec == -1], key=lambda x: kinds.index(x.Kind))
hits = [c for c in db.query(DjmdContent).all() if q in (c.Title or "").lower() and len(hot(c)) == 4]
if len(hits) != 1:
    sys.exit(f"Need exactly one track matching {q!r} with four hot cues; found {len(hits)}: "
             + ", ".join(c.Title for c in hits))
c = hits[0]
rows = hot(c)
print(f"{c.Title}: hot cues in slot order")
for n, x in enumerate(rows, 1):
    print(f"  cue {n} (slot {'ABCDE'[kinds.index(x.Kind)]})  {x.InMsec / 1000:8.3f}s  Color {x.Color}  ColorTableIndex {x.ColorTableIndex}")
if any(not x.ColorTableIndex for x in rows):  # rekordbox's uncoloured hot cues: ColorTableIndex 0
    sys.exit("Not all four hot cues have a colour: colour them in rekordbox and quit it first. Nothing saved.")
L.save_hotcue_colours({str(n): {"Color": x.Color, "ColorTableIndex": x.ColorTableIndex} for n, x in enumerate(rows, 1)})
print("Saved fixtures/hotcue-colours.json. Database writes now use these colours for cues 1-4 (A-D).")
