// Library health report: only reads, except pruning old backups when asked.
import { spawn } from "node:child_process";
import prompts from "prompts";
import { loadConfig } from "../config.mjs";
import { c } from "../ui.mjs";

export async function run(w, onCancel) {
  const cfg = loadConfig();
  console.log("Checking the library…");
  const r = await w.call("health", { musicFolder: cfg.musicFolder, audioExtensions: cfg.audioExtensions, keepBackups: cfg.keepBackups, ignore: cfg.ignorePlaylists, ignoreFolders: cfg.ignoreFolders });
  console.log(`\n${c.bold("Library health")} (${r.total} tracks)\n`);
  const line = (n, label) => console.log(`${n ? c.yellow(String(n).padStart(5)) : c.green("    ✓")}  ${label}`);
  for (const [id, label] of r.issues) line(r.counts[id], label);
  if (cfg.musicFolder) line(r.counts.newFiles, `Files in your music folder that rekordbox doesn't have (${r.newFileFolders} folders)`);
  else console.log(c.dim("        Set a music folder in Settings to also find moved files and files rekordbox doesn't have."));
  line(r.prune.length, `Backups beyond the newest ${r.keepBackups}`);
  if (r.worstPlaylists.length) {
    console.log(`\n${c.bold("Playlists with the most issues")} ${c.dim("(not counting missing hot cues)")}`);
    for (const [p, n] of r.worstPlaylists) console.log(`  ${String(n).padStart(4)}  ${p}`);
  }
  if (r.counts.moved) console.log(`\n${r.counts.moved} missing tracks were found in your music folder under a new path: Sync folders to playlists can relocate them and keep their cues.`);
  console.log(`\nFull report, organised by playlist: ${r.html}`);

  if (r.prune.length) {
    const { ok } = await prompts({ type: "confirm", name: "ok", message: `Delete the ${r.prune.length} oldest backup(s), keeping the newest ${cfg.keepBackups}?`, initial: false }, { onCancel });
    if (ok) console.log(`Deleted ${(await w.call("prune_backups", { keep: cfg.keepBackups })).length} backup(s).`);
  }
  const { open } = await prompts({ type: "confirm", name: "open", message: "Open the full report in your browser?", initial: true }, { onCancel });
  if (open) spawn("open", [r.html], { stdio: "ignore", detached: true }).unref();
}
