"""Musical keys: rekordbox's key names to Camelot, wheel colours, and which keys mix well together.

rekordbox stores keys either as Camelot ("8A") or musical names ("Am", "F#", "Dbm"), depending on the tags."""
import colorsys
import re

# Camelot number for each minor (A) and major (B) key, written with flats
MINOR = {"Abm": 1, "Ebm": 2, "Bbm": 3, "Fm": 4, "Cm": 5, "Gm": 6, "Dm": 7, "Am": 8, "Em": 9, "Bm": 10, "F#m": 11, "Dbm": 12}
MAJOR = {"B": 1, "F#": 2, "Db": 3, "Ab": 4, "Eb": 5, "Bb": 6, "F": 7, "C": 8, "G": 9, "D": 10, "A": 11, "E": 12}
SHARP_TO_FLAT = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb", "Gb": "F#", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}
MUSICAL = {**{f"{n}A": k for k, n in MINOR.items()}, **{f"{n}B": k for k, n in MAJOR.items()}}


def camelot(name):
    """"Am", "A minor", "G#m", "8A", "08a" -> "8A"; anything else -> None."""
    if not name:
        return None
    s = name.strip()
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([ABab])", s)
    if m:
        return f"{int(m.group(1))}{m.group(2).upper()}"
    s = s.replace("♯", "#").replace("♭", "b").replace(" minor", "m").replace(" min", "m").replace(" major", "").replace(" maj", "")
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(m?)", s)
    if not m:
        return None
    root = m.group(1).upper() + m.group(2)
    root = SHARP_TO_FLAT.get(root, root)
    if m.group(3):
        n = MINOR.get(root + "m")
        return f"{n}A" if n else None
    n = MAJOR.get(root)
    return f"{n}B" if n else None


def musical(cam):
    """"8A" -> "Am"."""
    return MUSICAL.get(cam)


def colour(cam):
    """Hex colour for a Camelot key: one hue per wheel number, minor (A) deeper, major (B) lighter."""
    if not cam:
        return None
    n, letter = int(cam[:-1]), cam[-1]
    hue = ((n - 1) * 30 + 165) % 360 / 360  # 1 teal, 2 cyan, ... round the wheel
    r, g, b = colorsys.hls_to_rgb(hue, 0.42 if letter == "A" else 0.62, 0.7)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def text_colour(cam):
    """Readable text on colour(cam): white on the deeper minor shades, near-black on the lighter major ones."""
    return "#111" if cam and cam.endswith("B") else "#fff"


def compatible(a, b):
    """True when two Camelot keys mix harmonically: the same key, one step round the wheel (same letter),
    or the relative major/minor (same number). Unknown keys are not judged (True)."""
    if not a or not b:
        return True
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    if la == lb:
        return (na - nb) % 12 in (0, 1, 11)
    return na == nb
