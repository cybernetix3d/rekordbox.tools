"""JSON-lines worker: one request per line on stdin, replies on stdout. Progress events have {"event": ...}."""
import hashlib, json, os, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rekordbox as L, safety
from cues import audio, calibrate, detect, plot, points as cuemod, report, write as writer

OUT = L.REPORTS
OUT.mkdir(parents=True, exist_ok=True)
L.CACHE.mkdir(parents=True, exist_ok=True)
STATE = {"db": None}
CACHE_PATH = L.CACHE / "cache.json"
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
    for t in tracks:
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
    plot_path = L.CACHE / "plots" / f"{cid}.png"
    if key in CACHE and plot_path.exists():
        res = CACHE[key]
    else:
        t0 = time.time()
        y = audio.decode(info["path"])
        res = detect.analyse(y, grid, L.load_phrases(c))
        dbg = res.pop("debug")
        plot_path.parent.mkdir(exist_ok=True)
        plot.plot(str(plot_path), f'{info["artist"]} - {info["title"]}', y, grid, L.load_phrases(c), {**res, "debug": dbg})
        res["seconds"] = round(time.time() - t0, 2)
        CACHE[key] = res
        CACHE_PATH.write_text(json.dumps(CACHE))
    min_conf = req.get("minConfidence", 0.6)
    cues, warns, conf = cuemod.build(res, grid, min_conf)
    status = "ok" if len(cues) == 4 and conf >= min_conf else "review"
    out = {**info, **{k: res[k] for k in ("firstKick", "bassIn", "bassOut", "mixIn", "mixOut")}, "confidence": conf, "conf": res["conf"],
           "warnings": res["warnings"] + warns, "cues": cues, "status": status, "grid": grid, "plot": str(plot_path)}
    RESULTS[cid] = out
    return {k: v for k, v in out.items() if k != "grid"}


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
    report.write(OUT / f"report-{stamp}.html", tracks)
    res.update(csv=str(OUT / f"cues-{stamp}.csv"), report=str(OUT / f"report-{stamp}.html"))
    if mode in ("xml", "db") and writable:
        if mode == "db" and safety.rekordbox_running():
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
    return {"rekordboxRunning": safety.rekordbox_running(), "kindsConfirmed": bool(L.hotcue_kinds()),
            "coloured": bool(L.hotcue_colours()), "rekordboxDir": str(L.RB_DIR)}


def cmd_backup(_):
    return safety.backup()


def cmd_calibrate_kinds(req):
    title, rows, kinds = calibrate.learn_kinds(req["title"])
    return {"title": title, "kinds": kinds}


def cmd_calibrate_colours(req):
    title, colours = calibrate.learn_colours(req["title"])
    return {"title": title, "colours": colours}


CMDS = {"list_playlists": cmd_list_playlists, "list_tracks": cmd_list_tracks,
        "analyse": cmd_analyse, "write_cues": cmd_write_cues, "preflight": cmd_preflight,
        "backup": cmd_backup, "calibrate_kinds": cmd_calibrate_kinds, "calibrate_colours": cmd_calibrate_colours}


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
