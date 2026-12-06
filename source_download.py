"""Verified HTTPS connection shared by the desktop downloader and its smoke test."""
import os
import ssl
import sys
import urllib.request

ARCHIVE_URL = "https://codeload.github.com/flyboy-byte/portal-2/zip/cbd804efac775f8b8a2d64b8b4d8960a3a8712bb"


def download_context():
    context = ssl.create_default_context()
    # A frozen Python can have OpenSSL defaults pointing into the build host.
    # Ship public roots as well, without replacing platform roots or explicit overrides.
    if getattr(sys, "frozen", False) and not (
        os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR")
    ):
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    return context


def open_source_archive(method="GET"):
    request = urllib.request.Request(
        ARCHIVE_URL, headers={"User-Agent": "Source-Trail"}, method=method
    )
    return urllib.request.urlopen(request, timeout=30, context=download_context())
