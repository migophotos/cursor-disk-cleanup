"""Window text. English unless Russian was asked for."""

from __future__ import annotations

import os
import sys
from pathlib import Path

STRINGS = {
    "en": {
        "title": "Cursor disk cleanup",
        "cursor_open": "Cursor is open. The lists are only for looking. Nothing is deleted until you mark rows, confirm, and quit Cursor.",
        "cursor_closed": "Cursor is quit. Mark the rows to remove, then confirm. Nothing is marked yet.",
        "reading": "Reading Cursor's data…",
        "counting": "Counting messages: {n}",
        "tab_chats": "Chats",
        "tab_copies": "Cursor copies",
        "tab_folders": "Project folders",
        "col_name": "Name",
        "col_messages": "Messages",
        "col_when": "Last change",
        "col_size": "Size",
        "col_where": "Copy",
        "col_path": "Folder",
        "col_git": "Git",
        "hint_chats": "Click a row to mark a chat. The largest are at the top. Pieces no remaining chat needs are removed with it, and the database file shrinks afterwards.",
        "hint_copies": "These copies let the agent undo its edits. Removing one leaves the project folder where it is.",
        "hint_folders": "Only folders Cursor has opened. A marked folder is deleted from disk, not moved to the Trash. The path is shown again before that happens.",
        "db_line": "Chat database file: {size}",
        "refresh": "Refresh lists",
        "delete": "Remove marked",
        "delete_n": "Remove marked ({n})",
        "nothing": "Mark at least one row.",
        "untitled": "Untitled",
        "missing": "missing",
        "no_git": "no git",
        "git_local": "git, no remote",
        "confirm_title": "Remove marked items",
        "confirm_body": "Remove {chats} chats, {copies} Cursor copies, and {folders} project folders?\n\nNothing is deleted until Cursor has quit.",
        "continue": "Continue",
        "cancel": "Cancel",
        "folders_title": "Delete these folders from disk",
        "folders_intro": "These folders will be deleted, not moved to the Trash. Check every path.",
        "folders_delete": "Delete these folders",
        "quit_cursor": "Quit Cursor completely. On a Mac that is Cmd+Q, not closing the window. This window stays and will say what it is doing.",
        "working": "Working. Don't close this window.",
        "looking": "Checking which stored pieces the remaining chats still need: {n}",
        "erasing": "Removing stored pieces: {done} of {total}",
        "erasing_chat": "Removing a marked chat",
        "compacting": "Compacting the chat database. This window may look frozen. Don't close it and don't open Cursor.",
        "space": "The marked chats were removed, but the file was not compacted: the disk does not have room for a second copy. Free some space and run this again.",
        "done": "Done. Removed {chats} chats, {copies} Cursor copies, and {folders} folders. The chat database file is now {size}. You can open Cursor.",
        "done_no_db": "Done. Removed {copies} Cursor copies and {folders} folders. You can open Cursor.",
        "error": "Stopped: {error}",
        "cursor_returned": "Cursor opened again, so the cleanup stopped. Quit it completely, then mark the rows and remove them once more.",
        "no_db": "Cursor's chat database was not found.",
        "close": "Close",
        "lang_label": "Language",
    },
    "ru": {
        "title": "Очистка диска Cursor",
        "cursor_open": "Cursor открыт. Списки можно только смотреть. Ничего не удалится, пока вы сами не отметите строки, не подтвердите и не закроете Cursor.",
        "cursor_closed": "Cursor закрыт. Отметьте, что убрать, и подтвердите. Пока ничего не отмечено.",
        "reading": "Читаю данные Cursor…",
        "counting": "Считаю сообщения: {n}",
        "tab_chats": "Диалоги",
        "tab_copies": "Копии Cursor",
        "tab_folders": "Папки проектов",
        "col_name": "Имя",
        "col_messages": "Сообщения",
        "col_when": "Последнее изменение",
        "col_size": "Размер",
        "col_where": "Копия",
        "col_path": "Папка",
        "col_git": "Git",
        "hint_chats": "Нажмите строку, чтобы отметить диалог. Сверху самые большие. Вместе с ним уйдут служебные куски, которые больше ни одному оставшемуся диалогу не нужны, и файл базы сожмётся.",
        "hint_copies": "Это копии Cursor, чтобы агент мог откатить свою правку. Удаление копии не трогает папку проекта.",
        "hint_folders": "Только папки, которые Cursor уже открывал. Отмеченная папка удаляется с диска, не в Корзину. Перед этим путь покажут ещё раз.",
        "db_line": "Файл базы диалогов: {size}",
        "refresh": "Обновить списки",
        "delete": "Убрать отмеченное",
        "delete_n": "Убрать отмеченное ({n})",
        "nothing": "Отметьте хотя бы одну строку.",
        "untitled": "Без названия",
        "missing": "папки нет",
        "no_git": "не git",
        "git_local": "git, без удалённого адреса",
        "confirm_title": "Убрать отмеченное",
        "confirm_body": "Убрать {chats} диалогов, {copies} копий Cursor и {folders} папок проектов?\n\nНичего не удалится, пока Cursor не будет закрыт.",
        "continue": "Продолжить",
        "cancel": "Отмена",
        "folders_title": "Удалить эти папки с диска",
        "folders_intro": "Эти папки будут удалены, не в Корзину. Проверьте каждый путь.",
        "folders_delete": "Удалить эти папки",
        "quit_cursor": "Полностью выйдите из Cursor. На Mac это Cmd+Q, а не закрытие окна. Это окно останется и будет писать, что происходит.",
        "working": "Идёт очистка. Не закрывайте это окно.",
        "looking": "Смотрю, какие куски ещё нужны оставшимся диалогам: {n}",
        "erasing": "Убираю служебные записи: {done} из {total}",
        "erasing_chat": "Убираю отмеченный диалог",
        "compacting": "Сжимаю базу диалогов. Окно может казаться зависшим. Не закрывайте его и не открывайте Cursor.",
        "space": "Отмеченные диалоги убраны, но файл не сжат: на диске нет места для второй копии. Освободите место и запустите программу ещё раз.",
        "done": "Готово. Убрано диалогов: {chats}, копий Cursor: {copies}, папок: {folders}. Файл базы диалогов сейчас {size}. Cursor можно открыть.",
        "done_no_db": "Готово. Убрано копий Cursor: {copies}, папок: {folders}. Cursor можно открыть.",
        "error": "Остановка: {error}",
        "cursor_returned": "Cursor снова открылся, поэтому очистка остановилась. Закройте его полностью и уберите отмеченное ещё раз.",
        "no_db": "База диалогов Cursor не найдена.",
        "close": "Закрыть",
        "lang_label": "Язык",
    },
}

LANGUAGE_NAMES = {"en": "English", "ru": "Русский"}


def preference_path() -> Path:
    """Where the chosen language is remembered. This is not Cursor's own folder."""
    if sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    elif sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home())
    else:
        config = os.environ.get("XDG_CONFIG_HOME")
        root = Path(config) if config else Path.home() / ".config"
    return root / "cursor-disk-cleanup" / "language"


def read_language(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    return text if text in LANGUAGE_NAMES else None


def write_language(path: Path, lang: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lang + "\n", encoding="utf-8")


def resolve_language(flag: str | None, saved: str | None) -> str:
    """English, unless this launch or a saved choice says Russian."""
    if flag in LANGUAGE_NAMES:
        return flag
    if saved in LANGUAGE_NAMES:
        return saved
    return "en"


def translate(lang: str, key: str, **values: object) -> str:
    text = STRINGS.get(lang, STRINGS["en"]).get(key, STRINGS["en"][key])
    return text.format(**values) if values else text
