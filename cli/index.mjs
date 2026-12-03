import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import prompts from "prompts";
import { startWorker } from "./worker.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// ---- args
const argv = process.argv.slice(2);
const opt = { playlist: [], mode: null, sample: 0, seed: 1, ids: [], includeLow: false, yes: false, allowTruth: false };
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "--playlist") opt.playlist.push(argv[++i]);
  else if (a === "--mode") opt.mode = argv[++i];
  else if (a === "--sample") opt.sample = Number(argv[++i]);
  else if (a === "--seed") opt.seed = Number(argv[++i]);
  else if (a === "--tracks") opt.ids = argv[++i].split(",");
  else if (a === "--include-low") opt.includeLow = true;
  else if (a === "--yes") opt.yes = true;
  else if (a === "--allow-truth") opt.allowTruth = true;
}

// ---- environment check
const missing = [];
if (!fs.existsSync(path.join(root, ".venv/bin/python"))) missing.push("python3.11 -m venv .venv && .venv/bin/pip install -r analyzer/requirements.txt");
if (spawnSync("ffmpeg", ["-version"]).status !== 0) missing.push("brew install ffmpeg");
if (missing.length) {
  console.error("Setup needed:\n  " + missing.join("\n  "));
  process.exit(1);
}

// seeded shuffle (mulberry32)
function rng(seed) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const bb = (c) => (c ? `${c.bar}.${c.beatInBar}` : "–");

const w = startWorker();
const onCancel = () => { w.close(); process.exit(130); };

console.log("Loading library…");
const playlists = await w.call("list_playlists");

let chosen = opt.playlist;
if (!chosen.length) {
  const r = await prompts({
    type: "multiselect", name: "ids", message: "Playlists", instructions: false, min: 1,
    choices: playlists.map((p) => ({ title: `${p.path} (${p.trackCount})`, value: p.id })),
  }, { onCancel });
  chosen = r.ids;
} else {
  chosen = chosen.map((n) => {
    const p = playlists.find((x) => x.path === n || x.name === n);
    if (!p) { console.error(`No playlist "${n}"`); process.exit(1); }
    return p.id;
  });
}

// offer a backup as soon as the playlists are chosen, in every mode. --yes takes the safe answer (not needed for a dry run).
let backupPath = null;
const wantBackup = opt.yes ? opt.mode !== "dry"
  : (await prompts({ type: "confirm", name: "ok", message: "Create a backup of your rekordbox library first?", initial: true }, { onCancel })).ok;
if (wantBackup) {
  // copying the library while rekordbox has it open can give a broken backup
  while ((await w.call("preflight")).rekordboxRunning) {
    const { ok } = await prompts({ type: "confirm", name: "ok", message: "rekordbox is open. Quit it, then continue?", initial: true }, { onCancel });
    if (!ok) { w.close(); process.exit(0); }
  }
  console.log("Backing up…");
  backupPath = await w.call("backup");
  console.log(`Backup: ${backupPath}`);
}

let mode = opt.mode;
if (!mode) {
  mode = (await prompts({
    type: "select", name: "mode", message: "Mode",
    choices: [
      { title: "Write to rekordbox library (default; rekordbox must be closed when writing)", value: "db" },
      { title: "Dry run (report and timestamps only)", value: "dry" },
      { title: "XML file (import in rekordbox by hand)", value: "xml" },
    ],
  }, { onCancel })).mode;
}

if (mode === "db" && !(await w.call("preflight")).kindsConfirmed) {
  console.error(`Hot cue slot numbers aren't confirmed yet: run  npm run kinds -- "<track title>"  first (see SPEC 6.2).`);
  w.close(); process.exit(1);
}

let tracks = await w.call("list_tracks", { playlistIds: chosen });
const playlistNames = {};
if (opt.ids.length) tracks = tracks.filter((t) => opt.ids.includes(t.contentId));
const missingFiles = tracks.filter((t) => !t.exists).length;
const noGrid = tracks.filter((t) => t.exists && !t.hasGrid).length;
let todo = tracks.filter((t) => t.exists && t.hasGrid);
if (opt.sample) {
  const r = rng(opt.seed);
  todo = todo.map((t) => [r(), t]).sort((a, b) => a[0] - b[0]).slice(0, opt.sample).map((x) => x[1]);
}
const replacing = todo.filter((t) => t.existingCues.some((c) => c.slot <= 3)).length;
console.log(`${tracks.length} tracks, ${missingFiles} missing files, ${noGrid} without a grid, ${replacing} with hot cues A–D that will be replaced; analysing ${todo.length}.`);
// the Truth playlist is the hand-set reference: keep it out of writes unless asked
const truth = todo.filter((t) => t.inTruth);
if (mode !== "dry" && truth.length && !opt.allowTruth) {
  console.log(`\n${truth.length} of these tracks are in the "Truth" playlist (your hand-set reference; their memory cues are never touched, but hot cues A–D would be replaced):`);
  for (const t of truth) console.log(`  - ${t.artist} – ${t.title}`);
  const { keep } = await prompts({ type: "select", name: "keep", message: "Truth tracks", choices: [
    { title: "Leave the Truth tracks out", value: true }, { title: "Overwrite them too", value: false }] }, { onCancel });
  if (keep) todo = todo.filter((t) => !t.inTruth);
}
if (!opt.yes && mode !== "dry") {
  const { ok } = await prompts({ type: "confirm", name: "ok", message: `Continue (${mode})?`, initial: true }, { onCancel });
  if (!ok) { w.close(); process.exit(0); }
}

const results = [];
for (const [i, t] of todo.entries()) {
  const label = `[${i + 1}/${todo.length}] ${t.artist} – ${t.title}`;
  try {
    const r = await w.call("analyse", { contentId: t.contentId });
    results.push(r);
    const c = Object.fromEntries(r.cues.map((x) => [x.num, x]));
    console.log(`${label} … mix in ${bb(c[1])} → ${bb(c[2])}, mix out ${bb(c[3])} → ${bb(c[4])} (${r.confidence})${r.status === "ok" ? "" : " [" + r.status + "]"}`);
  } catch (e) {
    results.push({ ...t, status: "skipped", reason: e.message, cues: [] });
    console.log(`${label} … ERROR ${e.message}`);
  }
}
for (const t of tracks.filter((t) => !t.exists || !t.hasGrid)) {
  results.push({ ...t, status: "skipped", reason: t.exists ? "no beat grid" : "file missing", cues: [] });
}

const analysed = results.filter((r) => r.contentId && r.cues);
// the database can only be written with rekordbox closed: wait for it rather than throw the analysis away
while (mode === "db" && (await w.call("preflight")).rekordboxRunning) {
  const { ok } = await prompts({ type: "confirm", name: "ok", message: "rekordbox is open. Quit it, then continue?", initial: true }, { onCancel });
  if (!ok) { console.log("Nothing written."); w.close(); process.exit(0); }
}
let out;
try {
  out = await w.call("write_cues", {
    mode, contentIds: analysed.map((r) => r.contentId), includeLow: opt.includeLow, playlistNames,
  });
} catch (e) {
  console.error("Write failed: " + e.message);
  w.close();
  process.exit(1);
}

console.log("\nHot cues (slot · time · bar.beat):");
for (const r of analysed.filter((r) => r.cues.length)) {
  console.log(`${r.artist} – ${r.title} [${r.status}, ${r.confidence}]`);
  for (const c of r.cues) console.log(`   ${c.letter}  ${Math.floor(c.time / 60)}:${(c.time % 60).toFixed(3).padStart(6, "0")}  ${bb(c)}`);
}
const review = analysed.filter((r) => r.status === "review");
console.log(`\nWritten: ${out.written}   Needs review: ${review.length}   Skipped: ${out.skipped.length}`);
for (const s of out.skipped) console.log(`  - ${s.title}: ${s.reason}`);
console.log(`CSV:    ${out.csv}\nReport: ${out.report}`);
if (out.xml) console.log(`XML:    ${out.xml}\nBackup: ${backupPath ?? "none"}\nImport it in rekordbox: Preferences → Advanced → Database → rekordbox xml, then All Tracks → select → Import to Collection.`);
if (mode === "db" && out.written) console.log(`Backup: ${backupPath ?? "none"}\nWritten to the rekordbox library and read back OK. Open rekordbox and check hot cues A–D.${(await w.call("preflight")).coloured ? "" : "\nCues are uncoloured; to colour them see: npm run colours"}${backupPath ? `\nTo undo: quit rekordbox, then  rsync -a --delete "${backupPath}/Library-Pioneer/rekordbox/" ~/Library/Pioneer/rekordbox/` : ""}`);
w.close();
