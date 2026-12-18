"""Three lists. Nothing is marked until the user clicks a row."""

from __future__ import annotations

import argparse
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from cursor_cleanup.cleanup import run_cleanup
from cursor_cleanup.models import Inventory
from cursor_cleanup.paths import database_path, snapshot_roots, support_dir
from cursor_cleanup.process import CursorIsOpen, cursor_running
from cursor_cleanup.scan import load_inventory
from cursor_cleanup.text import (
    LANGUAGE_NAMES,
    preference_path,
    read_language,
    resolve_language,
    translate,
    write_language,
)

POLL_MS = 200


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            text = f"{value:.1f}".rstrip("0").rstrip(".")
            return f"{text} {unit}"
        value /= 1024
    return f"{size} B"


def format_count(count: int, lang: str) -> str:
    separator = "\u00a0" if lang == "ru" else ","
    return f"{count:,}".replace(",", separator)


def format_when(updated_ms: int | None) -> str:
    if not updated_ms:
        return ""
    return datetime.fromtimestamp(updated_ms / 1000).strftime("%Y-%m-%d")


class App:
    def __init__(self, root: tk.Tk, support: Path | None = None, lang: str = "en") -> None:
        self.root = root
        self.support = support if support is not None else support_dir()
        self.lang = lang if lang in LANGUAGE_NAMES else "en"
        self.events: queue.Queue = queue.Queue()
        self.inventory: Inventory | None = None
        self.marked_chats: set[str] = set()
        self.marked_copies: set[str] = set()
        self.marked_folders: set[str] = set()
        self.copy_paths: dict[str, Path] = {}
        self.folder_paths: dict[str, Path] = {}
        self.working = False
        self.scanning = False
        root.title(self.tr("title"))
        root.geometry("980x680")
        root.minsize(760, 480)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.status = tk.StringVar(value=self.tr("reading"))
        self.db_line = tk.StringVar(value="")
        self._build()
        root.after(POLL_MS, self._poll)
        self.refresh()

    def tr(self, key: str, **values: object) -> str:
        return translate(self.lang, key, **values)

    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=12)
        top.pack(fill="both", expand=True)
        ttk.Label(top, textvariable=self.status, wraplength=940).pack(anchor="w")
        ttk.Label(top, textvariable=self.db_line).pack(anchor="w", pady=(4, 8))
        self.notebook = ttk.Notebook(top)
        self.notebook.pack(fill="both", expand=True)
        self.hint_labels: list[ttk.Label] = []
        self.chats = self._tree(
            self.tr("tab_chats"),
            self.tr("hint_chats"),
            ("name", "messages", "when"),
            (self.tr("col_name"), self.tr("col_messages"), self.tr("col_when")),
            (420, 120, 140),
            self.marked_chats,
        )
        self.copies = self._tree(
            self.tr("tab_copies"),
            self.tr("hint_copies"),
            ("name", "size", "where"),
            (self.tr("col_name"), self.tr("col_size"), self.tr("col_where")),
            (220, 100, 460),
            self.marked_copies,
        )
        self.folders = self._tree(
            self.tr("tab_folders"),
            self.tr("hint_folders"),
            ("path", "size", "git"),
            (self.tr("col_path"), self.tr("col_size"), self.tr("col_git")),
            (520, 100, 220),
            self.marked_folders,
        )
        buttons = ttk.Frame(top)
        buttons.pack(fill="x", pady=(10, 0))
        self.refresh_button = ttk.Button(buttons, text=self.tr("refresh"), command=self.refresh)
        self.refresh_button.pack(side="left")
        self.lang_label = ttk.Label(buttons, text=self.tr("lang_label"))
        self.lang_label.pack(side="left", padx=(16, 6))
        self.lang_choice = tk.StringVar(value=LANGUAGE_NAMES[self.lang])
        self.lang_box = ttk.Combobox(
            buttons,
            textvariable=self.lang_choice,
            values=tuple(LANGUAGE_NAMES.values()),
            state="readonly",
            width=12,
        )
        self.lang_box.pack(side="left")
        self.lang_box.bind("<<ComboboxSelected>>", self._on_language)
        self.delete_button = ttk.Button(buttons, text=self.tr("delete"), command=self.delete_marked)
        self.delete_button.pack(side="right")

    def _tree(self, tab, hint, columns, headings, widths, marked):
        frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(frame, text=tab)
        hint_label = ttk.Label(frame, text=hint, wraplength=920)
        hint_label.pack(anchor="w", pady=(0, 6))
        self.hint_labels.append(hint_label)
        tree = ttk.Treeview(frame, columns=columns, show="tree headings", selectmode="none")
        tree.column("#0", width=36, stretch=False, anchor="center")
        tree.heading("#0", text="")
        for column, heading, width in zip(columns, headings, widths):
            tree.column(column, width=width, anchor="w")
            tree.heading(column, text=heading)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        tree.tag_configure("missing", foreground="#888888")
        tree.bind("<Button-1>", lambda event, tree=tree, marked=marked: self._click(event, tree, marked))
        tree.bind("<space>", lambda event, tree=tree, marked=marked: self._space(tree, marked))
        return tree

    def _click(self, event, tree: ttk.Treeview, marked: set[str]) -> None:
        if self.working or self.scanning:
            return
        if tree.identify_region(event.x, event.y) not in {"tree", "cell"}:
            return
        row = tree.identify_row(event.y)
        if row:
            self._toggle(tree, row, marked)

    def _space(self, tree: ttk.Treeview, marked: set[str]) -> str:
        if self.working or self.scanning:
            return "break"
        row = tree.focus()
        if row:
            self._toggle(tree, row, marked)
        return "break"

    def _toggle(self, tree: ttk.Treeview, row: str, marked: set[str]) -> None:
        if "missing" in tree.item(row, "tags"):
            return
        if row in marked:
            marked.remove(row)
            tree.item(row, text="")
        else:
            marked.add(row)
            tree.item(row, text="✓")
        count = len(self.marked_chats) + len(self.marked_copies) + len(self.marked_folders)
        self.delete_button.configure(
            text=self.tr("delete_n", n=count) if count else self.tr("delete"),
        )

    def refresh(self) -> None:
        if self.working or self.scanning:
            return
        self.scanning = True
        self.marked_chats.clear()
        self.marked_copies.clear()
        self.marked_folders.clear()
        self.copy_paths.clear()
        self.folder_paths.clear()
        self.delete_button.configure(text=self.tr("delete"))
        self.refresh_button.state(["disabled"])
        self.delete_button.state(["disabled"])
        self.status.set(self.tr("reading"))
        threading.Thread(target=self._scan, daemon=True).start()

    def _scan(self) -> None:
        def progress(count: int) -> None:
            self.events.put(("status", self.tr("counting", n=format_count(count, self.lang))))

        try:
            inventory = load_inventory(self.support, progress)
            self.events.put(("inventory", inventory))
        except Exception as error:  # shown to the user; the scan itself does not delete
            self.events.put(("failed", str(error)))

    def _on_language(self, _event: object | None = None) -> None:
        if self.working:
            self.lang_choice.set(LANGUAGE_NAMES[self.lang])
            return
        chosen = next(
            (code for code, name in LANGUAGE_NAMES.items() if name == self.lang_choice.get()),
            self.lang,
        )
        if chosen == self.lang:
            return
        self.lang = chosen
        write_language(preference_path(), chosen)
        self._apply_language()

    def _apply_language(self) -> None:
        self.root.title(self.tr("title"))
        self.lang_label.configure(text=self.tr("lang_label"))
        for index, key in enumerate(("tab_chats", "tab_copies", "tab_folders")):
            self.notebook.tab(index, text=self.tr(key))
        hint_keys = ("hint_chats", "hint_copies", "hint_folders")
        for label, key in zip(self.hint_labels, hint_keys):
            label.configure(text=self.tr(key))
        for tree, keys in (
            (self.chats, ("col_name", "col_messages", "col_when")),
            (self.copies, ("col_name", "col_size", "col_where")),
            (self.folders, ("col_path", "col_size", "col_git")),
        ):
            for column, key in zip(tree["columns"], keys):
                tree.heading(column, text=self.tr(key))
        count = len(self.marked_chats) + len(self.marked_copies) + len(self.marked_folders)
        self.refresh_button.configure(text=self.tr("refresh"))
        self.delete_button.configure(text=self.tr("delete_n", n=count) if count else self.tr("delete"))
        if self.inventory is not None and not self.scanning:
            self._show_inventory(self.inventory, keep_marks=True)
        elif self.scanning:
            self.status.set(self.tr("reading"))

    def _show_inventory(self, inventory: Inventory, keep_marks: bool = False) -> None:
        self.inventory = inventory
        self.scanning = False
        for tree in (self.chats, self.copies, self.folders):
            tree.delete(*tree.get_children())
        for chat in inventory.chats:
            name = chat.name.strip() or self.tr("untitled")
            self.chats.insert("", "end", iid=chat.id, text="✓" if keep_marks and chat.id in self.marked_chats else "", values=(
                name,
                format_count(chat.messages, self.lang),
                format_when(chat.updated_ms),
            ))
        for index, copy in enumerate(inventory.snapshots):
            row = f"copy-{index}"
            self.copy_paths[row] = copy.path
            self.copies.insert("", "end", iid=row, text="✓" if keep_marks and row in self.marked_copies else "", values=(
                copy.label,
                format_size(copy.size),
                str(copy.path),
            ))
        for index, folder in enumerate(inventory.folders):
            if folder.missing:
                git = self.tr("missing")
                size = ""
            elif folder.remote == "local":
                git = self.tr("git_local")
                size = format_size(folder.size or 0)
            elif folder.remote:
                git = folder.remote
                size = format_size(folder.size or 0)
            else:
                git = self.tr("no_git")
                size = format_size(folder.size or 0)
            row = f"folder-{index}"
            self.folder_paths[row] = folder.path
            self.folders.insert(
                "",
                "end",
                iid=row,
                text="✓" if keep_marks and row in self.marked_folders else "",
                values=(str(folder.path), size, git),
                tags=("missing",) if folder.missing else (),
            )
        self.db_line.set(self.tr("db_line", size=format_size(inventory.db_bytes)))
        self.status.set(self.tr("cursor_open") if cursor_running() else self.tr("cursor_closed"))
        self.refresh_button.state(["!disabled"])
        self.delete_button.state(["!disabled"])

    def delete_marked(self) -> None:
        if self.working or self.scanning or self.inventory is None:
            return
        chats = set(self.marked_chats)
        copies = [self.copy_paths[row] for row in self.marked_copies]
        folders = [self.folder_paths[row] for row in self.marked_folders]
        if not chats and not copies and not folders:
            self.status.set(self.tr("nothing"))
            return
        if not self._confirm(
            self.tr("confirm_title"),
            self.tr("confirm_body", chats=len(chats), copies=len(copies), folders=len(folders)),
            self.tr("continue"),
        ):
            return
        if folders and not self._confirm_folders(folders):
            return
        self.working = True
        self.refresh_button.state(["disabled"])
        self.delete_button.state(["disabled"])
        self.lang_box.state(["disabled"])
        self.status.set(self.tr("quit_cursor"))
        threading.Thread(
            target=self._delete,
            args=(chats, copies, folders),
            daemon=True,
        ).start()

    def _confirm_folders(self, folders: list[Path]) -> bool:
        by_path = {folder.path: folder for folder in self.inventory.folders} if self.inventory else {}
        lines = [self.tr("folders_intro"), ""]
        for path in folders:
            info = by_path.get(path)
            remote = ""
            if info is not None:
                if info.remote == "local":
                    remote = self.tr("git_local")
                elif info.remote:
                    remote = info.remote
                else:
                    remote = self.tr("no_git")
            lines.append(str(path))
            if remote:
                lines.append(f"    {remote}")
            lines.append("")
        return self._confirm(
            self.tr("folders_title"),
            "\n".join(lines).rstrip(),
            self.tr("folders_delete"),
        )

    def _confirm(self, title: str, body: str, ok_text: str) -> bool:
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.resizable(True, True)
        dialog.geometry("640x360")
        answer = {"ok": False}

        text = tk.Text(dialog, wrap="word", height=12, relief="flat")
        text.insert("1.0", body)
        text.configure(state="disabled")
        text.pack(fill="both", expand=True, padx=16, pady=(16, 8))
        buttons = ttk.Frame(dialog, padding=(16, 0, 16, 16))
        buttons.pack(fill="x")

        def accept() -> None:
            answer["ok"] = True
            dialog.destroy()

        def cancel() -> None:
            dialog.destroy()

        ttk.Button(buttons, text=ok_text, command=accept).pack(side="right")
        cancel_button = ttk.Button(buttons, text=self.tr("cancel"), command=cancel)
        cancel_button.pack(side="right", padx=(0, 8))
        cancel_button.focus_set()
        dialog.bind("<Escape>", lambda _event: cancel())
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.grab_set()
        self.root.wait_window(dialog)
        return answer["ok"]

    def _delete(self, chats: set[str], copies: list[Path], folders: list[Path]) -> None:
        def post(key: str, **values: object) -> None:
            self.events.put(("status", self.tr(key, **values)))

        try:
            while True:
                while cursor_running():
                    post("quit_cursor")
                    time.sleep(1)
                time.sleep(3)
                if not cursor_running():
                    break
            post("working")
            if cursor_running():
                raise RuntimeError(self.tr("quit_cursor"))
            allowed = {folder.path for folder in self.inventory.folders} if self.inventory else set()

            def on_reachable(count: int) -> None:
                post("looking", n=format_count(count, self.lang))

            def on_erase(done: int, total: int) -> None:
                post("erasing", done=format_count(done, self.lang), total=format_count(total, self.lang))

            def on_compact(_count: int) -> None:
                post("compacting")

            result = run_cleanup(
                database=database_path(self.support),
                snapshot_root=snapshot_roots(self.support),
                support=self.support,
                home=Path.home(),
                allowed_folders=allowed,
                snapshot_paths=copies,
                folder_paths=folders,
                chat_ids=chats,
                on_reachable=on_reachable,
                on_erase=on_erase,
                on_compact=on_compact,
            )
            if result.vacuum_note == "space":
                post("space")
            elif result.chats_removed:
                post(
                    "done",
                    chats=result.chats_removed,
                    copies=result.snapshots_removed,
                    folders=result.folders_removed,
                    size=format_size(result.db_bytes_after),
                )
            else:
                post(
                    "done_no_db",
                    copies=result.snapshots_removed,
                    folders=result.folders_removed,
                )
            self.events.put(("finished", None))
        except CursorIsOpen:
            self.events.put(("cursor", None))
        except Exception as error:
            self.events.put(("failed", str(error)))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.status.set(payload)
                elif kind == "inventory":
                    self._show_inventory(payload)
                elif kind == "finished":
                    self._finish()
                elif kind == "cursor":
                    self.working = False
                    self.status.set(self.tr("cursor_returned"))
                    self.refresh_button.state(["!disabled"])
                    self.delete_button.state(["!disabled"])
                    self.lang_box.state(["!disabled"])
                elif kind == "failed":
                    self.working = False
                    self.scanning = False
                    self.status.set(self.tr("error", error=payload))
                    self.refresh_button.state(["!disabled"])
                    self.delete_button.state(["!disabled"])
                    self.lang_box.state(["!disabled"])
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._poll)

    def _finish(self) -> None:
        self.working = False
        button = ttk.Button(self.root, text=self.tr("close"), command=self.root.destroy)
        button.pack(pady=(0, 12))
        button.focus_set()

    def _on_close(self) -> None:
        if self.working:
            return
        self.root.destroy()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cursor_cleanup")
    parser.add_argument(
        "--lang",
        choices=tuple(LANGUAGE_NAMES),
        help="Window language. English is the default. ru turns Russian on and remembers it.",
    )
    args = parser.parse_args(argv)
    if args.lang:
        write_language(preference_path(), args.lang)
    root = tk.Tk()
    App(root, lang=resolve_language(args.lang, read_language(preference_path())))
    root.mainloop()


if __name__ == "__main__":
    main()
