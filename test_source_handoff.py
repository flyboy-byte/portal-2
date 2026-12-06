from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from app import create_index
from source_handoff import open_target


class SourceHandoffTests(unittest.TestCase):
    def test_zip_handoff_keeps_complete_text_and_file_extension(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            archive = root / "demo.zip"
            source = "// TODO: jump to the full file\n" + "\n" * 75 + "int last_line = 42;\n"
            with ZipFile(archive, "w") as out:
                out.writestr("project/nested/demo.cpp", source)
                out.writestr("project/other/demo.cpp", "int other_file = 1;")
            db = root / "index.sqlite"
            create_index(archive, db)
            snapshots = {}
            target, copied = open_target(db, "project/nested/demo.cpp", None, root, snapshots)
            self.assertTrue(copied)
            self.assertEqual(target.name, "demo.cpp")
            self.assertEqual(target.read_text(encoding="utf-8"), source)
            self.assertEqual(open_target(db, "project/nested/demo.cpp", None, root, snapshots)[0], target)
            other, _ = open_target(db, "project/other/demo.cpp", None, root, snapshots)
            self.assertNotEqual(other, target)

    def test_live_folder_uses_original_then_falls_back_if_moved(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "project"
            folder.mkdir()
            original = folder / "file.hpp"
            original.write_text("int version = 1;\n", encoding="utf-8")
            db = root / "index.sqlite"
            create_index(folder, db)
            self.assertEqual(open_target(db, "file.hpp", folder, root, {}), (original, False))
            original.unlink()
            copy, copied = open_target(db, "file.hpp", folder, root, {})
            self.assertTrue(copied)
            self.assertIn("version = 1", copy.read_text(encoding="utf-8"))

    def test_malicious_paths_are_not_opened(self):
        for path in ("../other.cpp", "/absolute.cpp", "C:/drive.cpp", r"x\x.cpp", "target.exe", "foo.cpp.lnk"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                open_target(None, path, None, None, {})

    def test_live_folder_never_follows_replaced_symlink(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "project"
            folder.mkdir()
            original = folder / "file.hpp"
            original.write_text("indexed text\n", encoding="utf-8")
            db = root / "index.sqlite"
            create_index(folder, db)
            outside = root / "outside.hpp"
            outside.write_text("not in the project\n", encoding="utf-8")
            original.unlink()
            try:
                original.symlink_to(outside)
            except OSError:
                self.skipTest("Symlinks are unavailable")
            copy, copied = open_target(db, "file.hpp", folder, root, {})
            self.assertTrue(copied)
            self.assertEqual(copy.read_text(encoding="utf-8"), "indexed text\n")
