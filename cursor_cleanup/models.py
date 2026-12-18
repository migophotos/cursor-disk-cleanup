"""Rows the window shows. Nothing here is marked for deletion by itself."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chat:
    id: str
    name: str
    updated_ms: int | None
    messages: int


@dataclass(frozen=True)
class SnapshotCopy:
    """One agent checkpoint directory under snapshots/roots. Not the project itself."""

    path: Path
    label: str
    size: int


@dataclass(frozen=True)
class ProjectFolder:
    """A folder Cursor has opened. `missing` means the folder is no longer on disk."""

    path: Path
    size: int | None
    remote: str
    missing: bool


@dataclass(frozen=True)
class Inventory:
    db_bytes: int
    chats: tuple[Chat, ...]
    snapshots: tuple[SnapshotCopy, ...]
    folders: tuple[ProjectFolder, ...]
