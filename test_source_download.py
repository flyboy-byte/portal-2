import os
import ssl
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import source_download


class SourceDownloadTests(unittest.TestCase):
    def test_verification_and_hostname_checking_stay_on(self):
        context = source_download.download_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_frozen_app_loads_bundled_roots(self):
        fake_certifi = SimpleNamespace(where=lambda: "bundled-ca.pem")
        with patch.object(sys, "frozen", True, create=True), patch.dict(os.environ, {}, clear=True), patch.dict(
            sys.modules, {"certifi": fake_certifi}
        ), patch.object(ssl, "create_default_context") as make_context:
            self.assertIs(source_download.download_context(), make_context.return_value)
            make_context.return_value.load_verify_locations.assert_called_once_with(cafile="bundled-ca.pem")

    def test_explicit_ca_override_is_respected(self):
        for variable in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
            with self.subTest(variable=variable), patch.object(sys, "frozen", True, create=True), patch.dict(
                os.environ, {variable: "custom"}, clear=True
            ), patch.object(ssl, "create_default_context") as make_context:
                source_download.download_context()
                make_context.return_value.load_verify_locations.assert_not_called()

    def test_get_and_head_share_verified_downloader(self):
        for method in ("GET", "HEAD"):
            with self.subTest(method=method), patch.object(
                source_download.urllib.request, "urlopen"
            ) as urlopen, patch.object(source_download, "download_context") as context:
                source_download.open_source_archive(method)
                request = urlopen.call_args.args[0]
                self.assertEqual(request.get_method(), method)
                self.assertEqual(request.full_url, source_download.ARCHIVE_URL)
                self.assertIs(urlopen.call_args.kwargs["context"], context.return_value)
