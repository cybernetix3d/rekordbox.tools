# The rekordbox library, as this project uses it

None of this is officially documented. It is what the code relies on, through `pyrekordbox` 0.5.0.

## Files

| Path under `rekordboxDir` | Holds |
| --- | --- |
| `master.db` (+ `-wal`, `-shm`) | encrypted SQLite database: collection, playlists, cues |
| `share/<AnalysisDataPath>` `.DAT` | beat grid (`PQTZ`), file path |
| `share/<AnalysisDataPath>` `.EXT` | phrase analysis (`PSSI`) |
| `masterPlaylists6.xml` | playlist index, updated by pyrekordbox on commit |

Backups also take `~/Library/Application Support/Pioneer/rekordbox6` and `rekordboxAgent`.

## Tables and fields

**`DjmdContent`** (tracks): `FolderPath` is the full file path; `BPM` is BPM × 100; `Length` is seconds; `Key.ScaleName` may be Camelot (`8A`) or musical (`Am`); `AnalysisDataPath` is empty until analysed; `rb_local_deleted` marks soft deletes.

**Playlists**: `Attribute` 0 is a playlist, 1 a folder, anything else a smart list. `ParentID` is `"root"` at the top. `"CUE Analysis Playlist"` is rekordbox's own and is hidden everywhere. `DjmdSongPlaylist.TrackNo` is the order and must stay gapless.

`Commnt` is the comment column. Playlist analysis owns it: `"Playlist": 3, "Other": 1`, one intensity rating per playlist name (`comments.py`). Writing a rating drops any other text in it.

**`DjmdCue`**:

| Field | Meaning |
| --- | --- |
| `Kind` | 0 = memory cue; otherwise a hot cue slot number |
| `InMsec` / `OutMsec` | position; `OutMsec` is -1 (or empty) unless it's a loop |
| `InFrame` | seconds × 150 |
| `InMpegFrame` | 0 for most files; about 75 per second for the MP3s where rekordbox fills it |
| `Color`, `ColorTableIndex` | uncoloured is `255` / `0` as this tool writes it |
| `Comment` | cue name; this tool leaves it empty |

## Things that bite

- **Close with `rekordbox.close_db`, never `db.close()` alone.** pyrekordbox's `close()` ends the session but leaves the engine's SQLite connection open, and SQLite shares one write-ahead index per file within a process. A later `copy_db` over the same file (the worker's read copy, a rehearsal copy) was then read through the stale index, so the worker showed the library as it was before a write. The live `master.db` is never copied over, so writes weren't affected.

- **Slot numbers vary.** The `Kind` for slots A–E isn't `1..5` (it may skip 4), so it's learned from the user's library. Database writes refuse until `hotcueKinds` exists. Until then, `hot_cues()` guesses `Kind - 1`.
- **MPEG frames** are checked against one of rekordbox's own cue rows on the same track; if the formula doesn't match, the track is skipped.
- **Cue writes replace** everything in slots A–E (E is cleared when a track gets no cue E), hot cues named by earlier versions of this tool (`OLD_CUE_NAMES`), and any non-loop cue at the same millisecond as a new one. "D12" in the `write_db` docstring is a decision number with no log in this repo.
- **IDs are text.** Some pyrekordbox helpers insert numbers, which breaks the flush; `sync.py` has its own row builders.
- **Relocating** a track updates `FolderPath`, `FileNameL` (and `OrgFolderPath` if it matched) in the database, then the path inside its analysis files after the commit. If the second step fails, the database is already changed: restore the backup.
- **Creating playlists** (`playlists.py`, and sync) uses pyrekordbox's `create_playlist_folder`, `create_playlist` and `add_to_playlist`, then one commit. Names are matched by full path (`folder/name`), so the same name can exist in another folder.
- **Fixing missing files** (`fix.py`) changes only `FolderPath`/`FileNameL` (relocate, as sync does), `DjmdSongPlaylist.ContentID` in place (repoint), or adds a track (replace, as sync does), so playlists keep their length and order.
- **Removing tracks** (`cleanup.py`): rekordbox deletes outright (the library has no soft-deleted rows and no rows left pointing at a deleted track), so this deletes the `DjmdContent` row and its rows in `DjmdCue`, `DjmdMixerParam`, `ContentCue`, `ContentFile`, `DjmdSongHistory` (renumbering the history), `DjmdSongMyTag`, `DjmdSongTagList`, `DjmdSongRelatedTracks` and the censor tables, through `db.delete` so the USNs are kept. Tracks used by `DjmdSongSampler` (rekordbox's built-in sampler sounds) or `DjmdSongHotCueBanklist` are never removed. Analysis files under `share/` stay.
- **Newly added tracks** are unanalysed: no beat grid or key until rekordbox analyses them.
- **XML export** carries tempo and hot cues only, without colours.
