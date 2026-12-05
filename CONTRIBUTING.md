# Contributing

Contributions should improve source discovery and make research results easier to reproduce.

Source Trail is a local indexing utility for this archive. Keep its documentation distinct from the Portal archive README. Avoid modifying archived game and engine files unless the change specifically concerns them.

## Development

The utility uses Python's standard library and Tkinter.

```sh
python3 -m unittest -v
python3 app.py
```

Add a focused fixture when changing comment parsing or indexing behavior. Preserve path and line references, and keep folder and ZIP scans consistent. Do not commit extracted game assets, source archives, or generated SQLite indexes.

## Pull requests

Describe the user-facing change, provide the command or steps used to verify it, and include source references plus reproduction details for any claims about engine behavior.