"""Intensity features of one track: how pronounced the kick and hi-hats are, how busy the percussion is, how much
melody there is and how much the bassline rolls. Raw numbers only; setlist.rate turns a playlist's worth into 1-5.

Everything is measured on rekordbox's beat grid, in the track's main section only (bars with both kick and bass), so
long intros and breakdowns don't make a track look softer. Levels are relative to the track's own loudness in that
section, so a loud master doesn't count as more intense. See docs/intensity.md.
"""
import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import stft

from cues.detect import _env, _otsu, bandpass, estimate_offset

SR = 44100   # hi-hats live above the 11 kHz that the cue detector's 22,050 Hz keeps
HOP = 256    # envelope step: about 5.8 ms
MELODY_SECONDS = 60  # of main section fed to the harmonic/percussive split (the slow part)


def _at(env, fs, t):
    return np.clip((np.asarray(t) * fs).astype(int), 0, len(env) - 1)


def _window_max(env, fs, t0, t1):
    a, b = _at(env, fs, t0), np.maximum(_at(env, fs, t1), _at(env, fs, t0) + 1)
    return np.array([env[i:j].max() for i, j in zip(a, b)])


def _window_min(env, fs, t0, t1):
    a, b = _at(env, fs, t0), np.maximum(_at(env, fs, t1), _at(env, fs, t0) + 1)
    return np.array([env[i:j].min() for i, j in zip(a, b)])


def _window_mean(env, fs, t0, t1):
    a, b = _at(env, fs, t0), np.maximum(_at(env, fs, t1), _at(env, fs, t0) + 1)
    return np.array([env[i:j].mean() for i, j in zip(a, b)])


def _onsets(env):
    """Positive change of the log envelope: large where something starts."""
    d = np.diff(np.log(env + 1e-6), prepend=np.log(env[0] + 1e-6))
    return np.maximum(d, 0)


def features(y, grid, sr=SR):
    """{kick, hats, perc, melody, roll, mainBars} for decoded mono audio and its rekordbox beat grid, or None when
    the grid is too short to judge."""
    times = np.asarray(grid["time"], float)
    if len(times) < 64:
        return None
    beat = np.diff(times, append=times[-1] + np.median(np.diff(times)))
    ek, fs = _env(bandpass(y, 40, 120, sr), sr, HOP)
    times = times + estimate_offset(ek, fs, times)

    # main section: bars whose kick (peak on the beat over the floor after it) and bass (between kicks) are both up
    k_peak = _window_max(ek, fs, times - 0.01, times + 0.06)
    k_floor = _window_mean(ek, fs, times + 0.4 * beat, times + 0.9 * beat)
    eb, _ = _env(bandpass(y, 50, 200, sr), sr, HOP)  # bass between kicks, for finding the main section
    bass = _window_mean(eb, fs, times + 0.2 * beat, times + 0.95 * beat)
    nbar = len(times) // 4
    kick_bar = np.maximum(k_peak - k_floor, 0)[: nbar * 4].reshape(nbar, 4).mean(1)
    bass_bar = bass[: nbar * 4].reshape(nbar, 4).mean(1)
    strength = kick_bar / (kick_bar.max() + 1e-9) * bass_bar / (bass_bar.max() + 1e-9)
    main = strength >= _otsu(strength) if nbar >= 16 else np.ones(nbar, bool)
    if main.sum() < 8:
        main = strength >= np.median(strength)
    beats = np.repeat(main, 4)
    beats = np.concatenate([beats, np.zeros(len(times) - len(beats), bool)])
    t, bt = times[beats], beat[beats]

    # loudness of the main section, the yardstick for every level below
    ea, _ = _env(y, sr, HOP)
    ref = float(np.sqrt(np.mean(_window_mean(ea ** 2, fs, t, t + bt)))) + 1e-9

    kick = float(np.median(np.maximum(k_peak - k_floor, 0)[beats])) / ref

    # hi-hats: how far the top end swings inside each beat; crisp, loud hats swing a lot, a quiet or smeared top end little
    eh, _ = _env(bandpass(y, 6000, min(16000, sr / 2 - 500), sr), sr, HOP)
    hats = float(np.median(_window_max(eh, fs, t, t + bt) - _window_min(eh, fs, t, t + bt))) / ref

    # percussion: share of 16th-note slots with a clear hit in the 2-8 kHz band
    op = _onsets(_env(bandpass(y, 2000, 8000, sr), sr, HOP)[0])
    slots = (t[:, None] + bt[:, None] * np.arange(4) / 4).ravel()
    hit = _window_max(op, fs, slots - 0.02, slots + 0.02)
    perc = float((hit > 0.35 * np.percentile(hit, 95)).mean())

    # rolling bass: notes on the three 16ths between kicks, per beat (rolling ~3, offbeat ~1, held or none ~0). A note
    # is a bass (60-250 Hz) peak just after the 16th that stands clearly above the dip just before it; a kick's tail
    # only decays, so it doesn't count
    er, _ = _env(bandpass(y, 60, 250, sr), sr, HOP)
    er = np.convolve(er, np.ones(5) / 5, "same")  # ~29 ms: smooth out the bass waves themselves (a 60 Hz cycle is 17 ms)
    notes = []
    for k in (1, 2, 3):
        st = t + bt * k / 4
        peak = _window_max(er, fs, st, st + bt / 8)
        dip = _window_min(er, fs, st - bt / 8, st + 0.01)
        notes.append((peak - dip) / (peak + 1e-9) > 0.35)
    roll = float(np.mean(np.sum(notes, 0)))

    melody = _melody(y, sr, t, bt)
    return {"kick": round(kick, 4), "hats": round(hats, 4), "perc": round(perc, 4), "melody": round(melody, 4),
            "roll": round(roll, 4), "mainBars": int(main.sum())}


def _melody(y, sr, t, bt):
    """Harmonic share of the 200 Hz-4 kHz energy: sustained, pitched sound (pads, leads, chords) against short hits,
    split by median filtering the spectrogram along time (harmonic) and frequency (percussive)."""
    # up to MELODY_SECONDS of the main section, from its middle, at 22,050 Hz
    seg = np.concatenate([y[int(a * sr): int((a + b) * sr)] for a, b in zip(t, bt)])
    n = MELODY_SECONDS * sr
    if len(seg) > n:
        seg = seg[(len(seg) - n) // 2: (len(seg) + n) // 2]
    seg = seg[::2]
    f, _, z = stft(seg, fs=sr / 2, nperseg=2048, noverlap=2048 - 512)
    m = np.abs(z[(f >= 200) & (f <= 4000)])
    h = median_filter(m, size=(1, 17))
    p = median_filter(m, size=(17, 1))
    mask = h ** 2 / (h ** 2 + p ** 2 + 1e-12)
    e = m ** 2
    return float((mask * e).sum() / (e.sum() + 1e-12))
