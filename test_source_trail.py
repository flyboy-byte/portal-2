import csv
import io
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

from app import create_index, export
from indexer import connect, context, extract_comments, search

SOURCE = '''// Craft Anything
auto url = "https://example.org"; /* inline */ // tail
auto n = 1'000; /// numeric separator
auto raw = R"tag(
// ignore this
/* ignore this too */
)tag";
 /** camera

 * mechanics */
void CameraProbe() {}
'''


class SourceTrailTest(unittest.TestCase):
    def test_comment_text_and_physical_lines(self):
        comments = list(extract_comments(SOURCE))
        self.assertEqual([row[0] for row in comments], [1, 2, 2, 3, 8])
        self.assertEqual(comments[1][3], "inline")
        self.assertEqual(comments[-1][3], "* camera\n\n * mechanics")
        self.assertTrue(comments[-1][2])

    def test_folder_and_zip_have_identical_search_results(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "tree"
            folder.mkdir()
            (folder / "Ä.cpp").write_text(SOURCE, encoding="utf-8")
            (folder / "noise.py").write_text("# ignored", encoding="utf-8")
            archive = root / "source.zip"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
                for file in folder.iterdir():
                    zipped.write(file, file.name)
            results = []
            for index, source in enumerate((folder, archive)):
                database = root / f"{index}.sqlite"
                summary = create_index(source, database)
                self.assertEqual(summary["other_types"], 1)
                with closing(connect(database)) as db:
                    rows = list(search(db, "Comments", path="ä.cpp", include_docs=False))
                    self.assertEqual(len(rows), 3)
                    hits = list(search(db, "Source", "CameraProbe"))
                    self.assertEqual([hit["line"] for hit in hits], [11])
                    self.assertFalse(list(search(db, "Source", "cameraprobe", match_case=True)))
                    self.assertIn("void CameraProbe()", context(db, "Ä.cpp", 11))
                    self.assertEqual(len(list(search(db, "Files", "ä"))), 1)
                results.append(rows)
            self.assertEqual(*results)

    def test_failed_scan_leaves_no_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            invalid = root / "bad.zip"
            invalid.write_text("invalid")
            index = root / "output.sqlite"
            with self.assertRaises(zipfile.BadZipFile):
                create_index(invalid, index)
            self.assertFalse(index.exists())

    def test_csv_escapes_spreadsheet_formulas(self):
        stream = io.StringIO()
        export([{"path": "a.cpp", "line": 1, "kind": "line", "text": "  =1+2"}], stream, "csv")
        self.assertEqual(next(csv.DictReader(io.StringIO(stream.getvalue())))["text"], "'  =1+2")


if __name__ == "__main__":
    unittest.main()
