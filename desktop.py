"""Qt desktop interface for Source Trail."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import islice
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import threading
from uuid import uuid4
import zipfile

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from app import MODES, create_index, export
from source_handoff import open_target
from indexer import PRESETS, connect, context, search
from source_download import ARCHIVE_URL, open_source_archive

PAGE_SIZE = 200


class Workbench(QMainWindow):
    def __init__(self, directory, pool):
        super().__init__()
        self.directory, self.pool = directory, pool
        self.events = SimpleQueue()
        self.database = None
        self.source_folder = None
        self.source_snapshots = {}
        self.generation = self.offset = 0
        self.pending_future = None
        self.rows = []
        self.building = False
        self.cancel_download = threading.Event()
        self.setWindowTitle("Source Trail")
        self.resize(1120, 760)
        self.setMinimumSize(780, 520)

        shell = QWidget()
        self.setCentralWidget(shell)
        layout = QVBoxLayout(shell)
        layout.setContentsMargins(22, 18, 22, 14)
        layout.setSpacing(11)
        title = QLabel("Source Trail")
        font = QFont(title.font())
        font.setPointSize(font.pointSize() + 9)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        self.inventory = QLabel("Find developer comments and read the code around them.")
        self.inventory.setTextFormat(Qt.TextFormat.PlainText)
        self.inventory.setWordWrap(True)
        layout.addWidget(self.inventory)

        sources = QHBoxLayout()
        self.open_buttons = []
        for text, action in (
            ("Open ZIP…", lambda: self.choose_source(False)), ("Open folder…", lambda: self.choose_source(True)),
            ("Open index…", self.open_index), ("Download source…", self.download_source),
        ):
            self.open_buttons.append(self.button(sources, text, action))
        self.button(sources, "Download in browser", self.browser_download)
        sources.addStretch()
        index_menu = QMenu(self)
        self.save_index_action = index_menu.addAction("Save index…", self.save_index)
        self.export_action = index_menu.addAction("Export matches…", self.save)
        for action in (self.save_index_action, self.export_action):
            action.setEnabled(False)
        index_button = QToolButton()
        index_button.setText("Index")
        index_button.setMenu(index_menu)
        index_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sources.addWidget(index_button)
        layout.addLayout(sources)

        browse = QHBoxLayout()
        browse.addWidget(QLabel("Browse comments"))
        for text, term in (("All", ""), ("Hacks", "hack"), ("FIXMEs", "FIXME"),
                           ("TODOs", "TODO"), ("Offhand remarks", "ugh")):
            self.button(browse, text, lambda checked=False, value=term: self.comments(value))
        browse.addStretch()
        leads = QMenu(self)
        for term in PRESETS:
            leads.addAction(term, lambda checked=False, value=term: self.preset(value))
        lead_button = QToolButton()
        lead_button.setText("F-Stop leads")
        lead_button.setMenu(leads)
        lead_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        browse.addWidget(lead_button)
        layout.addLayout(browse)

        filters = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setAccessibleName("Search mode")
        self.query = QLineEdit(placeholderText="Search comments, code, or filenames")
        self.query.setAccessibleName("Search")
        self.query.setClearButtonEnabled(True)
        self.path = QLineEdit(placeholderText="Path contains…")
        self.path.setAccessibleName("Path filter")
        self.path.setClearButtonEnabled(True)
        self.docs = QCheckBox("Include docs")
        self.docs.setChecked(True)
        self.match_case = QCheckBox("Match case")
        filters.addWidget(self.mode)
        filters.addWidget(self.query, 3)
        filters.addWidget(self.path, 2)
        filters.addWidget(self.docs)
        filters.addWidget(self.match_case)
        layout.addLayout(filters)

        panes = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(("File", "Line", "Type", "Match"))
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((285, 65, 105)):
            self.table.setColumnWidth(column, width)
        self.table.itemSelectionChanged.connect(self.show_context)
        self.table.cellDoubleClicked.connect(self.open_result)
        panes.addWidget(self.table)

        details = QWidget()
        preview_layout = QVBoxLayout(details)
        preview_layout.setContentsMargins(0, 8, 0, 0)
        detail_row = QHBoxLayout()
        self.location = QLabel("Source context")
        self.location.setTextFormat(Qt.TextFormat.PlainText)
        self.location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_row.addWidget(self.location, 1)
        self.button(detail_row, "Search selection", self.search_selected)
        self.button(detail_row, "Filter to file", self.filter_file)
        self.file_button = self.button(detail_row, "Open source file", self.open_result, enabled=False)
        preview_layout.addLayout(detail_row)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setPlaceholderText("Pick a match to see the surrounding source.")
        preview_layout.addWidget(self.preview)
        panes.addWidget(details)
        panes.setStretchFactor(0, 3)
        panes.setStretchFactor(1, 2)
        layout.addWidget(panes, 1)

        footer = QHBoxLayout()
        self.previous = self.button(footer, "Previous", lambda: self.page(-1), enabled=False)
        self.next = self.button(footer, "Next", lambda: self.page(1), enabled=False)
        self.status = QLabel("Open a folder, ZIP, or existing index to get started.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        footer.addWidget(self.status, 1)
        self.download_bar = QProgressBar()
        self.download_bar.setFixedWidth(150)
        self.download_bar.hide()
        footer.addWidget(self.download_bar)
        self.cancel_button = self.button(footer, "Cancel download", self.cancel_download.set)
        self.cancel_button.hide()
        layout.addLayout(footer)

        self.search_timer = QTimer(self, interval=220, singleShot=True)
        self.search_timer.timeout.connect(self.refresh)
        for signal in (self.query.textChanged, self.path.textChanged, self.mode.currentTextChanged,
                       self.docs.toggled, self.match_case.toggled):
            signal.connect(self.schedule)
        self.event_timer = QTimer(self, interval=70)
        self.event_timer.timeout.connect(self.poll)
        self.event_timer.start()

    @staticmethod
    def button(layout, label, handler, enabled=True):
        button = QPushButton(label)
        button.setEnabled(enabled)
        button.clicked.connect(handler)
        layout.addWidget(button)
        return button

    def submit(self, kind, operation, generation=None):
        future = self.pool.submit(operation)
        if kind == "search":
            self.pending_future = future
        future.add_done_callback(lambda value: self.events.put((kind, generation, value)))

    def choose_source(self, folder):
        selected = (QFileDialog.getExistingDirectory(self, "Open source folder") if folder else
                    QFileDialog.getOpenFileName(self, "Open source ZIP", filter="ZIP archive (*.zip)")[0])
        if selected:
            self.index_source(Path(selected))

    def browser_download(self):
        if not QDesktopServices.openUrl(QUrl(ARCHIVE_URL)):
            QMessageBox.warning(self, "Source Trail", "Could not open the default browser.")

    def busy(self, state):
        self.building = state
        for button in self.open_buttons:
            button.setEnabled(not state)

    def download_source(self):
        selected, _ = QFileDialog.getSaveFileName(
            self, "Save Portal source ZIP", "portal-2-source.zip", "ZIP archive (*.zip)")
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".zip":
            target = target.with_name(target.name + ".zip")
        if target.exists():
            QMessageBox.warning(self, "Choose another file", "Choose a new filename to preserve the existing file.")
            return
        self.cancel_download.clear()
        self.busy(True)
        self.cancel_button.show()
        self.download_bar.setRange(0, 0)
        self.download_bar.show()
        self.status.setText("Connecting to GitHub…")

        def download():
            with TemporaryDirectory(dir=target.parent) as directory:
                candidate = Path(directory, "download.zip")
                with open_source_archive() as response, candidate.open("wb") as output:
                    header = response.headers.get("Content-Length")
                    total = int(header) if header and header.isdigit() else None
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
                if self.cancel_download.is_set():
                    raise ValueError("Download cancelled.")
                if not zipfile.is_zipfile(candidate):
                    raise ValueError("Downloaded file is not a valid ZIP archive.")
                os.link(candidate, target)
            return target

        self.submit("download", download)

    def index_source(self, source):
        database = Path(self.directory, f"{uuid4().hex}.sqlite")
        source = source.resolve()
        folder = source if source.is_dir() else None
        self.busy(True)
        self.status.setText(f"Indexing {source.name}…")

        def index():
            create_index(source, database, lambda count: self.events.put(("index progress", None, count)))
            return database, folder

        self.submit("index", index)

    def open_index(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Open saved index", filter="SQLite index (*.sqlite *.db)")
        if selected:
            self.load_index(Path(selected))

    def load_index(self, database, folder=None):
        try:
            with closing(connect(database)) as db:
                metadata = dict(db.execute("SELECT key, value FROM metadata"))
        except (ValueError, sqlite3.Error, OSError) as error:
            QMessageBox.warning(self, "Could not open index", str(error))
            return
        self.table.setRowCount(0)
        self.rows = []
        self.preview.clear()
        self.database = database
        self.source_folder = folder
        self.inventory.setText(
            f'{Path(metadata.get("input", database)).name}  ·  {metadata.get("indexed_files", 0)} source files'
            f'  ·  {metadata.get("comments", 0)} comments'
        )
        self.save_index_action.setEnabled(True)
        self.export_action.setEnabled(True)
        self.schedule()

    def save_index(self):
        selected, _ = QFileDialog.getSaveFileName(self, "Save index", "source-trail.sqlite", "SQLite index (*.sqlite)")
        if not selected:
            return
        target, source = Path(selected), self.database
        if target.resolve() == source.resolve():
            QMessageBox.warning(self, "Could not save index", "Choose a different path from the open index.")
            return

        def copy_index():
            with TemporaryDirectory(dir=target.parent) as directory:
                candidate = Path(directory, "index.sqlite")
                shutil.copyfile(source, candidate)
                candidate.replace(target)
            return target.name

        self.submit("save index", copy_index)

    def search_selected(self):
        value = self.preview.textCursor().selectedText().strip()
        if value:
            self.preset(value.replace("\u2029", " "))
        else:
            self.status.setText("Select text in the source preview first.")

    def selected(self):
        position = self.table.currentRow()
        if self.table.selectedItems() and 0 <= position < len(self.rows):
            return self.rows[position]
        return None

    def filter_file(self):
        row = self.selected()
        if row:
            self.path.setText(row["path"])
        else:
            self.status.setText("Select a result first.")

    def comments(self, term):
        self.mode.setCurrentText("Comments")
        self.match_case.setChecked(False)
        self.query.setText(term)
        if self.database is None:
            self.status.setText("Open a folder, ZIP, or index to browse its comments.")

    def preset(self, term):
        self.mode.setCurrentText("Source")
        self.query.setText(term)

    def filters(self):
        return (self.mode.currentText(), self.query.text().strip(), self.path.text().strip(),
                self.docs.isChecked(), self.match_case.isChecked())

    def schedule(self, *_):
        self.offset = 0
        self.generation += 1
        self.search_timer.start()

    def page(self, direction):
        self.offset = max(0, self.offset + direction * PAGE_SIZE)
        self.refresh()

    def refresh(self):
        if self.database is None:
            return
        self.generation += 1
        if self.pending_future is not None:
            self.pending_future.cancel()
        generation, database, filters, offset = self.generation, self.database, self.filters(), self.offset
        self.previous.setEnabled(False)
        self.next.setEnabled(False)
        if not self.building:
            self.status.setText("Searching…")

        def run():
            with closing(connect(database)) as db:
                return list(islice(search(db, *filters), offset, offset + PAGE_SIZE + 1))

        self.submit("search", run, generation)

    def render(self, rows):
        self.table.clearSelection()
        self.rows = rows[:PAGE_SIZE]
        self.table.setRowCount(len(self.rows))
        for number, row in enumerate(self.rows):
            values = (row["path"], row["line"] or "", row["kind"], row["text"].split("\n", 1)[0][:400])
            for column, value in enumerate(values):
                self.table.setItem(number, column, QTableWidgetItem(str(value)))
        self.previous.setEnabled(bool(self.offset))
        self.next.setEnabled(len(rows) > PAGE_SIZE)
        if rows:
            self.table.selectRow(0)
        if not self.building:
            self.status.setText(
                f"Showing {self.offset + 1:,}–{self.offset + len(self.rows):,}" if rows else
                "Enter a term to search source." if self.mode.currentText() == "Source" and not self.query.text().strip()
                else "No matches."
            )

    def show_context(self):
        row = self.selected()
        self.file_button.setEnabled(row is not None)
        if not row:
            self.location.setText("Source context")
            self.preview.clear()
            return
        try:
            with closing(connect(self.database)) as db:
                excerpt = context(db, row["path"], row["line"] or 1)
        except (sqlite3.Error, OSError) as error:
            self.preview.setPlainText(str(error))
            return
        self.location.setText(f'{row["path"]}:{row["line"] or 1}')
        self.preview.setPlainText(excerpt)

    def open_result(self, *_):
        row = self.selected()
        if not row:
            return
        try:
            target, copied = open_target(self.database, row["path"], self.source_folder,
                                         self.directory, self.source_snapshots)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
                raise OSError("Could not hand the file to the default app. Check its file association.")
            kind = "Indexed copy" if copied else "Source file"
            self.status.setText(f'{kind} handed off · line {row["line"] or 1}')
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Source Trail", str(error))

    def save(self):
        selected, _ = QFileDialog.getSaveFileName(
            self, "Export matches", "source-trail.csv", "CSV (*.csv);;JSON Lines (*.jsonl)")
        if not selected:
            return
        target, database, filters = Path(selected), self.database, self.filters()
        if target.resolve() == database.resolve():
            QMessageBox.warning(self, "Could not export", "Choose a path other than the open index.")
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
                kind, generation, value = self.events.get_nowait()
            except Empty:
                return
            if kind == "index progress":
                self.status.setText(f"Indexed {value:,} files…")
                continue
            if kind == "download progress":
                size, total = value
                progress = f"Downloaded {size / 1024**2:,.0f} MiB"
                if total:
                    percent = min(100, size * 100 // total)
                    self.download_bar.setRange(0, 100)
                    self.download_bar.setValue(percent)
                    progress += f" of {total / 1024**2:,.0f} MiB"
                self.status.setText(progress)
                continue
            if kind == "search" and generation != self.generation:
                continue
            if kind in ("index", "download"):
                self.busy(False)
                self.cancel_button.hide()
                self.download_bar.hide()
            try:
                result = value.result()
            except Exception as error:
                cancelled = kind == "download" and self.cancel_download.is_set()
                self.status.setText("Download cancelled." if cancelled else f"{kind.title()} failed.")
                if not cancelled:
                    QMessageBox.warning(self, "Source Trail", str(error))
                continue
            if kind == "index":
                self.load_index(*result)
            elif kind == "download":
                self.index_source(result)
            elif kind == "search":
                self.render(result)
            else:
                label = "Saved index to" if kind == "save index" else "Exported"
                self.status.setText(f"{label} {result}")

    def closeEvent(self, event):
        self.cancel_download.set()
        super().closeEvent(event)


def launch():
    app = QApplication([])
    with TemporaryDirectory(prefix="source-trail-") as directory, ThreadPoolExecutor(max_workers=2) as pool:
        window = Workbench(directory, pool)
        window.show()
        app.exec()
