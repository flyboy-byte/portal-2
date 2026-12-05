# Source Trail

Source Trail indexes C/C++ and selected Source engine files from a ZIP or folder. The desktop app and CLI share a local SQLite index. The scanner reads source as text and never builds or executes archive contents.

## Desktop

Run `python3 app.py` with Python 3.10 or newer and Tk available. On Debian or Ubuntu, Tk is provided by `python3-tk`. Open a ZIP, source folder, or index created by the CLI.

- **Comments** searches extracted comments. Clear **Docs** to hide documentation comments.
- **Source** searches full source lines, including identifiers, strings, and comments. Select a hit to read its surrounding lines.
- **Files** searches paths and shows file sizes and line counts.
- **Craft Anything / F-Stop leads** populate Source search with candidate terms. A match is a text reference. Record the implementation and runtime evidence before drawing conclusions about a feature.
- **Export matches** writes all current matches as CSV or JSON Lines, including results on later pages. CSV protects leading spreadsheet formula characters. Choose JSON Lines to preserve text exactly.

Desktop scans use a temporary index. Use the CLI if you want an index you can reopen later.

## Terminal and CI

```sh
python3 app.py scan /path/to/source.zip portal.sqlite
python3 app.py search portal.sqlite 'craft anything'
python3 app.py search portal.sqlite 'camera' --mode source --path game --format csv > camera.csv
python3 app.py search portal.sqlite '' --mode files > inventory.jsonl
python3 -m unittest -v
```

The scan command accepts an extracted directory as well. It creates a new database and prints a JSON inventory with skip counts. Search accepts literal terms and ignores case unless you pass `--match-case`. Exit status is nonzero on input or indexing errors. The workflow at `.github/workflows/check.yml` runs fixture checks when this project is at the repository root. A CI job with access to a source archive can use the same scan and search commands. An index contains source text, so keep it within the same access boundary as the input.

## Investigating engine behavior

1. Record the source revision and the build or executable version you are observing. Keep the input or fixture that reproduces the behavior.
2. Search for several spellings and related identifiers. Record file and line locations, then follow declarations and references using Source search.
3. Write down a prediction before testing it. Run a baseline and a variant that changes one input. Record both observations with the inputs, reproduction steps, and environment.
4. Compare observations with the prediction. Keep source references and runtime observations in the evidence record so another run can confirm or challenge the proposed behavior.

Source search is literal. It neither resolves call targets nor measures runtime behavior. Comment extraction is lexical and targets C/C++ syntax. Unusual preprocessing such as a comment delimiter split across physical lines can be missed. Scans use a 12 MiB per-file limit and a 2 GiB eligible input limit. ZIPs are read entry by entry and do not need to be extracted.

## Audit coverage

The regression checks cover archive and folder parity, inline and multiline comments, raw strings, physical line numbers, path and source search, CSV formula escaping, and cleanup after a failed scan.
