"""Manage one physical or virtual mobile device for the Flutter client."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from client_config import (
    flutter_defines,
    local_catalog,
    local_settings,
    search_defines,
    supplied_settings,
)
from flutter_sdk import flutter_bin, run_sdk_command
from iphone_supabase import iphone_supabase

BOOT_TIMEOUT = 180
DEVICE_TIMEOUT = 10


def run(*command: str, timeout: int = 30, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"{' '.join(command)} failed: {detail}")
    return result


def android_tool(name: str, directory: str) -> str:
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if sdk := os.environ.get(variable):
            path = Path(sdk) / directory / name
            if path.is_file():
                return str(path)
    if path_on_host := shutil.which(name):
        return path_on_host

    local_sdk = Path.home() / "Library" / "Android" / "sdk"
    default = local_sdk / directory / name
    if sys.platform == "darwin" and default.is_file():
        return str(default)
    raise RuntimeError(f"Install Android SDK {directory} and set ANDROID_HOME or PATH.")


def android_serial(adb: str, avd: str) -> str | None:
    matching = []
    for line in run(adb, "devices").stdout.splitlines():
        fields = line.split()
        if not fields or not re.fullmatch(r"emulator-\d+", fields[0]):
            continue
        serial = fields[0]
        result = run(adb, "-s", serial, "emu", "avd", "name", check=False)
        if result.returncode == 0 and avd in result.stdout.splitlines():
            matching.append(serial)
    if len(matching) > 1:
        raise RuntimeError(f"Multiple instances of {avd} are running: {', '.join(matching)}.")
    return matching[0] if matching else None


def boot_android(emulator: str, adb: str, avd: str, serial: str | None) -> str:
    deadline = time.monotonic() + BOOT_TIMEOUT
    process = None
    log_path = None
    if serial is None:
        with tempfile.NamedTemporaryFile(
            prefix="discoveri-emulator-", suffix=".log", delete=False
        ) as log:
            log_path = Path(log.name)
            process = subprocess.Popen(
                [emulator, "-avd", avd],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Android AVD {avd} exited during launch. See {log_path}.")
        serial = android_serial(adb, avd)
        if serial:
            ready = run(adb, "-s", serial, "shell", "getprop", "sys.boot_completed", check=False)
            if ready.returncode == 0 and ready.stdout.strip() == "1":
                if log_path:
                    print(f"Emulator log: {log_path}", flush=True)
                return serial
        time.sleep(1)

    detail = f" See {log_path}." if log_path else ""
    raise RuntimeError(
        f"Android AVD {avd} did not finish booting within {BOOT_TIMEOUT} seconds.{detail}"
    )


def android_avds() -> list[str]:
    try:
        emulator = android_tool("emulator", "emulator")
    except RuntimeError:
        # Physical Android deployments only require the platform tools.
        return []
    return run(emulator, "-list-avds").stdout.splitlines()


def manage_android(action: str, device: str, app_id: str, *, physical: bool) -> str | None:
    if physical and action == "run":
        return device
    adb = android_tool("adb", "platform-tools")
    serial = device if physical else android_serial(adb, device)
    if action in ("boot", "run"):
        return boot_android(android_tool("emulator", "emulator"), adb, device, serial)
    if serial is None:
        if action == "shutdown":
            print(f"{device} is already shut down.")
            return None
        raise RuntimeError(f"{device} is not reachable. Boot the AVD before running {action}.")

    target = (adb, "-s", serial)
    if action == "close":
        run(*target, "shell", "am", "force-stop", app_id)
    elif action == "shutdown":
        run(*target, "emu", "kill")
    elif action == "clean":
        packages = run(*target, "shell", "pm", "list", "packages", app_id)
        if f"package:{app_id}" in packages.stdout.splitlines():
            run(*target, "uninstall", app_id)
        else:
            print(f"Discoveri is already uninstalled on {device}.")
    return None


def simulator_app() -> Path:
    # Resolve the GUI from the Xcode used by xcrun, including DEVELOPER_DIR overrides.
    developer_dir = Path(run("xcrun", "--find", "simctl").stdout.strip()).parents[2]
    for name in ("Simulator.app", "DeviceHub.app"):
        app = developer_dir / "Applications" / name
        if app.is_dir():
            return app
    raise RuntimeError("Install the iOS Simulator in the selected Xcode.")


def ios_simulators() -> list[tuple[str, dict[str, str]]]:
    if sys.platform != "darwin":
        raise RuntimeError("iOS devices require Xcode on macOS.")
    runtimes = json.loads(run("xcrun", "simctl", "list", "devices", "available", "-j").stdout)
    return [
        (runtime.removeprefix("com.apple.CoreSimulator.SimRuntime."), simulator)
        for runtime, devices in runtimes["devices"].items()
        if runtime.startswith("com.apple.CoreSimulator.SimRuntime.iOS-")
        for simulator in devices
        if simulator["isAvailable"]
    ]


def manage_simulator(action: str, selected: dict[str, str], app_id: str) -> str | None:
    simctl = ("xcrun", "simctl")
    udid = selected["udid"]
    state = selected["state"]
    if action in ("boot", "run"):
        run(*simctl, "bootstatus", udid, "-b", timeout=BOOT_TIMEOUT)
        run("open", "-a", str(simulator_app()), "--args", "-CurrentDeviceUDID", udid)
        return udid
    if state == "Shutdown" and action == "shutdown":
        print(f"{selected['name']} is already shut down.")
        return None
    if state != "Booted":
        raise RuntimeError(
            f"{selected['name']} is {state}. Boot the simulator before running {action}."
        )

    if action == "shutdown":
        run(*simctl, "shutdown", udid)
    elif action == "close":
        result = run(*simctl, "terminate", udid, app_id, check=False)
        if result.returncode and "found nothing to terminate" not in result.stderr.lower():
            raise RuntimeError(result.stderr.strip() or "Could not terminate Discoveri.")
    elif action == "clean":
        installed = run(*simctl, "listapps", udid)
        if re.search(rf'^\s*"{re.escape(app_id)}"\s*=\s*\{{', installed.stdout, re.MULTILINE):
            run(*simctl, "uninstall", udid, app_id)
        else:
            print(f"Discoveri is already uninstalled on {selected['name']}.")
    return None


def physical_devices(platform: str, bin_dir: Path) -> list[dict]:
    result = run(
        str(bin_dir / "flutter"),
        "--no-version-check",
        "devices",
        "--machine",
        "--device-timeout",
        str(DEVICE_TIMEOUT),
    )
    devices = json.loads(result.stdout)
    return [
        device
        for device in devices
        if device["targetPlatform"].split("-", 1)[0] == platform
        and device["isSupported"]
        and not device["emulator"]
    ]


def device_info(device: str, kind: str, *args: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="discoveri-device-") as directory:
        report = Path(directory) / "report.json"
        run(
            "xcrun",
            "devicectl",
            "device",
            "info",
            kind,
            "--device",
            device,
            "--json-output",
            str(report),
            *args,
        )
        return json.loads(report.read_text())["result"]


def device_path(url: str) -> PurePosixPath:
    # CoreDevice reports both file:///private/... and file:////private/... URLs.
    path = unquote(urlsplit(url).path).lstrip("/").removeprefix("private/")
    return PurePosixPath("/", path)


def manage_iphone(action: str, device: str, app_id: str) -> str | None:
    if action == "run":
        return device
    command = ("xcrun", "devicectl", "device")
    apps = device_info(device, "apps", "--bundle-id", app_id)["apps"]
    if not apps:
        print(f"{app_id} is already uninstalled.")
    elif action == "clean":
        run(*command, "uninstall", "app", "--device", device, app_id)
    else:
        install_path = device_path(apps[0]["url"])
        for process in device_info(device, "processes")["runningProcesses"]:
            if (executable := process.get("executable")) and device_path(
                executable
            ).parent == install_path:
                run(
                    *command,
                    "process",
                    "terminate",
                    "--device",
                    device,
                    "--pid",
                    str(process["processIdentifier"]),
                )
                return None
        print("Discoveri is already closed.")
    return None


@contextmanager
def android_supabase(device: str, upstream: str) -> Iterator[str]:
    """Forward a fresh port on this phone to the host's local Supabase API."""
    endpoint = urlsplit(upstream)
    if endpoint.scheme != "http":
        raise ValueError("Android local forwarding requires the local Supabase HTTP endpoint.")
    reverse = (android_tool("adb", "platform-tools"), "-s", device, "reverse")
    # Let adbd allocate the device port so concurrent runs can independently clean up.
    port = run(*reverse, "tcp:0", f"tcp:{endpoint.port or 80}").stdout.strip()
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise RuntimeError("ADB did not return a device port. Update Android SDK Platform-Tools.")
    url = f"http://127.0.0.1:{port}"
    try:
        print(f"Local Supabase via ADB: {url}", flush=True)
        yield url
    finally:
        try:
            run(*reverse, "--remove", f"tcp:{port}")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"Could not remove the ADB forwarding rule: {error}", file=sys.stderr)


@contextmanager
def mobile_search_defines(platform: str, *, physical_device: str | None) -> Iterator[list[str]]:
    local_catalog()
    settings = supplied_settings()
    if physical_device is None or any(settings):
        yield search_defines(platform, physical=physical_device is not None, settings=settings)
        return

    upstream, key = local_settings()
    connection = (
        android_supabase(physical_device, upstream)
        if platform == "android"
        else iphone_supabase(upstream, key)
    )
    with connection as url:
        yield flutter_defines(url, key)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "boot", "run", "close", "shutdown", "clean"))
    args = parser.parse_args()
    platform = os.environ.get("PLATFORM", "")
    device = os.environ.get("DEVICE", "")
    if platform not in ("android", "ios"):
        parser.error("Set PLATFORM=android or PLATFORM=ios.")
    if args.action != "list" and not device:
        parser.error("Set DEVICE to the AVD name or device ID shown by task client:mobile:list.")
    app_id = os.environ.get("APP_ID") or "com.example.discoveri"

    try:
        avds = android_avds() if platform == "android" else []
        simulators = ios_simulators() if platform == "ios" else []
        if args.action == "list":
            print("Installed emulators and simulators", flush=True)
            for avd in avds:
                print(avd)
            for runtime, simulator in simulators:
                print(
                    f"{simulator['udid']}  {simulator['name']}  {runtime}  ({simulator['state']})"
                )
            if not (avds or simulators):
                print("None")
            print("\nConnected physical devices", flush=True)
            connected = physical_devices(platform, flutter_bin())
            for phone in connected:
                print(f"{phone['id']}  {phone['name']}  ({phone['sdk']})")
            if not connected:
                print("None. Check pairing, device unlock and developer settings.")
            return 0

        simulator = next(
            (sim for _, sim in simulators if sim["udid"].lower() == device.lower()),
            None,
        )
        physical = device not in avds and simulator is None
        bin_dir = flutter_bin() if physical or args.action == "run" else None
        if physical:
            assert bin_dir is not None
            connected = physical_devices(platform, bin_dir)
            phone = next((phone for phone in connected if phone["id"] == device), None)
            if not phone:
                raise RuntimeError(
                    f"Device {device!r} is unavailable. Copy its ID from task client:mobile:list."
                )
            if args.action in ("boot", "shutdown"):
                raise RuntimeError("Boot and shutdown apply to emulators and simulators only.")

        with ExitStack() as session:
            defines = []
            if args.action == "run":
                defines = session.enter_context(
                    mobile_search_defines(platform, physical_device=device if physical else None)
                )
            if platform == "android":
                target = manage_android(args.action, device, app_id, physical=physical)
            elif simulator is not None:
                target = manage_simulator(args.action, simulator, app_id)
            else:
                target = manage_iphone(args.action, device, app_id)
            if target is not None:
                print(f"Ready: {device} ({target})", flush=True)
                if bin_dir is not None and args.action == "run":
                    discovery = ["--device-timeout", str(DEVICE_TIMEOUT)] if physical else []
                    return run_sdk_command(
                        bin_dir, "flutter", ["run", "-d", target, *discovery, *defines]
                    )
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Mobile device: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
