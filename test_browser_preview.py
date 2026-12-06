from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlparse
from urllib.request import url2pathname

from browser_preview import write_preview


class BrowserPreviewTests(unittest.TestCase):
    def test_result_stays_local_and_escapes_source(self):
        with TemporaryDirectory() as directory:
            uri = write_preview(directory, {"path": "<file>.cpp", "line": 2,
                                            "text": "<script>bad()</script>"},
                                '<img src="http://example.test/">')
            url = urlparse(uri)
            self.assertEqual(url.scheme, "file")
            page = (Path(directory) / Path(url2pathname(url.path)).name).read_text(encoding="utf-8")
            self.assertIn("&lt;file&gt;.cpp:2", page)
            self.assertIn("&lt;script&gt;", page)
            self.assertIn("&lt;img", page)
            self.assertNotIn("<script>", page)
            self.assertNotIn("<img", page)
            self.assertIn("default-src 'none'", page)
