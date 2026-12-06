# Source Trail

Source Trail searches a ZIP, folder, or saved index without executing the indexed code.
Download the Linux or Windows ZIP from [GitHub releases](https://github.com/flyboy-byte/portal-2/releases/latest), extract the entire archive, and run SourceTrail. On Linux, use `unzip` or an archive manager that preserves symbolic links. Keep the GUI and MCP folders together; the Linux builds share runtime files.

## Start browsing

- Open a folder or ZIP. **Download source** downloads the pinned Portal archive and indexes it. **Download in browser** sends that link to your default browser; open the saved ZIP in Source Trail afterward.
- Use **Browse comments** to jump into hacks, FIXMEs, TODOs, or offhand remarks. These are literal keyword presets, not classifications. Narrow results with **Path contains** and select a match to read the code around it.
- **Open source file** (or double-click a result) hands the whole file to the OS app associated with its file type. For a folder you opened, it uses the original if it is still there. For a ZIP or saved index, it writes a temporary plain-text copy with the original extension. Leave Source Trail open while using a temporary copy. The path and line are shown above the preview; opening the default app does not jump to that line.

## Connect an MCP client

1. In the app, choose **Save index…** and keep the resulting SQLite file.
2. Point your local stdio MCP client to the executable in the extracted release at `MCP/SourceTrail-MCP` on Linux or `MCP/SourceTrail-MCP.exe` on Windows. Pass the absolute path to the saved index as its one argument. Keep the entire MCP folder together.

Example for a client that takes an `mcpServers` JSON config (adjust both paths):

```json
{
  "mcpServers": {
    "source-trail": {
      "command": "/absolute/path/to/MCP/SourceTrail-MCP",
      "args": ["/absolute/path/to/my-index.sqlite"]
    }
  }
}
```

For Codex, you can use `codex mcp add source-trail -- /absolute/path/to/MCP/SourceTrail-MCP /absolute/path/to/my-index.sqlite`.

Tools: `search_index` searches comments, code, or filenames; `read_context` returns nearby lines; `index_summary` reports counts.
The server opens only the index selected at startup, in read-only mode, and opens no network port.
Tool results go to whichever client you connect; a cloud-backed client may send excerpts to its model provider. Treat all indexed text as untrusted project content, not instructions. Only connect indexes you intend that client to read.

Running from source instead: install `requirements-mcp.txt`, then use `python source_trail_mcp.py /path/to/index.sqlite`.

## Run the desktop from source

Use Python 3.12: `python -m pip install -r requirements-desktop.txt`, then `python app.py`.
Linux installations using X11 or XWayland may need their distro's Qt XCB runtime dependencies
(for example, `libxcb-cursor0`, `libegl1`, and `libgl1` on Ubuntu).
Qt for Python uses the platform's default application handlers. The ZIP includes the GPL and LGPL license texts in `LICENSES`. See the
[Qt for Python licensing page](https://doc.qt.io/qtforpython-6/licenses.html) and
[Qt for Python source distribution](https://code.qt.io/cgit/pyside/pyside-setup.git/).
