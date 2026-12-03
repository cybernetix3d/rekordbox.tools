"""Read-only access to the rekordbox library (a copy of master.db) and analysis files."""
import logging, os, shutil, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from pyrekordbox import MasterDatabase
from pyrekordbox.anlz import AnlzFile
# after the import: pyrekordbox sets its own level when it loads. Hides e.g. "No masterPlaylists6.xml" for our copy
logging.getLogger("pyrekordbox").setLevel(logging.ERROR)
import comments, config, keys

RB_DIR = config.rekordbox_dir()
ROOT = config.ROOT
CACHE = ROOT / "out/cache"     # copy of master.db, analysis cache, plots
REPORTS = ROOT / "out/reports" # CSV, XML and HTML reports


def copy_db(name="master.copy.db"):
    CACHE.mkdir(parents=True, exist_ok=True)
    dst = CACHE / name
    for ext in ("-wal", "-shm"):  # a stale -wal from an earlier copy would be replayed over the new copy
        if os.path.exists(str(dst) + ext):
            os.remove(str(dst) + ext)
    shutil.copy2(RB_DIR / "master.db", dst)
    for ext in ("-wal", "-shm"):
        s = RB_DIR / ("master.db" + ext)
        if s.exists():
            shutil.copy2(s, str(dst) + ext)
    return dst


def open_db(path=None):
    return MasterDatabase(path or copy_db(), unlock=True)


def close_db(db):
    """Close a database completely. pyrekordbox's close() only ends the session: its engine keeps an SQLite connection
    open, and SQLite shares one write-ahead index per file within a process. A copy taken later over the same file
    (copy_db) was then read through that stale index, giving the old data. Disposing the engine closes the file."""
    db.close()
    db.engine.dispose()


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


def playlist_tree(db):
    """Every playlist and playlist folder in rekordbox as {path, folder}, sorted by path (for the ignore list in Settings)."""
    pls, path = _playlist_paths(db)
    out = [{"path": path(p), "folder": p.Attribute == 1} for p in pls.values()
           if p.Attribute in (0, 1) and p.Name != "CUE Analysis Playlist"]
    return sorted(out, key=lambda x: x["path"].lower())


def is_ignored(path, ignore):
    """True for an ignored playlist, or anything inside an ignored playlist folder."""
    return any(path == i or path.startswith(i.rstrip("/") + "/") for i in ignore)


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


def hotcue_kinds():
    """djmdCue.Kind for hot cues A-E, learned from the library by calibrate.py kinds; None until that has run."""
    return config.get("hotcueKinds")


OLD_CUE_NAMES = {"Kick", "Bass in -64", "Bass in", "Bass out -64", "Bass out"}  # hot cues written by earlier versions


def hotcue_colours():
    """{"1".."5": {"Color": .., "ColorTableIndex": ..}} per cue number, learned by calibrate.py colours; None until then."""
    return config.get("hotcueColours")


def memory_cues(content):
    """Memory cues (not memory loops) as {ms, colour index}."""
    return [{"ms": c.InMsec, "colorIndex": c.ColorTableIndex} for c in content.Cues if not c.Kind and c.OutMsec in (-1, None)]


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
        "bpm": (c.BPM or 0) / 100, "exists": os.path.exists(path), "length": c.Length or 0,
        "camelot": keys.camelot(c.Key.ScaleName if c.Key else None),
        "analysed": bool(c.AnalysisDataPath), "existingCues": hot_cues(c),
        "memoryCues": memory_cues(c),
        "intensityTags": comments.parse(c.Commnt),  # {playlist name: 1-5} written by playlist analysis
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


def playlist_tracks(db, playlist_id):
    """The tracks of one playlist in playlist order (repeats kept), as track_info dicts."""
    from pyrekordbox.masterdb.models import DjmdSongPlaylist
    songs = db.query(DjmdSongPlaylist).filter(DjmdSongPlaylist.PlaylistID == str(playlist_id)).all()
    return [track_info(db, s.Content) for s in sorted(songs, key=lambda s: s.TrackNo or 0) if s.Content]
