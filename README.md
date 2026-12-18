# Cursor disk cleanup

A small desktop program that shows what is taking space in Cursor and deletes only the rows you mark.

It can run while Cursor is open. Until you mark rows and confirm, it only reads. Deletion starts after Cursor has fully quit, and the window stays up to show progress.

## What the three lists are

- **Chats** — your chats, largest first. Mark the ones to remove. Stored pieces that no remaining chat needs go with them. The database file shrinks only after that, and only when the disk has room for a second copy of what remains.
- **Cursor copies** — checkpoint copies Cursor keeps so the agent can undo its own edits. Removing one does not touch the project folder.
- **Project folders** — only folders Cursor has opened. A marked folder is deleted from disk, not moved to the Trash. The path and the git remote are shown again before that happens. Nothing is marked for you.

The program does not look through your whole home folder.

## Run

Python 3.10 or newer. No extra packages. On Debian or Ubuntu, install `python3-tk` if the window does not open.

```bash
git clone https://github.com/migophotos/cursor-disk-cleanup.git
cd cursor-disk-cleanup
python3 -m cursor_cleanup
```

The window is in English. Russian, remembered for the next launch:

```bash
python3 -m cursor_cleanup --lang ru
```

Switch back with `--lang en`, or with the Language menu at the bottom of the window.

Quit Cursor with Cmd+Q on a Mac (closing the window leaves it running). On Windows and Linux, quit the application the usual way. Then come back to this window.

## Mac desktop shortcut

The repository includes `shortcut/Cursor Disk Cleanup.app`. This puts it on the Desktop and points it at the folder you cloned:

```bash
./shortcut/install-on-desktop.sh
```

Double-click **Cursor Disk Cleanup**. No Terminal window. If you move the clone, run the installer again. The first time macOS may refuse an unsigned app: right-click the icon, choose Open, then Open.

## Where Cursor stores data

| System | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/Cursor` |
| Linux | `~/.config/Cursor` or `$XDG_CONFIG_HOME/Cursor` |
| Windows | `%APPDATA%\Cursor` |

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

## Как пользоваться

Окно по-английски. Русский включается так: `python3 -m cursor_cleanup --lang ru`, либо меню Language внизу окна. Выбор запоминается, обратно — `--lang en`. Ярлык на рабочий стол Mac: `./shortcut/install-on-desktop.sh`, затем двойной щелчок по Cursor Disk Cleanup. Если папку с программой перенесли, команду запускают ещё раз. Три списка, ничего не отмечено. Отметьте строки и подтвердите. Папки проектов удаляются с диска, не в Корзину, и каждый путь показывается ещё раз. Пока Cursor открыт, программа только читает. Полностью выйдите из Cursor (на Mac это Cmd+Q), и окно само продолжит работу.

## License

[MIT](LICENSE)
