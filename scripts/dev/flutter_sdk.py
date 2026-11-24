"""Run a client command with the Flutter SDK pinned in apps/client/.fvmrc."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from client_config import search_defines

ROOT = Path(__file__).resolve().parents[2]
CLIENT_DIR = ROOT / "apps" / "client"


def flutter_bin() -> Path:
    """Find the pinned SDK and report version mismatches before running a task."""
    version = json.loads((CLIENT_DIR / ".fvmrc").read_text(encoding="utf-8"))["flutter"]
    local_sdk = ROOT / ".local" / "flutter"
    fvm_sdk = CLIENT_DIR / ".fvm" / "flutter_sdk"
    instruction = (
        f"Install Flutter {version} in {local_sdk}, link it with FVM in apps/client, "
        "or set FLUTTER_SDK to its SDK directory."
    )

    if override := os.environ.get("FLUTTER_SDK"):
        launcher = Path(override).expanduser() / "bin" / "flutter"
    elif (fvm_sdk / "bin" / "flutter").is_file():
        launcher = fvm_sdk / "bin" / "flutter"
    elif (local_sdk / "bin" / "flutter").is_file():
        launcher = local_sdk / "bin" / "flutter"
    elif on_path := shutil.which("flutter"):
        launcher = Path(on_path)
    else:
        raise RuntimeError(f"Flutter SDK not found. {instruction}")

    launcher = launcher.resolve()
    if not os.access(launcher, os.X_OK) or not os.access(launcher.with_name("dart"), os.X_OK):
        raise RuntimeError(
            f"Expected Flutter and its bundled Dart beside {launcher}. {instruction}"
        )

    result = subprocess.run(
        [launcher, "--no-version-check", "--version", "--machine"],
        cwd=CLIENT_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"Could not inspect {launcher}: {detail}")
    info = json.loads(result.stdout)
    if info["frameworkVersion"] != version:
        raise RuntimeError(
            f"{launcher} is Flutter {info['frameworkVersion']} with Dart {info['dartSdkVersion']}. "
            f"Discoveri pins Flutter {version}. {instruction}"
        )
    return launcher.parent


def run_sdk_command(bin_dir: Path, tool: str, arguments: Sequence[str]) -> int:
    """Run the selected tool with the same SDK on PATH for subprocesses."""
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(bin_dir), env.get("PATH", os.defpath)])
    return subprocess.run([bin_dir / tool, *arguments], cwd=CLIENT_DIR, env=env).returncode


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("flutter", "dart"):
        print("Usage: flutter_sdk.py {flutter|dart} [arguments]", file=sys.stderr)
        return 2
    try:
        sdk = flutter_bin()
        tool, *arguments = sys.argv[1:]
        if tool == "flutter" and arguments[:1] == ["run"]:
            arguments += search_defines("web")
        elif tool == "flutter" and arguments[:2] == ["build", "web"]:
            arguments += search_defines("web", release=True)
        return run_sdk_command(sdk, tool, arguments)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"Flutter SDK: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
