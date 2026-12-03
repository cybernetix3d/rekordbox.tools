---
paths:
  - "cli/**"
---

# Node CLI

- ESM `.mjs`, Node 18+, no build step. `prompts` is the only dependency.
- The CLI never touches the library itself. It calls the worker with `w.call(cmd, args)`; a new command goes in `CMDS` in `engine/worker.py`.
- One file per tool in `cli/commands/`, exporting `run(...)`; register it in both `tools` and the menu choices in `cli/index.mjs`.
- Every `prompts` call passes `{ onCancel }`.
- Terminal colour and tables come from `cli/ui.mjs`, which drops colour when stdout isn't a TTY.
- A new setting needs: a default in `DEFAULTS` (`cli/config.mjs`), an entry in `SETTINGS` (`cli/commands/settings.mjs`), the value passed to the worker, and a README row. Python reads `config.json` only for `rekordboxDir` and the calibration.
- Save settings with `setConfig`, which re-reads the file so values written by Python survive.
- Any command-line argument at all skips the menu and runs the hot cue tool.
