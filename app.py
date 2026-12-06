#!/usr/bin/env python3
"""Launch Source Trail or index and search from a terminal."""
import argparse
import csv
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import tempfile

from indexer import build_index, connect, search

MODES = ("Comments", "Source", "Files")
FIELDS = ("path", "line", "kind", "text")


def export(rows, stream, format_name):
    if format_name == "jsonl":
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=stream)
        return

    def spreadsheet_text(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
            return "'" + value
        return value

    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: spreadsheet_text(value) for key, value in row.items()})


def create_index(source, destination, progress=lambda _: None):
    destination = Path(destination).resolve()
    if destination == Path(source).resolve():
        raise ValueError("Choose a database path different from the source archive.")
    if destination.exists():
        raise ValueError("Choose a new database path. That file already exists.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        candidate = Path(directory, "index.sqlite")
        summary = build_index(source, candidate, progress)
        os.link(candidate, destination)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    scan = commands.add_parser("scan", help="Build a SQLite index from a folder or ZIP")
    scan.add_argument("source", type=Path)
    scan.add_argument("database", type=Path)
    find = commands.add_parser("search", help="Write search matches to stdout")
    find.add_argument("database", type=Path)
    find.add_argument("query", nargs="?", default="")
    find.add_argument("--mode", choices=[mode.lower() for mode in MODES], default="comments")
    find.add_argument("--path", default="")
    find.add_argument("--format", choices=("csv", "jsonl"), default="jsonl")
    find.add_argument("--no-docs", action="store_true")
    find.add_argument("--match-case", action="store_true")
    commands.add_parser("check-download", help="Verify the source ZIP HTTPS connection without downloading")
    args = parser.parse_args()
    try:
        if args.command == "scan":
            print(json.dumps(create_index(args.source, args.database), sort_keys=True))
        elif args.command == "search":
            if not args.database.is_file():
                parser.error("Index file does not exist")
            with closing(connect(args.database)) as db:
                export(search(db, args.mode.title(), args.query, args.path, not args.no_docs, args.match_case),
                       sys.stdout, args.format)
        elif args.command == "check-download":
            from source_download import open_source_archive
            with open_source_archive(method="HEAD"):
                pass
        else:
            from desktop import launch
            launch()
    except Exception as error:
        parser.exit(1, f"Source Trail: {error}\n")


if __name__ == "__main__":
    main()
