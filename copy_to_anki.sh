#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
TARGET_DIR="$HOME/Library/Application Support/Anki2/addons21/218829258"
ARCHIVE="$SOURCE_DIR/fsrs4anki-helper.ankiaddon"

if [[ ! -d "$TARGET_DIR" || -L "$TARGET_DIR" ]]; then
    echo "Expected installed FSRS Helper directory: $TARGET_DIR" >&2
    exit 1
fi

STAGING_DIR=$(mktemp -d "${TMPDIR:-/tmp}/fsrs-helper-sync.XXXXXX")
trap 'rm -rf "$STAGING_DIR"' EXIT

python3 - "$SOURCE_DIR" "$ARCHIVE" "$STAGING_DIR" "$TARGET_DIR" <<'PY'
import json
import sys
import zipfile
from pathlib import Path

source, archive_path, staging, target = map(Path, sys.argv[1:])
installed = json.loads((target / "manifest.json").read_text())
assert installed["name"] == "FSRS Helper", "Unexpected installed add-on"
with zipfile.ZipFile(archive_path) as archive:
    for item in archive.infolist():
        path = Path(item.filename)
        assert not path.is_absolute() and ".." not in path.parts
        assert path.parts[0] not in {"meta.json", "user_files"}
        if not item.is_dir():
            content = archive.read(item)
            assert (source / path).read_bytes() == content, f"Run package.sh first: {path}"
            output = staging / path
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(content)
PY

rsync -a --delete --exclude=/meta.json --exclude=/user_files/ "$STAGING_DIR/" "$TARGET_DIR/"
echo "Synchronized FSRS Helper to $TARGET_DIR"
echo "Fully quit and reopen Anki to load the updated Python modules."
