"""Read-only access to the rekordbox library (a copy of master.db) and analysis files."""
import json, os, shutil, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from pyrekordbox import MasterDatabase
from pyrekordbox.anlz import AnlzFile

RB_DIR = Path.home() / "Library/Pioneer/rekordbox"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"


def copy_db():
    OUT.mkdir(exist_ok=True)
    dst = OUT / "master.copy.db"
    shutil.copy2(RB_DIR / "master.db", dst)
    for ext in ("-wal", "-shm"):
        s = RB_DIR / ("master.db" + ext)
        if s.exists():
            shutil.copy2(s, str(dst) + ext)
    return dst


def open_db(path=None):
    return MasterDatabase(path or copy_db(), unlock=True)


def _playlist_paths(db):
    pls = {str(p.ID): p for p in db.get_playlist().all()}
    def path(p):
        parts, seen = [p.Name], set()
        while p.ParentID and p.ParentID != "root" and p.ParentID in pls and p.ParentID not in seen:
            seen.add(p.ParentID); p = pls[p.ParentID]; parts.append(p.Name)
        return "/".join(reversed(parts))
    return pls, path


def list_playlists(db):
    pls, path = _playlist_paths(db)
    out = []
    for p in pls.values():
        if p.Attribute != 0 or p.Name == "CUE Analysis Playlist":
            continue  # folders / smart lists / analysis list
        out.append({"id": str(p.ID), "name": p.Name, "path": path(p),
                    "trackCount": len(db.get_playlist_contents(p).all())})
    return sorted(out, key=lambda x: x["path"].lower())


def _anlz(db_content, ext):
    p = RB_DIR / "share" / db_content.AnalysisDataPath.lstrip("/")
    p = p.with_suffix(ext)
    return AnlzFile.parse_file(p) if p.exists() else None


def load_grid(content):
    """Return list of (beat_in_bar, time_s, bpm) from the PQTZ tag, or None."""
    f = _anlz(content, ".DAT")
    if f is None:
        return None
    try:
        tag = f.get("beat_grid")
    except Exception:
        return None
    if tag is None:
        return None
    beats, bpms, times = tag  # (beat-in-bar, tempo, time in s)
    return {"beat": [int(b) for b in beats], "time": [float(t) for t in times], "bpm": [float(b) for b in bpms]}


def load_phrases(content):
    """Return list of (beat_index_1based, kind) for rekordbox phrases or []."""
    f = _anlz(content, ".EXT")
    if f is None:
        return []
    try:
        tag = f.get("PSSI")
    except Exception:
        return []
    if tag is None:
        return []
    try:
        return sorted({int(e.beat) for e in tag.entries})
    except Exception:
        return []


KINDS_PATH = ROOT / "fixtures/hotcue-kinds.json"


def hotcue_kinds():
    """djmdCue.Kind for hot cues A-E, learned from the library by kinds.py; None until that has run."""
    return json.loads(KINDS_PATH.read_text())["kinds"] if KINDS_PATH.exists() else None


def save_hotcue_kinds(kinds):
    KINDS_PATH.write_text(json.dumps({"kinds": kinds, "slots": "A B C D E"}) + "\n")


COLOURS_PATH = ROOT / "fixtures/hotcue-colours.json"
TRUTH_PLAYLIST = "Truth"
OLD_CUE_NAMES = {"Kick", "Bass in -64", "Bass in", "Bass out -64", "Bass out"}  # hot cues written by earlier versions
AUTO_A = "1.1Bars"  # the hot cue A rekordbox generates on the first beat; replaced by cue 1


def hotcue_colours():
    """{"1".."4": {"Color": .., "ColorTableIndex": ..}} per cue number, learned by colours.py; None until it has run."""
    return json.loads(COLOURS_PATH.read_text())["colours"] if COLOURS_PATH.exists() else None


def save_hotcue_colours(colours):
    COLOURS_PATH.write_text(json.dumps({"colours": colours}, indent=2) + "\n")


def memory_cues(content):
    """Memory cues (not memory loops) as {ms, colour index}."""
    return [{"ms": c.InMsec, "colorIndex": c.ColorTableIndex} for c in content.Cues if not c.Kind and c.OutMsec in (-1, None)]


def playlist_content_ids(db, name):
    """Content IDs of the tracks in the playlist with this name (empty if there is none)."""
    ids = set()
    for p in db.get_playlist().all():
        if p.Name == name and p.Attribute == 0:
            ids |= {str(c.ID) for c in db.get_playlist_contents(p).all()}
    return ids


def hot_cues(content):
    """Existing hot cues (and hot loops) as {slot, name, ms, loop}. Slots come from the learned Kind map;
    until that exists, Kind - 1 is shown (right for A, a guess for the others)."""
    kinds = hotcue_kinds()
    slot_of = {k: i for i, k in enumerate(kinds)} if kinds else {}
    out = []
    for c in content.Cues:
        if not c.Kind:
            continue  # memory cue
        slot = slot_of.get(c.Kind, c.Kind - 1 if not kinds else 5 + c.Kind)  # unknown kinds sort after E
        out.append({"slot": slot, "kind": c.Kind, "name": c.Comment, "ms": c.InMsec, "loop": c.OutMsec not in (-1, None)})
    return out


def track_info(db, c, load=True):
    path = c.FolderPath
    info = {
        "contentId": str(c.ID), "title": c.Title,
        "artist": c.Artist.Name if c.Artist else "",
        "path": path, "format": os.path.splitext(path)[1].lstrip(".").lower(),
        "bpm": (c.BPM or 0) / 100, "exists": os.path.exists(path),
        "analysed": bool(c.AnalysisDataPath), "existingCues": hot_cues(c),
        "memoryCues": memory_cues(c),
    }
    return info


def list_tracks(db, playlist_ids):
    seen, out = set(), []
    for pid in playlist_ids:
        pl = db.get_playlist(ID=pid)
        for sp in db.get_playlist_contents(pl).all():
            c = sp
            if str(c.ID) in seen:
                continue
            seen.add(str(c.ID))
            out.append(track_info(db, c))
    return out
