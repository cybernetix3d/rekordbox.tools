// Analyse playlists and set hot cues A–D.
import prompts from "prompts";
import { offerBackup, pickPlaylists, waitForRekordboxClosed } from "../ui.mjs";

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

export async function run(w, opt, onCancel) {
  console.log("Loading library…");
  const chosen = await pickPlaylists(w, onCancel, opt.playlist);

  // offer a backup as soon as the playlists are chosen, in every mode. --yes takes the safe answer (not needed for a dry run).
  const backupPath = await offerBackup(w, onCancel, { yes: opt.yes ? opt.mode !== "dry" : null });
  if (backupPath === false) return;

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
    throw new Error(`Hot cue slot numbers aren't confirmed yet: run  npm run kinds -- "<track title>"  first.`);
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
  if (!opt.yes && mode !== "dry") {
    const { ok } = await prompts({ type: "confirm", name: "ok", message: `Continue (${mode})?`, initial: true }, { onCancel });
    if (!ok) return;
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
  if (mode === "db" && !(await waitForRekordboxClosed(w, onCancel))) { console.log("Nothing written."); return; }
  let out;
  try {
    out = await w.call("write_cues", {
      mode, contentIds: analysed.map((r) => r.contentId), includeLow: opt.includeLow, playlistNames,
    });
  } catch (e) {
    throw new Error("Write failed: " + e.message);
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
  const pre = await w.call("preflight");
  if (mode === "db" && out.written) console.log(`Backup: ${backupPath ?? "none"}\nWritten to the rekordbox library and read back OK. Open rekordbox and check hot cues A–D.${pre.coloured ? "" : "\nCues are uncoloured; to colour them see: npm run colours"}${backupPath ? `\nTo undo: quit rekordbox, then  rsync -a --delete "${backupPath}/Library-Pioneer/rekordbox/" "${pre.rekordboxDir}/"` : ""}`);
}
