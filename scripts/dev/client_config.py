"""Pass the public Supabase settings to Flutter development runs."""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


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
            "Start local Supabase with 'task supabase:start' or set "
            "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY."
        ) from error


def search_defines(platform: str, *, physical: bool = False) -> list[str]:
    """Use explicit settings or discover the local stack for a development run."""
    url = os.environ.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    if not physical and not url and not key:
        url, key = local_settings()

    endpoint = urlsplit(url)
    if physical and (
        endpoint.scheme != "https" or endpoint.hostname in LOOPBACK_HOSTS | {"10.0.2.2"} or not key
    ):
        raise ValueError(
            "For a physical device, set SUPABASE_URL to an HTTPS endpoint reachable "
            "from the device and set SUPABASE_PUBLISHABLE_KEY."
        )
    if endpoint.username is not None or not (
        endpoint.hostname
        and (
            endpoint.scheme == "https"
            or (endpoint.scheme == "http" and endpoint.hostname in LOOPBACK_HOSTS | {"10.0.2.2"})
        )
    ):
        raise ValueError("Use an HTTPS Supabase URL or a local development endpoint.")
    if not key.startswith("sb_publishable_"):
        raise ValueError("Set SUPABASE_PUBLISHABLE_KEY to the project's publishable key.")

    if platform == "android" and endpoint.hostname in LOOPBACK_HOSTS:
        port = f":{endpoint.port}" if endpoint.port is not None else ""
        url = endpoint._replace(netloc=f"10.0.2.2{port}").geturl()

    return [
        f"--dart-define=SUPABASE_URL={url}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={key}",
    ]
