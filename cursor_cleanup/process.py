"""Whether the Cursor application itself is running.

Closing a window is not enough: the process has to be gone before anything is deleted.
"""

from __future__ import annotations

import os
import subprocess
import sys


class CursorIsOpen(Exception):
    """Deletion is refused while the Cursor process is still running."""


def cursor_running() -> bool:
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["tasklist", "/NH", "/FI", "IMAGENAME eq Cursor.exe"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return "Cursor.exe" in out.stdout
    try:
        out = subprocess.run(
            ["ps", "-ax", "-o", "command="],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    for line in out.stdout.splitlines():
        if "cursor_cleanup" in line or "cursor-disk-cleanup" in line:
            continue
        if sys.platform == "darwin":
            if (
                "Cursor.app/Contents/MacOS/Cursor" in line
                and "Helper" not in line
                and "CursorUIViewService" not in line
            ):
                return True
            continue
        parts = line.split()
        if not parts:
            continue
        base = os.path.basename(parts[0]).lower()
        if base in {"cursor", "cursor.exe"}:
            return True
    return False
