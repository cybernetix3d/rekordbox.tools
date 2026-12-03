"""Cue writers: CSV, rekordbox XML and the direct database write."""
import csv, uuid
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

from cues.points import mmss
import rekordbox as L


def write_csv(path, rows):
    cols = ["playlist", "artist", "title", "file", "bpm", "hot cue", "point", "time", "seconds", "bar.beat", "confidence"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for t in rows:
            for c in t["cues"]:
                w.writerow([t.get("playlist", ""), t["artist"], t["title"], t["path"], t["bpm"], c["letter"], c["key"],
                            mmss(c["time"]), f"{c['time']:.3f}", f"{c['bar']}.{c['beatInBar']}", t["confidence"]])


def _tempo_runs(grid):
    runs, prev = [], None
    for b, t, bpm in zip(grid["beat"], grid["time"], grid["bpm"]):
        if bpm != prev:
            runs.append((t, bpm, b))
        prev = bpm
    return runs


def write_xml(path, tracks):
    """Collection-only rekordbox XML; PLAYLISTS holds just an empty ROOT node. No colours: the XML takes RGB,
    and only rekordbox's colour numbers are known (hotcueColours in config.json)."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           '  <PRODUCT Name="rekordbox" Version="7.2.20" Company="AlphaTheta"/>',
           f'  <COLLECTION Entries="{len(tracks)}">']
    for t in tracks:
        loc = "file://localhost" + quote(t["path"])
        out.append(f'    <TRACK TrackID="{t["contentId"]}" Name={quoteattr(t["title"])} Artist={quoteattr(t["artist"])} '
                   f'AverageBpm="{t["bpm"]:.2f}" Location={quoteattr(loc)}>')
        for s, bpm, b in _tempo_runs(t["grid"]):
            out.append(f'      <TEMPO Inizio="{s:.3f}" Bpm="{bpm:.2f}" Metro="4/4" Battito="{b}"/>')
        for c in t["cues"]:  # hot cues A-E (Num 0-4), unnamed
            out.append(f'      <POSITION_MARK Name="" Type="0" Start="{c["time"]:.3f}" Num="{c["slot"]}"/>')
        out.append("    </TRACK>")
    out += ["  </COLLECTION>", "  <PLAYLISTS>", '    <NODE Type="0" Name="ROOT" Count="0"/>', "  </PLAYLISTS>", "</DJ_PLAYLISTS>"]
    Path(path).write_text("\n".join(out) + "\n", encoding="utf-8")


def _mpeg_frame(template, ms):
    """InMpegFrame the way rekordbox sets it for this track: 0 for most files; for the MP3s where rekordbox
    fills it (VBR), about 75 per second, rounded down. Checked against rekordbox's own row for the track."""
    if template is None or not template.InMpegFrame:
        return 0
    if int(template.InMsec * 75 / 1000) != template.InMpegFrame:
        raise ValueError(f"MPEG frame timing differs from rekordbox's ({template.InMsec} ms -> {template.InMpegFrame})")
    return int(ms * 75 / 1000)


def _key(x):
    """What the read-back compares; None becomes a sortable stand-in."""
    return (x.Kind or 0, x.InMsec, x.Comment or "", -1 if x.ColorTableIndex is None else x.ColorTableIndex)


def write_db(tracks, db_path=None):
    """Write the cues as hot cues A-E in the live database, then read them back to check.

    The caller must have checked rekordbox is closed and offered a backup. Per track (decision D12):
    - hot cues and hot loops in slots A-E are replaced (including rekordbox's automatic A "1.1Bars"), unnamed,
      coloured per cue once the colours are calibrated; E is cleared when the track gets no cue E;
    - leftovers from earlier versions of this tool are removed: hot cues named Kick, Bass in -64, ...; and any
      other cue at exactly the same millisecond as a new one (hot cue E from the B-E version, memory cues from
      the memory-cue version).
    Returns {"written": n, "skipped": [{title, reason}]}.
    """
    from pyrekordbox import MasterDatabase
    from pyrekordbox.masterdb.models import DjmdCue
    kinds = L.hotcue_kinds()
    if not kinds:
        raise RuntimeError("hot cue slot numbers not confirmed yet: run `npm run kinds -- \"<track title>\"` first")
    colours = L.hotcue_colours() or {}
    db = MasterDatabase(db_path or L.RB_DIR / "master.db", unlock=True)
    written, skipped, expect = 0, [], {}
    is_old = lambda x: x.Kind and x.Comment in L.OLD_CUE_NAMES
    try:
        for t in tracks:
            c = db.get_content(ID=t["contentId"])
            if c is None:
                skipped.append({"title": t["title"], "reason": "not in the library any more"}); continue
            # rekordbox's own cue row for this track is the template for the MPEG frame field
            template = next((x for x in c.Cues if x.OutMsec == -1 and not is_old(x)), None)
            try:
                rows = []
                for cue in t["cues"]:
                    ms = int(round(cue["time"] * 1000))
                    col = colours.get(str(cue["num"]))
                    rows.append(DjmdCue(
                        ID=str(db.generate_unused_id(DjmdCue)), ContentID=str(c.ID), ContentUUID=c.UUID, UUID=str(uuid.uuid4()),
                        InMsec=ms, InFrame=int(cue["time"] * 150), InMpegFrame=_mpeg_frame(template, ms), InMpegAbs=0,
                        OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, ActiveLoop=0, BeatLoopSize=0, CueMicrosec=0,
                        Kind=kinds[cue["slot"]], Comment=None,
                        Color=col["Color"] if col else 255, ColorTableIndex=col["ColorTableIndex"] if col else 0))
            except ValueError as e:
                skipped.append({"title": t["title"], "reason": str(e)}); continue
            new_ms = {r.InMsec for r in rows}
            leftover = lambda x: x.InMsec in new_ms and x.OutMsec in (-1, None)
            old = [x for x in c.Cues if is_old(x) or x.Kind in kinds[:5] or leftover(x)]
            for x in old:
                db.delete(x)
            for row in rows:
                db.add(row)
            keep = sorted(_key(x) for x in c.Cues if x not in old)
            expect[str(c.ID)] = sorted(keep + [_key(r) for r in rows])
            written += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        L.close_db(db)
    # read back from the live file and compare every cue row of each written track
    db = MasterDatabase(db_path or L.RB_DIR / "master.db", unlock=True)
    try:
        for cid, want in expect.items():
            got = sorted(_key(x) for x in db.get_content(ID=cid).Cues)
            if got != want:
                raise RuntimeError(f"read-back mismatch for track {cid}: wrote {want}, found {got}")
    finally:
        L.close_db(db)
    return {"written": written, "skipped": skipped}
