"""Exercise the comment-to-browser and transfer progress flows on a synthetic index."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from app import create_index
from desktop import Workbench


def wait_for(app, condition):
    deadline = time.monotonic() + 6
    while not condition():
        if time.monotonic() >= deadline:
            raise AssertionError("Timed out waiting for the Source Trail UI")
        app.processEvents()
        time.sleep(0.02)


def main():
    app = QApplication([])
    with TemporaryDirectory() as directory, ThreadPoolExecutor(max_workers=2) as pool:
        base = Path(directory)
        source = base / "fixture"
        source.mkdir()
        (source / "example.cpp").write_text("// TODO: check <angle>\nint angle = 3;\n", encoding="utf-8")
        index = base / "index.sqlite"
        create_index(source, index)
        ui = Workbench(directory, pool)
        ui.show()
        ui.load_index(index)
        ui.comments("TODO")
        wait_for(app, lambda: bool(ui.selected()) and "int angle = 3;" in ui.preview.toPlainText())
        with patch("desktop.QDesktopServices.openUrl", return_value=True) as browser:
            ui.open_result()
            assert browser.call_args.args[0].isLocalFile()
            assert "&lt;angle&gt;" in next(base.glob("preview-*.html")).read_text(encoding="utf-8")
            ui.browser_download()
            assert browser.call_args.args[0].host() == "codeload.github.com"
        ui.events.put(("download progress", None, (1024**2, 4 * 1024**2)))
        wait_for(app, lambda: ui.download_bar.value() == 25)
        assert "1 MiB of 4 MiB" in ui.status.text()
        ui.close()
    print("Comment browsing, default-browser preview, and transfer progress passed.")


if __name__ == "__main__":
    main()
