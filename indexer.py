"""Read-only source inventory and search backed by a local SQLite index."""
import os
import re
import sqlite3
import stat
import zipfile
from collections import Counter
from contextlib import closing
from pathlib import Path, PurePosixPath

EXTENSIONS = set(".c .cc .cpp .cxx .h .hh .hpp .hxx .inl .inc .ipp .m .mm .vpc .nut".split())
MAX_FILE = 12 * 1024**2
MAX_TOTAL = 2 * 1024**3
TOKENS = re.compile(
    r'(?P<line>//(?:[^\n\\]|\\[^\n]|\\\n)*)'
    r'|(?P<block>/\*[\s\S]*?(?:\*/|\Z))'
    r'|R"(?P<delimiter>[^ ()\\\t\n]{0,16})\([\s\S]*?(?:\)(?P=delimiter)"|\Z)'
    r'|"(?:[^"\\\n]|\\[\s\S])*"'
    r"|\b[0-9][\w.]*('[\w.]+)+"
    r"|'(?:[^'\\\n]|\\[\s\S])*'"
)
PRESETS = ("craft anything", "f-stop", "fstop", "prop_scalable", "camera", "paint", "gel")


def extract_comments(source):
    line, previous = 1, 0
    for match in TOKENS.finditer(source):
        line += source.count("\n", previous, match.start())
        previous = match.start()
        if not (match.group("line") or match.group("block")):
            continue
        raw = match[0]
        kind = "line" if match.group("line") else "block"
        body = raw[2:]
        if kind == "block":
            if raw.endswith("*/") and len(raw) >= 4:
                body = body[:-2]
            else:
                kind = "unterminated block"
        doc = raw.startswith(("///", "//!", "/**", "/*!"))
        if body.strip():
            yield line, kind, doc, body.strip()


def folder_entries(root):
    def fail(error):
        raise error

    for directory, directories, names in os.walk(root, onerror=fail):
        directories[:] = sorted(name for name in directories if name != ".git")
        for name in sorted(names):
            path = Path(directory, name)
            metadata = path.lstat()
            if stat.S_ISREG(metadata.st_mode):
                yield path.relative_to(root).as_posix(), metadata.st_size, path.open


def zip_entries(archive):
    for entry in sorted(archive.infolist(), key=lambda value: value.filename):
        path = PurePosixPath(entry.filename)
        mode = entry.external_attr >> 16
        if entry.is_dir() or stat.S_ISLNK(mode):
            continue
        if path.is_absolute() or ".." in path.parts or "\\" in entry.filename:
            continue
        yield path.as_posix(), entry.file_size, lambda mode: archive.open(entry, "r")


def connect(database, *, writable=False):
    uri = Path(database).resolve().as_uri()
    db = sqlite3.connect(uri + ("?mode=rwc" if writable else "?mode=ro"), uri=True)
    db.execute("PRAGMA trusted_schema = OFF")
    db.create_function("casefold", 1, str.casefold, deterministic=True)
    db.row_factory = sqlite3.Row
    return db


def build_index(source, database, progress=lambda _: None):
    source = Path(source).resolve()
    summary = Counter()
    with closing(connect(database, writable=True)) as db, db:
        db.executescript("""
            CREATE TABLE files (
                id INTEGER PRIMARY KEY, path TEXT UNIQUE, bytes INTEGER,
                lines INTEGER, source TEXT, folded TEXT
            );
            CREATE TABLE comments (
                file_id INTEGER REFERENCES files(id), line INTEGER,
                kind TEXT, doc INTEGER, text TEXT, folded TEXT
            );
            CREATE INDEX comments_file ON comments(file_id, line);
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT);
        """)
        if source.is_dir():
            scan_entries(db, folder_entries(source), summary, progress)
        else:
            with zipfile.ZipFile(source) as archive:
                scan_entries(db, zip_entries(archive), summary, progress)
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("input", str(source)),
            *((key, str(value)) for key, value in summary.items()),
        ])
    return dict(summary)


def scan_entries(db, entries, summary, progress):
    candidates = 0
    for path, size, open_file in entries:
        summary["files_seen"] += 1
        if Path(path).suffix.lower() not in EXTENSIONS:
            summary["other_types"] += 1
            continue
        if size > MAX_FILE:
            summary["oversize"] += 1
            continue
        candidates += size
        if candidates > MAX_TOTAL:
            raise ValueError("Eligible input exceeds 2 GiB. Choose a subset.")
        try:
            with open_file("rb") as stream:
                data = stream.read(MAX_FILE + 1)
        except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
            summary["unreadable"] += 1
            continue
        if len(data) > MAX_FILE:
            summary["oversize"] += 1
            continue
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            source = data.decode("utf-16", errors="replace")
        elif b"\0" in data:
            summary["binary"] += 1
            continue
        else:
            try:
                source = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                source = data.decode("cp1252", errors="replace")
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        lines = source.count("\n") + bool(source and not source.endswith("\n"))
        cursor = db.execute(
            "INSERT OR IGNORE INTO files(path, bytes, lines, source, folded) VALUES (?, ?, ?, ?, ?)",
            (path, len(data), lines, source, source.casefold()),
        )
        if cursor.rowcount == 0:
            summary["duplicate_paths"] += 1
            continue
        comments = list(extract_comments(source))
        db.executemany("INSERT INTO comments VALUES (?, ?, ?, ?, ?, ?)", (
            (cursor.lastrowid, line, kind, doc, text, text.casefold())
            for line, kind, doc, text in comments
        ))
        summary["indexed_files"] += 1
        summary["comments"] += len(comments)
        summary["indexed_bytes"] += len(data)
        if summary["indexed_files"] % 100 == 0:
            progress(summary["indexed_files"])


def search(db, mode, query="", path="", include_docs=True, match_case=False):
    if not match_case:
        query, path = query.casefold(), path.casefold()
    comment_text = "comments.text" if match_case else "comments.folded"
    source_text = "source" if match_case else "folded"
    path_text = "path" if match_case else "casefold(path)"
    if mode == "Comments":
        sql = f"""SELECT path, line, kind, text FROM files
                 JOIN comments ON files.id = comments.file_id
                 WHERE instr({comment_text}, ?) AND instr({path_text}, ?)
                   AND (? OR NOT doc) ORDER BY files.id, line, comments.rowid"""
        for row in db.execute(sql, (query, path, include_docs)):
            yield dict(row)
    elif mode == "Files":
        sql = f"""SELECT path, 0 AS line, 'file' AS kind, lines, bytes FROM files
                 WHERE instr({path_text}, ?) AND instr({path_text}, ?) ORDER BY id"""
        for row in db.execute(sql, (query, path)):
            yield {"path": row["path"], "line": 0, "kind": "file",
                   "text": f'{row["lines"]:,} lines · {row["bytes"]:,} bytes'}
    elif query:
        sql = f"""SELECT path, source FROM files WHERE instr({source_text}, ?)
                 AND instr({path_text}, ?) ORDER BY id"""
        for row in db.execute(sql, (query, path)):
            for number, line in enumerate(row["source"].split("\n"), 1):
                if query in (line if match_case else line.casefold()):
                    yield {"path": row["path"], "line": number, "kind": "source", "text": line.strip()}


def context(db, path, line, radius=5):
    row = db.execute("SELECT source FROM files WHERE path = ?", (path,)).fetchone()
    if row is None:
        return ""
    start = max(1, line - radius)
    stop = max(1, line) + radius
    return "\n".join(
        f"{'>' if number == line else ' '} {number:5}  {text}"
        for number, text in enumerate(row["source"].split("\n")[start - 1:stop], start)
    )
