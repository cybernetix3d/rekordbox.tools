"""Fix missing tracks: find each missing file again in the music folder and point rekordbox at it.

Files are named "01 - Artist - Title" with an index per playlist folder that can change, so files are matched by
name without the index (the same file type first), then by size and type, then by first artist and title (from the
tags, or the file name) so "Artist, Remixer - Title - Remix.mp3" finds "Artist - Title (Remix).m4a". Of several
matches, a file in a top-level folder of the music folder (the main playlists; not a set or archive folder, nor one
ignored in Settings) always wins, then one of the same size, then one in a folder named like the old one.

Three kinds of fix, none of which changes a playlist's length or order:
- relocate: rekordbox has no entry for the found file, so the missing entry is pointed at it (keeps its hot cues,
  beat grid and history), as sync does with moved files.
- repoint: rekordbox already has an entry for the found file (sync added it as new), so every playlist entry of the
  missing track is pointed at that one, in place. The missing entry is left in no playlist; rekordbox's own Display
  All Missing Files deletes it with everything linked to it (cues, history), which this tool doesn't attempt.
- replace: the file found is another version (a re-download, another format or size) that rekordbox doesn't have:
  it's added to the collection as a new track and the playlist entries are pointed at it. The new track needs
  analysing in rekordbox and has no hot cues yet (the old ones could be off in another encoding).
"""
import os, re, unicodedata

import sync

INDEX = re.compile(r"^\s*\d{1,3}\s*[-–.]\s*")


def name_key(path):
    """'03 - Artist - Title.m4a' -> 'artist - title': the file name without its playlist index or extension."""
    n = unicodedata.normalize("NFC", os.path.splitext(os.path.basename(path))[0])
    return re.sub(r"\s+", " ", INDEX.sub("", n)).strip().lower()


ARTISTS = re.compile(r"\s*(?:,|&|\bfeat\.?|\bft\.?|\bvs\.?|\bx\b)\s*")


def tag_key(artist, title):
    """'Miles From Mars, Suspect One' + 'Sicka - Suspect One Remix' -> 'milesfrommars|sickasuspectoneremix': the first
    artist and the title, letters and digits only, so brackets and dashes around a mix name don't matter."""
    a = re.sub(r"[^0-9a-z]+", "", ARTISTS.split(unicodedata.normalize("NFC", artist or "").lower())[0])
    t = re.sub(r"[^0-9a-z]+", "", unicodedata.normalize("NFC", title or "").lower())
    return f"{a}|{t}" if a and t else None


def file_key(path):
    """tag_key from a file name: '05 - Artist, Other - Title - Remix.mp3' -> artist 'Artist, Other', title the rest."""
    parts = INDEX.sub("", os.path.splitext(os.path.basename(path))[0]).split(" - ")
    return tag_key(parts[0], " ".join(parts[1:])) if len(parts) > 1 else None


def _label(c):
    return f'{c.Artist.Name if c.Artist else ""} – {c.Title or os.path.basename(c.FolderPath or "")}'


def plan(db, root, exts, ignore_folders=()):
    """What can be fixed. Returns {fixes: [{kind: relocate|repoint|replace, contentId, targetId, label, oldPath, newPath,
    entries, topLevel}] (a repoint onto a replaced track has targetId "new:<path>"), orphans: [...] (in no playlist,
    and rekordbox has or will have the file as another track: nothing to change), differs: [...] (another version
    found, but the track is in no playlist: add it with sync if wanted), unfound: [{label, oldPath, entries}]}.
    Searches the whole music folder, ignored folders included."""
    from pyrekordbox.masterdb.models import DjmdContent, DjmdSongPlaylist
    rows = [c for c in db.query(DjmdContent).filter(DjmdContent.rb_local_deleted == 0).all() if c.FolderPath]
    entries = {}
    for s in db.query(DjmdSongPlaylist).all():
        entries[str(s.ContentID)] = entries.get(str(s.ContentID), 0) + 1
    known = {sync.norm(c.FolderPath): c for c in rows if os.path.exists(c.FolderPath)}
    files = [f for fs in sync.scan(root, exts).values() for f in fs]
    by_name, by_size, by_tag = {}, {}, {}
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        by_name.setdefault(name_key(f), []).append(f)
        by_size.setdefault((os.path.getsize(f), ext), []).append(f)
        k = known.get(f)
        if k is not None:  # rekordbox's own tags for its files; the file's tags (read once) for the rest
            keys = {tag_key(k.Artist.Name if k.Artist else "", k.Title)}
        else:
            t = sync.read_tags(f)
            keys = {tag_key(t.get("artist"), t.get("title"))}
        for key in (keys | {file_key(f)}) - {None}:
            by_tag.setdefault(key, []).append(f)

    def rel_dir(f):
        r = os.path.relpath(os.path.dirname(f), root).replace(os.sep, "/")
        return "" if r == "." else sync.norm(r)

    top = lambda f: bool(rel_dir(f)) and "/" not in rel_dir(f) and not sync.skipped(rel_dir(f), list(ignore_folders))

    # each missing track's best file
    picks, unfound = {}, []
    for c in rows:
        if os.path.exists(c.FolderPath):
            continue
        ext = os.path.splitext(c.FolderPath)[1].lower()
        # by name (the same type first), by size and type, then by first artist and title
        named = by_name.get(name_key(c.FolderPath), [])
        tagged = {f for k in {tag_key(c.Artist.Name if c.Artist else "", c.Title), file_key(c.FolderPath)} - {None}
                  for f in by_tag.get(k, [])}
        cands = ([f for f in named if f.lower().endswith(ext)] or named
                 or (by_size.get((c.FileSize, ext)) if c.FileSize else None) or sorted(tagged))
        if not cands:
            unfound.append({"label": _label(c), "oldPath": c.FolderPath, "entries": entries.get(str(c.ID), 0)})
            continue
        old_dir = sync.norm(os.path.basename(os.path.dirname(c.FolderPath)))
        same_dir = lambda f: old_dir == os.path.basename(rel_dir(f)) or old_dir.startswith(os.path.basename(rel_dir(f)) + " ")
        best = min(cands, key=lambda f: (not top(f), os.path.getsize(f) != c.FileSize, not same_dir(f), rel_dir(f).count("/"), f))
        picks.setdefault(best, []).append(c)

    fixes, orphans, differs = [], [], []
    item = lambda c, f, kind, target: {"kind": kind, "contentId": str(c.ID), "targetId": target, "label": _label(c),
                                       "oldPath": c.FolderPath, "newPath": f, "entries": entries.get(str(c.ID), 0), "topLevel": top(f)}
    for f, group in sorted(picks.items()):
        target = known.get(sync.norm(f))
        n = lambda c: entries.get(str(c.ID), 0)
        if target is not None:
            target_id, rest = str(target.ID), group
        else:
            # the same file (same size): one missing entry takes it, the one with the most hot cues, then playlists
            group.sort(key=lambda c: (c.FileSize == os.path.getsize(f), sum(1 for x in c.Cues if x.Kind), n(c)), reverse=True)
            if group[0].FileSize == os.path.getsize(f):
                fixes.append(item(group[0], f, "relocate", str(group[0].ID)))
                target_id, rest = str(group[0].ID), group[1:]
            elif any(n(c) for c in group):
                # another version: added as a new track for the playlist entries to point at
                group.sort(key=n, reverse=True)
                fixes.append(item(group[0], f, "replace", "new:" + f))
                target_id, rest = "new:" + f, group[1:]
            else:
                differs += [item(c, f, "differs", None) for c in group]
                continue
        for c in rest:
            (fixes if n(c) else orphans).append(item(c, f, "repoint", target_id))
    return {"fixes": fixes, "orphans": orphans, "differs": differs, "unfound": unfound}


def apply(db_path, root, exts, ignore_folders=()):
    """Plan again on the database at db_path and apply every fix in one commit (rolled back on any error), then
    rewrite relocated tracks' analysis files (live library only). Read back: every playlist keeps the same entries in
    the same order, each pointing where planned; relocated tracks point at their new files, and added tracks exist.
    Returns {relocated, added, repointed, entries}."""
    from pyrekordbox import MasterDatabase
    from pyrekordbox.masterdb.models import DjmdSongPlaylist
    import rekordbox as L
    snapshot = lambda db: sorted((str(s.PlaylistID), s.TrackNo or 0, str(s.ID), str(s.ContentID)) for s in db.query(DjmdSongPlaylist).all())
    db = MasterDatabase(db_path, unlock=True)
    relocated, moved, added = {}, {}, {}
    try:
        p = plan(db, root, exts, ignore_folders)
        before = snapshot(db)
        cache = {"artist": {}, "album": {}, "genre": {}}
        for f in sorted(p["fixes"], key=lambda f: f["kind"] != "replace"):  # new tracks first: repoints may need them
            if f["kind"] == "relocate":
                sync.relocate_row(db.get_content(ID=f["contentId"]), f["newPath"])
                relocated[f["contentId"]] = f["newPath"]
                continue
            if f["kind"] == "replace":
                added[f["targetId"]] = str(sync.add_file(db, f["newPath"], cache).ID)
            target = added[f["targetId"]] if f["targetId"].startswith("new:") else f["targetId"]
            moved[f["contentId"]] = target
        for s in db.query(DjmdSongPlaylist).filter(DjmdSongPlaylist.ContentID.in_(list(moved))).all():
            s.ContentID = moved[str(s.ContentID)]
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        L.close_db(db)
    db = MasterDatabase(db_path, unlock=True)
    try:
        sync.update_anlz_paths(db, db_path, relocated)
        after = snapshot(db)
        wrong = [cid for cid, path in relocated.items() if sync.norm(db.get_content(ID=cid).FolderPath) != sync.norm(path)]
        wrong += [cid for key, cid in added.items() if sync.norm(db.get_content(ID=cid).FolderPath) != sync.norm(key[4:])]
    finally:
        L.close_db(db)
    want = [(pid, no, sid, moved.get(cid, cid)) for pid, no, sid, cid in before]
    if after != want or wrong:
        raise RuntimeError(f"read-back mismatch: playlists {'changed unexpectedly' if after != want else 'OK'}, "
                           f"{len(wrong)} track(s) not pointing at their new file")
    return {"relocated": len(relocated), "added": len(added), "repointed": len(moved),
            "entries": sum(1 for b, a in zip(before, after) if b != a)}
