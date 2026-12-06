"""Choose an on-disk source file for the OS's default file association."""
from contextlib import closing
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
from tempfile import mkdtemp

from indexer import EXTENSIONS, connect


def source_parts(indexed_path):
    parts = indexed_path.split("/")
    if any(part in ("", ".", "..") or any(
        c in '\\:*?"<>|' or not c.isprintable() for c in part
    ) for part in parts):
        raise ValueError("This indexed path cannot be opened as a source file.")
    if PurePosixPath(parts[-1]).suffix.lower() not in EXTENSIONS:
        raise ValueError("Only indexed source file types can be opened.")
    return parts


def live_file(folder, parts):
    """Use the original only for a real folder opened in this session."""
    if folder is None:
        return None
    requested = folder.joinpath(*parts)
    try:
        resolved = requested.resolve(strict=True)
        mode = resolved.stat().st_mode
    except (OSError, RuntimeError):
        return None
    if resolved == requested and stat.S_ISREG(mode) and not mode & 0o111:
        return resolved
    return None


def open_target(database, indexed_path, folder, scratch, snapshots):
    parts = source_parts(indexed_path)
    original = live_file(folder, parts)
    if original is not None:
        return original, False

    key = (database, indexed_path)
    existing = snapshots.get(key)
    if existing is not None and existing.is_file() and not existing.is_symlink():
        return existing, True

    with closing(connect(database)) as db:
        row = db.execute("SELECT source FROM files WHERE path = ?", (indexed_path,)).fetchone()
    if row is None:
        raise ValueError("This file was not found in the index.")
    name = parts[-1]
    if PureWindowsPath(name).is_reserved() or len(name.encode("utf-8")) > 240:
        name = f"source{PurePosixPath(name).suffix}"
    file = Path(mkdtemp(dir=scratch, prefix="source-file-")) / name
    file.write_text(row["source"], encoding="utf-8", newline="\n")
    snapshots[key] = file
    return file, True
