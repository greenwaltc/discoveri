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
