import io
import unittest
from contextlib import redirect_stderr

from catalog_worker.config import WorkerConfig


class WorkerConfigTests(unittest.TestCase):
    def test_default_batch_and_secret_handling(self):
        config = WorkerConfig.parse(["--mode", "full"], {"CATALOG_DATABASE_URL": "secret-dsn"})
        self.assertEqual(config.batch_size, 2000)
        self.assertEqual(config.load_method, "json")
        self.assertNotIn("secret-dsn", repr(config))

    def test_copy_overrides_the_default_transport(self):
        config = WorkerConfig.parse(
            ["--mode", "full", "--load-method", "copy", "--batch-size", "10000"],
            {"CATALOG_DATABASE_URL": "test"},
        )
        self.assertEqual(config.load_method, "copy")
        self.assertEqual(config.batch_size, 10_000)

    def test_release_workers_accept_serial_override_and_reject_out_of_range(self):
        env = {"CATALOG_DATABASE_URL": "test"}
        args = ["--mode", "full"]
        self.assertEqual(
            WorkerConfig.parse([*args, "--release-workers", "1"], env).release_workers, 1
        )
        for value in ("0", "5"):
            with (
                self.subTest(value=value),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                WorkerConfig.parse([*args, "--release-workers", value], env)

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
