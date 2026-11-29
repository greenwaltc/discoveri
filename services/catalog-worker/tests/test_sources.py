import hashlib
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from catalog_worker.catalog import allowlist, batches, collect, entities, select
from catalog_worker.source import InvalidRecord, records, resolve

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
            (dated / "SHA256SUMS.asc").write_bytes(b"signature")
            with patch("catalog_worker.source.verify_signature") as verify:
                snapshot = resolve(None, None, mirror.as_uri())
            verify.assert_called_once_with((dated / "SHA256SUMS").read_bytes(), b"signature")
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

    def test_zero_track_medium_can_omit_tracks_and_include_data_tracks(self):
        # The November 28 dump contained empty DVD media and data-only media.
        release = {
            "media": [
                {"track-count": 1, "tracks": [{"recording": {"id": 1}}]},
                {"track-count": 0, "format": "DVD-Video"},
                {"track-count": 0, "data-tracks": [{"recording": {"id": 2}}]},
            ]
        }
        self.assertEqual([r["id"] for r in entities("release", release)], [1, 2])

    def test_missing_nonempty_track_list_reports_release_location(self):
        release = {
            "id": "00000000-0000-4000-8000-000000000010",
            "media": [{"track-count": 1}],
        }
        counts = {
            group: dict.fromkeys(("input", "included", "emitted", "rejected"), 0)
            for group in ("songs", "albums", "artists")
        }
        with (
            closing(sqlite3.connect(":memory:")) as db,
            self.assertRaisesRegex(InvalidRecord, "medium 1: missing tracks") as failure,
        ):
            collect(
                db, lambda kind: iter([(20, release)] if kind == "release" else []), None, counts
            )
        self.assertEqual(failure.exception.archive, "release.tar.xz")
        self.assertEqual(failure.exception.line, 20)
        self.assertEqual(failure.exception.record_mbid, release["id"])
        self.assertEqual(counts["songs"]["rejected"], 1)

    def test_artwork_selection_is_independent_of_track_order(self):
        recording = {
            "id": "00000000-0000-4000-8000-000000000001",
            "title": "Night",
            "artist-credit": [
                {
                    "artist": {"id": "00000000-0000-4000-8000-000000000002"},
                    "name": "Echo",
                    "joinphrase": "",
                }
            ],
        }
        candidates = [
            ("Bootleg", "1990"),
            ("Official", ""),
            ("Official", "2020-01"),
            ("Official", "2019-12"),
            ("Official", "2019-12"),
        ]
        releases = [
            {
                "id": f"00000000-0000-4000-8000-{i:012d}",
                "status": status,
                "date": date,
                "media": [{"tracks": [{"recording": recording}]}],
            }
            for i, (status, date) in enumerate(candidates, start=10)
        ]
        for ordered in [releases, releases[::-1]]:
            with closing(sqlite3.connect(":memory:")) as db:
                inputs = {"release": ordered, "recording": [recording]}
                counts = {
                    k: dict.fromkeys(("input", "included", "emitted", "rejected"), 0)
                    for k in ("songs", "albums", "artists")
                }
                collect(db, lambda kind, rows=inputs: enumerate(rows.get(kind, [])), None, counts)
                (song,) = json.loads(next(batches(db, 5)))
                self.assertEqual(song["artwork_release_mbid"], releases[3]["id"])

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
