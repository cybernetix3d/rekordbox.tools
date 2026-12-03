"""Kick and bassline detection anchored to rekordbox's beat grid."""
import numpy as np
from scipy.signal import butter, sosfiltfilt

SR = 22050


def bandpass(y, lo, hi, sr=SR):
    return sosfiltfilt(butter(4, [lo, hi], btype="band", fs=sr, output="sos"), y)


def _env(y, sr=SR, hop=64):
    """RMS-like envelope, one value per `hop` samples."""
    n = len(y) // hop
    return np.sqrt((y[: n * hop].reshape(n, hop) ** 2).mean(1)), sr / hop


def _slice_mean(cum, fs, t0, t1):
    a = np.clip((np.asarray(t0) * fs).astype(int), 0, len(cum) - 1)
    b = np.clip((np.asarray(t1) * fs).astype(int), 0, len(cum) - 1)
    return (cum[b] - cum[a]) / np.maximum(b - a, 1)


def estimate_offset(kick_env, fs, times):
    """Shift (s) to add to grid times so they line up with kick peaks (checks decode offsets)."""
    best, best_v = 0.0, -1
    mid = times[len(times) // 4: 3 * len(times) // 4]
    for off in np.arange(-0.08, 0.0801, 0.005):
        idx = np.clip(((mid + off) * fs).astype(int), 0, len(kick_env) - 1)
        v = kick_env[idx].mean()
        if v > best_v:
            best, best_v = off, v
    return best


def _step(v, i, n=4):
    """Mean of the n beats from i minus the mean of the n beats before i."""
    return float(v[i:i + n].mean() - v[i - n:i].mean())


def _otsu(x):
    """Threshold that best splits x into two groups (Otsu's method)."""
    xs = np.sort(x)
    best, th = -1.0, float(np.median(xs))
    for c in np.linspace(xs[0], xs[-1], 100)[1:-1]:
        a, b = xs[xs < c], xs[xs >= c]
        if len(a) < 2 or len(b) < 2:
            continue
        v = len(a) * len(b) * (a.mean() - b.mean()) ** 2
        if v > best:
            best, th = v, float(c)
    return th


def analyse(y, grid, phrases, sr=SR):
    times = np.asarray(grid["time"])
    beatpos = np.asarray(grid["beat"])
    nb = len(times)
    warnings = []
    # beat durations (extend last)
    dur = np.diff(times, append=times[-1] + (times[-1] - times[-2]))

    # ---- kick band
    k = bandpass(y, 40, 120)
    kick_env, fs = _env(k)
    off = estimate_offset(kick_env, fs, times)
    t = times + off
    # kick prominence per beat: low-band peak near the beat vs. the quiet gap later in the beat
    mx = lambda t0, t1: np.array([kick_env[max(int(a * fs), 0): max(int(z * fs), 1) + 1].max(initial=0)
                                  for a, z in zip(t0, t1)])
    peak = mx(t - 0.02, t + 0.07)
    cum = np.concatenate([[0], np.cumsum(kick_env)])
    floor = _slice_mean(cum, fs, t + 0.5 * dur, t + 0.95 * dur)
    onset = np.maximum(peak - floor, 0)
    ref = np.percentile(onset, 80)
    has_kick = onset > 0.4 * ref
    # first kick: has kick and >=12 of next 16
    first = None
    for i in range(nb - 16):
        if has_kick[i] and has_kick[i + 1: i + 17].sum() >= 12:
            first = i
            break
    if first is not None:  # a fading-in kick starts earlier than the strict threshold finds
        while first > 0 and onset[first - 1] > 0.2 * ref:
            first -= 1
    else:
        warnings.append("no kick found")
    # grid sanity: fraction of beats with kick in the body of the track
    body = has_kick[first:] if first is not None else has_kick
    kick_ratio = float(body.mean()) if len(body) else 0.0
    if kick_ratio < 0.5:
        warnings.append("grid looks wrong (kicks don't line up)")

    # ---- bass: absolute low-band energy between the kicks (45-95% of each beat), scaled per track.
    # Not divided by the kick peak: bass raises that peak too, so a ratio cancels the very change we look for.
    b_env, fs2 = _env(bandpass(y, 40, 250))
    bcum = np.concatenate([[0], np.cumsum(b_env)])
    late = _slice_mean(bcum, fs2, t + 0.45 * dur, t + 0.95 * dur)
    L = late / max(float(np.percentile(late[has_kick] if has_kick.any() else late, 90)), 1e-9)
    # full-band loudness per beat, for the "quiet bar before the drop" check
    f_env, fs3 = _env(y)
    fcum = np.concatenate([[0], np.cumsum(f_env)])
    F = _slice_mean(fcum, fs3, t, t + dur)
    F = F / max(float(np.percentile(F, 90)), 1e-9)

    # ---- bars (rekordbox's downbeats)
    bar_start = np.where(beatpos == 1)[0]
    bar_start = bar_start[bar_start + 4 <= nb]
    bars = np.array([np.median(L[i:i + 4]) for i in bar_start])
    kicked = np.array([has_kick[i:i + 4].sum() >= 3 for i in bar_start])
    first_bar = int(np.searchsorted(bar_start, first)) if first is not None else 0
    active = np.arange(len(bars))
    active = active[(active >= first_bar) & kicked]
    kb = bars[active]

    # ---- three levels: silence/breakdown, kick only, kick + bass.
    # Split only the bars with a kick. If they split cleanly the kick starts before the bass;
    # if not, the bass plays wherever the kick does ("bass with kick"), which is a result, not "can't tell".
    split, lo_k, hi_k = False, 0.0, 0.0
    if len(kb) >= 8:
        th = _otsu(kb)  # linear, so the split falls between "kick only" and "kick + bass", not at near-silent bars
        lo_k, hi_k = float(np.median(kb[kb < th])) if (kb < th).any() else 0.0, float(np.median(kb[kb >= th]))
        split = (kb < th).sum() >= 4 and lo_k < 0.7 * hi_k
    if not split:
        hi_k = float(np.median(kb)) if len(kb) else 1.0
        lo_k = 0.0
        th = 0.5 * hi_k
    gap = max(hi_k - lo_k, 1e-9)
    # Otsu only forms the two groups; switch on at 50% of the gap between their medians, off at 35%
    th = lo_k + 0.5 * gap
    on_t, off_t = th, lo_k + 0.35 * gap  # hysteresis so the state doesn't flicker
    on = np.zeros(len(bars), bool)
    state = False
    for j, r_ in enumerate(bars):
        if not kicked[j] or j < first_bar:
            state = False
        elif not state and r_ > on_t:
            state = True
        elif state and r_ < off_t:
            state = False
        on[j] = state
    runs = _runs(on)
    merged = []
    for a_, z_ in runs:
        if merged and a_ - merged[-1][1] < 2:
            merged[-1] = (merged[-1][0], z_)
        else:
            merged.append((a_, z_))
    runs = [(a_, z_) for a_, z_ in merged if z_ - a_ >= 8]

    # ---- refine to the beat: sharpest step in bass energy within 2 bars of the bar-level point.
    # A quiet bar right before it (the pre-drop dip) makes the point more certain; beats off the bar line cost a bit.
    on_bar = np.zeros(nb, bool)
    on_bar[bar_start] = True

    def dip_depth(i):
        if i < 12:
            return 0.0
        before = float(np.median(F[i - 12:i - 4]))
        return float(np.clip(1 - F[i - 4:i].min() / max(before, 1e-9), 0, 1)) if before > 0.05 else 0.0

    def refine(c, lo, hi, up, bars_only=False):
        best = (-9.0, c, 0.0, 0.0)
        for i in range(max(lo, 4), min(hi, nb - 4) + 1):
            if bars_only and not on_bar[i]:
                continue
            s = _step(L, i) * (1 if up else -1)
            d = dip_depth(i) if up else 0.0
            score = s + 0.25 * d - (0 if on_bar[i] else 0.15)
            if score > best[0]:
                best = (score, i, s, d)
        return best[1], best[2], best[3]

    bass_in = bass_out = None
    in_step = out_step = dip = 0.0
    same = False
    if runs:
        bi, bo = runs[0][0], runs[-1][1]  # bar indices, bo exclusive
        c_in = int(bar_start[bi])
        if first is not None and c_in - first < 8:
            # bass starts within 2 bars of the kick: a short kick-only lead-in shows up as a clear step
            i_, s_, d_ = refine(c_in, first + 4, c_in + 8, True)
            if s_ >= 0.3:
                bass_in, in_step, dip = i_, s_, d_
            else:
                bass_in, same = first, True
        else:
            bass_in, in_step, dip = refine(c_in, c_in - 8, c_in + 8, True)
        if first is not None:
            bass_in = max(bass_in, first)
            same = same or bass_in == first
        c_out = int(bar_start[bo]) if bo < len(bar_start) else int(bar_start[-1] + 4)
        c_out = min(c_out, nb - 1)
        # bass out goes on the bar line where the outro starts; fills often stop the bass a beat or two early
        bass_out, out_step, _ = refine(c_out, c_out - 8, c_out + 8, False, bars_only=True)
        # phrase snap only when the audio evidence is weak (a clear step is more exact than the phrase grid)
        if not same and in_step < 0.35:
            bass_in = _snap(bass_in, phrases)
            if first is not None:
                bass_in = max(bass_in, first)
        if out_step < 0.35:
            bass_out = _snap(bass_out, phrases)
    else:
        warnings.append("no sustained bassline found")
    rel = bars / max(on_t, 1e-9)

    # ---- confidence per cue point (0-1), from measured evidence
    # kick: grid agreement + how clearly the first 16 kicks stand out from the quiet gaps
    if first is not None:
        stand = float(np.clip(np.median(onset[first:first + 16]) / (0.8 * ref + 1e-12), 0, 1))
        kick_conf = 0.6 * min(1.0, kick_ratio / 0.85) + 0.4 * stand
        if "grid looks wrong" in " ".join(warnings):
            kick_conf = min(kick_conf, 0.3)
    else:
        kick_conf = 0.0
    # how clearly the bars with a kick fall on one side of the threshold
    clarity = float(np.mean(np.abs(kb - th) > 0.15 * gap)) if len(kb) else 0.0
    # bass in: size of the step (full marks at 0.6), plus a bonus for a quiet bar before it.
    # A slow filter fade-in has a small step and comes out low on its own.
    if bass_in is None:
        in_conf = 0.0
    elif same:
        # evidence the bass rides with the kick: the low band empties when the kick stops (intro, breakdowns)
        nk = bars[(~kicked) & (np.arange(len(bars)) >= first_bar)]
        nk = nk if len(nk) else bars[~kicked]
        in_conf = float(np.clip(1 - np.median(nk) / max(hi_k, 1e-9), 0, 1)) if len(nk) else 0.5
    else:
        in_conf = float(np.clip(in_step / 0.6, 0, 1) * (0.85 + 0.15 * min(dip / 0.5, 1)) * (0.5 + 0.5 * clarity))
    out_conf = 0.0 if bass_out is None else float(np.clip(out_step / 0.6, 0, 1) * (0.5 + 0.5 * clarity))
    mix_in, mix_out, mi_conf, mo_conf = mix_points(bars, kicked, on_t, bar_start, phrases)
    if kick_conf == 0.0:
        in_conf = out_conf = mi_conf = mo_conf = 0.0
    conf = {"kick": kick_conf, "bassIn": in_conf, "bassOut": out_conf, "mixIn": mi_conf, "mixOut": mo_conf}
    return {
        "firstKick": None if first is None else int(first),
        "bassIn": None if bass_in is None else int(bass_in),
        "bassOut": None if bass_out is None else int(bass_out),
        "mixIn": mix_in, "mixOut": mix_out,
        "conf": {k: round(float(v), 2) for k, v in conf.items()}, "warnings": warnings,
        "offset": float(off),
        "debug": {"onset": (onset / (ref + 1e-12)).round(3).tolist(),
                  "barStart": bar_start.tolist(), "barRel": rel.round(3).tolist(),
                  "on": on.tolist(), "runs": runs,
                  "split": bool(split), "levels": [round(lo_k, 3), round(hi_k, 3)],
                  "inStep": round(in_step, 3), "outStep": round(out_step, 3), "dip": round(dip, 3)},
    }


MIX_BARS = 32      # cue 1 -> 2 and cue 3 -> 4 (the Truth playlist uses 32 bars on every track)
OUT_BEFORE_END = 24  # cue 4 sits at least this many bars before the full bass ends


def mix_points(bars, kicked, on_t, bar_start, phrases):
    """The two points the Truth playlist is built on, as grid indices, with a 0-1 confidence each.

    - mixIn (cue 2): the first "drop" at bar 33 or later (so cue 1, 32 bars earlier, is inside the track):
      full kick + bass coming back after at least one bar without it, snapped to a rekordbox phrase within 2 bars.
    - mixOut (cue 4): the latest phrase start at least 24 bars before the full bass ends.
    Measured on the Truth playlist (23 tracks with audio): cue 2 exact on 13, cue 4 exact on 15 (21 within a phrase).
    """
    full = kicked & (bars >= 0.7 * on_t)
    if not full.any():
        return None, None, 0.0, 0.0
    starts = set(bar_start.tolist())
    ph = sorted({int(np.searchsorted(bar_start, p - 1)) for p in phrases if (p - 1) in starts})
    drops = [j for j in range(1, len(full)) if full[j] and not full[j - 1] and full[j:j + 8].mean() >= 0.75]
    snap = lambda j: min([p for p in ph if abs(p - j) <= 2] or [j], key=lambda p: abs(p - j))

    mi, mi_c = None, 0.0
    c = [j for j in drops if j >= MIX_BARS]
    if c:
        mi = snap(c[0]); mi_c = 1.0 if mi in ph else 0.8
    else:
        c = [p for p in ph if p >= MIX_BARS and full[p:p + 8].mean() >= 0.5]
        if c:
            mi, mi_c = c[0], 0.6

    last = int(np.where(full)[0].max())
    mo, mo_c = None, 0.0
    c = [p for p in ph if last + 1 - p >= OUT_BEFORE_END]
    if c:
        mo = c[-1]; gap = last + 1 - mo
        mo_c = 1.0 if gap <= 32 else 0.8 if gap <= 40 else 0.6
    else:
        c = [j for j in drops if last + 1 - j >= OUT_BEFORE_END]
        if c:
            mo, mo_c = c[-1], 0.6
    if mi is not None and mo is not None and mo - MIX_BARS < mi:
        mo, mo_c = None, 0.0  # outro window would overlap the mix-in: the track is too short for both
    to_idx = lambda j: None if j is None else int(bar_start[j])
    return to_idx(mi), to_idx(mo), mi_c, mo_c


def _runs(mask):
    out, a = [], None
    for i, v in enumerate(mask):
        if v and a is None:
            a = i
        if not v and a is not None:
            out.append((a, i)); a = None
    if a is not None:
        out.append((a, len(mask)))
    return out


def _snap(beat_idx, phrases):
    """Snap to the nearest rekordbox phrase boundary (PSSI beats are 1-based) within 2 bars (8 beats)."""
    cands = [p - 1 for p in phrases if abs((p - 1) - beat_idx) <= 8]
    if cands:
        return int(min(cands, key=lambda c: abs(c - beat_idx)))
    return int(beat_idx)
