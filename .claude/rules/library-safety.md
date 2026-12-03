---
paths:
  - "engine/**"
  - "cli/**"
---

# Writing to the rekordbox library

## Invariants every write path keeps

1. rekordbox is closed (`safety.rekordbox_running()` in the worker, `waitForRekordboxClosed` in the CLI).
2. A backup is offered first (`offerBackup`, which follows the `backupBeforeWrite` setting).
3. One commit per operation, with rollback on any exception.
4. The result is read back from the written file and compared; a mismatch raises.
5. After a write, the CLI prints the backup path and the undo command.

Sync also rehearses on `out/cache/rehearsal.db` before the live write. A new write path keeps all five, and rehearses too if it changes more than cue rows.

## Reading

Read from a copy (`rekordbox.copy_db()` / `rekordbox.open_db()`), never from the live `master.db`. A caller that needs its own copy while the worker is running passes its own file name, as `calibrate.py` does.

## Trying a write safely

Copy the library into the scratchpad or `out/cache/`, then pass that path:

```python
path = rekordbox.copy_db("scratch.db")
write.write_db(tracks, db_path=path)   # engine/cues/write.py
sync.apply(path, root, exts, sync_folder, ignore, paths, remove, relocate, skip)
playlists.create(path, folder, name, content_ids)
comments.write(path, playlist_name, {content_id: rating})
fix.apply(path, music_folder, exts, ignore_folders)
cleanup.apply(path)
```

- Always pass the path. All of these, or their worker commands, can target the live library.
- pyrekordbox refuses to commit while rekordbox is running, copies included.
- A copy has no `share/` folder beside it, so relocated tracks' analysis files aren't rewritten. That part can't be rehearsed.
- Analysis files are read from the live `share/` folder (`rekordbox.RB_DIR`), whichever database is open.
