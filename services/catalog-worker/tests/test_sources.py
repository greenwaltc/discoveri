import hashlib
import io
import json
import lzma
import shutil
import sqlite3
import tarfile
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from catalog_worker.catalog import allowlist, batches, collect
from catalog_worker.normalization import entities, select
from catalog_worker.source import InvalidRecord, resolve, snapshot_lines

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
        tar_bytes = io.BytesIO()
        with tarfile.open(fileobj=tar_bytes, mode="w") as tar:
            member = tarfile.TarInfo("mbdump/release")
            member.size = 3
            tar.addfile(member, io.BytesIO(b"{}\n"))
        # The tar reader can find the member and its JSON before reaching the broken xz footer.
        data = lzma.compress(tar_bytes.getvalue())[:-12]
        with TemporaryDirectory() as temp:
            scratch = Path(temp)
            root = scratch / DATE
            root.mkdir()
            sums = []
            for kind in ("artist", "release", "release-group", "recording"):
                filename = f"{kind}.tar.xz"
                (root / filename).write_bytes(data)
                sums.append(f"{hashlib.sha256(data).hexdigest()}  {filename}")
            (root / "SHA256SUMS").write_text("\n".join(sums))
            snapshot = resolve(None, root)
            decoders = [(None, EOFError, "end-of-stream")]
            if xz := shutil.which("xz"):
                decoders.append((xz, OSError, "release.tar.xz: xz decompression failed"))
            for path, error, reason in decoders:
                with (
                    self.subTest(decoder=path),
                    patch("catalog_worker.source.shutil.which", return_value=path),
                    closing(snapshot_lines(snapshot, "release", scratch)) as rows,
                ):
                    self.assertEqual(next(rows), (1, b"{}\n"))
                    with self.assertRaisesRegex(error, reason):
                        next(rows)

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

        def lines(kind):
            if kind == "release":
                yield 20, json.dumps(release).encode()
                yield 21, b"{"
                raise OSError("later archive failure")

        counts = {
            group: dict.fromkeys(("input", "included", "emitted", "rejected"), 0)
            for group in ("songs", "albums", "artists")
        }
        with (
            closing(sqlite3.connect(":memory:")) as db,
            TemporaryDirectory() as scratch,
            patch("catalog_worker.release.RELEASE_BATCH_LINES", 1),
            self.assertRaisesRegex(InvalidRecord, "medium 1: missing tracks") as failure,
        ):
            collect(db, lines, None, counts, release_workers=2, scratch=Path(scratch))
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
                "media": [{"tracks": [{"recording": {**recording, "title": f"Edition {i}"}}]}],
            }
            for i, (status, date) in enumerate(candidates, start=10)
        ]
        for ordered, standalone, title in [
            (releases, [recording], "Night"),
            (releases, [], "Edition 10"),
            (releases[::-1], [], "Edition 14"),
        ]:
            inputs = {"release": ordered, "recording": standalone}

            def lines(kind, rows=inputs):
                for number, row in enumerate(rows.get(kind, []), 1):
                    yield number, json.dumps(row).encode()

            for workers in (1, 2):
                with (
                    self.subTest(title=title, workers=workers),
                    closing(sqlite3.connect(":memory:")) as db,
                    TemporaryDirectory() as scratch,
                    patch("catalog_worker.release.RELEASE_BATCH_LINES", 1),
                ):
                    counts = {
                        k: dict.fromkeys(("input", "included", "emitted", "rejected"), 0)
                        for k in ("songs", "albums", "artists")
                    }
                    songs = collect(
                        db, lines, None, counts, release_workers=workers, scratch=Path(scratch)
                    )
                    (song,) = json.loads(next(batches(db, 5, songs)))
                    self.assertEqual(song["artwork_release_mbid"], releases[3]["id"])
                    self.assertEqual(song["display_name"], title)

    def test_malformed_credit_fails(self):
        with self.assertRaisesRegex(ValueError, "credit"):
            select(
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
