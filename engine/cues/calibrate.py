"""Learn this library's hot cue numbering and colours from one track you set up by hand. Saved in config.json.

    npm run kinds -- "<track title>"     which djmdCue.Kind rekordbox uses for hot cues A-E (required before writing)
    npm run colours -- "<track title>"   the colours for cues 1-5 (optional; cues are uncoloured until then)

kinds: in rekordbox, on any one track, keep the existing hot cue A (the "1.1Bars" cue on the first beat) and set
hot cues B, C, D and E after it, left to right (B earliest, E latest, any positions). Then quit rekordbox. The value
isn't documented and can't be guessed safely (it may skip 4), so it is read from your own library.

colours: on any one track with exactly five hot cues (for example one this tool has written), colour them the way
you want in rekordbox, quit rekordbox, then run this. The colours in slot order become the colours of cues 1-5 (A-E).
"""
import os, sys

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
import rekordbox as L


_OPEN = []  # the last calibration's database: its tracks are read after _find returns, so it's closed on the next call


def _find(title, has):
    from pyrekordbox.masterdb.models import DjmdContent
    q = title.lower()
    while _OPEN:  # fully closed before calibrate.db is copied over again (see rekordbox.close_db)
        L.close_db(_OPEN.pop())
    db = L.open_db(L.copy_db("calibrate.db"))  # its own copy: the worker keeps master.copy.db open
    _OPEN.append(db)
    hits = [c for c in db.query(DjmdContent).all() if q in (c.Title or "").lower() and has(c)]
    return hits


def learn_kinds(title):
    """Returns (track title, [(kind, seconds, name)], kinds). Raises ValueError if it can't learn them."""
    hot = lambda c: sorted([x for x in c.Cues if x.Kind and x.OutMsec == -1], key=lambda x: x.InMsec)
    hits = _find(title, lambda c: len(hot(c)) >= 5)
    if len(hits) != 1:
        raise ValueError(f"Need exactly one track matching {title!r} with at least 5 hot cues; found {len(hits)}: "
                         + ", ".join(c.Title for c in hits))
    rows = hot(hits[0])
    kinds = [x.Kind for x in rows[:5]]
    if kinds[0] != 1 or kinds != sorted(set(kinds)):
        raise ValueError(f"Kinds {kinds} aren't increasing from 1: were A-E set left to right? Nothing saved.")
    config.set("hotcueKinds", kinds)
    return hits[0].Title, [(x.Kind, x.InMsec / 1000, x.Comment or "") for x in rows], kinds


def learn_colours(title):
    """Returns (track title, {"1".."5": {Color, ColorTableIndex}}). Raises ValueError if it can't learn them."""
    kinds = L.hotcue_kinds()
    if not kinds:
        raise ValueError('Hot cue slot numbers not learned yet: run  npm run kinds -- "<track title>"  first.')
    hot = lambda c: sorted([x for x in c.Cues if x.Kind in kinds and x.OutMsec == -1], key=lambda x: kinds.index(x.Kind))
    hits = _find(title, lambda c: len(hot(c)) == 5)
    if len(hits) != 1:
        raise ValueError(f"Need exactly one track matching {title!r} with five hot cues (A-E); found {len(hits)}: "
                         + ", ".join(c.Title for c in hits))
    rows = hot(hits[0])
    if any(not x.ColorTableIndex for x in rows):  # rekordbox's uncoloured hot cues: ColorTableIndex 0
        raise ValueError("Not all five hot cues have a colour: colour them in rekordbox and quit it first. Nothing saved.")
    colours = {str(n): {"Color": x.Color, "ColorTableIndex": x.ColorTableIndex} for n, x in enumerate(rows, 1)}
    config.set("hotcueColours", colours)
    return hits[0].Title, colours


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("kinds", "colours"):
        sys.exit(__doc__)
    title = " ".join(sys.argv[2:])
    try:
        if sys.argv[1] == "kinds":
            name, rows, kinds = learn_kinds(title)
            print(f"{name}: hot cues by time")
            for k, s, n in rows:
                print(f"  Kind {k:2}  {s:8.3f}s  {n}")
            print(f"Saved to config.json: A-E = Kind {kinds}")
        else:
            name, colours = learn_colours(title)
            print(f"{name}: hot cues in slot order")
            for n, c in colours.items():
                print(f"  cue {n} ({'ABCDE'[int(n) - 1]})  Color {c['Color']}  ColorTableIndex {c['ColorTableIndex']}")
            print("Saved to config.json. Database writes now use these colours for cues 1-5 (A-E).")
    except ValueError as e:
        sys.exit(str(e))
