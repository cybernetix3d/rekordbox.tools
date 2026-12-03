"""HTML report of a cue run: per track, the cues, the hot cues they replace and the detection plot."""
import base64, os
from html import escape as esc

import pages
import rekordbox as L
from cues.points import LABEL, mmss

STATUS = {"ok": ("Ready", "good"), "review": ("Needs review", "warning"), "skipped": ("Skipped", "critical")}
CUE_COLOUR = {"A": "#257de0", "B": "#00b894", "C": "#d9a400", "D": "#f47230", "E": "#ec4647"}
POINT = {"A": " (start)", "C": " (start)", "E": " + 32 bars"}


def write(path, tracks):
    n = {k: sum(1 for t in tracks if t["status"] == k) for k in STATUS}
    tiles = (pages.tile(len(tracks), "Tracks") + pages.tile(n["ok"], "Ready to write", "good")
             + pages.tile(n["review"], "Need review", "warning") + pages.tile(n["skipped"], "Skipped", "critical"))
    cards = []
    for t in sorted(tracks, key=lambda t: (list(STATUS).index(t["status"]), t["artist"].lower(), t["title"].lower())):
        label, status = STATUS[t["status"]]
        cues = "".join(f'<tr><td><span class=cue style="background:{CUE_COLOUR[c["letter"]]}">{c["letter"]}</span></td>'
                       f'<td>{LABEL[c["key"]]}{POINT.get(c["letter"], "")}</td><td class=num>{mmss(c["time"])}</td>'
                       f'<td class=num>{c["bar"]}.{c["beatInBar"]}</td></tr>' for c in t["cues"])
        cues = (f'<table class=cues><thead><tr><th>Cue</th><th>Point</th><th class=num>Time</th><th class=num>Bar.beat</th></tr></thead>'
                f'<tbody>{cues}</tbody></table>') if cues else '<p class=muted>No cues set.</p>'
        notes = t.get("warnings") or ([t["reason"]] if t.get("reason") else [])
        notes = "".join(f"<li>{esc(x)}</li>" for x in notes)
        old = [o for o in t.get("existingCues", []) if o["slot"] <= 4 or o["name"] in L.OLD_CUE_NAMES]
        old = "".join(f'<li>{esc("ABCDEFGH"[o["slot"]] if 0 <= o["slot"] < 8 else "?")} · {mmss(o["ms"] / 1000)}'
                      f'{" · " + esc(str(o["name"])) if o["name"] else ""}</li>' for o in old)
        img = ""
        if t.get("plot") and os.path.exists(t["plot"]):
            img = ('<details class=plot><summary>Detection plot</summary><img alt="Kick and bass detection for this track" src="data:image/png;base64,%s">'
                   '</details>' % base64.b64encode(open(t["plot"], "rb").read()).decode())
        conf = f'confidence {t["confidence"]}' if t.get("confidence") not in (None, "-") else ""
        cards.append(f'<section class=card><div class=head><h2 class=grow><b>{esc(t["artist"])}</b> – {esc(t["title"])}</h2>'
                     f'<span class="muted small">{esc(conf)}</span>{pages.badge(label, status)}</div><div class="body grid">'
                     f'<div>{cues}</div><div>{f"<h3>Notes</h3><ul>{notes}</ul>" if notes else ""}'
                     f'{f"<h3>Replaces</h3><ul>{old}</ul>" if old else ""}</div></div>{f"<div class=body>{img}</div>" if img else ""}</section>')
    pages.page(path, "Hot cue report", f'<div class=tiles>{tiles}</div>{"".join(cards)}', CSS, eyebrow="Analyse playlists and set hot cues",
               subtitle=f"{len(tracks)} tracks")


CSS = """
.card h2 b{font-weight:700}.grid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:24px}
@media (max-width:760px){.grid{grid-template-columns:1fr}}
.cue{display:inline-block;width:24px;height:24px;line-height:24px;text-align:center;border-radius:6px;color:#fff;font-weight:700}
table.cues td{vertical-align:middle}
h3{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-2);margin:10px 0 4px}
.grid ul{margin:0;padding-left:18px;color:var(--text-2)}
details.plot summary{cursor:pointer;color:var(--accent);font-size:12.5px;margin:4px 0}
details.plot img{width:100%;border-radius:6px;margin-top:8px;background:#fff}
"""
