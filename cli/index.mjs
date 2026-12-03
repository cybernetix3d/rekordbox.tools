import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { startWorker } from "./worker.mjs";
import * as cues from "./commands/cues.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// ---- args (the cue tool's flags)
const argv = process.argv.slice(2);
const opt = { playlist: [], mode: null, sample: 0, seed: 1, ids: [], includeLow: false, yes: false };
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "--playlist") opt.playlist.push(argv[++i]);
  else if (a === "--mode") opt.mode = argv[++i];
  else if (a === "--sample") opt.sample = Number(argv[++i]);
  else if (a === "--seed") opt.seed = Number(argv[++i]);
  else if (a === "--tracks") opt.ids = argv[++i].split(",");
  else if (a === "--include-low") opt.includeLow = true;
  else if (a === "--yes") opt.yes = true;
}

// ---- environment check
const missing = [];
if (!fs.existsSync(path.join(root, ".venv/bin/python"))) missing.push("python3.11 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt");
if (spawnSync("ffmpeg", ["-version"]).status !== 0) missing.push("brew install ffmpeg");
if (missing.length) {
  console.error("Setup needed:\n  " + missing.join("\n  "));
  process.exit(1);
}

const w = startWorker();
const onCancel = () => { w.close(); process.exit(130); };
try {
  await cues.run(w, opt, onCancel);
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
} finally {
  w.close();
}
