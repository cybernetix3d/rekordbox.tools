import prompts from "prompts";

// rekordbox must be closed to copy or write its library. Returns false if the user gives up.
export async function waitForRekordboxClosed(w, onCancel) {
  while ((await w.call("preflight")).rekordboxRunning) {
    const { ok } = await prompts({ type: "confirm", name: "ok", message: "rekordbox is open. Quit it, then continue?", initial: true }, { onCancel });
    if (!ok) return false;
  }
  return true;
}

// Offer a backup of the library (default yes). `yes` takes the answer without asking.
// Returns the backup path, null for no backup, or false if the user gave up waiting for rekordbox to close.
export async function offerBackup(w, onCancel, { yes = null } = {}) {
  const want = yes ?? (await prompts({ type: "confirm", name: "ok", message: "Create a backup of your rekordbox library first?", initial: true }, { onCancel })).ok;
  if (!want) return null;
  if (!(await waitForRekordboxClosed(w, onCancel))) return false; // copying an open library can give a broken backup
  console.log("Backing up…");
  const path = await w.call("backup");
  console.log(`Backup: ${path}`);
  return path;
}

// Multiselect of playlists, or the given names/paths resolved to ids. Returns playlist ids.
export async function pickPlaylists(w, onCancel, names = []) {
  const playlists = await w.call("list_playlists");
  if (!names.length) {
    const r = await prompts({
      type: "multiselect", name: "ids", message: "Playlists", instructions: false, min: 1,
      choices: playlists.map((p) => ({ title: `${p.path} (${p.trackCount})`, value: p.id })),
    }, { onCancel });
    return r.ids;
  }
  return names.map((n) => {
    const p = playlists.find((x) => x.path === n || x.name === n);
    if (!p) throw new Error(`No playlist "${n}"`);
    return p.id;
  });
}
