import bz2
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from catalog_relational_worker.scratch import decoded_archive


@unittest.skipUnless(shutil.which("lbzip2"), "lbzip2 is installed in the worker image")
class DecoderTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.archive = Path(work.name) / "sample.tar.bz2"
        self.payload = random.Random(31).randbytes(2 * 1024 * 1024)
        self.compressed = bz2.compress(self.payload, compresslevel=1)

    def test_parallel_and_python_streams_match(self):
        self.archive.write_bytes(self.compressed)
        for threads in (0, 1, 2, 4):
            with self.subTest(threads=threads), decoded_archive(self.archive, threads) as stream:
                self.assertEqual(stream.read(), self.payload)

    def test_corrupt_block_is_rejected_after_drain(self):
        damaged = bytearray(self.compressed)
        damaged[10] ^= 1  # First block CRC, after the stream and block headers.
        self.archive.write_bytes(damaged)
        with (
            self.assertRaisesRegex(RuntimeError, "bzip2 decompression failed"),
            decoded_archive(self.archive) as stream,
        ):
            stream.read()

    def test_interruption_reaps_decoder_with_unread_output(self):
        self.archive.write_bytes(self.compressed)
        processes = []
        popen = subprocess.Popen

        def start(*args, **kwargs):
            child = popen(*args, **kwargs)
            processes.append(child)
            return child

        with (
            patch("catalog_relational_worker.scratch.subprocess.Popen", side_effect=start),
            self.assertRaisesRegex(InterruptedError, "cancelled"),
            decoded_archive(self.archive) as stream,
        ):
            self.assertEqual(stream.read(8), self.payload[:8])
            raise InterruptedError("cancelled")
        self.assertIsNotNone(processes[0].returncode)
