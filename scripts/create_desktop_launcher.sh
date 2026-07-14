#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE="$ROOT/launch_hapa_second_brain_desktop.command"
TARGET="$HOME/Desktop/Launch Hapa Second Brain.command"

install -m 755 "$SOURCE" "$TARGET"
echo "Created launcher: $TARGET"
