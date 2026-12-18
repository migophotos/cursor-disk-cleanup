"""The checks that must hold before this program is allowed to delete anything."""

from __future__ import annotations

import base64
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from cursor_cleanup.cleanup import expand_drop, hashes_in, purge_chats, state_bytes
from cursor_cleanup.safety import UnsafePath, ensure_folder_deletable, ensure_snapshot_deletable
from cursor_cleanup.scan import file_uri_to_path, project_folders, snapshot_label
from cursor_cleanup.text import read_language, resolve_language, write_language


def header(composer_id: str, parent: str = "", root: str = "") -> dict:
    return {"id": composer_id, "parent_id": parent, "root_id": root}


class LanguageTests(unittest.TestCase):
    def test_english_unless_asked(self) -> None:
        self.assertEqual(resolve_language(None, None), "en")
        self.assertEqual(resolve_language(None, "ru"), "ru")
        self.assertEqual(resolve_language("ru", "en"), "ru")
        self.assertEqual(resolve_language("en", "ru"), "en")
        self.assertEqual(resolve_language("nope", "nope"), "en")

    def test_saved_language_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "language"
            self.assertIsNone(read_language(path))
            write_language(path, "ru")
            self.assertEqual(read_language(path), "ru")
            path.write_text("fr\n", encoding="utf-8")
            self.assertIsNone(read_language(path))


class HashTests(unittest.TestCase):
    def test_known_hash_only(self) -> None:
        digest = bytes.fromhex("ab" * 32)
        raw = bytes([0x0A, 32]) + digest + b"tail"
        self.assertEqual(hashes_in(raw, {digest.hex()}), [digest.hex()])
        self.assertEqual(hashes_in(raw, set()), [])

    def test_state_bytes_strips_tilde(self) -> None:
        raw = b"\x0a hello"
        encoded = base64.b64encode(raw).decode()
        payload = json.dumps({"conversationState": "~" + encoded})
        self.assertEqual(state_bytes(payload), raw)
        self.assertEqual(state_bytes("{}"), b"")

    def test_blob_prefix_length(self) -> None:
        self.assertEqual(len("agentKv:blob:"), 13)
        self.assertEqual(len("composer.content."), 17)


class DropTests(unittest.TestCase):
    def test_subagents_follow_the_chat(self) -> None:
        headers = [
            header("keep"),
            header("drop"),
            header("child", parent="drop", root="drop"),
            header("grandchild", parent="child", root="drop"),
            header("other", parent="keep", root="keep"),
        ]
        self.assertEqual(expand_drop(headers, {"drop"}), {"drop", "child", "grandchild"})


class PathTests(unittest.TestCase):
    def test_snapshot_label(self) -> None:
        self.assertEqual(snapshot_label("catalogofworks-f934e27e"), "catalogofworks")
        self.assertEqual(snapshot_label("notes"), "notes")
        self.assertEqual(snapshot_label("flpbox-main-clean-67f66a00"), "flpbox-main-clean")

    def test_file_uri(self) -> None:
        self.assertEqual(file_uri_to_path("file:///Users/migophotos/Documents/app"), Path("/Users/migophotos/Documents/app"))
        self.assertEqual(
            file_uri_to_path("file:///Users/migo/My%20Project"),
            Path("/Users/migo/My Project"),
        )

    def test_opened_folders_skip_cursor_itself(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            support = root / "Cursor"
            project = root / "work" / "app"
            other = root / "work" / "other"
            project.mkdir(parents=True)
            other.mkdir(parents=True)
            workspace = root / "mine.code-workspace"
            workspace.write_text(json.dumps({"folders": [{"path": str(other)}]}), encoding="utf-8")
            first = support / "User" / "workspaceStorage" / "one"
            second = support / "User" / "workspaceStorage" / "two"
            third = support / "User" / "workspaceStorage" / "three"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            third.mkdir(parents=True)
            (first / "workspace.json").write_text(
                json.dumps({"folder": project.as_uri()}),
                encoding="utf-8",
            )
            (second / "workspace.json").write_text(
                json.dumps({"workspace": workspace.as_uri()}),
                encoding="utf-8",
            )
            (third / "workspace.json").write_text(
                json.dumps({"folder": (support / "User").as_uri()}),
                encoding="utf-8",
            )
            found = project_folders(support)
            self.assertEqual(found, sorted((project.resolve(), other.resolve()), key=lambda item: str(item).lower()))

    def test_folder_denylist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            support = home / "Library" / "Cursor"
            project = root / "work" / "app"
            outside = root / "elsewhere"
            home.mkdir()
            support.mkdir(parents=True)
            project.mkdir(parents=True)
            outside.mkdir()
            allowed = {project}
            self.assertEqual(
                ensure_folder_deletable(project, allowed, support, home),
                project.resolve(),
            )
            for path in (home, root, support, support.parent):
                with self.assertRaises(UnsafePath):
                    ensure_folder_deletable(path, allowed | {path}, support, home)
            with self.assertRaises(UnsafePath):
                ensure_folder_deletable(outside, allowed, support, home)

    def test_snapshot_must_be_a_direct_child(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            roots = Path(tmp) / "roots"
            copy = roots / "app-abcdef12"
            nested = copy / "nested"
            copy.mkdir(parents=True)
            nested.mkdir()
            self.assertEqual(ensure_snapshot_deletable(copy, roots), copy.resolve())
            with self.assertRaises(UnsafePath):
                ensure_snapshot_deletable(nested, roots)
            with self.assertRaises(UnsafePath):
                ensure_snapshot_deletable(roots, roots)


class PurgeTests(unittest.TestCase):
    def test_orphan_blob_goes_and_the_kept_chat_stays(self) -> None:
        kept = bytes.fromhex("cd" * 32)
        orphan = bytes.fromhex("ef" * 32)
        raw = bytes([0x0A, 32]) + kept
        state = json.dumps({"conversationState": "~" + base64.b64encode(raw).decode()})
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "state.vscdb"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
            connection.execute(
                """
                CREATE TABLE composerHeaders (
                    composerId TEXT PRIMARY KEY,
                    isSubagent INTEGER,
                    value TEXT
                )
                """
            )
            rows = [
                (f"composerData:keep", state),
                (f"agentKv:blob:{kept.hex()}", b"kept"),
                (f"agentKv:blob:{orphan.hex()}", b"orphan"),
                ("bubbleId:drop:1", b"bye"),
                ("composerData:drop", "{}"),
            ]
            connection.executemany("INSERT INTO cursorDiskKV (key, value) VALUES (?, ?)", rows)
            connection.execute(
                "INSERT INTO composerHeaders VALUES (?, ?, ?)",
                ("keep", 0, json.dumps({"name": "Keep", "lastUpdatedAt": 1})),
            )
            connection.execute(
                "INSERT INTO composerHeaders VALUES (?, ?, ?)",
                ("drop", 0, json.dumps({"name": "Drop", "lastUpdatedAt": 2})),
            )
            connection.commit()
            connection.close()

            removed, _vacuumed, _note = purge_chats(database, {"drop"})
            self.assertEqual(removed, 1)
            connection = sqlite3.connect(database)
            keys = {row[0] for row in connection.execute("SELECT key FROM cursorDiskKV")}
            headers = {row[0] for row in connection.execute("SELECT composerId FROM composerHeaders")}
            connection.close()
            self.assertIn(f"agentKv:blob:{kept.hex()}", keys)
            self.assertNotIn(f"agentKv:blob:{orphan.hex()}", keys)
            self.assertNotIn("bubbleId:drop:1", keys)
            self.assertEqual(headers, {"keep"})


if __name__ == "__main__":
    unittest.main()
