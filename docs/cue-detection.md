# Hot cue detection

Built for four-on-the-floor music, anchored to rekordbox's beat grid.

## Pipeline

1. `audio.decode`: ffmpeg to mono float32 at 22,050 Hz.
2. `detect.analyse`:
   - Align the grid to the audio (offset search, ±80 ms).
   - **Kick per beat**: 40–120 Hz peak at the beat minus the floor later in the beat, above 0.4 × the 80th percentile.
   - **Bass per beat**: 40–250 Hz energy between kicks, scaled per track, then the median per bar.
   - Otsu split of kicked bars into "kick only" and "kick + bass", with hysteresis (on at 50% of the gap, off at 35%). Runs under 8 bars are dropped.
   - `mix_points` picks the two anchors.
3. `points.build`: the five cues, confidence filtering, seconds and bar.beat.

## The two anchors

A bar is "full" when it has a kick and bass of at least 0.7 × the on threshold.

| Anchor | Choice | Confidence |
| --- | --- | --- |
| `mixIn` (cue B) | first drop at bar 33 or later (full bar after a non-full one, then ≥ 75% full over 8 bars), snapped to a phrase within 2 bars | 1.0 on a phrase, 0.8 off |
| | else the first phrase start at bar 33+ that is at least half full | 0.6 |
| `mixOut` (cue D) | latest phrase start at least 24 bars before the last full bar | 1.0 / 0.8 / 0.6 by distance (≤ 32 / ≤ 40 / more bars) |
| | else the last drop that far from the end | 0.6 |

`mixOut` is dropped if its 32-bar lead-in would overlap `mixIn`. Cues A and C sit 32 bars before B and D. Cue E sits 32 bars after D and goes with the mix-out pair; it's left out (with a note) when that is past the end of the beat grid, which doesn't affect the status.

Each anchor's confidence is then capped at the kick confidence (grid agreement and how clearly the kicks stand out; 0.3 at most when the grid looks wrong). On well-gridded tracks the kick confidence is about 0.75–0.95, so the cap rarely bites; on a bad grid it takes both pairs below the default minimum.

`firstKick`, `bassIn` and `bassOut` are also computed. They appear in plots and results but no cue is placed on them.

## Status and what gets written

`ok` means all of A–D (E is optional) and confidence ≥ `cues.minConfidence`. Anything else is `review`, and `review` tracks are **not written** unless `--include-low` is passed. The menu has no equivalent.

## Known gaps

- A track with one good pair is left untouched by default; only `--include-low` writes partial results.
- The fallback placements score 0.6, which passes the default minimum. Raise it to 0.61 to reject them.
- No accuracy test against hand-marked tracks.

## Debugging a track

The HTML report embeds each track's plot (also `out/cache/plots/<contentId>.png`): kick onset, bass per bar and low-band RMS, with phrase lines, `firstKick` (green), `bassIn` (red), `bassOut` (blue) and the cue positions (magenta).
