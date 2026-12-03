"""Playlist analysis: per track BPM, key, length, cues and intensity, the flow between tracks, a suggested order and the set time."""
from html import escape as esc
from pathlib import Path

import comments, keys, pages, setlist
import rekordbox as L


def mmss(s):
    s = round(s or 0)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# intensity pill colours, 1 (soft, cool) to 5 (banging, hot), with readable text on each
INT_COLOURS = {1: ("#3d7fc4", "#fff"), 2: ("#3aa39a", "#fff"), 3: ("#e3b43c", "#111"), 4: ("#ea7f36", "#111"), 5: ("#d4433b", "#fff")}
CATEGORIES = [("kick", "Kick"), ("hats", "Hi-hats"), ("perc", "Percussion"), ("melody", "Less melody"), ("roll", "Rolling bass"), ("bpm", "BPM")]


def details(db, playlist_id, last_end="D", max_jump_pct=4, intensity_of=None, tag_name=None):
    """intensity_of(contentId, compute) -> {features} or {skipped: reason}; compute=False only looks in the cache.
    Without it (the user chose not to rate intensity) nothing is rated and the suggested order is
    setlist.harmonic_order, shown only when it differs from the playlist.
    tag_name: the playlist's name in the comments. A track whose comment already rates it for this playlist keeps
    that rating and isn't analysed; the others are rated and listed in toWrite."""
    tracks = L.playlist_tracks(db, playlist_id)
    for t in tracks:
        hot = {c["slot"]: c["ms"] / 1000 for c in t["existingCues"] if not c["loop"] and c["slot"] <= 3}
        t["cues"] = {"ABCD"[i]: hot.get(i) for i in range(4)}
        t["hasCues"] = setlist.has_cues(t)
        t["musical"] = keys.musical(t["camelot"])
        t["keyColour"], t["keyText"] = keys.colour(t["camelot"]), keys.text_colour(t["camelot"])
    avg = setlist.average_bpm(tracks)
    st = setlist.set_time(tracks, avg, last_end)
    fl = setlist.flow(tracks, max_jump_pct)
    for i, t in enumerate(tracks):
        t["flow"] = fl[i]
        if st:
            t["setMixIn"], t["setDrop"], t["setOut"] = (st["tracks"][i][k] for k in ("mixIn", "drop", "out"))
    base = {"tracks": tracks, "avgBpm": avg, "totalLength": sum(t["length"] for t in tracks),
            "setTime": st and st["total"], "lastTrackEnd": last_end, "missingCues": [i for i, t in enumerate(tracks) if not t["hasCues"]],
            "rated": intensity_of is not None, "byIntensity": False, "arc": None, "unrated": [], "toWrite": {},
            "maxJumpPct": max_jump_pct, "clashes": sum(1 for f in fl if f and (f["keyClash"] or f["bpmJump"]))}
    if intensity_of is None:
        for t in tracks:
            t["intensity"] = t["intensityRaw"] = t["scores"] = None
        order = setlist.harmonic_order(tracks)
        return {**base, "suggestedOrder": order if order != list(range(len(tracks))) else None}
    to_write = rate(tracks, intensity_of, tag_name)
    sg = setlist.suggest_order(tracks)
    order = sg["order"]
    rated = sum(t["intensityRaw"] is not None for t in tracks)
    arc = setlist.arc(len(order), *setlist.ARC) if rated >= 3 else None  # the ideal 1 -> 5 -> 3, drawn under the order
    return {**base, "suggestedOrder": order if len(order) > 1 else None, "byIntensity": arc is not None, "arc": arc,
            "unrated": sg["unrated"], "toWrite": to_write}


def rate(tracks, intensity_of, tag_name=None):
    """Rate a playlist's tracks in place (intensity, intensityRaw, scores, writtenIntensity, unratedReason).
    intensity_of(contentId, compute) -> {features} or {skipped: reason}; compute=False only looks in the cache.
    A track whose comment already rates it for tag_name keeps that rating and isn't analysed.
    Returns {contentId: 1-5} for the rated tracks that don't have it in their comment yet."""
    for t in tracks:
        t["writtenIntensity"] = t["intensityTags"].get(tag_name) if tag_name else None
        r = intensity_of(t["contentId"], t["writtenIntensity"] is None)
        t["features"], t["unratedReason"] = r.get("features"), r.get("skipped")
    setlist.rate(tracks)
    for t in tracks:
        if t["writtenIntensity"] is not None:  # the comment's rating stands; its parts only if the cache had them
            t["intensity"], t["unratedReason"] = t["writtenIntensity"], None
            if t["intensityRaw"] is None or round(t["intensityRaw"]) != t["writtenIntensity"]:
                t["intensityRaw"], t["scores"] = float(t["writtenIntensity"]), None
        elif t["intensity"] is None and not t["unratedReason"]:
            t["unratedReason"] = "too few tracks to compare"
    return {t["contentId"]: t["intensity"] for t in tracks if t["intensity"] is not None and t["writtenIntensity"] is None}


def intensity_only(db, playlist_id, intensity_of, tag_name):
    """One playlist's intensity ratings, for the Analyse intensity tool: {tracks, toWrite}."""
    tracks = L.playlist_tracks(db, playlist_id)
    to_write = rate(tracks, intensity_of, tag_name)
    keep = ("contentId", "artist", "title", "bpm", "camelot", "intensity", "intensityRaw", "scores", "writtenIntensity", "unratedReason")
    return {"tracks": [{k: t[k] for k in keep} for t in tracks], "toWrite": to_write}


def track_cell(t):
    """Artist and title, with a play/pause button that previews the file from its drop (hot cue B), or from a third
    of the way in without one. The browser plays the file straight from disk (Chrome can't play AIFF; Safari can)."""
    name = f'<div><b>{esc(t["artist"])}</b><span class=sub>{esc(t["title"] or "")}</span></div>'
    if not t.get("exists") or not t.get("path"):
        return f'<div class=trk><span class=play-gap></span>{name}</div>'
    start = t["cues"].get("B") if t["cues"].get("B") is not None else (t["length"] or 0) / 3
    return (f'<div class=trk><button class=play type=button data-src="{esc(Path(t["path"]).as_uri())}#t={start:.1f}" '
            f'aria-label="Preview" title="Preview from {"the drop (B)" if t["cues"].get("B") is not None else "a third of the way in"}">'
            f'<span>▶</span></button>{name}</div>')


def int_pill(t):
    """Intensity as a coloured 1-5 pill; the tooltip has the unrounded score and each category's score."""
    if t.get("intensity") is None:
        return '<span class="muted small">–</span>'
    bg, fg = INT_COLOURS[t["intensity"]]
    if t.get("scores"):
        tip = f'Intensity {t["intensityRaw"]:.2f}&#10;' + "&#10;".join(f'{label}: {t["scores"][k]:.1f}' for k, label in CATEGORIES)
    else:
        tip = f'Intensity {t["intensity"]}, from the rekordbox comment'
    if t.get("writtenIntensity") is not None and t.get("scores"):
        tip += "&#10;(from the rekordbox comment)"
    return f'<span class=key style="background:{bg};color:{fg}" title="{tip}">{t["intensity"]}</span>'


def curve(d):
    """The suggested order's intensity (dots and line) over the ideal 1 -> 5 -> 3 arc (dashed)."""
    tr, order, arc = d["tracks"], d["suggestedOrder"], d["arc"]
    n, w, h, pad = len(order), 1000, 120, 10
    x = lambda p: pad + (w - 2 * pad) * (p / (n - 1) if n > 1 else 0)
    y = lambda v: h - pad - (h - 2 * pad) * (v - 1) / 4
    line = lambda vs: " ".join(f"{x(p):.1f},{y(v):.1f}" for p, v in enumerate(vs))
    vals = [tr[i]["intensityRaw"] for i in order]
    grid = "".join(f'<line x1=0 x2={w} y1={y(v):.1f} y2={y(v):.1f} stroke="var(--line)"/>'
                   f'<text x=0 y={y(v) - 2:.1f} font-size=10 fill="var(--text-2)">{v}</text>' for v in range(1, 6))
    dots = "".join(f'<circle cx={x(p):.1f} cy={y(v):.1f} r=4 fill="{INT_COLOURS[tr[i]["intensity"]][0]}"><title>{p + 1}. '
                   f'{esc(tr[i]["title"] or "")} · {v:.2f}</title></circle>' for p, (i, v) in enumerate(zip(order, vals)))
    return (f'<svg viewBox="0 0 {w} {h}" width=100% height={h} preserveAspectRatio=none style="display:block;margin:8px 0 4px">{grid}'
            f'<polyline points="{line(arc)}" fill=none stroke="var(--text-2)" stroke-dasharray="4 4" vector-effect=non-scaling-stroke/>'
            f'<polyline points="{line(vals)}" fill=none stroke="var(--accent)" stroke-width=2 vector-effect=non-scaling-stroke/>{dots}</svg>')


def html(path, name, d, notation="camelot"):
    tr = d["tracks"]
    key = lambda t: (t["musical"] if notation == "musical" else t["camelot"]) or "?"
    pill = lambda t: pages.key_pill(key(t), t["keyColour"], t["keyText"])
    has_set = d["setTime"] is not None

    tiles = [pages.tile(len(tr), "Tracks"), pages.tile(mmss(d["totalLength"]), "Total length"),
             pages.tile(d["avgBpm"] or "–", "Average BPM")]
    if has_set:
        tiles.append(pages.tile(mmss(d["setTime"]), f'Estimated set time at {d["avgBpm"]} BPM', "good"))
    else:
        tiles.append(pages.tile(f'{len(tr) - len(d["missingCues"])}/{len(tr)}', "Tracks with hot cues A–D (set time needs all)", "warning"))
    tiles.append(pages.tile(d["clashes"], "Transitions flagged", "serious" if d["clashes"] else "good"))

    rows = []
    for i, t in enumerate(tr):
        f = t["flow"] or {}
        flow = (pages.badge("Key clash", "serious") if f.get("keyClash") else "") + \
               (pages.badge(f'BPM {"+" if t["bpm"] >= tr[i - 1]["bpm"] else "−"}{f["bpmJumpPct"]}%', "warning") if f.get("bpmJump") else "")
        if i and not flow:
            flow = pages.badge("Smooth", "good")
        cues = pages.badge("A–D", "good") if t["hasCues"] else pages.badge(
            "Missing " + "".join(k for k in "ABCD" if t["cues"][k] is None), "warning")
        rows.append(f'<tr><td class="num muted">{i + 1}</td><td>{track_cell(t)}</td>'
                    + (f'<td class=num>{int_pill(t)}</td>' if d["rated"] else "") + f'<td class=num>{t["bpm"]:.1f}</td><td>{pill(t)}</td><td class=num>{mmss(t["length"])}</td><td>{cues}</td>'
                    + (f'<td class=num>{mmss(t["setMixIn"])}</td>' if has_set else "") + f'<td>{flow}</td></tr>')
    table = (f'<section class=card><div class=head><h2 class=grow>Tracks</h2><span class="muted small">in playlist order</span></div>'
             f'<div class=body><table><thead><tr><th class=num>#</th><th>Track</th>{"<th class=num>Intensity</th>" if d["rated"] else ""}<th class=num>BPM</th><th>Key</th>'
             f'<th class=num>Length</th><th>Hot cues</th>{"<th class=num>In at</th>" if has_set else ""}<th>Flow from previous</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div></section>')

    timeline = ""
    if has_set:
        total = d["setTime"]
        ticks = "".join(f'<span style="left:{m * 60 / total * 100:.3f}%">{m // 60}:{m % 60:02d}</span>'
                        for m in range(0, int(total // 60) + 1, max(5, int(total // 60 // 8) // 5 * 5 or 5)))
        bars = "".join(
            f'<div class=tl-row><div class=tl-label>{i + 1}. {esc(t["title"])}</div><div class=tl-track>'
            f'<div class=tl-bar style="left:{t["setMixIn"] / total * 100:.3f}%;width:{(t["setOut"] - t["setMixIn"]) / total * 100:.3f}%;'
            f'background:{t["keyColour"] or "var(--neutral)"}" title="{esc(t["artist"])} – {esc(t["title"])}&#10;in {mmss(t["setMixIn"])} · drop {mmss(t["setDrop"])} · out {mmss(t["setOut"])}"></div>'
            f'</div></div>' for i, t in enumerate(tr))
        timeline = (f'<section class=card><div class=head><h2 class=grow>Set timeline</h2><span class="muted small">each bar runs from '
                    f'mixing in (A) to mixed out (D{", or the end of the last track" if d["lastTrackEnd"] == "end" else ""}); '
                    f'overlaps are the 32-bar mixes</span></div><div class=body><div class=tl>{bars}'
                    f'<div class=tl-row><div></div><div class=tl-axis>{ticks}</div></div></div></div></section>')

    order = ""
    if d["suggestedOrder"]:
        items = []
        for n, i in enumerate(d["suggestedOrder"]):
            t = tr[i]
            prev = tr[d["suggestedOrder"][n - 1]] if n else None
            ok = ""
            if prev:
                ok = pages.badge("Harmonic", "good") if keys.compatible(prev["camelot"], t["camelot"]) else pages.badge("Key clash", "serious")
                jump = abs(t["bpm"] - prev["bpm"]) / prev["bpm"] * 100 if prev["bpm"] and t["bpm"] else 0
                if jump > d["maxJumpPct"]:
                    ok += pages.badge(f'BPM {"+" if t["bpm"] >= prev["bpm"] else "−"}{jump:.1f}%', "warning")
            items.append(f'<tr><td class="num muted">{n + 1}</td><td>{track_cell(t)}</td>'
                         + (f'<td class=num>{int_pill(t)}</td>' if d["byIntensity"] else "")
                         + f'<td class=num>{t["bpm"]:.1f}</td><td>{pill(t)}</td><td>{ok}</td><td class="num muted small">was #{i + 1}</td></tr>')
        how_order = ("builds from 1 to 5 three quarters of the way through, then eases back to about 3; keys kept harmonic "
                     "and BPM jumps small along the way" if d["byIntensity"] else "harmonically compatible first, then the closest BPM")
        unrated = ""
        if d["unrated"]:
            unrated = ('<p class="muted small" style="margin-top:12px"><b>Left out (no intensity rating):</b> '
                       + " · ".join(f'{esc(tr[i]["artist"])} – {esc(tr[i]["title"])} ({esc(tr[i]["unratedReason"] or "?")})' for i in d["unrated"]) + "</p>")
        order = (f'<section class=card><div class=head><h2 class=grow>Suggested order</h2><span class="muted small">{how_order}</span></div>'
                 f'<div class=body>{curve(d) if d["byIntensity"] else ""}<table><thead><tr><th class=num>#</th><th>Track</th>'
                 + ("<th class=num>Intensity</th>" if d["byIntensity"] else "")
                 + f'<th class=num>BPM</th><th>Key</th><th>Into this track</th><th></th></tr></thead><tbody>{"".join(items)}</tbody></table>{unrated}</div></section>')

    how = ('<p class="muted small">Set time: each mix is 32 bars, the outgoing track\'s C→D over the incoming track\'s A→B. The first track '
           'plays A→D, every later track B→D, and every track is pitched to the average BPM. Flow flags a key that clashes with the '
           'previous track on the Camelot wheel, or a BPM jump above the limit in Settings. Intensity (1 soft and melodic, 5 banging) '
           'compares the tracks in this playlist with each other: kick, hi-hats, percussion, how little melody, how much the bassline '
           'rolls, and BPM; hover a rating for its parts.</p>')
    sub = f'{len(tr)} tracks · keys in {"musical" if notation == "musical" else "Camelot"} notation'
    pages.page(path, name, f'<div class=tiles>{"".join(tiles)}</div>{table}{timeline}{order}{how}', CSS, JS, eyebrow="Playlist analysis", subtitle=esc(sub))


CSS = """
.trk{display:flex;gap:10px;align-items:flex-start}
.play,.play-gap{flex:none;width:26px;height:26px;margin-top:1px}
.play{border-radius:50%;border:1px solid var(--line);background:var(--surface-2);color:var(--text);cursor:pointer;font-size:10px;
  display:grid;place-items:center;padding:0}
.play:hover{border-color:var(--text-2)}
.play.on{background:var(--accent);border-color:var(--accent);color:#fff}
.play.bad{opacity:.4;cursor:not-allowed}
.tl{display:grid;gap:4px;padding-top:8px}
.tl-row{display:grid;grid-template-columns:200px 1fr;gap:12px;align-items:center}
.tl-label{font-size:12px;color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tl-track{position:relative;height:14px;background:var(--surface-2);border-radius:4px}
.tl-bar{position:absolute;top:0;bottom:0;border-radius:4px;opacity:.9;box-shadow:0 0 0 2px var(--surface)}
.tl-bar:hover{opacity:1}
.tl-axis{position:relative;height:18px;border-top:1px solid var(--line);margin-top:4px}
.tl-axis span{position:absolute;top:3px;transform:translateX(-50%);font-size:11px;color:var(--text-2);font-variant-numeric:tabular-nums}
"""

# one shared player: a button plays its track (the #t= fragment starts it at the drop), the same button pauses and
# resumes, another button switches track
JS = """
const audio = new Audio();
let cur = null;
const show = (b, on) => { b.classList.toggle("on", on); b.firstChild.textContent = on ? "❚❚" : "▶"; };
document.addEventListener("click", (e) => {
  const b = e.target.closest("button.play");
  if (!b || b.classList.contains("bad")) return;
  if (b === cur) { audio.paused ? audio.play() : audio.pause(); return; }
  if (cur) show(cur, false);
  cur = b;
  audio.src = b.dataset.src;
  audio.play().catch(() => {});
});
audio.addEventListener("play", () => cur && show(cur, true));
audio.addEventListener("pause", () => cur && show(cur, false));
audio.addEventListener("ended", () => cur && show(cur, false));
audio.addEventListener("error", () => {
  if (!cur) return;
  show(cur, false);
  cur.classList.add("bad");
  cur.title = "This browser can't play this file (Chrome can't play AIFF; try Safari)";
  cur = null;
});
"""
