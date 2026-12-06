from pathlib import Path
import os
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from package_source_trail import create_zip, deduplicate_linux_runtime


@unittest.skipUnless(os.name == "posix", "The Linux ZIP uses POSIX symlinks")
class PackageSourceTrailTests(unittest.TestCase):
    def test_shared_runtime_links_and_linux_file_modes_survive_zip(self):
        with TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            root = base / "release"
            core, mcp = root / "_internal", root / "MCP" / "_internal"
            for runtime in (core, mcp):
                runtime.mkdir(parents=True)
                (runtime / "shared.so").write_bytes(b"identical library")
            (core / "different.so").write_bytes(b"GUI variant")
            (mcp / "different.so").write_bytes(b"MCP variant")
            (core / "alias.so").symlink_to("shared.so")
            executable = root / "SourceTrail"
            executable.write_bytes(b"example")
            executable.chmod(0o755)
            self.assertEqual(deduplicate_linux_runtime(root), 1)
            self.assertEqual((mcp / "shared.so").resolve(), core / "shared.so")
            zip_path = base / "bundle.zip"
            create_zip(root, zip_path)
            with ZipFile(zip_path) as bundle:
                for name in ("MCP/_internal/shared.so", "_internal/alias.so"):
                    self.assertTrue(stat.S_ISLNK(bundle.getinfo(name).external_attr >> 16))
                self.assertEqual(bundle.read("MCP/_internal/shared.so"), b"../../_internal/shared.so")
                self.assertEqual(bundle.read("MCP/_internal/different.so"), b"MCP variant")
                self.assertTrue(bundle.getinfo("SourceTrail").external_attr >> 16 & 0o111)

    def test_symlink_cannot_escape_the_package(self):
        with TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            root = base / "release"
            root.mkdir()
            outside = base / "outside"
            outside.write_text("outside", encoding="utf-8")
            (root / "bad").symlink_to("../outside")
            with self.assertRaises(ValueError):
                create_zip(root, base / "bundle.zip")
