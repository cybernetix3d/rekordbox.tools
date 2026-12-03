"""Library health, organised by playlist: missing (or moved) files, likely duplicates, tracks not analysed or without a
key or hot cues A-D, music files rekordbox doesn't have, and backups past the number to keep. Only reads."""
import os, re
from html import escape as esc

import pages, safety, sync
import rekordbox as L
from pyrekordbox.masterdb.models import DjmdContent, DjmdSongPlaylist

# id, badge label, status colour, tile label, shown by default
ISSUES = [
    ("missing", "File missing", "critical", "Missing files", True),
    ("moved", "File moved", "serious", "Moved (Sync can relocate)", True),
    ("duplicate", "Duplicate", "serious", "Duplicates", True),
    ("unanalysed", "Not analysed", "warning", "Not analysed", True),
    ("nokey", "No key", "warning", "No key", True),
    ("nocues", "No hot cues A–D", "", "Without hot cues A–D", False),
]
NO_PLAYLIST = "Not in any playlist"


def _title_key(artist, title):
    s = f"{artist} {title}".lower()
    s = re.sub(r"[\(\[]?\s*original mix\s*[\)\]]?", "", s)
    return re.sub(r"[^0-9a-z]+", "", s)


def check(db, music_folder=None, exts=(), keep_backups=10, ignore=(), skip=()):
    rows = db.query(DjmdContent).filter(DjmdContent.rb_local_deleted == 0).all()
    pls, path_of = L._playlist_paths(db)
    in_pl = {}
    for s in db.query(DjmdSongPlaylist).all():
        p = pls.get(str(s.PlaylistID))
        if p is not None and p.Attribute == 0 and p.Name != "CUE Analysis Playlist":
            in_pl.setdefault(str(s.ContentID), set()).add(path_of(p))

    tracks = {}
    for c in rows:
        path = c.FolderPath or ""
        artist = c.Artist.Name if c.Artist else ""
        anlz = L.RB_DIR / "share" / (c.AnalysisDataPath or "").lstrip("/")
        slots = {h["slot"] for h in L.hot_cues(c) if not h["loop"]}
        t = {"id": str(c.ID), "artist": artist, "title": c.Title or os.path.basename(path), "path": path,
             "ext": os.path.splitext(path)[1].lstrip(".").lower(), "exists": os.path.exists(path),
             "hotCues": len(slots), "issues": [],
             # ignored playlists (Settings) aren't shown anywhere; inIgnored keeps such tracks out of "Not in any playlist"
             "playlists": sorted((p for p in in_pl.get(str(c.ID), []) if not L.is_ignored(p, ignore)), key=str.lower),
             "inIgnored": any(L.is_ignored(p, ignore) for p in in_pl.get(str(c.ID), [])),
             "size": c.FileSize, "length": c.Length}
        if not t["exists"]:
            t["issues"].append("missing")
        if not c.AnalysisDataPath or not anlz.exists():
            t["issues"].append("unanalysed")
        if not L.keys.camelot(c.Key.ScaleName if c.Key else None):
            t["issues"].append("nokey")
        if not {0, 1, 2, 3} <= slots:
            t["issues"].append("nocues")
        tracks[t["id"]] = t

    # duplicates: same artist and title, or same size and length; the best copy has its file, then the most cues
    groups, seen = [], set()
    by_title, by_size = {}, {}
    for t in tracks.values():
        by_title.setdefault(_title_key(t["artist"], t["title"]), []).append(t["id"])
        if t["size"] and t["length"]:
            by_size.setdefault((t["size"], t["length"]), []).append(t["id"])
    for g in list(by_title.values()) + list(by_size.values()):
        key = frozenset(g)
        if len(g) > 1 and key not in seen:
            seen.add(key)
            groups.append(g)
    for g in groups:
        best = max(g, key=lambda i: (tracks[i]["exists"], tracks[i]["hotCues"], len(tracks[i]["playlists"])))
        for i in g:
            t = tracks[i]
            if "duplicate" not in t["issues"]:
                t["issues"].append("duplicate")
            t.setdefault("dups", [])
            t["dups"] += [{"id": j, "best": j == best} for j in g if j != i and j not in {d["id"] for d in t["dups"]}]
            t["best"] = t.get("best", False) or i == best

    # files in the music folder: moved tracks (same size and type as a missing track) and files rekordbox doesn't have
    new_files, moved = {}, 0
    if music_folder and os.path.isdir(music_folder):
        known = {sync.norm(t["path"]) for t in tracks.values() if t["path"]}
        missing = {}
        for t in tracks.values():
            if not t["exists"] and t["size"]:
                missing.setdefault((t["size"], t["ext"]), []).append(t)
        for folder, files in sync.scan(music_folder, exts, skip).items():
            for f in files:
                if f in known:
                    continue
                cands = [t for t in missing.get((os.path.getsize(f), os.path.splitext(f)[1].lstrip(".").lower()), []) if "movedTo" not in t]
                if cands:
                    t = max(cands, key=lambda t: t["hotCues"])
                    t["movedTo"] = f
                    t["issues"].append("moved")
                    moved += 1
                else:
                    new_files.setdefault(folder or "(music folder itself)", []).append(os.path.basename(f))

    backups = safety.list_backups()
    prune = [p.name for p in (backups[:-keep_backups] if keep_backups > 0 else [])]
    counts = {i[0]: sum(1 for t in tracks.values() if i[0] in t["issues"]) for i in ISSUES}
    counts["newFiles"] = sum(len(v) for v in new_files.values())
    # ignored playlists (Settings) are left out; a track only in ignored playlists isn't listed at all
    by_playlist = {}
    for t in tracks.values():
        if t["issues"]:
            for p in t["playlists"] or ([] if t["inIgnored"] else [NO_PLAYLIST]):
                by_playlist.setdefault(p, []).append(t["id"])
    return {"total": len(tracks), "counts": counts, "tracks": tracks, "byPlaylist": by_playlist,
            "newFiles": new_files, "prune": prune, "ignore": list(ignore), "skip": list(skip),
            "keepBackups": keep_backups, "musicFolder": music_folder}


def summary(r):
    """What the terminal shows: counts, and the playlists with the most issues (hot cues A-D aside)."""
    worst = sorted(((p, sum(1 for i in ids if set(r["tracks"][i]["issues"]) - {"nocues"})) for p, ids in r["byPlaylist"].items()),
                   key=lambda x: -x[1])
    return {"total": r["total"], "counts": r["counts"], "issues": [[i[0], i[3]] for i in ISSUES],
            "worstPlaylists": [w for w in worst if w[1]][:8], "newFileFolders": len(r["newFiles"]), "prune": r["prune"],
            "keepBackups": r["keepBackups"]}


SEVERITY = {i[0]: n for n, i in enumerate(ISSUES)}


def html(path, r):
    T, labels = r["tracks"], {i[0]: (i[1], i[2]) for i in ISSUES}
    c = r["counts"]
    tiles = "".join(pages.tile("–", "Moved: set a music folder in Settings to check") if i[0] == "moved" and not r["musicFolder"]
                    else pages.tile(c[i[0]], i[3], i[2] or None, button=i[0], pressed=i[4]) for i in ISSUES)
    tiles += pages.tile(c["newFiles"], "Files rekordbox doesn't have") if r["musicFolder"] else ""
    tiles += pages.tile(len(r["prune"]), f"Backups beyond {r['keepBackups']}")

    mf = (r["musicFolder"] or "").rstrip("/") + "/"
    short = lambda p: p[len(mf):] if r["musicFolder"] and p.startswith(mf) else p

    def copy_line(o, best):
        state = pages.badge("File missing", "critical") if not o["exists"] else f'{o["hotCues"]} hot cue{"" if o["hotCues"] == 1 else "s"}'
        where = ", ".join(o["playlists"]) or ("ignored playlists only" if o["inIgnored"] else "no playlist")
        return (f'<li title="{esc(o["path"])}">{"<b>★ " if best else ""}{esc(where)}{"</b>" if best else ""} '
                f'<span class=muted>· {esc(o["ext"])} ·</span> {state}</li>')

    def row(t):
        issues = sorted(t["issues"], key=SEVERITY.get)
        shown = [x for x in issues if not (x == "missing" and "moved" in issues)]  # "moved" says it better
        badges = "".join(f'<span data-issue="{x}">{pages.badge(*labels[x])}</span>' for x in shown)
        best = next((T[d["id"]] for d in t.get("dups", []) if d["best"]), None)
        if t.get("movedTo"):
            todo = (f'<b>Moved</b> to <span class=mono>{esc(short(t["movedTo"]))}</span>. Sync folders to playlists can relocate '
                    f'it and keep its cues.')
        elif "missing" in t["issues"] and best and best["exists"]:
            todo = (f'<b>Safe to remove</b> from rekordbox: another copy has its file (★ in '
                    f'{esc(", ".join(best["playlists"]) or ("ignored playlists only" if best["inIgnored"] else "no playlist"))}).')
        elif "missing" in t["issues"]:
            todo = "<b>File gone.</b> Find it and relocate it in rekordbox, or remove the entry."
        elif t.get("best") and t.get("dups"):
            todo = "<b>★ Keep this copy</b>: it has its file and the most hot cues."
        elif t.get("dups"):
            todo = "<b>Another copy is better</b> (★): consider removing this one."
        else:
            todo = ""
        copies = ""
        if t.get("dups"):
            copies = (f'<details class=copies><summary>{len(t["dups"])} other cop{"y" if len(t["dups"]) == 1 else "ies"}</summary><ul>'
                      + "".join(copy_line(T[d["id"]], d["best"]) for d in t["dups"]) + "</ul></details>")
        return (f'<tr data-issues="{" ".join(issues)}"><td><b>{esc(t["artist"] or "Unknown artist")}</b> – {esc(t["title"])}'
                f'<span class="sub mono" title="{esc(t["path"])}">{esc(short(t["path"]))}</span></td><td class=badges>{badges}</td>'
                f'<td class=notes>{f"<div>{todo}</div>" if todo else ""}{copies}</td></tr>')

    def chips(ids):
        n = {i[0]: sum(1 for x in ids if i[0] in T[x]["issues"]) for i in ISSUES}
        n["missing"] -= n["moved"]  # moved ones are counted as moved
        return "".join(f'<span data-issue="{k}">{n[k]} {lbl}</span>' for k, lbl in
                          (("missing", "missing"), ("moved", "moved"), ("duplicate", "duplicates"), ("unanalysed", "not analysed"),
                           ("nokey", "no key"), ("nocues", "without A–D")) if n[k])

    cards, nav = [], []
    names = sorted((p for p in r["byPlaylist"] if p != NO_PLAYLIST), key=str.lower) + ([NO_PLAYLIST] if NO_PLAYLIST in r["byPlaylist"] else [])
    for n, p in enumerate(names):
        ids = sorted(r["byPlaylist"][p], key=lambda i: (min(SEVERITY[x] for x in T[i]["issues"]), T[i]["artist"].lower(), T[i]["title"].lower()))
        anchor = f"pl{n}"
        nav.append(f'<a href="#{anchor}" data-for="{anchor}"><span>{esc(p)}</span><span class=count>0</span></a>')
        cards.append(f'<details class="card pl" id="{anchor}" open><summary class=head><span class=chev>▶</span>'
                     f'<h2>{esc(p)}</h2><span class="chips grow">{chips(ids)}</span><span class="count rows">0</span></summary><div class=body><table>'
                     f'<thead><tr><th style="width:42%">Track</th><th style="width:22%">Issues</th><th>Details</th></tr></thead>'
                     f'<tbody>{"".join(row(T[i]) for i in ids)}</tbody></table></div></details>')

    extra = ""
    if r["newFiles"]:
        groups = "".join(f'<h3>{esc(folder)} <span class=count>{len(files)}</span></h3><ul class=files>'
                         + "".join(f"<li>{esc(f)}</li>" for f in sorted(files, key=str.lower)) + "</ul>"
                         for folder, files in sorted(r["newFiles"].items(), key=lambda kv: kv[0].lower()))
        extra += (f'<details class=card><summary class=head><span class=chev>▶</span><h2 class=grow>Files in your music folder '
                  f'that rekordbox doesn\'t have</h2><span class=count>{c["newFiles"]}</span></summary><div class=body>'
                  f'<p class="muted small">Sync folders to playlists adds them. Files that match a missing track are listed '
                  f'above as moved instead.</p>{groups}</div></details>')
    if r["prune"]:
        extra += (f'<details class=card><summary class=head><span class=chev>▶</span><h2 class=grow>Backups beyond the newest '
                  f'{r["keepBackups"]}</h2><span class=count>{len(r["prune"])}</span></summary><div class=body><ul class=files>'
                  + "".join(f"<li class=mono>{esc(b)}</li>" for b in r["prune"]) + "</ul></div></details>")

    body = (f'<div class=tiles>{tiles}</div>'
            f'<div class=toolbar><input type=search id=q placeholder="Search tracks, paths or playlists…">'
            f'<span class="muted small" id=shown></span></div>'
            f'<div class=layout><nav class=side><div class=title>Playlists</div>{"".join(nav)}</nav>'
            f'<main>{"".join(cards)}<div class="card empty hidden" id=none>Nothing to show with these filters.</div>{extra}</main></div>')
    sub = f'{r["total"]} tracks in the collection'
    pages.page(path, "Library health", body, CSS, JS, subtitle=sub)


CSS = """
td.badges{white-space:normal;width:1%}td.notes{font-size:12.5px;color:var(--text-2)}td.notes b{color:var(--text)}
td.notes .mono{color:var(--text)}
details.copies{margin-top:6px}details.copies summary{cursor:pointer;color:var(--accent);font-size:12px}
details.copies ul{margin:6px 0 0;padding-left:16px}details.copies li{margin:3px 0}details.copies .badge{font-size:11px;padding:0 6px}
.chips{color:var(--text-2);font-size:12.5px}.chips span:not(.off)~span:not(.off)::before{content:" · "}.chips{margin-left:4px}
[data-issue].off{display:none}
ul.files{columns:2 320px;margin:6px 0 14px;padding-left:18px}ul.files li{break-inside:avoid;margin:2px 0}
h3{font-size:13px;margin:14px 0 4px}
nav.side a.hidden{display:none}
"""

JS = """
const tiles=[...document.querySelectorAll('button.tile')], q=document.getElementById('q');
function apply(){
  const on=new Set(tiles.filter(t=>t.getAttribute('aria-pressed')==='true').map(t=>t.dataset.filter));
  const term=q.value.trim().toLowerCase(); let total=0, cards=0;
  document.querySelectorAll('details.pl').forEach(card=>{
    const name=card.querySelector('h2').textContent.toLowerCase(); let n=0;
    card.querySelectorAll('tbody tr').forEach(tr=>{
      const show=tr.dataset.issues.split(' ').some(i=>on.has(i)) && (!term||name.includes(term)||tr.textContent.toLowerCase().includes(term));
      tr.classList.toggle('hidden',!show); if(show) n++;
    });
    card.querySelectorAll('[data-issue]').forEach(b=>b.classList.toggle('off',!on.has(b.dataset.issue)));
    card.classList.toggle('hidden',!n); card.querySelector('.rows').textContent=n;
    const a=document.querySelector(`nav a[data-for="${card.id}"]`); a.classList.toggle('hidden',!n); a.querySelector('.count').textContent=n;
    total+=n; if(n) cards++;
  });
  document.getElementById('none').classList.toggle('hidden',total>0);
  document.getElementById('shown').textContent=`${total} rows in ${cards} playlists`;
}
tiles.forEach(t=>t.addEventListener('click',()=>{t.setAttribute('aria-pressed',t.getAttribute('aria-pressed')==='true'?'false':'true');apply();}));
q.addEventListener('input',apply); apply();
"""
