// Playlist analysis: BPM, key, length, cues and flow per track, average BPM, a suggested order and the set time.
import { spawn } from "node:child_process";
import prompts from "prompts";
import { loadConfig } from "../config.mjs";
import { c, mmss, pickPlaylist, table } from "../ui.mjs";

export async function run(w, onCancel) {
  const cfg = loadConfig();
  const pl = await pickPlaylist(w, onCancel);
  const d = await w.call("playlist_details", {
    playlistId: pl.id, name: pl.path, lastTrackEnd: cfg.setTime.lastTrackEnd,
    maxBpmJumpPct: cfg.flow.maxBpmJumpPct, keyNotation: cfg.keyNotation,
  });
  if (!d.tracks.length) { console.log("That playlist is empty."); return; }
  const key = (t) => (cfg.keyNotation === "musical" ? t.musical : t.camelot) ?? "?";
  const label = (t) => `${t.artist} – ${t.title}`;

  console.log(`\n${c.bold(pl.path)}\n`);
  table(
    [{ title: "#", align: "right" }, { title: "Track", flex: true }, { title: "BPM", align: "right" }, { title: "Key" },
      { title: "Length", align: "right" }, { title: "Cues" }, ...(d.setTime != null ? [{ title: "In at", align: "right" }] : []), { title: "Flow" }],
    d.tracks.map((t, i) => {
      const f = t.flow;
      const flow = f ? [f.keyClash && c.yellow("⚠ key"), f.bpmJump && c.yellow(`⚠ ${f.bpmJumpPct}% BPM`)].filter(Boolean).join(" ") : "";
      return [String(i + 1), label(t), t.bpm.toFixed(1), c.hex(` ${key(t).padEnd(3)} `, t.keyColour, t.keyText), mmss(t.length),
        t.hasCues ? c.green("✓") : c.red("✗"), ...(d.setTime != null ? [mmss(t.setMixIn)] : []), flow];
    }),
  );

  console.log(`\n${d.tracks.length} tracks · ${mmss(d.totalLength)} total length · average BPM ${c.bold(d.avgBpm ?? "–")}`);
  if (d.setTime != null) {
    console.log(`Estimated set time: ${c.bold(mmss(d.setTime))} at ${d.avgBpm} BPM (first track from A, the rest from B, last track to ${d.lastTrackEnd === "end" ? "the end" : "D"}). "In at" is when each track starts mixing in.`);
  } else {
    console.log(`Set time needs hot cues A–D on ${d.missingCues.length} of ${d.tracks.length} tracks:`);
    for (const i of d.missingCues.slice(0, 10)) console.log(c.dim(`  ${i + 1}. ${label(d.tracks[i])}`));
    if (d.missingCues.length > 10) console.log(c.dim(`  … and ${d.missingCues.length - 10} more`));
  }
  if (d.clashes) console.log(`${d.clashes} transition(s) flagged: a clashing key, or a BPM jump above ${cfg.flow.maxBpmJumpPct}%.`);
  if (d.suggestedOrder) {
    console.log(`\nSuggested order (harmonic first, then closest BPM; not saved):`);
    d.suggestedOrder.forEach((i, n) => console.log(`  ${String(n + 1).padStart(2)}. ${c.hex(` ${key(d.tracks[i]).padEnd(3)} `, d.tracks[i].keyColour, d.tracks[i].keyText)} ${d.tracks[i].bpm.toFixed(1)}  ${label(d.tracks[i])}`));
  }

  console.log(`\nReport: ${d.html}`);
  const { open } = await prompts({ type: "confirm", name: "open", message: "Open the report in your browser?", initial: true }, { onCancel });
  if (open) spawn("open", [d.html], { stdio: "ignore", detached: true }).unref();
}
