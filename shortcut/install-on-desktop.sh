#!/bin/bash
# Copy the Mac shortcut onto the Desktop and point it at this clone.
set -euo pipefail
SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
NAME="Cursor Disk Cleanup.app"
DEST="$HOME/Desktop/$NAME"
rm -rf "$DEST"
cp -R "$SOURCE/shortcut/$NAME" "$DEST"
mkdir -p "$DEST/Contents/Resources"
printf '%s\n' "$SOURCE" > "$DEST/Contents/Resources/install-root"
chmod +x "$DEST/Contents/MacOS/launcher"
xattr -cr "$DEST" 2>/dev/null || true
if command -v codesign >/dev/null 2>&1; then
  codesign --force --sign - "$DEST" >/dev/null 2>&1 || true
fi
echo "Installed: $DEST"
echo "It opens: $SOURCE"
