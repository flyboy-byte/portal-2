# Source Trail

Source Trail is a local desktop and command-line tool for indexing C/C++ and selected Source engine files. It extracts comments, searches source and paths, shows context, and exports results.

## Intent

This tool supports exploration of an unfamiliar source tree. Search hits are leads. Verify behavior by following source references and recording a reproducible experiment against a known build. Source Trail does not infer call graphs or establish runtime behavior.

## Use

The app files are currently at the repository root on this branch. Launch the desktop app with `python3 app.py`. It requires Python 3 and Tkinter. Windows users can run `start-source-trail.bat`; macOS and Linux users can run `start-source-trail.command`.

In the desktop app, use **Save index** to keep an index for later. Select text in the source preview and choose **Search selected text** to find related lines. Select a result and choose **Filter to selected file** to narrow the results.

Choose **Download Portal source** to save the pinned GitHub archive and automatically index it. The download is roughly 552 MB; indexing needs additional disk space. You can cancel a download or open a ZIP, folder, or existing index. Save the index to reuse it later.

Build and query a local index:

```sh
python3 app.py scan /path/to/source.zip portal.sqlite
python3 app.py search portal.sqlite 'camera' --mode source --format csv
python3 -m unittest -v
```

The scan command also accepts a directory. Search terms are literal and case-insensitive unless `--match-case` is passed. The GitHub Actions workflow runs fixture checks.

Indexes contain source text. Keep them within the same access boundary as the source archive.

## Limits

The scanner targets C/C++ comment syntax and skips common quoted strings. It is lexical, not compiler-grade. It has a 12 MiB per-file limit and a 2 GiB eligible-input limit. Review the original source around each result.