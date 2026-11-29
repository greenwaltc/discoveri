"""Pass the public Supabase settings to Flutter development runs."""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def local_catalog() -> str:
    selected = os.environ.get("LOCAL_CATALOG") or "regular"
    if selected not in {"regular", "relational"}:
        raise ValueError("Set LOCAL_CATALOG to regular or relational.")
    if os.environ.get("LOCAL_CATALOG") and any(supplied_settings()):
        raise ValueError("Choose LOCAL_CATALOG or explicit Supabase settings.")
    return selected


def local_settings() -> tuple[str, str]:
    project = local_catalog()
    cwd = ROOT / ".local/relational" if project == "relational" else ROOT
    try:
        result = subprocess.run(
            ["supabase", "status", "--output", "json"],
            cwd=cwd,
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
        if project == "relational":
            print(f"Local Supabase project {project} at {url}", flush=True)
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


def supplied_settings() -> tuple[str, str]:
    return os.environ.get("SUPABASE_URL", ""), os.environ.get(
        "SUPABASE_PUBLISHABLE_KEY", ""
    )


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


def flutter_defines(url: str, key: str, *, android_emulator: bool = False) -> list[str]:
    """Validate the resolved debug endpoint and encode the two public Flutter settings."""
    endpoint = urlsplit(url)
    if endpoint.path.rstrip("/").endswith("/rest/v1"):
        raise ValueError("Use the Supabase project base URL without /rest/v1.")
    if endpoint.username is not None or not (
        endpoint.hostname
        and (
            endpoint.scheme == "https"
            or (
                endpoint.scheme == "http"
                and endpoint.hostname in LOOPBACK_HOSTS | {"10.0.2.2"}
            )
        )
    ):
        raise ValueError("Use an HTTPS Supabase URL or a local development endpoint.")
    if not key.startswith("sb_publishable_"):
        raise ValueError(
            "Set SUPABASE_PUBLISHABLE_KEY to the project's publishable key."
        )

    if android_emulator and endpoint.hostname in LOOPBACK_HOSTS:
        port = f":{endpoint.port}" if endpoint.port is not None else ""
        url = endpoint._replace(netloc=f"10.0.2.2{port}").geturl()
    return [
        f"--dart-define=SUPABASE_URL={url}",
        f"--dart-define=SUPABASE_PUBLISHABLE_KEY={key}",
    ]
