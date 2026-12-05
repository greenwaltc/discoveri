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
    def test_run_and_build_get_an_absolute_path_before_switching_directories(self):
        with (
            patch.dict("os.environ", {"DISCOVERI_SUPABASE_DEFINES": ".local/search config.json"}),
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

    def test_missing_default_is_optional_and_bad_override_fails(self):
        with patch.object(Path, "is_file", return_value=False):
            with patch.dict("os.environ", {}, clear=True):
                self.assertEqual(flutter_sdk.supabase_defines(["run"]), [])
            with patch.dict("os.environ", {"DISCOVERI_SUPABASE_DEFINES": "absent.json"}):
                with self.assertRaisesRegex(ValueError, "DISCOVERI_SUPABASE_DEFINES"):
                    flutter_sdk.supabase_defines(["run"])
