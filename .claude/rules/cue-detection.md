---
paths:
  - "engine/cues/**"
---

# Hot cue detection

Read [docs/cue-detection.md](../../docs/cue-detection.md) first.

- All positions are indexes into rekordbox's beat grid until `points.build` turns them into seconds. Phrase beats (PSSI) are 1-based; grid indexes are 0-based.
- The 32-bar mix length is repeated: `MIX_BARS` (`detect.py`), `MIX` in beats (`points.py`), a literal `128` (`plot.py`, before C and after D for E), and the set time rules (`setlist.py`, `playlist.py`, README). Change them together.
- The analysis cache is invalidated by a hash of `detect.py` and `points.py` only. After changing `audio.py`, how phrases are loaded, or `plot.py`, delete `out/cache/cache.json`.
- Thresholds were tuned by ear and there's no automated accuracy test. For a detection change, compare cue positions before and after on the same tracks with a dry run, and report what moved.
