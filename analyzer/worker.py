"""JSON-lines worker: one request per line on stdin, replies on stdout. Progress events have {"event": ...}."""
import base64, hashlib, html, json, os, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio, cues as cuemod, detect, library as L, report, writer

OUT = L.OUT
OUT.mkdir(exist_ok=True)
STATE = {"db": None}
CACHE_PATH = OUT / "cache.json"
CACHE = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
RESULTS = {}  # contentId -> full analysis incl. plot path
# cache entries are tied to the detector's source, so editing detect.py invalidates them without a manual bump
DETECT_VER = hashlib.md5(open(detect.__file__, "rb").read() + open(cuemod.__file__, "rb").read()).hexdigest()[:10]
CACHE = {k: v for k, v in CACHE.items() if k.startswith(DETECT_VER + "|")}  # drop results from older detectors


def db():
    if STATE["db"] is None:
        STATE["db"] = L.open_db()
    return STATE["db"]


def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def cmd_list_playlists(_):
    return L.list_playlists(db())


def cmd_list_tracks(req):
    tracks = L.list_tracks(db(), req["playlistIds"])
    truth = L.playlist_content_ids(db(), L.TRUTH_PLAYLIST)
    for t in tracks:
        t["inTruth"] = t["contentId"] in truth
        c = db().get_content(ID=t["contentId"])
        t["hasGrid"] = bool(t["exists"] and L.load_grid(c))
    return tracks


def cmd_analyse(req):
    cid = req["contentId"]
    c = db().get_content(ID=cid)
    info = L.track_info(db(), c)
    grid = L.load_grid(c)
    if not info["exists"]:
        return {**info, "status": "skipped", "reason": "file missing", "cues": []}
    if not grid or len(grid["time"]) < 32:
        return {**info, "status": "skipped", "reason": "no beat grid", "cues": []}
    key = f'{DETECT_VER}|{cid}|{os.path.getmtime(info["path"])}|{hashlib.md5(json.dumps(grid["time"]).encode()).hexdigest()}'
    plot = OUT / "plots" / f"{cid}.png"
    if key in CACHE and plot.exists():
        res = CACHE[key]
    else:
        t0 = time.time()
        y = audio.decode(info["path"])
        res = detect.analyse(y, grid, L.load_phrases(c))
        dbg = res.pop("debug")
        plot.parent.mkdir(exist_ok=True)
        report.plot(str(plot), f'{info["artist"]} - {info["title"]}', y, grid, L.load_phrases(c), {**res, "debug": dbg})
        res["seconds"] = round(time.time() - t0, 2)
        CACHE[key] = res
        CACHE_PATH.write_text(json.dumps(CACHE))
    min_conf = req.get("minConfidence", 0.6)
    cues, warns, conf = cuemod.build(res, grid, min_conf)
    status = "ok" if len(cues) == 4 and conf >= min_conf else "review"
    out = {**info, **{k: res[k] for k in ("firstKick", "bassIn", "bassOut", "mixIn", "mixOut")}, "confidence": conf, "conf": res["conf"],
           "warnings": res["warnings"] + warns, "cues": cues, "status": status, "grid": grid, "plot": str(plot)}
    RESULTS[cid] = out
    return {k: v for k, v in out.items() if k != "grid"}


def _html(path, tracks):
    rows = []
    for t in tracks:
        img = ""
        if t.get("plot") and os.path.exists(t["plot"]):
            img = '<img src="data:image/png;base64,%s">' % base64.b64encode(open(t["plot"], "rb").read()).decode()
        cl = "".join(f'<tr><td>{c["letter"]}</td><td>{cuemod.LABEL[c["key"]]}</td><td>{cuemod.mmss(c["time"])}</td>'
                     f'<td>{c["bar"]}.{c["beatInBar"]}</td></tr>' for c in t["cues"])
        old = "".join(f'<li>hot cue {html.escape(str(o["name"] or ""))} @ {cuemod.mmss(o["ms"] / 1000)}</li>'
                      for o in t["existingCues"] if o["slot"] <= 3 or o["name"] in L.OLD_CUE_NAMES)
        rows.append(f'<section class="{t["status"]}"><h3>{html.escape(t["artist"])} – {html.escape(t["title"])} '
                    f'<small>{t["status"]} · conf {t.get("confidence", "-")} · {html.escape("; ".join(t.get("warnings", [])) or t.get("reason", ""))}</small></h3>'
                    f'<table>{cl}</table><details><summary>replaced cues</summary><ul>{old}</ul></details>{img}</section>')
    open(path, "w").write("<!doctype html><meta charset=utf-8><title>Cue report</title><style>body{font:14px system-ui;margin:2em}"
                          "section{border-top:1px solid #ccc;padding:.5em 0}.review h3{color:#b60}.skipped h3{color:#999}img{max-width:100%}"
                          "small{font-weight:400;color:#666}td{padding:0 1em 0 0}</style>" + "".join(rows))


def cmd_write_cues(req):
    mode = req["mode"]  # dry | xml | db
    ids = req["contentIds"]
    include_low = req.get("includeLow", False)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tracks = [RESULTS[i] for i in ids if i in RESULTS]
    for t in tracks:
        t["playlist"] = req.get("playlistNames", {}).get(t["contentId"], "")
    writable = [t for t in tracks if t["cues"] and (t["status"] == "ok" or (include_low and t["status"] == "review"))]
    res = {"written": len(writable), "skipped": [{"title": t["title"], "reason": t.get("reason") or t["status"]}
                                                 for t in tracks if t not in writable]}
    write_csv_rows = writable if mode != "dry" else [t for t in tracks if t["cues"]]
    writer.write_csv(OUT / f"cues-{stamp}.csv", write_csv_rows)
    _html(OUT / f"report-{stamp}.html", tracks)
    res.update(csv=str(OUT / f"cues-{stamp}.csv"), report=str(OUT / f"report-{stamp}.html"))
    if mode in ("xml", "db") and writable:
        if mode == "db" and writer.rekordbox_running():
            raise RuntimeError("rekordbox is running — close it first")
        if mode == "xml":
            writer.write_xml(OUT / f"cues-{stamp}.xml", writable)
            res["xml"] = str(OUT / f"cues-{stamp}.xml")
        else:
            w = writer.write_db(writable)
            res["written"] = w["written"]
            res["skipped"] += w["skipped"]
    return res


def cmd_preflight(req):
    """What blocks or changes a write: rekordbox open, hot cue slots not learned, colours not calibrated."""
    return {"rekordboxRunning": writer.rekordbox_running(), "kindsConfirmed": bool(L.hotcue_kinds()),
            "coloured": bool(L.hotcue_colours())}


def cmd_backup(_):
    return writer.backup()


CMDS = {"list_playlists": cmd_list_playlists, "list_tracks": cmd_list_tracks,
        "analyse": cmd_analyse, "write_cues": cmd_write_cues, "preflight": cmd_preflight,
        "backup": cmd_backup}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            send({"id": req.get("id"), "ok": True, "result": CMDS[req["cmd"]](req)})
        except Exception as e:
            send({"id": req.get("id"), "ok": False, "error": str(e), "trace": traceback.format_exc()})


if __name__ == "__main__":
    main()
