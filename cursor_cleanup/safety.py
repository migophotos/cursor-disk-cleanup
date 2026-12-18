"""Refuse paths that would delete the home folder, the disk root, or Cursor itself."""

from __future__ import annotations

from pathlib import Path


class UnsafePath(Exception):
    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


def _resolved(path: Path) -> Path:
    return path.expanduser().resolve()


def ensure_snapshot_deletable(path: Path, roots: Path) -> Path:
    if path.is_symlink():
        raise UnsafePath(path, "refusing to follow a link")
    real = _resolved(path)
    root = _resolved(roots)
    if real.parent != root:
        raise UnsafePath(real, "not a snapshot directory")
    if not real.is_dir():
        raise UnsafePath(real, "snapshot is not a directory")
    return real


def ensure_folder_deletable(path: Path, allowed: set[Path], support: Path, home: Path) -> Path:
    if path.is_symlink():
        raise UnsafePath(path, "refusing to follow a link")
    real = _resolved(path)
    allowed_real = {_resolved(item) for item in allowed}
    if real not in allowed_real:
        raise UnsafePath(real, "folder was not opened in Cursor")
    support_real = _resolved(support)
    home_real = _resolved(home)
    if real == Path(real.anchor) or real == home_real or real == support_real:
        raise UnsafePath(real, "refusing to delete this directory")
    if real in home_real.parents:
        raise UnsafePath(real, "refusing to delete this directory")
    if support_real in real.parents or real in support_real.parents:
        raise UnsafePath(real, "refusing to delete Cursor's own data")
    if not real.is_dir():
        raise UnsafePath(real, "folder is not on disk")
    return real
