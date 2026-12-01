from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from catalog_relational_worker.scratch import narrow_tracks


class TrackCopyTest(TestCase):
    def test_split_buffers_and_postgresql_escapes(self):
        # The raw string keeps COPY escapes. Only these separators become literal tabs.
        row = b"\t".join(
            (b"1", br"\N", br"\061", b"2", b"0", b"", br"name\twith\nescapes\r\\",
             br"\N", br"\N", b"0", br"\N", b"t")
        )
        source = BytesIO(row + b"\n" + row)
        with patch("catalog_relational_worker.scratch.CHUNK", 7):
            self.assertEqual(b"".join(narrow_tracks(source)), b"\\061\t2\n" * 2)

    def test_rejects_malformed_width_with_source_row(self):
        valid = b"1\t2\t3\t4\t5\t6\t7\t8\t9\t10\t11\t12\n"
        with self.assertRaisesRegex(ValueError, "track:2: expected 12 COPY fields"):
            list(narrow_tracks(BytesIO(valid + b"1\t2\n")))
