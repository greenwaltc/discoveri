"""Manage one Android AVD or iOS simulator for the Flutter client."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from client_config import search_defines
from flutter_sdk import flutter_bin, run_sdk_command

APP_ID = "com.example.discoveri"
BOOT_TIMEOUT = 180


def run(*command: str, timeout: int = 30, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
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


def manage_android(action: str, device: str) -> str | None:
    emulator = android_tool("emulator", "emulator")
    avds = run(emulator, "-list-avds").stdout.splitlines()
    if action == "list":
        print("\n".join(avds) if avds else "No Android AVDs installed.")
        return None
    if device not in avds:
        raise RuntimeError(
            f"Unknown Android AVD {device!r}. Copy an exact name from the device list."
        )

    adb = android_tool("adb", "platform-tools")
    serial = android_serial(adb, device)
    if action in ("boot", "run"):
        return boot_android(emulator, adb, device, serial)
    if serial is None:
        if action == "shutdown":
            print(f"{device} is already shut down.")
            return None
        raise RuntimeError(f"{device} is not reachable. Boot the AVD before running {action}.")

    target = (adb, "-s", serial)
    if action == "close":
        run(*target, "shell", "am", "force-stop", APP_ID)
    elif action == "shutdown":
        run(*target, "emu", "kill")
    elif action == "clean":
        packages = run(*target, "shell", "pm", "list", "packages", APP_ID)
        if f"package:{APP_ID}" in packages.stdout.splitlines():
            run(*target, "uninstall", APP_ID)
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


def manage_ios(action: str, device: str) -> str | None:
    if sys.platform != "darwin":
        raise RuntimeError("iOS simulators require Xcode on macOS.")
    simctl = ("xcrun", "simctl")
    runtimes = json.loads(run(*simctl, "list", "devices", "available", "-j").stdout)
    simulators = [
        (runtime.removeprefix("com.apple.CoreSimulator.SimRuntime."), simulator)
        for runtime, devices in runtimes["devices"].items()
        if runtime.startswith("com.apple.CoreSimulator.SimRuntime.iOS-")
        for simulator in devices
        if simulator["isAvailable"]
    ]
    if action == "list":
        for runtime, simulator in simulators:
            print(f"{simulator['udid']}  {simulator['name']}  {runtime}  ({simulator['state']})")
        if not simulators:
            print("No iOS simulators installed.")
        return None

    selected = next((sim for _, sim in simulators if sim["udid"].lower() == device.lower()), None)
    if selected is None:
        raise RuntimeError(
            f"Unknown iOS simulator {device!r}. Copy an iOS UDID from the device list."
        )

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
        result = run(*simctl, "terminate", udid, APP_ID, check=False)
        if result.returncode and "found nothing to terminate" not in result.stderr.lower():
            raise RuntimeError(result.stderr.strip() or "Could not terminate Discoveri.")
    elif action == "clean":
        installed = run(*simctl, "listapps", udid)
        if re.search(rf'^\s*"{re.escape(APP_ID)}"\s*=\s*\{{', installed.stdout, re.MULTILINE):
            run(*simctl, "uninstall", udid, APP_ID)
        else:
            print(f"Discoveri is already uninstalled on {selected['name']}.")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "boot", "run", "close", "shutdown", "clean"))
    args = parser.parse_args()
    platform = os.environ.get("PLATFORM", "")
    device = os.environ.get("DEVICE", "")
    if platform not in ("android", "ios"):
        parser.error("Set PLATFORM=android or PLATFORM=ios.")
    if args.action != "list" and not device:
        parser.error("Set DEVICE to an Android AVD name or an iOS simulator UDID from the list.")

    try:
        bin_dir = flutter_bin() if args.action == "run" else None
        defines = search_defines(platform) if bin_dir is not None else []
        manage = manage_android if platform == "android" else manage_ios
        target = manage(args.action, device)
        if target is not None:
            print(f"Ready: {device} ({target})", flush=True)
            if bin_dir is not None:
                return run_sdk_command(bin_dir, "flutter", ["run", "-d", target, *defines])
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Mobile device: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
