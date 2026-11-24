import io
import unittest
from contextlib import redirect_stderr

from catalog_worker.config import WorkerConfig


class WorkerConfigTests(unittest.TestCase):
    def test_default_batch_and_secret_handling(self):
        config = WorkerConfig.parse(["--mode", "full"], {"CATALOG_DATABASE_URL": "secret-dsn"})
        self.assertEqual(config.batch_size, 500)
        self.assertNotIn("secret-dsn", repr(config))

    def test_remote_mirror_setting(self):
        config = WorkerConfig.parse(
            ["--mode", "full", "--dump-base-url", "https://mirror.example/dumps/"],
            {"CATALOG_DATABASE_URL": "test"},
        )
        self.assertEqual(config.dump_base_url, "https://mirror.example/dumps")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            WorkerConfig.parse(["--mode", "full", "--dump-base-url", "file:///tmp"], {})

    def test_missing_dsn_and_invalid_batches(self):
        with self.assertRaisesRegex(ValueError, "CATALOG_DATABASE_URL"):
            WorkerConfig.parse(["--mode", "full"], {})
        for value in ["0", "-1", "10001", "many"]:
            with (
                self.subTest(value=value),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                WorkerConfig.parse(["--mode", "full", "--batch-size", value], {})
