# 🥁 Rekordbox Tools

Automatically set mix-in and mix-out **hot cues** on your tracks in rekordbox. Built for four-on-the-floor dance music with a strong bassline.

Pick one or more playlists and the tool finds where each track's drop comes in and where its bass ends, then writes four hot cues (A–D) per track, snapped to rekordbox's own beat grid.

## ✨ What you get

| Hot cue | Meaning          | Where                                                   |
| ------- | ---------------- | ------------------------------------------------------- |
| A       | Start mixing in  | 32 bars before B                                        |
| B       | Mix-in drop      | First drop (kick and bass back after a gap), bar 33+    |
| C       | Start mixing out | 32 bars before D                                        |
| D       | Mix-out point    | Last phrase start at least 24 bars before the bass ends |

- Cues come in pairs (A+B, C+D). If a point can't be found with confidence, that pair is skipped and its two slots are cleared.
- Cues are unnamed and sit on bar starts.
- Hot cues and hot loops in slots A–D are replaced, including the automatic `1.1Bars` cue rekordbox puts on the first beat. Hot cues E–H and memory cues are left alone.

## ⚙️ How it works

```text
Node CLI (playlist picker)  ⇄  Python worker  →  rekordbox library
                                 ├─ reads playlists, beat grid and phrases (pyrekordbox)
                                 ├─ decodes audio (ffmpeg)
                                 └─ detects kick and bass on every beat (numpy, scipy, librosa)
```

Detection is anchored to rekordbox's beat grid, so the question is never "where is an event?" but "is there a kick on this beat?" and "is there bass between the kicks?". The audio is decoded to mono, band-passed (40–120 Hz for kicks, 40–250 Hz for bass) and turned into an energy envelope. A beat has a kick when the low-band peak at the beat clearly beats the quiet gap later in the same beat. Bass is measured as low-band energy in the gap between kicks, scaled per track.

Bars are then sorted into silence, kick only and kick plus bass (Otsu threshold with hysteresis, so the state doesn't flicker). The mix-in cue goes on the first drop, where kick and bass come back after a gap, at bar 33 or later. The mix-out cue goes on the latest rekordbox phrase start that is at least 24 bars before the bass ends. Both are snapped to bar lines and phrases, the other cue of each pair is placed 32 bars earlier, and any pair below the confidence threshold is dropped.

## 📋 Requirements

| Tool      | Version | 🍎 Mac                                 | 🪟 Windows                             |
| --------- | ------- | -------------------------------------- | -------------------------------------- |
| Node.js   | 18+     | `brew install node`                    | `winget install OpenJS.NodeJS.LTS`     |
| Python    | 3.11    | `brew install python@3.11`             | `winget install Python.Python.3.11`    |
| ffmpeg    | any     | `brew install ffmpeg`                  | `winget install Gyan.FFmpeg`           |
| rekordbox | 7       | [rekordbox.com](https://rekordbox.com) | [rekordbox.com](https://rekordbox.com) |

> ⚠️ **Windows:** the tools above install fine, but the project currently looks for rekordbox in the macOS library folder and a Unix-style `.venv/bin/python`. It has only been run on macOS.

## 📦 Install

```bash
git clone https://github.com/lerouxsteyn/rekordbox.tools.git
cd rekordbox.tools
npm install
python3.11 -m venv .venv
.venv/bin/pip install -r engine/requirements.txt
```

### 🔧 One-time setup

Writing to the library needs to know how rekordbox numbers hot cue slots. In rekordbox, set hot cues A, B, C, D and E (left to right) on any one track, quit rekordbox, then run:

```bash
npm run kinds -- "track title"
```

This and the hot cue colours (below) are saved in `config.json`, which is gitignored because it belongs to your library. On a new machine, run it again.

## 🚀 Usage

> ⚠️ **This replaces existing hot cues in A–D.** Any hot cues already in slots A–D on the tracks you run it on are overwritten, and hand-set ones are lost. You're offered a backup first, but don't point it at your whole library on a first go. **Create a small test playlist** (5–10 tracks you don't mind changing; a playlist only points at tracks, so the cues are written to the real ones), run it on that first, and check the cues in rekordbox before running anything bigger.

```bash
npm start
```

1. Pick your playlists.
2. Choose whether to back up your library (default yes).
3. Pick a mode: **Write to library**, **Dry run** (report only) or **XML** (import by hand).
4. Confirm. Close rekordbox first when writing to the library.

| Flag                  | Does                              |
| --------------------- | --------------------------------- |
| `--playlist "Name"`   | Skip the picker (repeat for more) |
| `--mode db\|dry\|xml` | Skip the mode prompt              |
| `--sample 10`         | Only analyse 10 random tracks     |
| `--yes`               | Skip the confirmation             |

🎨 Cues are written uncoloured. To colour them, colour four hot cues the way you want on one track in rekordbox, quit it, then run `npm run colours -- "track title"`. The colours are saved in `config.json` and used for every later write.

🛟 After you pick playlists, you're asked whether to back up your library to `backup/` (default yes; `--yes` backs up without asking, except on a dry run). With a backup, a database write prints the command to undo it. Try a **dry run** first.

## 🗂️ Project layout

```text
cli/            Node: the menu and prompts (commands/ holds one file per tool)
engine/         Python worker: rekordbox library access, backups, report pages
engine/cues/    the hot cue tool: audio decoding, detection, cue points, writers, calibration
out/            generated: cache/ (library copy, analysis cache, plots) and reports/
config.json     your settings and hot cue calibration (gitignored)
```
