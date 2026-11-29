import hashlib
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from catalog_relational_worker.cli import allowlist
from catalog_relational_worker.source import ARCHIVE, MANIFEST, SIGNATURE, Snapshot, acquire
from catalog_relational_worker.transfer import download

PAYLOAD = bytes(range(256)) * 64
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()
MANIFEST_BYTES = f"{DIGEST}  {ARCHIVE}\n".encode()


@contextmanager
def server(*, ignore_range=False):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            ranged = self.headers.get("Range")
            requests.append(ranged)
            offset = int(ranged.removeprefix("bytes=").rstrip("-")) if ranged else 0
            if ignore_range:
                offset = 0
            self.send_response(206 if offset else 200)
            self.send_header("Content-Length", str(len(PAYLOAD) - offset))
            if offset:
                self.send_header(
                    "Content-Range", f"bytes {offset}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"
                )
            self.end_headers()
            body = PAYLOAD[offset:]
            self.wfile.write(body[:4096] if len(requests) == 1 and not ranged else body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        runner = threading.Thread(target=http.serve_forever, daemon=True)
        runner.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}/{ARCHIVE}", requests
        finally:
            http.shutdown()
            runner.join()


class TransferTest(unittest.TestCase):
    def test_resume_after_restart(self):
        with tempfile.TemporaryDirectory() as temp, server() as (url, requests):
            archive = Path(temp) / ARCHIVE
            with (
                patch("catalog_relational_worker.transfer.DOWNLOAD_ATTEMPTS", 1),
                self.assertRaises(OSError),
            ):
                download(url, archive, DIGEST)
            self.assertFalse(archive.exists())
            download(url, archive, DIGEST)
            self.assertEqual(archive.read_bytes(), PAYLOAD)
            self.assertEqual(requests, [None, "bytes=4096-"])

    def test_full_response_replaces_prefix(self):
        with tempfile.TemporaryDirectory() as temp, server(ignore_range=True) as (url, requests):
            archive = Path(temp) / ARCHIVE
            archive.with_name(f"{ARCHIVE}.{DIGEST}.part").write_bytes(PAYLOAD[:4096])
            download(url, archive, DIGEST)
            self.assertEqual(archive.read_bytes(), PAYLOAD)
            self.assertEqual(requests, ["bytes=4096-"])

    def test_failed_replacement_keeps_verified_date(self):
        with tempfile.TemporaryDirectory() as temp, server() as (url, _):
            cache = Path(temp)
            first = Snapshot("20260101-000000", url, DIGEST, MANIFEST_BYTES, b"test", None)
            with (
                patch("catalog_relational_worker.transfer.sleep"),
                acquire(first, cache, cache) as path,
            ):
                self.assertEqual(path.read_bytes(), PAYLOAD)
            older = cache / first.date
            second = Snapshot("20260108-000000", url, "a" * 64, b"invalid", b"test", None)
            with self.assertRaisesRegex(OSError, "SHA-256 mismatch"), acquire(second, cache, cache):
                self.fail("Invalid replacement exposed")
            self.assertEqual((older / ARCHIVE).read_bytes(), PAYLOAD)
            self.assertEqual((older / MANIFEST).read_bytes(), MANIFEST_BYTES)
            self.assertEqual((older / SIGNATURE).read_bytes(), b"test")
            offline = Snapshot(first.date, url, DIGEST, MANIFEST_BYTES, b"test", older)
            with acquire(offline, cache, cache) as path:
                self.assertEqual(path.read_bytes(), PAYLOAD)

    def test_empty_allowlist(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "artists.yaml"
            path.write_text("[]")
            with self.assertRaisesRegex(ValueError, "nonempty"):
                allowlist("subset", path)
