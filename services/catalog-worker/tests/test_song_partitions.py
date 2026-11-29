import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from catalog_worker.normalization import StagedEntity
from catalog_worker.song_partitions import SongPartitions


class SongPartitionTests(unittest.TestCase):
    def test_skewed_partition_spills_and_keeps_independent_winners(self):
        first = "10000000-0000-4000-8000-000000000001"
        second = "10000000-0000-4000-8000-000000000002"
        third = "20000000-0000-4000-8000-000000000003"
        original_artist = "30000000-0000-4000-8000-000000000001"
        later_artist = "30000000-0000-4000-8000-000000000002"
        better_release = "40000000-0000-4000-8000-000000000002"
        earlier_mbid = "40000000-0000-4000-8000-000000000001"

        def entity(mbid, title, artist):
            return StagedEntity(mbid, json.dumps({"mbid": mbid, "title": title}), (artist,))

        with (
            TemporaryDirectory() as scratch,
            ExitStack() as handles,
            patch("catalog_worker.song_partitions.REDUCE_BYTES", 600),
        ):
            directory = Path(scratch, "songs")
            partitions = SongPartitions(directory, handles)
            partitions.append([entity(first, "夜\tNight\n", original_artist)], None)
            partitions.append(
                [entity(first, "Later", later_artist), entity(second, "Second", later_artist)],
                (False, "2020-01", earlier_mbid),
            )
            partitions.append(
                [entity(first, "Artwork only", later_artist)],
                (False, "2020", better_release),
            )
            partitions.append([entity(third, "Standalone", original_artist)], None)
            needed = []
            outputs = list(partitions.finish(needed.extend))
            self.assertEqual([count for _, count in outputs], [1, 1, 1])
            self.assertTrue(any("-" in path.stem for path, _ in outputs))
            self.assertEqual(list(directory.glob("*.rows")), [])
            songs = [json.loads(path.read_bytes()) for path, _ in outputs]
        self.assertEqual(
            songs,
            [
                {"mbid": first, "title": "夜\tNight\n", "artwork_release_mbid": better_release},
                {"mbid": second, "title": "Second", "artwork_release_mbid": earlier_mbid},
                {"mbid": third, "title": "Standalone"},
            ],
        )
        self.assertEqual(needed, [original_artist, later_artist, original_artist])
