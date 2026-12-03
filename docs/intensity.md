# Intensity and the suggested order

When the user chooses to (the CLI asks; `rateIntensity: false` skips it), playlist analysis rates each track's intensity from 1 (soft, melodic) to 5 (banging) and orders the playlist along an arc. Features are in `engine/intensity.py`; rating and ordering are pure maths in `engine/setlist.py`, covered by `npm test`.

## Features (`intensity.features`)

The audio is decoded at 44,100 Hz (the cue detector's 22,050 Hz cuts the hi-hats off at 11 kHz) and measured on rekordbox's beat grid, after the same offset search as cue detection.

**Main section.** Per bar: kick (40–120 Hz peak on the beat over the floor after it) × bass (50–200 Hz between kicks), each scaled to its maximum. An Otsu split keeps the strong bars; if fewer than 8 survive, the bars above the median are kept. Everything below is measured on those bars only.

**Loudness.** Levels are divided by the RMS of the main section, so mastering loudness doesn't count.

| Feature | Measure | Typical range |
| --- | --- | --- |
| `kick` | median over beats of (kick peak − floor), relative to loudness | 0.5–1.9 |
| `hats` | median over beats of the swing (max − min) of the 6–16 kHz envelope within the beat, relative to loudness | 0.25–0.65 |
| `perc` | share of 16th slots with a 2–8 kHz onset above 35% of the track's 95th percentile | 0.15–0.55 |
| `melody` | harmonic share of 200 Hz–4 kHz energy: an STFT of up to 60 s of the main section, split by median filters along time (harmonic) and frequency (percussive) | 0.33–0.67 |
| `roll` | bass notes per beat on the three 16ths between kicks: a 60–250 Hz peak (envelope smoothed over ~29 ms) at least 35% above the dip before it | 0.8–3 |

The ranges are from two playlists (melodic techno, psy/prog) and are only a guide. Rating is by rank, so they don't need to be calibrated.

Results are cached in `out/cache/intensity.json`, keyed by a hash of `intensity.py`, the track, its file mtime and its beat grid. About 4 s a track uncached.

## Rating (`setlist.rate`)

1. Per category (the five features, plus BPM), the track's rank in the playlist maps to 1–5 (ties share a rank; melody is inverted).
2. Weighted average with `WEIGHTS`: 1.0 each, 0.5 for BPM.
3. The playlist's 5th–95th percentile of the averages is stretched to 1–5 and clipped. This gives `intensityRaw` (2 decimals) and `intensity` (rounded).

At least 3 rated tracks are needed. If all tracks score the same, all get 3.

## Order (`setlist.suggest_order`)

- **Targets.** `arc` is the ideal: `ARC` (1 → 5 → 3), peaking at `ARC_PEAK` (0.75). `targets` turns it into one of the playlist's own `intensityRaw` per position. Positions after the peak go first, each taking the remaining rating nearest the arc there, so the set ends near 3 whatever the spread. The climb then gets the rest, softest first. A playlist of mostly soft tracks therefore gets a long warm-up, not a soft ending. The report draws the ideal arc dashed under the order.
- **Cost.** `W_INT·|intensity − target|` per position, plus between neighbours `W_KEY·key_cost` (0 when the keys mix, 0.5 when a key is unknown, 1 for a clash) and `W_BPM·jump% / 4`. Weights are 1.0, 0.6 and 0.3. Each track that would be the 4th or later in a row in the same key (`MAX_SAME_KEY`) adds `W_RUN` (0.8), so the order steps to a neighbouring key (which costs nothing) when one is close in intensity. Unknown keys never count as a run. `harmonic_order`, used without intensity, has no run limit.
- **Search.** Greedy fill, then pairwise swaps that lower the total, until none does (at most 50 passes).
- **Unrated tracks** are left out and returned as `unrated`. With fewer than 3 rated tracks, `harmonic_order` (the old keys-then-BPM greedy) is used. When intensity isn't rated at all, `playlist.details` calls `harmonic_order` directly and, as before, only suggests it when it differs from the playlist order.

## Where it runs

- Playlist analysis rates one playlist (`playlist.details`), for its report and suggested order.
- Analyse intensity (`cli/commands/intensity.mjs`) rates several playlists (`playlist.intensity_only`, the `playlist_intensity` worker command), without a report.

Both use `playlist.rate`.

## Ratings in rekordbox comments (`comments.py`)

The CLI asks before the analysis whether to write the ratings. A comment holds one rating per playlist name, `"Psytech": 3, "Psytrance": 1`; `parse` reads them, ignoring any other text, and `merged` keeps the ratings already there and drops the rest. In `playlist.details`, a track that already has a rating for this playlist (`tag_name`) keeps it. Its features are taken from the cache only (`compute=False`), never analysed, and if the cached score doesn't round to the written rating, the written number is used as `intensityRaw`. The other tracks are rated as usual and returned in `toWrite`. `comments.write` never overwrites an existing rating for the playlist.

Ratings are relative to the playlist at the time they were written. If tracks are added later, only the new ones are rated, against the features of whichever tracks are in the cache.

## Saving the order

`playlists.create(db_path, folder, name, content_ids)` creates any missing folders along `folder`, then the playlist, in one commit, and reads it back. `playlists.check` gives the reason a name can't be used (taken in that folder, empty, contains `/`, or the folder path runs through a playlist). The CLI rehearses on `out/cache/rehearsal.db`, then writes live.

## Known gaps

- Weights are guesses, and there's no accuracy test against hand-rated tracks. The planned next step is fitting `WEIGHTS` to your own ratings (least squares on the category scores).
- Pads and long reverbs count as melody; a very dense hi-hat pattern can look less "swingy" than a sparse loud one.
- `roll` counts any bass note on a 16th, so a busy synth bass and a rolling sub look alike.
- Changing `audio.py` doesn't invalidate the intensity cache: delete `out/cache/intensity.json`.
