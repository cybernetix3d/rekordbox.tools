"""Remove tracks from the rekordbox collection whose file is missing and that are in no playlist.

rekordbox deletes a track outright, with every row linked to it (the library holds no soft-deleted rows and no
rows pointing at a track that's gone), so this does the same. Linked tables: cues, mixer gain, cue and analysis file
records, history entries (each history keeps its track numbers gapless), My Tags, tag lists, related tracks and
censors. Kept: tracks whose file exists, tracks in any playlist (ignored ones and rekordbox's own included), and
tracks the sampler or a hot cue bank uses (rekordbox's built-in sampler sounds). Files on disk are never touched;
the analysis files under share/ stay until rekordbox tidies them.
"""
import os

# tables with a ContentID whose rows go with the track (the sampler and hot cue banks keep their tracks instead)
LINKED = ["DjmdCue", "DjmdMixerParam", "ContentCue", "ContentFile", "DjmdSongHistory", "DjmdSongMyTag", "DjmdSongTagList",
          "DjmdSongRelatedTracks", "DjmdActiveCensor", "ContentActiveCensor"]
KEEPERS = ["DjmdSongPlaylist", "DjmdSongSampler", "DjmdSongHotCueBanklist"]


def plan(db):
    """{tracks: [{contentId, label, path}], linked: {table: rows}} for every track that would be removed."""
    from pyrekordbox.masterdb import models as M
    keep = set()
    for name in KEEPERS:
        keep |= {str(r.ContentID) for r in db.query(getattr(M, name)).all()}
    gone = [c for c in db.query(M.DjmdContent).filter(M.DjmdContent.rb_local_deleted == 0).all()
            if str(c.ID) not in keep and not (c.FolderPath and os.path.exists(c.FolderPath))]
    ids = {str(c.ID) for c in gone}
    linked = {name: sum(1 for r in db.query(getattr(M, name)).all() if str(r.ContentID) in ids) for name in LINKED}
    label = lambda c: f'{c.Artist.Name if c.Artist else ""} – {c.Title or os.path.basename(c.FolderPath or "")}'
    return {"tracks": [{"contentId": str(c.ID), "label": label(c), "path": c.FolderPath} for c in gone],
            "linked": {k: v for k, v in linked.items() if v}}


def apply(db_path):
    """Plan again on the database at db_path and remove those tracks with their linked rows, in one commit (rolled
    back on any error). Read back: none of them, nor any row linked to them, is left; every playlist is unchanged;
    each touched history is numbered 1..n; and SQLite's integrity check passes. Returns {tracks, linked}."""
    import datetime
    from pyrekordbox import MasterDatabase
    from pyrekordbox.masterdb import models as M
    from sqlalchemy import text
    import rekordbox as L
    playlists = lambda db: sorted((str(s.PlaylistID), s.TrackNo or 0, str(s.ID), str(s.ContentID)) for s in db.query(M.DjmdSongPlaylist).all())
    db = MasterDatabase(db_path, unlock=True)
    try:
        p = plan(db)
        ids = {t["contentId"] for t in p["tracks"]}
        before = playlists(db)
        histories = set()
        for name in LINKED:
            for r in db.query(getattr(M, name)).filter(getattr(M, name).ContentID.in_(list(ids))).all():
                if name == "DjmdSongHistory":
                    histories.add(str(r.HistoryID))
                db.delete(r)
        db.flush()
        for c in db.query(M.DjmdContent).filter(M.DjmdContent.ID.in_(list(ids))).all():
            db.delete(c)
        db.flush()
        now = datetime.datetime.now()
        for hid in histories:  # close the gaps the removed entries left
            for n, s in enumerate(sorted(db.query(M.DjmdSongHistory).filter(M.DjmdSongHistory.HistoryID == hid).all(),
                                         key=lambda s: s.TrackNo or 0), 1):
                if s.TrackNo != n:
                    s.TrackNo, s.updated_at = n, now
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        L.close_db(db)
    db = MasterDatabase(db_path, unlock=True)
    try:
        left = db.query(M.DjmdContent).filter(M.DjmdContent.ID.in_(list(ids))).count()
        left += sum(db.query(getattr(M, n)).filter(getattr(M, n).ContentID.in_(list(ids))).count() for n in LINKED + KEEPERS)
        same = playlists(db) == before
        gaps = [h for h in histories if sorted(s.TrackNo for s in db.query(M.DjmdSongHistory).filter(M.DjmdSongHistory.HistoryID == h).all())
                != list(range(1, db.query(M.DjmdSongHistory).filter(M.DjmdSongHistory.HistoryID == h).count() + 1))]
        ok = db.session.execute(text("PRAGMA integrity_check")).scalar()
    finally:
        L.close_db(db)
    if left or not same or gaps or ok != "ok":
        raise RuntimeError(f"read-back mismatch: {left} row(s) left, playlists {'unchanged' if same else 'changed'}, "
                           f"{len(gaps)} history list(s) with gaps, integrity {ok}")
    return {"tracks": len(ids), "linked": p["linked"]}
