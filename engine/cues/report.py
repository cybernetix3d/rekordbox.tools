"""HTML report of a cue run: per track, the cues, the hot cues they replace and the detection plot."""
import base64, os
from html import escape as esc

import pages
import rekordbox as L
from cues.points import LABEL, mmss


def write(path, tracks):
    rows = []
    for t in tracks:
        img = ""
        if t.get("plot") and os.path.exists(t["plot"]):
            img = '<img src="data:image/png;base64,%s">' % base64.b64encode(open(t["plot"], "rb").read()).decode()
        cl = "".join(f'<tr><td>{c["letter"]}</td><td>{LABEL[c["key"]]}</td><td>{mmss(c["time"])}</td>'
                     f'<td>{c["bar"]}.{c["beatInBar"]}</td></tr>' for c in t["cues"])
        old = "".join(f'<li>hot cue {esc(str(o["name"] or ""))} @ {mmss(o["ms"] / 1000)}</li>'
                      for o in t["existingCues"] if o["slot"] <= 3 or o["name"] in L.OLD_CUE_NAMES)
        rows.append(f'<section class="{t["status"]}"><h3>{esc(t["artist"])} – {esc(t["title"])} '
                    f'<small>{t["status"]} · conf {t.get("confidence", "-")} · {esc("; ".join(t.get("warnings", [])) or t.get("reason", ""))}</small></h3>'
                    f'<table>{cl}</table><details><summary>replaced cues</summary><ul>{old}</ul></details>{img}</section>')
    pages.page(path, "Cue report", "".join(rows),
                   "section{border-top:1px solid #ccc;padding:.5em 0}.review h3{color:#b60}.skipped h3{color:#999}")
