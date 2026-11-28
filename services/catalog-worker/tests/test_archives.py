import hashlib
import shutil
import unittest
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from catalog_worker.archives import CHUNK, archive_path, download, snapshot_cache, verify_signature
from catalog_worker.publication import import_snapshot
from catalog_worker.source import Snapshot


class ArchiveTests(unittest.TestCase):
    def test_download_retries_a_short_response_from_the_saved_offset(self):
        data = b"abcdefgh"
        with (
            TemporaryDirectory() as tmp,
            patch("catalog_worker.archives.urlopen") as fetch,
            patch("catalog_worker.archives.sleep"),
        ):
            target = Path(tmp, "release.tar.xz")
            fetch.side_effect = [
                self.response(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nabc"),
                self.response(
                    b"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 3-7/8\r\n"
                    b"Content-Length: 5\r\n\r\ndefgh"
                ),
            ]
            download("https://example.org/file", target, hashlib.sha256(data).hexdigest())
            self.assertIsNone(fetch.call_args_list[0].args[0].get_header("Range"))
            self.assertEqual(fetch.call_args_list[1].args[0].get_header("Range"), "bytes=3-")
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(list(Path(tmp).glob("*.part")), [])

    def test_saved_prefix_handles_ignored_range_and_rejects_wrong_offset(self):
        data = b"abcdefgh"
        expected = hashlib.sha256(data).hexdigest()
        for initial in (
            [b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nabcdefgh"],
            [
                (
                    b"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 4-7/8\r\n"
                    b"Content-Length: 4\r\n\r\nefgh"
                ),
                b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nabcdefgh",
            ],
        ):
            with (
                self.subTest(status=initial[0][:12]),
                TemporaryDirectory() as tmp,
                patch(
                    "catalog_worker.archives.urlopen", side_effect=map(self.response, initial)
                ) as fetch,
                patch("catalog_worker.archives.sleep"),
            ):
                target = Path(tmp, "release.tar.xz")
                Path(tmp, f"{target.name}.{expected}.part").write_bytes(data[:3])
                download("https://example.org/file", target, expected)
                self.assertEqual(fetch.call_args_list[0].args[0].get_header("Range"), "bytes=3-")
                if len(initial) == 2:
                    self.assertIsNone(fetch.call_args_list[1].args[0].get_header("Range"))
                self.assertEqual(target.read_bytes(), data)

    def test_legacy_partial_with_wrong_bytes_restarts_after_hash_mismatch(self):
        data = b"abcdefgh"
        expected = hashlib.sha256(data).hexdigest()
        with (
            TemporaryDirectory() as tmp,
            patch("catalog_worker.archives.urlopen") as fetch,
            patch("catalog_worker.archives.sleep"),
        ):
            target = Path(tmp, "release.tar.xz")
            legacy = target.with_suffix(".xz.part")
            legacy.write_bytes(b"ABC")
            fetch.side_effect = [
                self.response(
                    b"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 3-7/8\r\n"
                    b"Content-Length: 5\r\n\r\ndefgh"
                ),
                self.response(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nabcdefgh"),
            ]
            download("https://example.org/file", target, expected)
            self.assertEqual(fetch.call_args_list[0].args[0].get_header("Range"), "bytes=3-")
            self.assertIsNone(fetch.call_args_list[1].args[0].get_header("Range"))
            self.assertFalse(legacy.exists())
            self.assertEqual(target.read_bytes(), data)

    @staticmethod
    def response(raw: bytes) -> HTTPResponse:
        socket = MagicMock()
        socket.makefile.return_value = BytesIO(raw)
        response = HTTPResponse(socket)
        response.begin()
        return response

    def test_download_reports_live_bytes_with_and_without_content_length(self):
        data = b"x" * (4 * CHUNK + 7)
        for length in (len(data), None):
            header = f"Content-Length: {length}\r\n".encode() if length else b""
            response = self.response(b"HTTP/1.1 200 OK\r\n" + header + b"\r\n" + data)
            with (
                self.subTest(length=length),
                TemporaryDirectory() as tmp,
                patch("catalog_worker.archives.urlopen", return_value=response),
                patch("catalog_worker.archives.monotonic", side_effect=[0, 3, 10, 12, 20, 21]),
                patch("catalog_worker.archives.event") as report,
            ):
                target = Path(tmp, "release.tar.xz")
                download("https://example.org/file", target, hashlib.sha256(data).hexdigest())
                self.assertEqual(target.read_bytes(), data)
                self.assertEqual(
                    [entry.args[0] for entry in report.call_args_list],
                    ["download_progress", "download_progress", "download_complete"],
                )
                for entry, received in zip(
                    report.call_args_list[:2], (2 * CHUNK, 4 * CHUNK), strict=True
                ):
                    self.assertEqual(
                        entry.kwargs,
                        {
                            "archive": target.name,
                            "downloaded_bytes": received,
                            "total_bytes": length,
                            "percent": received * 100 // length if length else None,
                            "mib_per_second": 0.2,
                        },
                    )
                self.assertEqual(
                    report.call_args.kwargs, {"archive": target.name, "downloaded_bytes": len(data)}
                )

    @unittest.skipUnless(shutil.which("gpgv"), "gpgv is available in the worker image")
    def test_upstream_signature_and_tampering(self):
        signed = Path(__file__).parent / "signed-manifest"
        sums = (signed / "SHA256SUMS").read_bytes()
        signature = (signed / "SHA256SUMS.asc").read_bytes()
        verify_signature(sums, signature)
        with self.assertRaisesRegex(ValueError, "Invalid MusicBrainz signature"):
            verify_signature(sums + b"x", signature)

    def test_replay_precedes_all_archive_and_cache_access(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = (12, True)
        snapshot = Snapshot("20260101-000000", {}, b"", None, None)
        with patch("catalog_worker.publication.snapshot_cache", side_effect=AssertionError):
            import_snapshot(db, snapshot, "full", None, "", 500)

    def test_cache_download_repair_reuse_and_rotation(self):
        data = b"archive"
        src = {"url": "https://example.org/file", "sha256": hashlib.sha256(data).hexdigest()}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)

            def acquire(date, get):
                with (
                    snapshot_cache(root, date, b"sums", b"sig", False) as cache,
                    patch("catalog_worker.archives.urlopen", get),
                    archive_path("artist", src, None, root, cache) as archive,
                ):
                    self.assertEqual(archive.read_bytes(), data)

            first, second = "20260101-000000", "20260108-000000"

            def source(body):
                response = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body
                return MagicMock(side_effect=lambda *args, **kwargs: self.response(response))

            acquire(first, source(data))
            acquire(first, MagicMock(side_effect=AssertionError("unexpected download")))
            (root / first / "artist.tar.xz").write_bytes(b"corrupt")
            acquire(first, source(data))
            with (
                patch("catalog_worker.archives.event") as report,
                self.assertRaisesRegex(OSError, "SHA-256 mismatch"),
            ):
                acquire(second, source(b"partial"))
            self.assertNotIn(
                "download_complete", [entry.args[0] for entry in report.call_args_list]
            )
            self.assertTrue((root / first / "SHA256SUMS").is_file())
            self.assertEqual(list((root / second).glob("*.part")), [])
            self.assertFalse((root / second / "SHA256SUMS").exists())
            (root / first / "my-notes").touch()
            acquire(second, source(data))
            self.assertEqual(list((root / first).iterdir()), [root / first / "my-notes"])
            self.assertEqual((root / second / "SHA256SUMS.asc").read_bytes(), b"sig")
            acquire(first, source(data))
            self.assertFalse((root / first / "artist.tar.xz").exists())
            self.assertTrue((root / second / "artist.tar.xz").exists())
