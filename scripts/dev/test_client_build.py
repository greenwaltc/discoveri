import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import client_config
import flutter_sdk


class ClientBuildTests(unittest.TestCase):
    def setUp(self):
        self.client_dir = Path(self.enterContext(TemporaryDirectory()))
        self.config_dir = self.client_dir / "config"
        self.config_dir.mkdir()
        self.profile = {
            "SUPABASE_URL": "https://profile.example",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_profile",
        }
        (self.config_dir / "staging.json").write_text(json.dumps(self.profile))
        self.enterContext(patch.object(client_config, "CLIENT_DIR", self.client_dir))
        self.enterContext(patch.object(flutter_sdk, "CLIENT_DIR", self.client_dir))
        self.enterContext(patch.dict(os.environ, {"APP_ENV": "staging"}, clear=True))

    def test_environment_can_override_each_profile_field(self):
        overrides = {
            "SUPABASE_URL": "https://override.example",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_override",
        }
        for name, value in overrides.items():
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                self.assertEqual(
                    client_config.build_settings("staging", "apk"),
                    self.profile | {name: value},
                )

    def test_rejects_partial_or_invalid_configuration(self):
        for name, value in [
            ("SUPABASE_URL", ""),
            ("SUPABASE_URL", "http://localhost:54321"),
            ("SUPABASE_URL", "https://project.example/rest/v1"),
            ("SUPABASE_PUBLISHABLE_KEY", "sb_secret_fixture"),
        ]:
            with self.subTest(name=name, value=value), patch.dict(os.environ, {name: value}):
                with self.assertRaises(ValueError):
                    client_config.build_settings("staging", "web")
        with self.assertRaisesRegex(ValueError, "APP_ENV"):
            client_config.build_settings("../staging", "web")

    def test_web_writes_runtime_config_and_clears_it_on_an_empty_build(self):
        output = self.client_dir / "build" / "web"
        output.mkdir(parents=True)
        with (
            patch.object(flutter_sdk, "flutter_bin", return_value=Path("/sdk/bin")),
            patch.object(flutter_sdk, "run_sdk_command", return_value=0) as run,
        ):
            self.assertEqual(flutter_sdk.build_client([]), 0)
            run.assert_called_once_with(
                Path("/sdk/bin"), "flutter", ["build", "web", "--release", "--output=build/web"]
            )
            config = output / "config.json"
            self.assertEqual(json.loads(config.read_text()), self.profile)
            with patch.dict(os.environ, dict.fromkeys(self.profile, "")):
                self.assertEqual(flutter_sdk.build_client([]), 0)
                self.assertEqual(json.loads(config.read_text()), {})
                with self.assertRaisesRegex(ValueError, "Set both"):
                    client_config.build_settings("staging", "ipa")

    def test_native_build_passes_validated_defines_and_flutter_options(self):
        with (
            patch.dict(os.environ, {"FLUTTER_TARGET": "ios"}),
            patch.object(flutter_sdk, "flutter_bin", return_value=Path("/sdk/bin")),
            patch.object(flutter_sdk, "run_sdk_command", return_value=0) as run,
        ):
            self.assertEqual(flutter_sdk.build_client(["--no-codesign"]), 0)
            run.assert_called_once_with(
                Path("/sdk/bin"),
                "flutter",
                [
                    "build",
                    "ios",
                    "--release",
                    "--no-codesign",
                    "--dart-define=SUPABASE_URL=https://profile.example",
                    "--dart-define=SUPABASE_PUBLISHABLE_KEY=sb_publishable_profile",
                ],
            )
