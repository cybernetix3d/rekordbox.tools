"""Create a playlist (the suggested order from playlist analysis) inside a playlist folder, making the folder if needed.

Writes to whichever database it's given: the worker passes a rehearsal copy first, then the live master.db."""
import rekordbox as L


def _split(folder):
    return [p.strip() for p in (folder or "").split("/") if p.strip()]


def check(db, folder, name):
    """Why a playlist `name` can't go in `folder` ("A/B" for nested, "" for the top level), or None if it can."""
    if not name.strip():
        return "the name is empty"
    if "/" in name:
        return 'the name can\'t contain "/"'
    pls, path_of = L._playlist_paths(db)
    by_path = {path_of(p): p for p in pls.values()}
    parts = _split(folder)
    for i in range(1, len(parts) + 1):
        p = by_path.get("/".join(parts[:i]))
        if p is not None and p.Attribute != 1:
            return f'"{"/".join(parts[:i])}" is a playlist in rekordbox, not a playlist folder'
    if "/".join(parts + [name.strip()]) in by_path:
        return f'there is already a playlist called "{name.strip()}" in {"/".join(parts) or "the top level"}'
    return None


def create(db_path, folder, name, content_ids):
    """Create playlist `name` holding content_ids in order, inside `folder` (created when missing). One commit, rolled
    back on any error; then read back from the written file. Returns {path, tracks, createdFolders}."""
    from pyrekordbox import MasterDatabase
    from pyrekordbox.masterdb.models import DjmdSongPlaylist
    name, parts = name.strip(), _split(folder)
    content_ids = [str(c) for c in content_ids]
    db = MasterDatabase(db_path, unlock=True)
    created = 0
    try:
        why = check(db, folder, name)
        if why:
            raise RuntimeError(why)
        pls, path_of = L._playlist_paths(db)
        by_path = {path_of(p): p for p in pls.values()}
        parent = None
        for i in range(1, len(parts) + 1):
            path = "/".join(parts[:i])
            if path not in by_path:
                by_path[path] = db.create_playlist_folder(parts[i - 1], parent=parent)
                created += 1
            parent = by_path[path]
        pl = db.create_playlist(name, parent=parent)
        pid = str(pl.ID)
        for cid in content_ids:
            db.add_to_playlist(pl, cid)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        L.close_db(db)
    db = MasterDatabase(db_path, unlock=True)
    try:
        songs = db.query(DjmdSongPlaylist).filter(DjmdSongPlaylist.PlaylistID == pid).all()
        got = [str(s.ContentID) for s in sorted(songs, key=lambda s: s.TrackNo or 0)]
        pls, path_of = L._playlist_paths(db)
        path = path_of(pls[pid]) if pid in pls else None
    finally:
        L.close_db(db)
    want_path = "/".join(parts + [name])
    if got != content_ids or path != want_path:
        raise RuntimeError(f"read-back mismatch: {path} holds {len(got)} tracks, expected {want_path} with {len(content_ids)}")
    return {"path": path, "tracks": len(got), "createdFolders": created}
