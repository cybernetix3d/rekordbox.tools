// Settings: view and change config.json, and calibrate hot cue slots and colours.
import prompts from "prompts";
import { askFolder, getPath, loadConfig, setConfig } from "../config.mjs";
import { c } from "../ui.mjs";

const SETTINGS = [
  { key: "musicFolder", label: "Music folder", type: "folder" },
  { key: "syncPlaylistFolder", label: "rekordbox playlist folder to sync into (empty = top level)", type: "text" },
  { key: "audioExtensions", label: "Audio file types to sync", type: "list" },
  { key: "sync.defaultMode", label: "Default sync mode", type: "select", choices: [["add", "Only add tracks"], ["add-remove", "Add and remove tracks"]] },
  { key: "ignorePlaylists", label: "Ignored rekordbox playlists and playlist folders", type: "ignore" },
  { key: "ignoreFolders", label: "Ignored folders in your music folder", type: "musicFolders" },
  { key: "backupBeforeWrite", label: "Back up before writing to rekordbox", type: "select", choices: [["ask", "Ask each time"], ["always", "Always"], ["never", "Never"]] },
  { key: "keepBackups", label: "Backups to keep when pruning", type: "number", min: 1 },
  { key: "keyNotation", label: "Key notation", type: "select", choices: [["camelot", "Camelot (8A)"], ["musical", "Musical (Am)"]] },
  { key: "setTime.lastTrackEnd", label: "Set time: last track ends at", type: "select", choices: [["D", "Hot cue D"], ["end", "The end of the track"]] },
  { key: "suggestedPlaylistFolder", label: "rekordbox playlist folder for suggested orders (empty = top level)", type: "text" },
  { key: "flow.maxBpmJumpPct", label: "Flow: flag BPM jumps above (%)", type: "number", min: 0, float: true },
  { key: "cues.minConfidence", label: "Hot cues: minimum confidence (0–1)", type: "number", min: 0, max: 1, float: true },
  { key: "rekordboxDir", label: "rekordbox library folder (restart to apply)", type: "folder" },
];

const show = (s, v) => {
  if (Array.isArray(v)) return v.length ? v.join(", ") : c.dim("none");
  if (s.type === "select") return s.choices.find(([k]) => k === v)?.[1] ?? v;
  return v === "" || v == null ? c.dim("not set") : String(v);
};

export async function run(w, onCancel) {
  for (;;) {
    const cfg = loadConfig();
    const pre = await w.call("preflight");
    const { pick } = await prompts({
      type: "select", name: "pick", message: "Settings",
      choices: [
        ...SETTINGS.map((s) => ({ title: `${s.label}: ${c.bold(show(s, getPath(cfg, s.key)))}`, value: s })),
        { title: `Calibrate hot cue slots: ${c.bold(pre.kindsConfirmed ? "done" : "not yet (needed to write cues)")}`, value: "kinds" },
        { title: `Calibrate hot cue colours: ${c.bold(pre.coloured ? "done" : "not yet (cues are uncoloured)")}`, value: "colours" },
        { title: "Back", value: "back" },
      ],
    }, { onCancel });
    if (pick === "back") return;
    if (pick === "kinds" || pick === "colours") { await calibrate(w, pick, onCancel); continue; }
    const value = await edit(w, pick, getPath(cfg, pick.key), onCancel);
    if (value !== undefined) setConfig(pick.key, value);
  }
}

async function edit(w, s, current, onCancel) {
  const ask = (q) => prompts({ name: "v", message: s.label, ...q }, { onCancel }).then((r) => r.v);
  switch (s.type) {
    case "folder":
      return askFolder(s.label, current || "~", onCancel);
    case "text":
      return (await ask({ type: "text", initial: current })).trim();
    case "list":
      return (await ask({ type: "text", initial: current.join(", "), message: `${s.label} (comma separated)` }))
        .split(",").map((x) => x.trim().replace(/^\./, "").toLowerCase()).filter(Boolean);
    case "select":
      return ask({ type: "select", choices: s.choices.map(([value, title]) => ({ title, value })), initial: Math.max(0, s.choices.findIndex(([k]) => k === current)) });
    case "number":
      return ask({ type: "number", initial: current, min: s.min, max: s.max, float: s.float, round: s.float ? 2 : 0 });
    case "ignore": {
      // playlists and playlist folders; an ignored folder covers everything inside it
      const tree = await w.call("playlist_tree");
      const gone = current.filter((p) => !tree.some((x) => x.path === p)).map((path) => ({ path, folder: false, gone: true }));
      const picked = await ask({
        type: "autocompleteMultiselect", instructions: false, hint: "type to filter, ↑↓ to scroll, space to tick, enter to save",
        optionsPerPage: Math.max(10, (process.stdout.rows || 30) - 8),
        choices: [...tree, ...gone].map((x) => ({
          title: (x.folder ? `📁 ${x.path}/  ${c.dim("playlist folder: everything inside it")}` : `   ${x.path}`)
            + (x.gone ? c.dim("  (not in rekordbox any more)") : ""),
          value: x.path, selected: current.includes(x.path),
        })),
      });
      // a playlist inside a ticked folder is already covered
      return picked.filter((p) => !picked.some((f) => f !== p && p.startsWith(f + "/")));
    }
    case "musicFolders": {
      // folders inside the music folder; an ignored folder covers everything inside it
      const cfg = loadConfig();
      if (!cfg.musicFolder) { console.log("Set your music folder first."); return undefined; }
      const tree = await w.call("music_folders", { musicFolder: cfg.musicFolder, audioExtensions: cfg.audioExtensions });
      const gone = current.filter((p) => !tree.some((x) => x.path === p)).map((path) => ({ path, gone: true }));
      const picked = await ask({
        type: "autocompleteMultiselect", instructions: false, hint: "type to filter, ↑↓ to scroll, space to tick, enter to save",
        message: `${s.label} (${cfg.musicFolder})`, optionsPerPage: Math.max(10, (process.stdout.rows || 30) - 8),
        choices: [...tree, ...gone].map((x) => ({
          title: `📁 ${x.path}/` + (x.gone ? c.dim("  (not there any more)")
            : c.dim(`  ${x.files ? `${x.files} file${x.files === 1 ? "" : "s"}` : ""}${x.files && x.parent ? " + " : ""}${x.parent ? "subfolders" : ""}`)),
          value: x.path, selected: current.includes(x.path),
        })),
      });
      return picked.filter((p) => !picked.some((f) => f !== p && p.startsWith(f + "/")));
    }
  }
}

async function calibrate(w, what, onCancel) {
  console.log(what === "kinds"
    ? "\nOn any one track in rekordbox, keep hot cue A (the automatic one on the first beat) and set hot cues B, C, D and E after it, left to right. Then quit rekordbox."
    : "\nOn any one track with exactly five hot cues (A–E), colour them the way you want in rekordbox (for example C yellow, D orange, E red). Then quit rekordbox.");
  const { title } = await prompts({ type: "text", name: "title", message: "Track title (or part of it)" }, { onCancel });
  if (!title?.trim()) return;
  try {
    const r = await w.call(what === "kinds" ? "calibrate_kinds" : "calibrate_colours", { title: title.trim() });
    console.log(c.green(`Saved from "${r.title}".`));
  } catch (e) {
    console.log(c.red(e.message));
  }
}
