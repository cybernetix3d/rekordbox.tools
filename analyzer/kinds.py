"""npm run kinds -- "<track title>": learn which djmdCue.Kind rekordbox uses for hot cues A-E.

The value isn't documented and can't be guessed safely (it may skip 4), so it is read from your own library:
in rekordbox, on any one track, keep the existing hot cue A (the "1.1Bars" cue on the first beat) and set
hot cues B, C, D and E after it, left to right (B earliest, E latest, any positions). Then save or quit rekordbox.
This script reads a fresh copy of master.db, sorts that track's hot cues by time and saves the slot -> Kind map
to fixtures/hotcue-kinds.json. Database writes refuse to run until that file exists.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library as L

if len(sys.argv) < 2:
    sys.exit(__doc__)
q = " ".join(sys.argv[1:]).lower()
db = L.open_db()
from pyrekordbox.masterdb.models import DjmdContent
hits = [c for c in db.query(DjmdContent).all() if q in (c.Title or "").lower()]
hits = [c for c in hits if len([x for x in c.Cues if x.Kind and x.OutMsec == -1]) >= 5]
if len(hits) != 1:
    sys.exit(f"Need exactly one track matching {q!r} with at least 5 hot cues; found {len(hits)}: "
             + ", ".join(c.Title for c in hits))
c = hits[0]
hot = sorted([x for x in c.Cues if x.Kind and x.OutMsec == -1], key=lambda x: x.InMsec)
print(f"{c.Title}: hot cues by time")
for x in hot:
    print(f"  Kind {x.Kind:2}  {x.InMsec / 1000:8.3f}s  {x.Comment or ''}")
kinds = [x.Kind for x in hot[:5]]
if kinds[0] != 1 or kinds != sorted(set(kinds)):
    sys.exit(f"Kinds {kinds} aren't increasing from 1: were A-E set left to right? Nothing saved.")
L.save_hotcue_kinds(kinds)
print(f"Saved fixtures/hotcue-kinds.json: A-E = Kind {kinds}")
