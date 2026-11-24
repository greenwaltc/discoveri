import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog_worker.catalog import allowlist, entities, select
from catalog_worker.source import records, resolve

DATE = "20260101-000000"


class SourceTests(unittest.TestCase):
    def test_mode_requires_a_nonempty_subset(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "artists.yaml"
            path.write_text("[]")
            for mode, config in [("subset", None), ("subset", path), ("full", path)]:
                with self.subTest(mode=mode, config=config), self.assertRaises(ValueError):
                    allowlist(mode, config)

    def test_latest_and_manifest_share_the_selected_mirror(self):
        with TemporaryDirectory() as temp:
            mirror = Path(temp)
            (mirror / "LATEST").write_text(DATE)
            dated = mirror / DATE
            dated.mkdir()
            kinds = ("artist", "release", "release-group", "recording")
            (dated / "SHA256SUMS").write_text(
                "\n".join(f"{'a' * 64}  {kind}.tar.xz" for kind in kinds)
            )
            snapshot = resolve(None, None, mirror.as_uri())
            self.assertEqual(snapshot.date, DATE)
            for kind in kinds:
                self.assertEqual(snapshot.files[kind]["url"], (dated / f"{kind}.tar.xz").as_uri())

    def test_missing_archive_in_dated_manifest(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / DATE
            root.mkdir()
            (root / "SHA256SUMS").write_text("")
            with self.assertRaisesRegex(ValueError, "expected one entry"):
                resolve(None, root)

    def test_truncated_xz_with_matching_checksum(self):
        import lzma

        with TemporaryDirectory() as temp:
            scratch = Path(temp)
            root = scratch / DATE
            root.mkdir()
            data = lzma.compress(bytes(2048))[:-12]
            sums = []
            for kind in ("artist", "release", "release-group", "recording"):
                filename = f"{kind}.tar.xz"
                (root / filename).write_bytes(data)
                sums.append(f"{hashlib.sha256(data).hexdigest()}  {filename}")
            (root / "SHA256SUMS").write_text("\n".join(sums))
            with self.assertRaises(EOFError):
                list(records(resolve(None, root), "release", scratch))

    def test_data_tracks_and_pregap_use_recording_identity(self):
        medium = {
            "pregap": {"recording": {"id": 1}},
            "tracks": [{"recording": {"id": 2}}],
            "data-tracks": [{"recording": {"id": 3}}],
        }
        self.assertEqual([r["id"] for r in entities("release", {"media": [medium]})], [1, 2, 3])

    def test_malformed_credit_fails(self):
        with (
            closing(sqlite3.connect(":memory:")) as db,
            self.assertRaisesRegex(ValueError, "credit"),
        ):
            select(
                db,
                "songs",
                {
                    "id": "00000000-0000-4000-8000-000000000001",
                    "title": "Missing performer",
                    "artist-credit": [],
                },
                None,
            )


if __name__ == "__main__":
    unittest.main()
