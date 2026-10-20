# Packaging Data

`package.sh` creates `fsrs4anki-helper.ankiaddon` at the repository root by
default, independent of the caller's current directory. Optional arguments select
another source directory and output directory. It reads the add-on source files
and writes a fresh package archive. If an
older archive exists at the target path, it is deleted before the new archive is
created.

After creating the archive, the script runs `scripts/validate_anki_addon.py`.
Validation reads the archive, checks that required runtime files and docs are
present, and rejects cache/build files that should not ship.

The generated archive is ignored by git because it is build output.

`copy_to_anki.sh` verifies that the root archive matches the current source,
extracts it into a temporary staging directory, and synchronizes only the exact
installed add-on `addons21/218829258`. It removes stale runtime files while
preserving Anki-owned `meta.json` and `user_files/`. Run `package.sh` first.
Fully quit and reopen Anki after synchronization to load changed Python modules.
