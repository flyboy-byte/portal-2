"""Native desktop interface for Source Trail."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import islice
from pathlib import Path
from queue import Empty, SimpleQueue
import sqlite3
import shutil
import threading
import urllib.request
from tempfile import TemporaryDirectory
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from app import MODES, create_index, export
from indexer import PRESETS, connect, context, search

PAGE_SIZE = 200
ARCHIVE_URL = "https://codeload.github.com/flyboy-byte/portal-2/zip/cbd804efac775f8b8a2d64b8b4d8960a3a8712bb"


class Workbench:
    def __init__(self, root, directory, pool):
        self.root, self.directory, self.pool = root, directory, pool
        self.events = SimpleQueue()
        self.database = None
        self.generation = 0
        self.pending = None
        self.pending_future = None
        self.offset = 0
        self.rows = []
        self.status = tk.StringVar(value="Open a source folder, ZIP archive, or existing index.")
        self.inventory = tk.StringVar()
        self.mode = tk.StringVar(value="Comments")
        self.query = tk.StringVar()
        self.path = tk.StringVar()
        self.docs = tk.BooleanVar(value=True)
        self.match_case = tk.BooleanVar()
        self.building = False
        self.cancel_download = threading.Event()

        root.title("Source Trail")
        root.geometry("1100x720")
        root.minsize(740, 490)
        shell = ttk.Frame(root, padding=16)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Source Trail", font=("TkDefaultFont", 21, "bold")).pack(anchor="w")
        ttk.Label(shell, text="Get source → build an index → search comments and code").pack(anchor="w")

        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=10)
        self.open_buttons = []
        for title, action in (
            ("Download Portal source", self.download_source),
            ("Open ZIP", lambda: self.choose_source(False)),
            ("Open folder", lambda: self.choose_source(True)),
            ("Open index", self.open_index),
        ):
            button = ttk.Button(actions, text=title, command=action)
            button.pack(side="left", padx=(0, 6))
            self.open_buttons.append(button)
        self.cancel_button = ttk.Button(actions, text="Cancel download", command=self.cancel_download.set, state="disabled")
        self.cancel_button.pack(side="left", padx=6)
        self.export_button = ttk.Button(actions, text="Export matches…", command=self.save, state="disabled")
        self.export_button.pack(side="right")
        self.save_index_button = ttk.Button(actions, text="Save index…", command=self.save_index, state="disabled")
        self.save_index_button.pack(side="right", padx=6)
        ttk.Label(shell, textvariable=self.inventory, wraplength=710).pack(anchor="w")

        filters = ttk.Frame(shell)
        filters.pack(fill="x", pady=10)
        for label, variable, width in (("View", self.mode, 11), ("Search", self.query, 30),
                                        ("Path contains", self.path, 22)):
            ttk.Label(filters, text=label).pack(side="left", padx=(0, 5))
            if label == "View":
                widget = ttk.Combobox(filters, textvariable=variable, values=MODES,
                                      width=width, state="readonly")
            else:
                widget = ttk.Entry(filters, textvariable=variable, width=width)
            widget.pack(side="left", padx=(0, 9), fill="x", expand=label == "Search")
        ttk.Checkbutton(filters, text="Docs", variable=self.docs).pack(side="left")
        ttk.Checkbutton(filters, text="Match case", variable=self.match_case).pack(side="left")

        navigation = ttk.Frame(shell)
        navigation.pack(fill="x", pady=(0, 6))
        ttk.Button(navigation, text="Search selected text", command=self.search_selected).pack(side="left")
        ttk.Button(navigation, text="Filter to selected file", command=self.filter_file).pack(side="left", padx=6)
        ttk.Button(navigation, text="Clear filters", command=self.clear_filters).pack(side="left")

        presets = ttk.Frame(shell)
        presets.pack(fill="x", pady=(0, 8))
        ttk.Label(presets, text="Craft Anything / F-Stop leads").pack(side="left", padx=(0, 9))
        for term in PRESETS:
            ttk.Button(presets, text=term, command=lambda value=term: self.preset(value)).pack(
                side="left", padx=(0, 3)
            )

        panes = ttk.Panedwindow(shell, orient="vertical")
        panes.pack(fill="both", expand=True)
        results = ttk.Frame(panes)
        panes.add(results, weight=3)
        self.table = ttk.Treeview(results, columns=("path", "line", "kind", "text"),
                                  show="headings", selectmode="browse")
        for name, width in (("path", 300), ("line", 55), ("kind", 95), ("text", 450)):
            self.table.heading(name, text=name.title())
            self.table.column(name, width=width, stretch=name in ("path", "text"))
        self.table.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(results, command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.bind("<<TreeviewSelect>>", self.show_context)
        self.preview = tk.Text(panes, height=10, wrap="none", state="disabled",
                               font="TkFixedFont", padx=8, pady=8)
        panes.add(self.preview, weight=2)

        footer = ttk.Frame(shell)
        footer.pack(fill="x", pady=(8, 0))
        self.previous = ttk.Button(footer, text="Previous", command=lambda: self.page(-1), state="disabled")
        self.next = ttk.Button(footer, text="Next", command=lambda: self.page(1), state="disabled")
        self.previous.pack(side="left")
        self.next.pack(side="left", padx=5)
        ttk.Label(footer, textvariable=self.status).pack(side="left", padx=5)
        for variable in (self.query, self.path, self.mode, self.docs, self.match_case):
            variable.trace_add("write", self.schedule)
        root.after(50, self.poll)

    def submit(self, kind, operation, generation=None):
        future = self.pool.submit(operation)
        if kind == "search":
            self.pending_future = future
        future.add_done_callback(lambda done: self.events.put((kind, generation, done)))

    def choose_source(self, folder):
        selected = (filedialog.askdirectory() if folder else
                    filedialog.askopenfilename(filetypes=[("ZIP archive", "*.zip")]))
        if selected:
            self.index_source(selected)

    def download_source(self):
        target = filedialog.asksaveasfilename(title="Save Portal source ZIP", initialfile="portal-2-source.zip",
                                              defaultextension=".zip", filetypes=[("ZIP archive", "*.zip")])
        if not target:
            return
        target = Path(target)
        if target.exists():
            messagebox.showerror("Choose another file", "Choose a new filename to preserve the existing file.")
            return
        self.cancel_download.clear()
        self.building = True
        for button in self.open_buttons:
            button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.status.set("Connecting to GitHub…")

        def download():
            with TemporaryDirectory(dir=target.parent) as directory:
                candidate = Path(directory, "download.zip")
                request = urllib.request.Request(ARCHIVE_URL, headers={"User-Agent": "Source-Trail"})
                with urllib.request.urlopen(request, timeout=30) as response, candidate.open("wb") as output:
                    total = response.headers.get("Content-Length")
                    total = int(total) if total and total.isdigit() else None
                    size = 0
                    while True:
                        if self.cancel_download.is_set():
                            raise ValueError("Download cancelled.")
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
                        size += len(chunk)
                        self.events.put(("download progress", None, (size, total)))
                if total is not None and size != total:
                    raise ValueError("Download ended before all bytes arrived.")
                import zipfile
                if not zipfile.is_zipfile(candidate):
                    raise ValueError("Downloaded file is not a valid ZIP archive.")
                import os
                os.link(candidate, target)
            return target

        self.submit("download", download)

    def index_source(self, source):
        name = Path(source).name
        database = Path(self.directory, f"{uuid4().hex}.sqlite")
        self.building = True
        for button in self.open_buttons:
            button.configure(state="disabled")
        self.status.set(f"Indexing {name}…")

        def index():
            create_index(source, database, lambda count: self.events.put(("progress", None, count)))
            return database

        self.submit("index", index)

    def open_index(self):
        selected = filedialog.askopenfilename(filetypes=[("SQLite index", "*.sqlite *.db"), ("All files", "*")])
        if selected:
            self.load_index(Path(selected))

    def load_index(self, database):
        try:
            with closing(connect(database)) as db:
                metadata = dict(db.execute("SELECT key, value FROM metadata"))
        except (ValueError, sqlite3.Error, OSError) as error:
            messagebox.showerror("Could not open index", str(error))
            return
        self.table.delete(*self.table.get_children())
        self.rows = []
        self.set_preview("")
        self.database = database
        skipped = ", ".join(f"{metadata[key]} {label}" for key, label in (
            ("other_types", "other file types"), ("oversize", "oversize"),
            ("unreadable", "unreadable"), ("binary", "binary"), ("duplicate_paths", "duplicate paths"),
        ) if key in metadata)
        self.inventory.set(
            f'{Path(metadata.get("input", database)).name} · {metadata.get("indexed_files", 0)} source files'
            f' · {metadata.get("comments", 0)} comments' + (f" · Skipped {skipped}" if skipped else "")
        )
        self.export_button.configure(state="normal")
        self.save_index_button.configure(state="normal")
        self.schedule()

    def save_index(self):
        selected = filedialog.asksaveasfilename(defaultextension=".sqlite", filetypes=[("SQLite index", "*.sqlite")])
        if not selected:
            return
        target = Path(selected)
        source = self.database
        if target.resolve() == source.resolve():
            messagebox.showerror("Could not save index", "Choose a different path from the open index.")
            return

        def copy_index():
            with TemporaryDirectory(dir=target.parent) as directory:
                candidate = Path(directory, "index.sqlite")
                shutil.copyfile(source, candidate)
                candidate.replace(target)
            return target.name

        self.submit("save index", copy_index)

    def search_selected(self):
        try:
            value = self.preview.get("sel.first", "sel.last").strip()
        except tk.TclError:
            self.status.set("Select text in the source preview first.")
            return
        if value:
            self.mode.set("Source")
            self.query.set(value)

    def filter_file(self):
        selected = self.table.selection()
        if not selected:
            self.status.set("Select a result first.")
            return
        self.path.set(self.rows[int(selected[0])]["path"])

    def clear_filters(self):
        self.query.set("")
        self.path.set("")

    def preset(self, term):
        self.mode.set("Source")
        self.query.set(term)

    def filters(self):
        return (self.mode.get(), self.query.get().strip(), self.path.get().strip(),
                self.docs.get(), self.match_case.get())

    def schedule(self, *_):
        self.offset = 0
        self.generation += 1
        if self.pending:
            self.root.after_cancel(self.pending)
        self.pending = self.root.after(200, self.refresh)

    def page(self, direction):
        self.offset = max(0, self.offset + direction * PAGE_SIZE)
        self.refresh()

    def refresh(self):
        self.pending = None
        if self.database is None:
            return
        self.generation += 1
        if self.pending_future is not None:
            self.pending_future.cancel()
        generation, database, filters, offset = self.generation, self.database, self.filters(), self.offset
        self.previous.configure(state="disabled")
        self.next.configure(state="disabled")
        if not self.building:
            self.status.set("Searching…")

        def run():
            with closing(connect(database)) as db:
                return list(islice(search(db, *filters), offset, offset + PAGE_SIZE + 1))

        self.submit("search", run, generation)

    def render(self, rows):
        self.rows = rows[:PAGE_SIZE]
        self.table.delete(*self.table.get_children())
        self.set_preview("")
        for number, row in enumerate(self.rows):
            snippet = row["text"].split("\n", 1)[0][:400]
            self.table.insert("", "end", iid=str(number), values=(
                row["path"], row["line"] or "", row["kind"], snippet
            ))
        self.previous.configure(state="normal" if self.offset else "disabled")
        self.next.configure(state="normal" if len(rows) > PAGE_SIZE else "disabled")
        if not self.building:
            if rows:
                self.status.set(f"Showing {self.offset + 1:,}–{self.offset + len(self.rows):,}")
            else:
                self.status.set("Enter a term to search source." if self.mode.get() == "Source" and
                                not self.query.get().strip() else "No matches.")

    def set_preview(self, text):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def show_context(self, _):
        selected = self.table.selection()
        if selected:
            row = self.rows[int(selected[0])]
            with closing(connect(self.database)) as db:
                excerpt = context(db, row["path"], row["line"])
            self.set_preview(f'{row["path"]}:{row["line"] or 1}\n\n{row["text"]}\n\n{excerpt}')

    def save(self):
        target = filedialog.asksaveasfilename(defaultextension=".csv",
                                             filetypes=[("CSV", "*.csv"), ("JSON Lines", "*.jsonl")])
        if not target:
            return
        target = Path(target)
        database, filters = self.database, self.filters()
        if target.resolve() == database.resolve():
            messagebox.showerror("Could not export", "Choose a path other than the open index.")
            return

        def write():
            with TemporaryDirectory(dir=target.parent) as directory:
                candidate = Path(directory, "export")
                with closing(connect(database)) as db, candidate.open("w", encoding="utf-8", newline="") as stream:
                    export(search(db, *filters), stream, "jsonl" if target.suffix.lower() == ".jsonl" else "csv")
                candidate.replace(target)
            return target.name

        self.submit("export", write)

    def poll(self):
        while True:
            try:
                kind, generation, future = self.events.get_nowait()
            except Empty:
                break
            if kind == "progress":
                self.status.set(f"Indexed {future:,} files…")
                continue
            if kind == "download progress":
                size, total = future
                progress = f"Downloading {size / 1024**2:.0f} MiB"
                if total:
                    progress += f" of {total / 1024**2:.0f} MiB"
                self.status.set(progress + "…")
                continue
            if kind == "search" and generation != self.generation:
                continue
            if kind in ("index", "download"):
                self.building = False
                for button in self.open_buttons:
                    button.configure(state="normal")
                self.cancel_button.configure(state="disabled")
            try:
                result = future.result()
            except Exception as error:
                self.status.set(f"{kind.title()} failed")
                messagebox.showerror("Source Trail", str(error))
                continue
            if kind == "index":
                self.load_index(result)
            elif kind == "download":
                self.index_source(result)
            elif kind == "search":
                self.render(result)
            else:
                self.status.set(f"Exported {result}")
        self.root.after(50, self.poll)


def launch():
    root = tk.Tk()
    with TemporaryDirectory(prefix="source-trail-") as directory, ThreadPoolExecutor(max_workers=2) as pool:
        Workbench(root, directory, pool)
        root.mainloop()
