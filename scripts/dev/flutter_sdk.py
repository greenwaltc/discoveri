"""Run a client command with the Flutter SDK pinned in apps/client/.fvmrc."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIENT_DIR = ROOT / "apps" / "client"
DEFAULT_SUPABASE_DEFINES = Path(".local/supabase-flutter.json")
FLUTTER_CONFIG_KEYS = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "DEPLOYMENT_ENVIRONMENT")

BUILD_TARGETS = ("web", "apk", "appbundle", "ios", "ipa")
WEB_OUTPUT = Path("build/web")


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


def accepts_flutter_config(arguments: Sequence[str]) -> bool:
    return bool(arguments) and arguments[0] in ("run", "build") and not {"--help", "-h"}.intersection(arguments)


def supabase_defines(arguments: Sequence[str]) -> list[str]:
    """Resolve the optional ignored build input before entering the client directory."""
    if not accepts_flutter_config(arguments):
        return []
    if any(arg.split("=", 1)[0] == "--dart-define-from-file" for arg in arguments):
        return []
    override = os.environ.get("DISCOVERI_SUPABASE_DEFINES")
    path = Path(override).expanduser() if override else DEFAULT_SUPABASE_DEFINES
    path = (ROOT / path).resolve()
    if path.is_file():
        return [f"--dart-define-from-file={path}"]
    if override:
        raise ValueError("DISCOVERI_SUPABASE_DEFINES must name an existing file.")
    return []


def configure_local_supabase() -> int:
    status = json.loads(subprocess.check_output(
        ["supabase", "status", "-o", "json"], cwd=ROOT, text=True
    ))
    if not isinstance(status, dict):
        raise ValueError("Expected a local Supabase status object.")
    url = status.get("API_URL")
    key = status.get("PUBLISHABLE_KEY")
    if not (isinstance(url, str) and url and isinstance(key, str) and key.startswith("sb_publishable_")):
        raise ValueError("Local Supabase did not report an API URL and publishable key.")

    destination = ROOT / DEFAULT_SUPABASE_DEFINES
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        prepared = Path(directory) / destination.name
        settings = {"SUPABASE_URL": url, "SUPABASE_PUBLISHABLE_KEY": key}
        prepared.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        try:
            # Publish the complete file without replacing a concurrent or manual configuration.
            destination.hardlink_to(prepared)
        except FileExistsError:
            return 0
    print(f"Configured Flutter from local Supabase in {DEFAULT_SUPABASE_DEFINES}.")
    return 0


def run_sdk_command(bin_dir: Path, tool: str, arguments: Sequence[str]) -> int:
    """Run the selected tool with the same SDK on PATH for subprocesses."""
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(bin_dir), env.get("PATH", os.defpath)])
    defines = supabase_defines(list(arguments)) if tool == "flutter" else []
    with ExitStack() as resources:
        if tool == "flutter" and accepts_flutter_config(arguments):
            settings = {key: env[key] for key in FLUTTER_CONFIG_KEYS if env.get(key)}
            if settings:
                key = settings.get("SUPABASE_PUBLISHABLE_KEY")
                if key and not key.strip().startswith("sb_publishable_"):
                    raise ValueError("SUPABASE_PUBLISHABLE_KEY must begin with sb_publishable_.")
                directory = resources.enter_context(tempfile.TemporaryDirectory(prefix="discoveri-flutter-"))
                overlay = (Path(directory) / "environment.json").resolve()
                overlay.write_text(json.dumps(settings), encoding="utf-8")
                # Flutter merges define files in order, then applies individual --dart-define flags.
                defines.append(f"--dart-define-from-file={overlay}")
        return subprocess.run(
            [bin_dir / tool, *arguments, *defines], cwd=CLIENT_DIR, env=env
        ).returncode


def build_client(arguments: Sequence[str]) -> int:
    """Build a Flutter release artifact."""
    target = os.environ.get("FLUTTER_TARGET", "web")
    if target not in BUILD_TARGETS:
        raise ValueError(f"Set FLUTTER_TARGET to one of: {', '.join(BUILD_TARGETS)}.")
    options = {argument.split("=", 1)[0] for argument in arguments}
    if options & {"--help", "-h"}:
        return run_sdk_command(flutter_bin(), "flutter", ["build", target, "--help"])
    if target == "web" and options & {"--output", "--output-dir", "-o"}:
        raise ValueError("The web build writes to apps/client/build/web.")

    output = [f"--output={WEB_OUTPUT}"] if target == "web" else []
    return run_sdk_command(
        flutter_bin(), "flutter", ["build", target, "--release", *arguments, *output]
    )


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("flutter", "dart", "build", "configure-local-supabase"):
        print("Usage: flutter_sdk.py {flutter|dart|build|configure-local-supabase} [arguments]", file=sys.stderr)
        return 2
    try:
        tool, *arguments = sys.argv[1:]
        if tool == "configure-local-supabase":
            return configure_local_supabase()
        if tool == "build":
            return build_client(arguments)
        sdk = flutter_bin()
        return run_sdk_command(sdk, tool, arguments)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Flutter SDK: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
