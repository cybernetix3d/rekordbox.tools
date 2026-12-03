# Architecture

```text
cli/index.mjs ── prompts, tables
      │  JSON lines over stdin/stdout (cli/worker.mjs)
engine/worker.py ── one request at a time
      ├── rekordbox.py   reads (from a copy), analysis files
      ├── sync.py        folders → playlists (plan, apply)
      ├── cues/          decode → detect → points → write / report / plot
      ├── playlist.py    analysis table and report (setlist.py, keys.py)
      ├── health.py      health report
      ├── safety.py      rekordbox running? backups, pruning
      └── pages.py       shared HTML report design
```

The CLI owns interaction and decisions; the engine owns all library, audio and report work.

## Protocol

Request: `{"id": 1, "cmd": "preflight", ...args}`. Reply: `{"id": 1, "ok": true, "result": ...}` or `{"id": 1, "ok": false, "error": "...", "trace": "..."}`. The CLI shows only `error`. (The docstring in `worker.py` mentions progress events; none are sent.)

To call the worker by hand:

```bash
echo '{"id":1,"cmd":"preflight"}' | .venv/bin/python -I engine/worker.py
```

| Command | Does | Changes |
| --- | --- | --- |
| `preflight` | rekordbox running, calibration state, library folder | nothing |
| `list_playlists`, `playlist_tree`, `list_tracks` | library listings | nothing |
| `music_folders` | folder tree of the music folder | nothing |
| `analyse` | detect one track's cues | cache, plot |
| `write_cues` | CSV and report; XML or database by `mode` (`dry`, `xml`, `db`) | `out/`; **library** when `db` |
| `playlist_details` | playlist analysis and HTML report | `out/reports` |
| `health` | health report | `out/reports` |
| `sync_plan` | compare music folder with playlists | nothing |
| `sync_apply` | `target: "rehearsal"` or `"live"` | copy, or **library** |
| `backup` | copy the library folders to `backup/<timestamp>/` | `backup/` |
| `prune_backups` | delete old backups | **deletes** from `backup/` |
| `calibrate_kinds`, `calibrate_colours` | learn from one track | `config.json` |

`write_cues` only knows tracks analysed by the same worker process (`RESULTS` is in memory).

## State on disk

| Path | Holds |
| --- | --- |
| `config.json` | settings (written by Node) and calibration `hotcueKinds`, `hotcueColours` (written by Python) |
| `out/cache/master.copy.db` | the worker's read copy, retaken when the live `master.db` or its `-wal` changes |
| `out/cache/cache.json`, `plots/` | detection results, keyed by detector hash, track, file mtime and beat grid |
| `out/reports/` | CSV, XML and HTML output; never cleaned up |
| `backup/` | library backups |

`rekordboxDir` is read once when the engine imports, so changing it needs a restart.

## Hot cue flags

`--playlist` (repeatable), `--mode db|dry|xml`, `--sample N`, `--seed N` (default 1), `--tracks id,id`, `--include-low` (also write tracks marked "needs review"), `--yes`, `--overwrite`.

## Platform

macOS assumptions: `.venv/bin/python`, `open` for reports, `pgrep` on the app bundle path, `~/Library/...` backup sources, `rsync` in the undo hint.
