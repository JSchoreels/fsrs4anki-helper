#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
ADDON_DIR="/Users/jschoreels/Library/Application Support/Anki2/addons21/218829258"

mkdir -p "$ADDON_DIR"

rsync -a --delete "$ROOT/browser/" "$ADDON_DIR/browser/"
rsync -a --delete "$ROOT/docs/" "$ADDON_DIR/docs/"
rsync -a --delete "$ROOT/locale/" "$ADDON_DIR/locale/"
rsync -a --delete "$ROOT/schedule/" "$ADDON_DIR/schedule/"
rsync -a --delete "$ROOT/python_i18n/" "$ADDON_DIR/python_i18n/"
rsync -a \
  "$ROOT/__init__.py" \
  "$ROOT/config.json" \
  "$ROOT/config.md" \
  "$ROOT/configuration.py" \
  "$ROOT/dsr_state.py" \
  "$ROOT/fsrs_math.py" \
  "$ROOT/fsrs_adr.py" \
  "$ROOT/i18n.py" \
  "$ROOT/License" \
  "$ROOT/manifest.json" \
  "$ROOT/README.md" \
  "$ROOT/stats.py" \
  "$ROOT/steps.py" \
  "$ROOT/sync_hook.py" \
  "$ROOT/utils.py" \
  "$ADDON_DIR/"

echo "Synced FSRS Helper to $ADDON_DIR"
