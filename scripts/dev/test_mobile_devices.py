import json
import unittest
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import Mock, call, patch

from client_config import ROOT, local_settings, search_defines
from mobile_devices import (
    android_supabase,
    main,
    manage_iphone,
    mobile_search_defines,
    physical_devices,
)

SDK = Path("/flutter/bin")


class MobileDeviceTests(unittest.TestCase):
    def test_relational_project_discovers_its_url_and_key_together(self):
        settings = {
            "API_URL": "http://127.0.0.1:55321",
            "PUBLISHABLE_KEY": "sb_publishable_relational_test",
        }
        with (
            patch.dict("os.environ", {"LOCAL_CATALOG": "relational"}, clear=True),
            patch(
                "client_config.subprocess.run",
                return_value=Mock(stdout=json.dumps(settings)),
            ) as status,
        ):
            self.assertEqual(
                local_settings(), (settings["API_URL"], settings["PUBLISHABLE_KEY"])
            )
            self.assertEqual(status.call_args.kwargs["cwd"], ROOT / ".local/relational")

    def test_catalog_selection_rejects_an_explicit_endpoint(self):
        env = {"LOCAL_CATALOG": "relational", "SUPABASE_URL": "https://example.test"}
        with patch.dict("os.environ", env, clear=True):
            with self.assertRaisesRegex(ValueError, "Choose LOCAL_CATALOG"):
                with mobile_search_defines("ios", physical_device="phone"):
                    pass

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
                patch(
                    "mobile_devices.mobile_search_defines",
                    return_value=nullcontext(defines),
                ) as settings,
                patch("mobile_devices.run_sdk_command", return_value=0) as launch,
            ):
                self.assertEqual(main(), 0)
                self.assertEqual(phones.called, physical)
                self.assertEqual(simulator.called, not physical)
                settings.assert_called_once_with(
                    "ios", physical_device=device if physical else None
                )
                launch.assert_called_once_with(
                    SDK, "flutter", ["run", "-d", device, *discovery, *defines]
                )

    def test_local_iphone_uses_proxy_for_entire_run(self):
        key = "sb_publishable_example"
        running = False

        @contextmanager
        def proxy(upstream, given_key):
            nonlocal running
            self.assertEqual((upstream, given_key), ("http://127.0.0.1:54321", key))
            running = True
            try:
                yield "https://192.168.1.3:8443"
            finally:
                running = False

        with (
            patch.dict("os.environ", {}, clear=True),
            patch(
                "mobile_devices.local_settings",
                return_value=("http://127.0.0.1:54321", key),
            ),
            patch("mobile_devices.iphone_supabase", side_effect=proxy),
            mobile_search_defines("ios", physical_device="phone") as defines,
        ):
            self.assertTrue(running)
            self.assertEqual(
                defines,
                [
                    "--dart-define=SUPABASE_URL=https://192.168.1.3:8443",
                    f"--dart-define=SUPABASE_PUBLISHABLE_KEY={key}",
                ],
            )
        self.assertFalse(running)

    def test_hosted_iphone_skips_proxy_and_requires_project_base_url(self):
        overrides = {
            "SUPABASE_URL": "https://example.test",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_example",
        }
        with (
            patch.dict("os.environ", overrides, clear=True),
            patch("mobile_devices.iphone_supabase") as proxy,
        ):
            with mobile_search_defines("ios", physical_device="phone") as defines:
                self.assertIn("--dart-define=SUPABASE_URL=https://example.test", defines)
            proxy.assert_not_called()
        with self.assertRaisesRegex(ValueError, "without /rest/v1"):
            search_defines(
                "ios",
                physical=True,
                settings=(
                    "https://example.test/rest/v1",
                    overrides["SUPABASE_PUBLISHABLE_KEY"],
                ),
            )

    def test_android_run_uses_the_selected_adb_transport_and_cleans_up(self):
        device = "192.168.1.42:37551"
        adb = ("adb", "-s", device, "reverse")
        key = "sb_publishable_fixture"
        with (
            patch("sys.argv", ["mobile_devices.py", "run"]),
            patch.dict("os.environ", {"PLATFORM": "android", "DEVICE": device}, clear=True),
            patch("mobile_devices.android_avds", return_value=[]),
            patch("mobile_devices.flutter_bin", return_value=SDK),
            patch("mobile_devices.physical_devices", return_value=[{"id": device}]),
            patch("mobile_devices.local_settings", return_value=("http://localhost:55421", key)),
            patch("mobile_devices.android_tool", return_value="adb"),
            patch("mobile_devices.run", return_value=Mock(stdout="40321\n")) as run,
            patch("mobile_devices.run_sdk_command") as launch,
        ):

            def flutter(bin_dir, tool, args):
                run.assert_called_once_with(*adb, "tcp:0", "tcp:55421")
                self.assertEqual((bin_dir, tool), (SDK, "flutter"))
                self.assertEqual(
                    args,
                    [
                        "run",
                        "-d",
                        device,
                        "--device-timeout",
                        "10",
                        "--dart-define=SUPABASE_URL=http://127.0.0.1:40321",
                        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={key}",
                    ],
                )
                return 1

            launch.side_effect = flutter
            self.assertEqual(main(), 1)
            self.assertEqual(
                run.call_args_list,
                [
                    call(*adb, "tcp:0", "tcp:55421"),
                    call(*adb, "--remove", "tcp:40321"),
                ],
            )

    def test_android_cleans_up_after_interrupt(self):
        with (
            patch("mobile_devices.android_tool", return_value="adb"),
            patch("mobile_devices.run", return_value=Mock(stdout="40321")) as run,
            self.assertRaises(KeyboardInterrupt),
            android_supabase("usb-serial", "http://127.0.0.1:54321"),
        ):
            raise KeyboardInterrupt
        run.assert_called_with("adb", "-s", "usb-serial", "reverse", "--remove", "tcp:40321")

    def test_android_overrides_skip_local_setup_even_when_incomplete(self):
        with (
            patch.dict("os.environ", {"SUPABASE_URL": "https://example.test"}, clear=True),
            patch("mobile_devices.local_settings") as local,
            patch("mobile_devices.android_supabase") as tunnel,
        ):
            with (
                self.assertRaisesRegex(ValueError, "SUPABASE_PUBLISHABLE_KEY"),
                mobile_search_defines("android", physical_device="phone"),
            ):
                self.fail("Partial settings must fail before launch")
            with (
                patch.dict("os.environ", {"SUPABASE_PUBLISHABLE_KEY": "sb_publishable_example"}),
                mobile_search_defines("android", physical_device="phone") as defines,
            ):
                self.assertIn("--dart-define=SUPABASE_URL=https://example.test", defines)
            local.assert_not_called()
            tunnel.assert_not_called()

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
