"""Playlist analysis: per track BPM, key, length and cues, the flow between tracks, a suggested order and the set time."""
from html import escape as esc

import keys, pages, setlist
import rekordbox as L


def mmss(s):
    s = round(s or 0)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def details(db, playlist_id, last_end="D", max_jump_pct=4):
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
    order = setlist.suggest_order(tracks)
    return {"tracks": tracks, "avgBpm": avg, "totalLength": sum(t["length"] for t in tracks),
            "setTime": st and st["total"], "lastTrackEnd": last_end, "missingCues": [i for i, t in enumerate(tracks) if not t["hasCues"]],
            "suggestedOrder": order if order != list(range(len(tracks))) else None,
            "clashes": sum(1 for f in fl if f and (f["keyClash"] or f["bpmJump"]))}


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
        rows.append(f'<tr><td class="num muted">{i + 1}</td><td><b>{esc(t["artist"])}</b><span class=sub>{esc(t["title"])}</span></td>'
                    f'<td class=num>{t["bpm"]:.1f}</td><td>{pill(t)}</td><td class=num>{mmss(t["length"])}</td><td>{cues}</td>'
                    + (f'<td class=num>{mmss(t["setMixIn"])}</td>' if has_set else "") + f'<td>{flow}</td></tr>')
    table = (f'<section class=card><div class=head><h2 class=grow>Tracks</h2><span class="muted small">in playlist order</span></div>'
             f'<div class=body><table><thead><tr><th class=num>#</th><th>Track</th><th class=num>BPM</th><th>Key</th>'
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
            ok = "" if not prev else (pages.badge("Harmonic", "good") if keys.compatible(prev["camelot"], t["camelot"]) else pages.badge("Key clash", "serious"))
            items.append(f'<tr><td class="num muted">{n + 1}</td><td><b>{esc(t["artist"])}</b><span class=sub>{esc(t["title"])}</span></td>'
                         f'<td class=num>{t["bpm"]:.1f}</td><td>{pill(t)}</td><td>{ok}</td><td class="num muted small">was #{i + 1}</td></tr>')
        order = (f'<section class=card><div class=head><h2 class=grow>Suggested order</h2><span class="muted small">harmonically compatible first, '
                 f'then the closest BPM · not saved to rekordbox</span></div><div class=body><table><thead><tr><th class=num>#</th><th>Track</th>'
                 f'<th class=num>BPM</th><th>Key</th><th>Into this track</th><th></th></tr></thead><tbody>{"".join(items)}</tbody></table></div></section>')

    how = ('<p class="muted small">Set time: each mix is 32 bars, the outgoing track\'s C→D over the incoming track\'s A→B. The first track '
           'plays A→D, every later track B→D, and every track is pitched to the average BPM. Flow flags a key that clashes with the '
           'previous track on the Camelot wheel, or a BPM jump above the limit in Settings.</p>')
    sub = f'{len(tr)} tracks · keys in {"musical" if notation == "musical" else "Camelot"} notation'
    pages.page(path, name, f'<div class=tiles>{"".join(tiles)}</div>{table}{timeline}{order}{how}', CSS, eyebrow="Playlist analysis", subtitle=esc(sub))


CSS = """
.tl{display:grid;gap:4px;padding-top:8px}
.tl-row{display:grid;grid-template-columns:200px 1fr;gap:12px;align-items:center}
.tl-label{font-size:12px;color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tl-track{position:relative;height:14px;background:var(--surface-2);border-radius:4px}
.tl-bar{position:absolute;top:0;bottom:0;border-radius:4px;opacity:.9;box-shadow:0 0 0 2px var(--surface)}
.tl-bar:hover{opacity:1}
.tl-axis{position:relative;height:18px;border-top:1px solid var(--line);margin-top:4px}
.tl-axis span{position:absolute;top:3px;transform:translateX(-50%);font-size:11px;color:var(--text-2);font-variant-numeric:tabular-nums}
"""
