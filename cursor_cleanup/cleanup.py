"""Delete only the chats, snapshot copies, and folders the user marked.

Chat rows stay in the database file until it is compacted. Compaction needs a
second copy of what remains, so it is skipped when the disk is too full.
"""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from cursor_cleanup.process import CursorIsOpen, cursor_running
from cursor_cleanup.safety import ensure_folder_deletable, ensure_snapshot_deletable
from cursor_cleanup.scan import _load_headers, descendant_ids

KEY_PREFIXES = (
    "bubbleId:",
    "checkpointId:",
    "ofsContent:",
    "codeBlockPartialInlineDiffFates:",
    "composerData:",
    "composerConvHeaders:",
)

Progress = callable


@dataclass(frozen=True)
class CleanupResult:
    snapshots_removed: int
    folders_removed: int
    chats_removed: int
    db_bytes_after: int
    vacuumed: bool
    vacuum_note: str


def state_bytes(value: bytes | str) -> bytes:
    try:
        payload = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return b""
    encoded = payload.get("conversationState") if isinstance(payload, dict) else ""
    if not isinstance(encoded, str) or not encoded.startswith("~"):
        return b""
    encoded = encoded[1:]
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    try:
        return base64.b64decode(encoded + padding)
    except ValueError:
        return b""


def as_bytes(value: bytes | str | None) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8", "surrogateescape")
    return b""


def hashes_in(raw: bytes, known: set[str]) -> list[str]:
    """32-byte fields that are real blob ids. Other bytes are ignored."""
    found: list[str] = []
    index = 0
    limit = len(raw) - 33
    while index < limit:
        if raw[index + 1] == 32 and (raw[index] & 7) == 2:
            digest = raw[index + 2:index + 34].hex()
            if digest in known:
                found.append(digest)
            index += 34
            continue
        index += 1
    return found


def expand_drop(headers: list[dict], drop_roots: set[str]) -> set[str]:
    drop: set[str] = set()
    for root in drop_roots:
        drop.update(descendant_ids(headers, root))
    return drop


def _blob_pool(connection: sqlite3.Connection) -> tuple[set[str], set[str]]:
    agent: set[str] = set()
    content: set[str] = set()
    agent_prefix = "agentKv:blob:"
    content_prefix = "composer.content."
    for (key,) in connection.execute(
        "SELECT key FROM cursorDiskKV WHERE key >= ? AND key < ?",
        (agent_prefix, "agentKv:blob;"),
    ):
        agent.add(key[len(agent_prefix):])
    for (key,) in connection.execute(
        "SELECT key FROM cursorDiskKV WHERE key >= ? AND key < ?",
        (content_prefix, "composer.content/"),
    ):
        content.add(key[len(content_prefix):])
    return agent, content


def reachable_hashes(
    connection: sqlite3.Connection,
    keep_ids: set[str],
    progress: Progress | None = None,
) -> set[str]:
    agent, content = _blob_pool(connection)
    known = agent | content
    seen: set[str] = set()
    queue: list[str] = []
    for composer_id in keep_ids:
        row = connection.execute(
            "SELECT value FROM cursorDiskKV WHERE key = ?",
            (f"composerData:{composer_id}",),
        ).fetchone()
        if row is None:
            continue
        for digest in hashes_in(state_bytes(row[0]), known):
            if digest not in seen:
                seen.add(digest)
                queue.append(digest)
    loaded = 0
    while queue:
        digest = queue.pop()
        if digest in agent:
            key = f"agentKv:blob:{digest}"
        elif digest in content:
            key = f"composer.content.{digest}"
        else:
            continue
        row = connection.execute(
            "SELECT value FROM cursorDiskKV WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            continue
        loaded += 1
        if progress is not None and loaded % 5000 == 0:
            progress(loaded)
        for child in hashes_in(as_bytes(row[0]), known):
            if child not in seen:
                seen.add(child)
                queue.append(child)
    return seen


def _delete_keys(
    connection: sqlite3.Connection,
    keys: list[str],
    progress: Progress | None,
    guard: Progress | None = None,
) -> None:
    for start in range(0, len(keys), 300):
        if guard is not None:
            guard(0)
        chunk = [(key,) for key in keys[start:start + 300]]
        connection.executemany("DELETE FROM cursorDiskKV WHERE key = ?", chunk)
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if progress is not None and start and start % 3000 == 0:
            progress(start, len(keys))


def _delete_composer(connection: sqlite3.Connection, composer_id: str) -> None:
    # ";" sorts just after ":" and after the end of the id, so one range covers
    # both `prefix{id}` and `prefix{id}:...`.
    for prefix in KEY_PREFIXES:
        start = prefix + composer_id
        connection.execute(
            "DELETE FROM cursorDiskKV WHERE key >= ? AND key < ?",
            (start, start + ";"),
        )
    connection.execute("DELETE FROM composerHeaders WHERE composerId = ?", (composer_id,))
    connection.commit()
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _vacuum(connection: sqlite3.Connection, database: Path) -> tuple[bool, str]:
    page_size = connection.execute("PRAGMA page_size").fetchone()[0]
    page_count = connection.execute("PRAGMA page_count").fetchone()[0]
    freelist = connection.execute("PRAGMA freelist_count").fetchone()[0]
    used = (page_count - freelist) * page_size
    free = shutil.disk_usage(database.parent).free
    if free < used * 1.2 + 2 * 1024 ** 3:
        return False, "space"
    connection.execute("VACUUM")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return True, ""


def remove_snapshots(paths: list[Path], roots: Path) -> int:
    removed = 0
    for path in paths:
        real = ensure_snapshot_deletable(path, roots)
        shutil.rmtree(real)
        removed += 1
    return removed


def remove_folders(paths: list[Path], allowed: set[Path], support: Path, home: Path) -> int:
    removed = 0
    for path in paths:
        real = ensure_folder_deletable(path, allowed, support, home)
        shutil.rmtree(real)
        removed += 1
    return removed


def purge_chats(
    database: Path,
    drop_roots: set[str],
    on_reachable: Progress | None = None,
    on_erase: Progress | None = None,
    on_compact: Progress | None = None,
    guard: Progress | None = None,
) -> tuple[int, bool, str]:
    if not drop_roots:
        return 0, False, ""
    connection = sqlite3.connect(database, timeout=60)
    connection.execute("PRAGMA busy_timeout=60000")
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.commit()
        headers = _load_headers(connection)
        drop_ids = expand_drop(headers, drop_roots)
        known_ids = {header["id"] for header in headers}
        drop_ids &= known_ids
        if not drop_ids:
            return 0, False, ""
        keep_ids = known_ids - drop_ids
        keep_hashes = reachable_hashes(connection, keep_ids, on_reachable)
        doomed: list[str] = []
        for prefix, end, width in (
            ("agentKv:blob:", "agentKv:blob;", len("agentKv:blob:")),
            ("composer.content.", "composer.content/", len("composer.content.")),
        ):
            for (key,) in connection.execute(
                "SELECT key FROM cursorDiskKV WHERE key >= ? AND key < ?",
                (prefix, end),
            ):
                if key[width:] not in keep_hashes:
                    doomed.append(key)
        _delete_keys(connection, doomed, on_erase, guard)
        for composer_id in drop_ids:
            _delete_composer(connection, composer_id)
        if guard is not None:
            guard(0)
        if on_compact is not None:
            on_compact(0)
        vacuumed, note = _vacuum(connection, database)
        return len(drop_ids), vacuumed, note
    finally:
        connection.close()


def run_cleanup(
    *,
    database: Path,
    snapshot_root: Path,
    support: Path,
    home: Path,
    allowed_folders: set[Path],
    snapshot_paths: list[Path],
    folder_paths: list[Path],
    chat_ids: set[str],
    on_reachable: Progress | None = None,
    on_erase: Progress | None = None,
    on_compact: Progress | None = None,
) -> CleanupResult:
    if cursor_running():
        raise CursorIsOpen()
    snapshots_removed = remove_snapshots(snapshot_paths, snapshot_root)
    if cursor_running():
        raise CursorIsOpen()
    folders_removed = remove_folders(folder_paths, allowed_folders, support, home)
    if cursor_running():
        raise CursorIsOpen()
    def guard(_step: int) -> None:
        if cursor_running():
            raise CursorIsOpen()

    chats_removed, vacuumed, note = purge_chats(
        database, chat_ids, on_reachable, on_erase, on_compact, guard,
    )
    db_bytes = database.stat().st_size if database.is_file() else 0
    return CleanupResult(
        snapshots_removed=snapshots_removed,
        folders_removed=folders_removed,
        chats_removed=chats_removed,
        db_bytes_after=db_bytes,
        vacuumed=vacuumed,
        vacuum_note=note,
    )
