"""Guards around writing to the library: is rekordbox open, and backups."""
import shutil, subprocess, time
from pathlib import Path

import rekordbox as L

BACKUP_SOURCES = {
    "Library-Pioneer/rekordbox": L.RB_DIR,
    "ApplicationSupport-Pioneer/rekordbox6": Path.home() / "Library/Application Support/Pioneer/rekordbox6",
    "ApplicationSupport-Pioneer/rekordboxAgent": Path.home() / "Library/Application Support/Pioneer/rekordboxAgent",
}


def rekordbox_running():
    """True if the rekordbox app is open. Checks the process path as well as the name, plus pyrekordbox's own lookup."""
    if subprocess.run(["pgrep", "-f", "rekordbox.app/Contents/MacOS/rekordbox$"], capture_output=True).returncode == 0:
        return True
    from pyrekordbox.utils import get_rekordbox_pid
    return bool(get_rekordbox_pid())


def backup():
    dst = L.ROOT / "backup" / time.strftime("%Y-%m-%d_%H%M%S")
    for rel, src in BACKUP_SOURCES.items():
        if src.exists():
            shutil.copytree(src, dst / rel, symlinks=True)
    return str(dst)
