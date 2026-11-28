import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from client_config import search_defines
from mobile_devices import main, manage_iphone, physical_devices

SDK = Path("/flutter/bin")


class MobileDeviceTests(unittest.TestCase):
    def test_discovery_filters_virtual_unsupported_and_other_platforms(self):
        catalog = [
            {
                "id": name,
                "targetPlatform": platform,
                "emulator": virtual,
                "isSupported": supported,
            }
            for name, platform, virtual, supported in (
                ("phone", "ios", False, True),
                ("old-phone", "ios", False, False),
                ("simulator", "ios", True, True),
                ("android", "android-arm64", False, True),
                ("desktop", "darwin", False, True),
            )
        ]
        with patch("mobile_devices.run", return_value=Mock(stdout=json.dumps(catalog))):
            self.assertEqual([entry["id"] for entry in physical_devices("ios", SDK)], ["phone"])
            self.assertEqual(
                [entry["id"] for entry in physical_devices("android", SDK)], ["android"]
            )

    def test_run_routes_virtual_and_physical_to_the_pinned_sdk(self):
        for device, physical, defines, discovery in (
            ("simulator", False, ["simulator-define"], []),
            ("phone", True, ["phone-define"], ["--device-timeout", "10"]),
        ):
            with (
                self.subTest(device=device),
                patch("sys.argv", ["mobile_devices.py", "run"]),
                patch.dict("os.environ", {"PLATFORM": "ios", "DEVICE": device}, clear=True),
                patch("mobile_devices.flutter_bin", return_value=SDK),
                patch(
                    "mobile_devices.ios_simulators",
                    return_value=[("iOS", {"udid": "simulator"})],
                ),
                patch("mobile_devices.physical_devices", return_value=[{"id": "phone"}]) as phones,
                patch("mobile_devices.manage_simulator", return_value="simulator") as simulator,
                patch("mobile_devices.search_defines", return_value=defines) as settings,
                patch("mobile_devices.run_sdk_command", return_value=0) as launch,
            ):
                self.assertEqual(main(), 0)
                self.assertEqual(phones.called, physical)
                self.assertEqual(simulator.called, not physical)
                settings.assert_called_once_with("ios", physical=physical)
                launch.assert_called_once_with(
                    SDK, "flutter", ["run", "-d", device, *discovery, *defines]
                )

    def test_close_terminates_only_the_process_in_the_configured_app_bundle(self):
        with (
            patch(
                "mobile_devices.device_info",
                side_effect=[
                    {"apps": [{"url": "file:///private/var/ABC/Runner.app/"}]},
                    {
                        "runningProcesses": [
                            {
                                "executable": "file:///var/XYZ/Runner.app/Runner",
                                "processIdentifier": 10,
                            },
                            {
                                "executable": "file:////private/var/ABC/Runner.app/Runner",
                                "processIdentifier": 11,
                            },
                        ]
                    },
                ],
            ) as info,
            patch("mobile_devices.run") as run,
        ):
            manage_iphone("close", "phone", "example.custom")
        info.assert_any_call("phone", "apps", "--bundle-id", "example.custom")
        run.assert_called_once_with(
            "xcrun",
            "devicectl",
            "device",
            "process",
            "terminate",
            "--device",
            "phone",
            "--pid",
            "11",
        )

    def test_physical_backend_requires_a_reachable_https_url(self):
        key = "sb_publishable_example"
        for url in ("", "http://192.168.1.2:54321", "https://localhost:54321"):
            with (
                self.subTest(url=url),
                patch.dict(
                    "os.environ",
                    {"SUPABASE_URL": url, "SUPABASE_PUBLISHABLE_KEY": key},
                    clear=True,
                ),
                self.assertRaisesRegex(ValueError, "For a physical device"),
            ):
                search_defines("ios", physical=True)
        url = "https://192.168.1.2:8443"
        with patch.dict(
            "os.environ",
            {"SUPABASE_URL": url, "SUPABASE_PUBLISHABLE_KEY": key},
            clear=True,
        ):
            self.assertEqual(
                search_defines("android", physical=True)[0],
                f"--dart-define=SUPABASE_URL={url}",
            )
        with (
            patch.dict("os.environ", {}, clear=True),
            patch(
                "client_config.local_settings",
                return_value=("http://127.0.0.1:54321", key),
            ),
        ):
            self.assertEqual(
                search_defines("android")[0],
                "--dart-define=SUPABASE_URL=http://10.0.2.2:54321",
            )
