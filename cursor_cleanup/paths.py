"""Where Cursor keeps its own data. Project folders are discovered, not guessed."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def support_dir() -> Path:
    """Cursor's configuration directory for this operating system."""
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Cursor"
    if sys.platform == "win32":
        root = os.environ.get("APPDATA")
        if not root:
            raise RuntimeError("APPDATA is not set")
        return Path(root) / "Cursor"
    config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config) if config else Path.home() / ".config"
    return base / "Cursor"


def database_path(support: Path | None = None) -> Path:
    root = support if support is not None else support_dir()
    return root / "User" / "globalStorage" / "state.vscdb"


def snapshot_roots(support: Path | None = None) -> Path:
    root = support if support is not None else support_dir()
    return root / "snapshots" / "roots"


def workspace_storage(support: Path | None = None) -> Path:
    root = support if support is not None else support_dir()
    return root / "User" / "workspaceStorage"
