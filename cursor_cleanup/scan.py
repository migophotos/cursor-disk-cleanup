"""Read chats, Cursor's checkpoint copies, and folders Cursor has opened.

The scan never deletes and never walks the whole home folder.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from cursor_cleanup.models import Chat, Inventory, ProjectFolder, SnapshotCopy
from cursor_cleanup.paths import database_path, snapshot_roots, workspace_storage

Progress = callable


def directory_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    if sys.platform != "win32":
        try:
            out = subprocess.run(
                ["du", "-sk", str(path)],
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            if out.returncode == 0 and out.stdout.split():
                return int(out.stdout.split()[0]) * 1024
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    total = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
    return total


def file_uri_to_path(uri: str) -> Path | None:
    if not isinstance(uri, str) or not uri.startswith("file:"):
        return None
    parsed = urlparse(uri)
    raw = unquote(parsed.path)
    if sys.platform == "win32" and raw.startswith("/") and len(raw) > 2 and raw[2] == ":":
        raw = raw[1:]
    if not raw:
        return None
    return Path(raw)


def snapshot_label(dirname: str) -> str:
    head, sep, tail = dirname.rpartition("-")
    if sep and len(tail) == 8 and all(char in "0123456789abcdef" for char in tail):
        return head or dirname
    return dirname


def git_remote(path: Path) -> str:
    """Origin URL, "local" when the folder is a git repo without origin, or ""."""
    try:
        inside = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return ""
    try:
        origin = subprocess.run(
            ["git", "-C", str(path), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "local"
    url = origin.stdout.strip()
    return url or "local"


def _folders_in_workspace_file(workspace_file: Path) -> list[Path]:
    try:
        data = json.loads(workspace_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    found: list[Path] = []
    for item in data.get("folders") or []:
        if not isinstance(item, dict):
            continue
        raw = item.get("path")
        if not isinstance(raw, str) or not raw:
            continue
        path = Path(raw)
        if not path.is_absolute():
            path = workspace_file.parent / path
        found.append(path)
    folder_uri = data.get("folder")
    if isinstance(folder_uri, str):
        parsed = file_uri_to_path(folder_uri)
        if parsed is not None:
            found.append(parsed)
    return found


def project_folders(support: Path) -> list[Path]:
    """Folders Cursor has opened. Skips Cursor's own directory and the home folder."""
    storage = workspace_storage(support)
    found: list[Path] = []
    if not storage.is_dir():
        return []
    for entry in storage.iterdir():
        manifest = entry / "workspace.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(data.get("folder"), str):
            path = file_uri_to_path(data["folder"])
            if path is not None:
                found.append(path)
            continue
        if isinstance(data.get("workspace"), str):
            workspace = file_uri_to_path(data["workspace"])
            if workspace is None:
                continue
            found.extend(_folders_in_workspace_file(workspace))
    support_real = support.expanduser().resolve()
    home = Path.home().resolve()
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in found:
        try:
            real = path.expanduser().resolve()
        except OSError:
            continue
        if real in seen or real == home or real == Path(real.anchor):
            continue
        if real == support_real or support_real in real.parents or real in support_real.parents:
            continue
        seen.add(real)
        unique.append(real)
    unique.sort(key=lambda item: str(item).lower())
    return unique


def _load_headers(connection) -> list[dict]:
    rows = []
    query = "SELECT composerId, isSubagent, value FROM composerHeaders"
    for composer_id, is_subagent, value in connection.execute(query):
        try:
            payload = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            payload = {}
        info = payload.get("subagentInfo") if isinstance(payload, dict) else None
        if not isinstance(info, dict):
            info = {}
        updated = payload.get("lastUpdatedAt") if isinstance(payload, dict) else None
        name = payload.get("name") if isinstance(payload, dict) else ""
        rows.append({
            "id": composer_id,
            "subagent": bool(is_subagent),
            "name": name if isinstance(name, str) else "",
            "updated_ms": updated if isinstance(updated, int) else None,
            "parent_id": info.get("parentComposerId") or "",
            "root_id": info.get("rootParentConversationId") or "",
        })
    return rows


def descendant_ids(headers: list[dict], root_id: str) -> set[str]:
    """The chat itself and every subagent that belongs to it."""
    found = {root_id}
    changed = True
    while changed:
        changed = False
        for header in headers:
            if header["id"] in found:
                continue
            if header["parent_id"] in found or header["root_id"] in found:
                found.add(header["id"])
                changed = True
    return found


def _bubble_counts(connection, progress: Progress | None) -> dict[str, int]:
    counts: dict[str, int] = {}
    seen = 0
    query = "SELECT key FROM cursorDiskKV WHERE key >= 'bubbleId:' AND key < 'bubbleId;'"
    for (key,) in connection.execute(query):
        seen += 1
        if progress is not None and seen % 200000 == 0:
            progress(seen)
        rest = key[len("bubbleId:"):]
        composer_id = rest.split(":", 1)[0]
        if composer_id:
            counts[composer_id] = counts.get(composer_id, 0) + 1
    return counts


def load_chats(database: Path, progress: Progress | None = None) -> list[Chat]:
    import sqlite3

    if not database.is_file():
        return []
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        headers = _load_headers(connection)
        counts = _bubble_counts(connection, progress)
    finally:
        connection.close()
    chats: list[Chat] = []
    for header in headers:
        if header["subagent"]:
            continue
        members = descendant_ids(headers, header["id"])
        messages = sum(counts.get(member, 0) for member in members)
        chats.append(Chat(
            id=header["id"],
            name=header["name"],
            updated_ms=header["updated_ms"],
            messages=messages,
        ))
    chats.sort(key=lambda chat: (chat.messages, chat.updated_ms or 0), reverse=True)
    return chats


def load_snapshots(support: Path) -> list[SnapshotCopy]:
    roots = snapshot_roots(support)
    if not roots.is_dir():
        return []
    copies: list[SnapshotCopy] = []
    for entry in roots.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        copies.append(SnapshotCopy(
            path=entry.resolve(),
            label=snapshot_label(entry.name),
            size=directory_size(entry),
        ))
    copies.sort(key=lambda item: item.size, reverse=True)
    return copies


def load_project_folders(support: Path) -> list[ProjectFolder]:
    folders: list[ProjectFolder] = []
    for path in project_folders(support):
        missing = not path.is_dir()
        folders.append(ProjectFolder(
            path=path,
            size=None if missing else directory_size(path),
            remote="" if missing else git_remote(path),
            missing=missing,
        ))
    return folders


def load_inventory(support: Path, progress: Progress | None = None) -> Inventory:
    database = database_path(support)
    db_bytes = database.stat().st_size if database.is_file() else 0
    return Inventory(
        db_bytes=db_bytes,
        chats=tuple(load_chats(database, progress)),
        snapshots=tuple(load_snapshots(support)),
        folders=tuple(load_project_folders(support)),
    )
