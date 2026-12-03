"""Per-track debug plot (PNG)."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot(path, title, y, grid, phrases, r, sr=22050):
    from cues.detect import bandpass
    times = np.asarray(grid["time"]); d = r["debug"]
    fig, ax = plt.subplots(3, 1, figsize=(16, 8), sharex=True)
    x = np.arange(len(times))
    ax[0].plot(x, np.minimum(d["onset"], 3), lw=.6); ax[0].set_ylabel("kick onset / ref")
    bs = np.array(d["barStart"])
    ax[1].step(bs, d["barRel"], where="post"); ax[1].plot(bs, np.array(d["on"]) * 1.0, "r", lw=.5)
    ax[1].set_ylabel("bass (bars, rel)")
    low = bandpass(y, 40, 250)
    hop = 512; n = len(low) // hop
    e = np.sqrt((low[:n * hop].reshape(n, hop) ** 2).mean(1))
    bt = np.searchsorted(times, np.arange(n) * hop / sr)
    ax[2].plot(bt, e, lw=.4); ax[2].set_ylabel("40-250Hz rms")
    for a in ax:
        for p in phrases: a.axvline(p - 1, c="gray", lw=.4, ls=":")
        for k, c in (("firstKick", "g"), ("bassIn", "r"), ("bassOut", "b")):
            if r[k] is not None: a.axvline(r[k], c=c, lw=.8, ls="--")
        for k in ("mixIn", "mixOut"):  # cues 2 and 4 (solid) and 1 and 3, 32 bars earlier (thin)
            if r.get(k) is not None:
                a.axvline(r[k], c="m", lw=1.6); a.axvline(r[k] - 128, c="m", lw=.8)
        if r.get("mixOut") is not None and r["mixOut"] + 128 < len(times):  # cue 5 (E), 32 bars after 4 (thin)
            a.axvline(r["mixOut"] + 128, c="m", lw=.8)
    fig.suptitle(f"{title}  conf {r['conf']} {r['warnings']}")
    fig.tight_layout(); fig.savefig(path, dpi=70); plt.close(fig)
