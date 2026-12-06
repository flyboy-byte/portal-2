"""Render an inert local HTML snapshot for the system's default browser."""
from html import escape
from pathlib import Path
from uuid import uuid4


def write_preview(directory, row, excerpt):
    location = escape(f'{row["path"]}:{row["line"] or 1}')
    snippet = escape(row["text"])
    code = escape(excerpt)
    page = Path(directory) / f"preview-{uuid4().hex}.html"
    page.write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Source Trail: {location}</title>
<style>
:root{{color-scheme:light dark}}body{{margin:2rem auto;padding:0 1rem;max-width:68rem;font:1rem system-ui}}
h1{{overflow-wrap:anywhere}}pre{{border:1px solid GrayText;border-radius:.5rem;padding:1rem;overflow:auto}}
</style><main><p>Source Trail · local index</p><h1>{location}</h1>
<h2>Match</h2><pre>{snippet}</pre><h2>Source context</h2><pre>{code}</pre></main></html>
""", encoding="utf-8")
    return page.as_uri()
