import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import flutter_sdk


class ClientBuildTests(unittest.TestCase):
    def test_web_uses_the_standard_flutter_output_path(self):
        with (
            patch.object(flutter_sdk, "flutter_bin", return_value=Path("/sdk/bin")),
            patch.object(flutter_sdk, "run_sdk_command", return_value=0) as run,
            patch.dict("os.environ", {}, clear=True),
        ):
            self.assertEqual(flutter_sdk.build_client([]), 0)
            run.assert_called_once_with(
                Path("/sdk/bin"), "flutter", ["build", "web", "--release", "--output=build/web"]
            )

    def test_native_build_passes_flutter_options_and_returns_failure(self):
        with (
            patch.object(flutter_sdk, "flutter_bin", return_value=Path("/sdk/bin")),
            patch.object(flutter_sdk, "run_sdk_command", return_value=1) as run,
            patch.dict("os.environ", {"FLUTTER_TARGET": "ios"}, clear=True),
        ):
            self.assertEqual(flutter_sdk.build_client(["--no-codesign"]), 1)
            run.assert_called_once_with(
                Path("/sdk/bin"), "flutter", ["build", "ios", "--release", "--no-codesign"]
            )


class SupabaseDefinesTests(unittest.TestCase):
    def test_cold_start_writes_only_public_supabase_settings(self):
        status = {
            "API_URL": "http://127.0.0.1:54321",
            "PUBLISHABLE_KEY": "sb_publishable_test",
            "SECRET_KEY": "sb_secret_test",
            "DB_URL": "postgres://test",
        }
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(flutter_sdk.subprocess, "check_output", return_value=json.dumps(status)) as run,
            patch.dict("os.environ", {}, clear=True),
        ):
            root = Path(directory).resolve()
            with patch.object(flutter_sdk, "ROOT", root):
                self.assertEqual(flutter_sdk.configure_local_supabase(), 0)
                destination = root / flutter_sdk.DEFAULT_SUPABASE_DEFINES
                self.assertEqual(json.loads(destination.read_text()), {
                    "SUPABASE_URL": status["API_URL"],
                    "SUPABASE_PUBLISHABLE_KEY": status["PUBLISHABLE_KEY"],
                })
                self.assertEqual(flutter_sdk.supabase_defines(["run"]), [f"--dart-define-from-file={destination}"])
                run.assert_called_once_with(["supabase", "status", "-o", "json"], cwd=root, text=True)
                destination.write_text('{"existing": true}')
                self.assertEqual(flutter_sdk.configure_local_supabase(), 0)
                self.assertEqual(json.loads(destination.read_text()), {"existing": True})

    def test_cold_start_requires_a_publishable_key(self):
        status = {"API_URL": "http://127.0.0.1:54321", "SECRET_KEY": "sb_secret_test"}
        with (
            patch.object(flutter_sdk.subprocess, "check_output", return_value=json.dumps(status)),
            self.assertRaisesRegex(ValueError, "API URL and publishable key"),
        ):
            flutter_sdk.configure_local_supabase()

    def test_run_and_build_get_an_absolute_path_before_switching_directories(self):
        with (
            patch.dict("os.environ", {"DISCOVERI_SUPABASE_DEFINES": ".local/search config.json"}, clear=True),
            patch.object(Path, "is_file", return_value=True),
            patch.object(flutter_sdk.subprocess, "run") as run,
        ):
            for arguments in (["run", "-d", "chrome"], ["run", "-d", "device"], ["build", "web"], ["build", "apk"]):
                with self.subTest(arguments=arguments):
                    flutter_sdk.run_sdk_command(Path("/sdk/bin"), "flutter", arguments)
                    command = run.call_args.args[0]
                    self.assertEqual(command[1:-1], arguments)
                    path = flutter_sdk.ROOT / ".local" / "search config.json"
                    self.assertEqual(command[-1], f"--dart-define-from-file={path}")
                    self.assertEqual(run.call_args.kwargs["cwd"], flutter_sdk.CLIENT_DIR)
            self.assertEqual(flutter_sdk.supabase_defines(["test"]), [])
            self.assertEqual(flutter_sdk.supabase_defines(["build", "web", "--help"]), [])
            self.assertEqual(flutter_sdk.supabase_defines(["build", "web", "--dart-define-from-file=explicit.json"]), [])

    def test_environment_values_follow_the_selected_file_and_are_removed_after_flutter_exits(self):
        def run_with_defines(command, **_kwargs):
            self.assertEqual(command[-2], f"--dart-define-from-file={fallback}")
            overlays.append(Path(command[-1].split("=", 1)[1]))
            self.assertEqual(json.loads(overlays[-1].read_text()), {
                "SUPABASE_URL": "https://env.example.net",
                "DEPLOYMENT_ENVIRONMENT": "test",
            })
            return subprocess.CompletedProcess(command, 0)

        overlays = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            fallback = root / ".local/preview.json"
            fallback.parent.mkdir()
            file_settings = {"SUPABASE_URL": "http://127.0.0.1:54321", "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_file"}
            fallback.write_text(json.dumps(file_settings))
            with (
                patch.object(flutter_sdk, "ROOT", root),
                patch.dict("os.environ", {
                    "SUPABASE_URL": "https://env.example.net",
                    "SUPABASE_PUBLISHABLE_KEY": "",
                    "DEPLOYMENT_ENVIRONMENT": "test",
                    "DISCOVERI_SUPABASE_DEFINES": str(fallback),
                    "OPENAI_API_KEY": "ignored",
                }, clear=True),
                patch.object(flutter_sdk.subprocess, "run", side_effect=run_with_defines),
            ):
                flutter_sdk.run_sdk_command(Path("/sdk/bin"), "flutter", ["run", "-d", "chrome"])
                flutter_sdk.run_sdk_command(Path("/sdk/bin"), "flutter", [
                    "build", "web", f"--dart-define-from-file={fallback}",
                ])
            self.assertEqual(json.loads(fallback.read_text()), file_settings)
            self.assertEqual(len(overlays), 2)
            self.assertTrue(all(not overlay.exists() for overlay in overlays))

    def test_environment_build_rejects_a_nonpublishable_key(self):
        with (
            patch.dict("os.environ", {"SUPABASE_PUBLISHABLE_KEY": "sb_secret_test"}, clear=True),
            patch.object(flutter_sdk.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "sb_publishable_"):
                flutter_sdk.run_sdk_command(Path("/sdk/bin"), "flutter", ["build", "web"])
            run.assert_not_called()

    def test_missing_default_is_optional_and_bad_override_fails(self):
        with patch.object(Path, "is_file", return_value=False):
            with patch.dict("os.environ", {}, clear=True):
                self.assertEqual(flutter_sdk.supabase_defines(["run"]), [])
            with patch.dict("os.environ", {"DISCOVERI_SUPABASE_DEFINES": "absent.json"}):
                with self.assertRaisesRegex(ValueError, "DISCOVERI_SUPABASE_DEFINES"):
                    flutter_sdk.supabase_defines(["run"])
