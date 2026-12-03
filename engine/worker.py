"""JSON-lines worker: one request per line on stdin, replies on stdout. Progress events have {"event": ...}."""
import hashlib, json, os, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cleanup, comments, fix, health, intensity, playlist, playlists, rekordbox as L, safety, sync
from cues import audio, calibrate, detect, plot, points as cuemod, report, write as writer

OUT = L.REPORTS
OUT.mkdir(parents=True, exist_ok=True)
L.CACHE.mkdir(parents=True, exist_ok=True)
STATE = {"db": None, "stamp": None}
CACHE_PATH = L.CACHE / "cache.json"
CACHE = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
RESULTS = {}  # contentId -> full analysis incl. plot path
# cache entries are tied to the detector's source, so editing detect.py invalidates them without a manual bump
DETECT_VER = hashlib.md5(open(detect.__file__, "rb").read() + open(cuemod.__file__, "rb").read()).hexdigest()[:10]
CACHE = {k: v for k, v in CACHE.items() if k.startswith(DETECT_VER + "|")}  # drop results from older detectors
# intensity features: their own cache, invalidated the same way by a hash of intensity.py
INT_PATH = L.CACHE / "intensity.json"
INT_VER = hashlib.md5(open(intensity.__file__, "rb").read()).hexdigest()[:10]
INT_CACHE = json.loads(INT_PATH.read_text()) if INT_PATH.exists() else {}
INT_CACHE = {k: v for k, v in INT_CACHE.items() if k.startswith(INT_VER + "|")}


def _live_stamp():
    return tuple(os.path.getmtime(p) if os.path.exists(p) else 0
                 for p in (L.RB_DIR / "master.db", L.RB_DIR / "master.db-wal"))


def db():
    """A copy of the library, taken again whenever the live database has changed (rekordbox or a sync wrote to it)."""
    stamp = _live_stamp()
    if STATE["db"] is None or stamp != STATE["stamp"]:
        if STATE["db"] is not None:
            L.close_db(STATE["db"])
        STATE["db"], STATE["stamp"] = L.open_db(), stamp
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
    status = "ok" if sum(c["num"] <= 4 for c in cues) == 4 and conf >= min_conf else "review"  # E is optional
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


def _intensity(cid, compute=True):
    """Intensity features of one track (cached): {features} or {skipped: reason}. compute=False only looks in the
    cache (for tracks whose rating is already in their comment)."""
    c = db().get_content(ID=cid)
    if not c.FolderPath or not os.path.exists(c.FolderPath):
        return {"skipped": "file missing"}
    grid = L.load_grid(c)
    if not grid or len(grid["time"]) < 64:
        return {"skipped": "no beat grid"}
    key = f'{INT_VER}|{cid}|{os.path.getmtime(c.FolderPath)}|{hashlib.md5(json.dumps(grid["time"]).encode()).hexdigest()}'
    if key not in INT_CACHE and not compute:
        return {"skipped": "not analysed"}
    if key not in INT_CACHE:
        f = intensity.features(audio.decode(c.FolderPath, intensity.SR), grid)
        INT_CACHE[key] = {"features": f} if f else {"skipped": "track too short"}
        INT_PATH.write_text(json.dumps(INT_CACHE))
    return INT_CACHE[key]


def cmd_intensity(req):
    """Analyse one track's intensity features (the CLI calls this per track to show progress)."""
    return _intensity(req["contentId"])


def cmd_playlist_details(req):
    """One playlist for the analysis table and the suggested order, with intensity unless rateIntensity is false;
    also writes the HTML report."""
    d = playlist.details(db(), req["playlistId"], req.get("lastTrackEnd", "D"), req.get("maxBpmJumpPct", 4),
                         _intensity if req.get("rateIntensity", True) else None, req.get("tagName"))
    name = req.get("name") or "Playlist"
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in name).strip()
    d["html"] = str(OUT / f'playlist-{safe}-{time.strftime("%Y%m%d-%H%M%S")}.html')
    playlist.html(d["html"], name, d, req.get("keyNotation", "camelot"))
    return d


def cmd_playlist_tree(_):
    return L.playlist_tree(db())


def cmd_music_folders(req):
    return sync.folder_tree(req["musicFolder"], req.get("audioExtensions", []))


def cmd_health(req):
    r = health.check(db(), req.get("musicFolder"), req.get("audioExtensions", []), req.get("keepBackups", 10), req.get("ignore", []),
                     req.get("ignoreFolders", []))
    out = str(OUT / f'health-{time.strftime("%Y%m%d-%H%M%S")}.html')
    health.html(out, r)
    return {**health.summary(r), "html": out, "removable": len(cleanup.plan(db())["tracks"])}


def cmd_fix_apply(req):
    """Apply every recommended fix for missing files. target "rehearsal" or "live", as sync_apply."""
    if safety.rekordbox_running():
        raise RuntimeError("rekordbox is running — close it first")
    path = L.copy_db("rehearsal.db") if req["target"] == "rehearsal" else L.RB_DIR / "master.db"
    return fix.apply(path, req["musicFolder"], req.get("audioExtensions", []), req.get("ignoreFolders", []))


def cmd_cleanup_apply(req):
    """Remove the tracks whose file is missing and that are in no playlist (cleanup.py). target as fix_apply."""
    if safety.rekordbox_running():
        raise RuntimeError("rekordbox is running — close it first")
    path = L.copy_db("rehearsal.db") if req["target"] == "rehearsal" else L.RB_DIR / "master.db"
    return cleanup.apply(path)


def cmd_prune_backups(req):
    return safety.prune_backups(int(req["keep"]))


def _sync_args(req):
    return req["musicFolder"], req.get("audioExtensions", []), req.get("syncPlaylistFolder", ""), req.get("ignorePlaylists", [])


def cmd_sync_plan(req):
    return sync.plan(db(), *_sync_args(req), req.get("relocate", True), req.get("ignoreFolders", []))


def cmd_sync_apply(req):
    """target "rehearsal": a fresh copy of the library (nothing in rekordbox changes); "live": the real master.db."""
    if safety.rekordbox_running():
        raise RuntimeError("rekordbox is running — close it first")
    path = L.copy_db("rehearsal.db") if req["target"] == "rehearsal" else L.RB_DIR / "master.db"
    return sync.apply(path, *_sync_args(req), req["paths"], req.get("remove", False), req.get("relocate", True),
                      req.get("ignoreFolders", []))


def cmd_playlist_intensity(req):
    """One playlist's intensity ratings (no report): {tracks, toWrite}. tagName: the playlist's name in the comments."""
    return playlist.intensity_only(db(), req["playlistId"], _intensity, req.get("tagName"))


def cmd_playlist_check(req):
    """Why a playlist called `name` can't be created in `folder`, or null if it can."""
    return playlists.check(db(), req.get("folder", ""), req["name"])


def cmd_create_playlist(req):
    """target "rehearsal": a fresh copy of the library (nothing in rekordbox changes); "live": the real master.db."""
    if safety.rekordbox_running():
        raise RuntimeError("rekordbox is running — close it first")
    path = L.copy_db("rehearsal.db") if req["target"] == "rehearsal" else L.RB_DIR / "master.db"
    return playlists.create(path, req.get("folder", ""), req["name"], req["contentIds"])


def cmd_write_intensity(req):
    """Write {contentId: 1-5} for playlist `name` into the comments. target "rehearsal" or "live", as create_playlist."""
    if safety.rekordbox_running():
        raise RuntimeError("rekordbox is running — close it first")
    path = L.copy_db("rehearsal.db") if req["target"] == "rehearsal" else L.RB_DIR / "master.db"
    return comments.write(path, req["name"], req["ratings"])


def cmd_calibrate_kinds(req):
    title, rows, kinds = calibrate.learn_kinds(req["title"])
    return {"title": title, "kinds": kinds}


def cmd_calibrate_colours(req):
    title, colours = calibrate.learn_colours(req["title"])
    return {"title": title, "colours": colours}


CMDS = {"list_playlists": cmd_list_playlists, "list_tracks": cmd_list_tracks,
        "analyse": cmd_analyse, "write_cues": cmd_write_cues, "preflight": cmd_preflight,
        "backup": cmd_backup, "calibrate_kinds": cmd_calibrate_kinds, "calibrate_colours": cmd_calibrate_colours,
        "playlist_details": cmd_playlist_details,
        "health": cmd_health, "prune_backups": cmd_prune_backups,
        "sync_plan": cmd_sync_plan, "playlist_tree": cmd_playlist_tree, "music_folders": cmd_music_folders, "sync_apply": cmd_sync_apply,
        "intensity": cmd_intensity, "playlist_check": cmd_playlist_check, "create_playlist": cmd_create_playlist,
        "write_intensity": cmd_write_intensity, "playlist_intensity": cmd_playlist_intensity,
        "fix_apply": cmd_fix_apply, "cleanup_apply": cmd_cleanup_apply}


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
