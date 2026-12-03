"""One design for every HTML report: a header, stat tiles, cards, tables, badges and pills, in light and dark."""
import time
from html import escape as esc

CSS = """
:root{--bg:#f4f4f2;--surface:#fff;--surface-2:#f8f8f6;--line:#e4e4e0;--text:#191919;--text-2:#666;--accent:#257de0;
  --critical:#dc3c3d;--serious:#f18a59;--warning:#fbb315;--good:#0aac23;--neutral:#8a8a8a;--radius:10px;
  --shadow:0 1px 2px rgb(0 0 0/.05),0 2px 8px rgb(0 0 0/.04)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#111;--surface:#191919;--surface-2:#202020;--line:#2e2e2e;
  --text:#efefef;--text-2:#9c9c9c;--accent:#338ced;--shadow:none}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Inter","Segoe UI",system-ui,sans-serif;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:32px 24px 64px}
header.top{margin-bottom:24px}
header.top .eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--text-2);font-weight:600}
header.top h1{font-size:28px;line-height:1.2;margin:4px 0 6px;font-weight:700;letter-spacing:-.01em}
header.top p{margin:0;color:var(--text-2)}
h2{font-size:16px;margin:0;font-weight:650}
.muted{color:var(--text-2)}.small{font-size:12px}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
/* stat tiles */
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;margin:0 0 24px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:14px 16px;box-shadow:var(--shadow);
  text-align:left;color:inherit;font:inherit;position:relative}
.tile .v{font-size:28px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.tile .l{color:var(--text-2);font-size:12.5px;margin-top:4px}
.tile .s{position:absolute;top:14px;right:14px;width:10px;height:10px;border-radius:50%}
button.tile{cursor:pointer;transition:opacity .15s,border-color .15s;display:flex;flex-direction:column;justify-content:flex-start}
button.tile[aria-pressed=false]{opacity:.45}
button.tile:hover{border-color:var(--text-2)}
/* cards */
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow);margin:0 0 16px;overflow:hidden}
.card>.head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:14px 18px;border-bottom:1px solid var(--line)}
.card>.head .grow{flex:1}
.card>.body{padding:6px 18px 14px}
details.card>summary{list-style:none;cursor:pointer}
details.card>summary::-webkit-details-marker{display:none}
details.card>summary .chev{transition:transform .15s;color:var(--text-2)}
details.card[open]>summary .chev{transform:rotate(90deg)}
details.card:not([open])>.head{border-bottom:0}
/* tables */
table{width:100%;border-collapse:collapse}
th{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-2);font-weight:600;text-align:left;padding:10px 10px 8px;
  border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
tr:last-child td{border-bottom:0}
tbody tr:hover td{background:var(--surface-2)}
td .sub{display:block;color:var(--text-2);font-size:12px;margin-top:2px;word-break:break-all}
/* badges: always icon + label, never colour alone */
.badge{display:inline-flex;align-items:center;gap:5px;padding:2px 8px 2px 7px;border-radius:999px;font-size:12px;font-weight:600;
  white-space:nowrap;margin:1px 4px 1px 0;background:var(--surface-2);border:1px solid var(--line)}
.badge::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--c,var(--neutral))}
.badge.critical{--c:var(--critical)}.badge.serious{--c:var(--serious)}.badge.warning{--c:var(--warning)}.badge.good{--c:var(--good)}
.badge.info{--c:var(--accent)}
.count{display:inline-block;flex:none;align-self:center;height:20px;line-height:18px;min-width:22px;padding:0 7px;border-radius:999px;background:var(--surface-2);border:1px solid var(--line);
  font-size:12px;font-weight:600;text-align:center;font-variant-numeric:tabular-nums}
/* key pills */
.key{display:inline-block;min-width:38px;text-align:center;border-radius:6px;padding:2px 7px;font-weight:700;font-size:12.5px;
  font-variant-numeric:tabular-nums}
/* toolbar */
.toolbar{display:flex;gap:10px;align-items:center;margin:0 0 16px;flex-wrap:wrap}
.toolbar input[type=search]{flex:1;min-width:220px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--surface);
  color:var(--text);font:inherit}
.layout{display:grid;grid-template-columns:240px 1fr;gap:20px;align-items:start}
nav.side{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto;background:var(--surface);border:1px solid var(--line);
  border-radius:var(--radius);padding:8px}
nav.side a{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 8px;border-radius:6px;color:var(--text);text-decoration:none;
  font-size:13px}
nav.side a:hover{background:var(--surface-2)}
nav.side .title{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-2);font-weight:600;padding:6px 8px}
@media (max-width:860px){.layout{grid-template-columns:1fr}nav.side{position:static;max-height:none}}
.empty{padding:28px;text-align:center;color:var(--text-2)}
.hidden{display:none!important}
footer{margin-top:32px;color:var(--text-2);font-size:12px}
"""


def page(path, title, body, css="", js="", eyebrow="Rekordbox Tools", subtitle=""):
    """Write a standalone HTML page to path."""
    stamp = time.strftime("%-d %B %Y, %H:%M")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f"<title>{esc(title)}</title><style>{CSS}{css}</style><div class=wrap>"
                f'<header class=top><div class=eyebrow>{esc(eyebrow)}</div><h1>{esc(title)}</h1>'
                f'<p>{subtitle}{" · " if subtitle else ""}{esc(stamp)}</p></header>{body}'
                f"<footer>Made by Rekordbox Tools.</footer></div>{f'<script>{js}</script>' if js else ''}</html>")


def tile(value, label, status=None, button=None, pressed=True):
    """A stat tile. status: critical|serious|warning|good draws a status dot; button: a filter key makes it a toggle."""
    dot = f'<span class="s" style="background:var(--{status})"></span>' if status else ""
    inner = f'{dot}<div class="v">{esc(str(value))}</div><div class="l">{esc(label)}</div>'
    if button:
        return f'<button class="tile" data-filter="{esc(button)}" aria-pressed="{str(pressed).lower()}">{inner}</button>'
    return f'<div class="tile">{inner}</div>'


def badge(label, status=""):
    return f'<span class="badge {status}">{esc(label)}</span>'


def key_pill(text, bg, fg):
    return f'<span class="key" style="background:{bg or "var(--surface-2)"};color:{fg if bg else "var(--text-2)"}">{esc(text or "?")}</span>'
