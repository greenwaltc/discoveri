"""Resolve the public Supabase settings for Flutter runs and release builds."""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

ROOT = Path(__file__).resolve().parents[2]
CLIENT_DIR = ROOT / "apps" / "client"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
BUILD_PROFILES = ("dev", "staging", "prod")
SETTING_NAMES = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")


def local_settings() -> tuple[str, str]:
    try:
        result = subprocess.run(
            ["supabase", "status", "--output", "json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        status = json.loads(result.stdout)
        url, key = status["API_URL"], status["PUBLISHABLE_KEY"]
        if (
            not isinstance(url, str)
            or not isinstance(key, str)
            or urlsplit(url).hostname not in LOOPBACK_HOSTS
        ):
            raise ValueError("Expected local Supabase settings.")
        return url, key
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        raise RuntimeError(
            "Start local Supabase with 'task dev:backend' or set "
            "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY."
        ) from error


def supplied_settings() -> tuple[str, str]:
    return os.environ.get("SUPABASE_URL", ""), os.environ.get(
        "SUPABASE_PUBLISHABLE_KEY", ""
    )


def build_settings(profile: str, target: str) -> dict[str, str]:
    """Merge release defaults with environment variables and validate the pair."""
    if profile not in BUILD_PROFILES:
        raise ValueError(f"Set APP_ENV to one of: {', '.join(BUILD_PROFILES)}.")
    path = CLIENT_DIR / "config" / f"{profile}.json"
    try:
        defaults = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Read valid JSON from apps/client/config/{path.name}.") from error
    if not isinstance(defaults, dict) or defaults.keys() != set(SETTING_NAMES) or any(
        not isinstance(value, str) for value in defaults.values()
    ):
        raise ValueError(
            f"{path.name} must contain SUPABASE_URL and "
            "SUPABASE_PUBLISHABLE_KEY as strings."
        )

    settings = {name: os.environ.get(name, defaults[name]) for name in SETTING_NAMES}
    url, key = (settings[name] for name in SETTING_NAMES)
    if target == "web" and not url and not key:
        return {}
    if not url or not key:
        raise ValueError("Set both SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY.")
    validate_settings(url, key, allow_local_http=False)
    return settings


def search_defines(
    platform: str, *, physical: bool = False, settings: tuple[str, str] | None = None
) -> list[str]:
    """Use explicit settings or discover the local stack for a development run."""
    url, key = supplied_settings() if settings is None else settings
    if not physical and not url and not key:
        url, key = local_settings()

    endpoint = urlsplit(url)
    if physical and (
        endpoint.scheme != "https"
        or endpoint.hostname in LOOPBACK_HOSTS | {"10.0.2.2"}
        or not key
    ):
        raise ValueError(
            "For a physical device, set SUPABASE_URL to an HTTPS endpoint reachable "
            "from the device and set SUPABASE_PUBLISHABLE_KEY. "
            "Omit both settings to use the local Supabase connection."
        )

    return flutter_defines(
        url, key, android_emulator=platform == "android" and not physical
    )


def validate_settings(url: str, key: str, *, allow_local_http: bool) -> SplitResult:
    """Validate settings at the launcher boundary and return the parsed URL."""
    try:
        endpoint = urlsplit(url)
        endpoint.port  # Force validation of any explicit port.
    except ValueError:
        raise ValueError("Use a valid Supabase project URL.") from None
    if endpoint.path.rstrip("/").endswith("/rest/v1"):
        raise ValueError("Use the Supabase project base URL without /rest/v1.")
    is_local_http = (
        endpoint.scheme == "http" and endpoint.hostname in LOOPBACK_HOSTS | {"10.0.2.2"}
    )
    if (
        not endpoint.hostname
        or endpoint.username is not None
        or not (endpoint.scheme == "https" or (allow_local_http and is_local_http))
        or (not allow_local_http and (endpoint.query or endpoint.fragment))
    ):
        suffix = " or a local development endpoint" if allow_local_http else ""
        raise ValueError(f"Use an HTTPS Supabase project URL{suffix}.")
    if not key.startswith("sb_publishable_"):
        raise ValueError(
            "Set SUPABASE_PUBLISHABLE_KEY to the project's publishable key."
        )

    return endpoint


def flutter_defines(url: str, key: str, *, android_emulator: bool = False) -> list[str]:
    """Validate the resolved debug endpoint and encode the two public Flutter settings."""
    endpoint = validate_settings(url, key, allow_local_http=True)
    if android_emulator and endpoint.hostname in LOOPBACK_HOSTS:
        port = f":{endpoint.port}" if endpoint.port is not None else ""
        url = endpoint._replace(netloc=f"10.0.2.2{port}").geturl()
    return [
        f"--dart-define=SUPABASE_URL={url}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={key}",
    ]
