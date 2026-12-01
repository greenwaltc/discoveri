"""Run an HTTPS proxy to local catalog search for the lifetime of an iPhone debug session."""

import ipaddress
import plistlib
import shutil
import ssl
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import NAMESPACE_URL, uuid5

from client_config import ROOT

PORT = 8443
PROFILE = ROOT / ".local" / "Discoveri-Caddy.mobileconfig"
RPC_PATH = "/rest/v1/rpc/search_catalog_v1"


def wifi_address() -> str:
    hardware = subprocess.check_output(
        ["networksetup", "-listallhardwareports"], text=True, timeout=10
    )
    for port, device in pairwise(hardware.splitlines()):
        if port in (
            "Hardware Port: Wi-Fi",
            "Hardware Port: AirPort",
        ) and device.startswith("Device: "):
            result = subprocess.run(
                ["ipconfig", "getifaddr", device.removeprefix("Device: ")],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if result.returncode == 0:
                return str(ipaddress.IPv4Address(result.stdout.strip()))
    raise RuntimeError("Connect the Mac to Wi-Fi with an IPv4 address to use local Supabase.")


def write_profile(root_certificate: Path) -> None:
    """Export the public CA certificate only. The profile imports it into iOS."""
    cert = ssl.PEM_cert_to_DER_cert(root_certificate.read_text(encoding="ascii"))
    profile_id = "com.discoveri.development.caddy"
    cert_id = profile_id + ".root"
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    PROFILE.write_bytes(
        plistlib.dumps(
            {
                "PayloadContent": [
                    {
                        "PayloadCertificateFileName": "caddy-root.cer",
                        "PayloadContent": cert,
                        "PayloadDisplayName": "Caddy Local Authority",
                        "PayloadIdentifier": cert_id,
                        "PayloadType": "com.apple.security.root",
                        "PayloadUUID": str(uuid5(NAMESPACE_URL, cert_id)),
                        "PayloadVersion": 1,
                    }
                ],
                "PayloadDisplayName": "Discoveri Local HTTPS",
                "PayloadIdentifier": profile_id,
                "PayloadType": "Configuration",
                "PayloadUUID": str(uuid5(NAMESPACE_URL, profile_id)),
                "PayloadVersion": 1,
            }
        )
    )


def wait_for_proxy(
    process: subprocess.Popen[bytes],
    url: str,
    key: str,
    root_certificate: Path,
    log: Path,
) -> None:
    deadline = time.monotonic() + 10
    last_error = None
    request = Request(
        url + RPC_PATH,
        data=b'{"query_text":""}',
        headers={"apikey": key, "Content-Type": "application/json"},
    )
    while process.poll() is None and time.monotonic() < deadline:
        if root_certificate.is_file():
            try:
                context = ssl.create_default_context(cafile=str(root_certificate))
                local = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
                with local.open(request, timeout=1):
                    return
            except OSError as error:
                last_error = error
        time.sleep(0.2)
    messages = log.read_text(encoding="utf-8").splitlines()[-5:]
    detail = "\n".join(messages)
    if last_error:
        detail += f"\nLast HTTPS probe: {last_error}"
    raise RuntimeError(f"Could not start local HTTPS at {url}.\n{detail}")


@contextmanager
def iphone_supabase(upstream: str, key: str) -> Iterator[str]:
    caddy = shutil.which("caddy")
    if not caddy:
        raise RuntimeError(
            "Install Caddy with 'brew install caddy' to use local Supabase on iPhone."
        )
    address = wifi_address()
    url = f"https://{address}:{PORT}"
    settings = subprocess.check_output([caddy, "environ"], text=True, timeout=10)
    data_dir = next(
        (
            line.removeprefix("caddy.AppDataDir=")
            for line in settings.splitlines()
            if line.startswith("caddy.AppDataDir=")
        ),
        "",
    )
    if not data_dir:
        raise RuntimeError("Caddy did not report its certificate storage directory.")
    root_certificate = Path(data_dir) / "pki/authorities/local/root.crt"
    with TemporaryDirectory(prefix="discoveri-https-") as directory:
        config = Path(directory) / "Caddyfile"
        config.write_text(
            f"""{{
    admin off
    auto_https disable_redirects
    skip_install_trust
}}
{url} {{
    bind {address}
    tls internal
    @catalog path /rest/v1/ {RPC_PATH}
    reverse_proxy @catalog {upstream}
}}
""",
            encoding="utf-8",
        )
        log = Path(directory) / "caddy.log"
        with (
            log.open("wb") as output,
            subprocess.Popen(
                [caddy, "run", "--config", str(config)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            ) as proxy,
        ):
            try:
                wait_for_proxy(proxy, url, key, root_certificate, log)
                write_profile(root_certificate)
                print(
                    f"Local Supabase on Wi-Fi: {url}\n"
                    f"Check trust in iPhone Safari at {url}/rest/v1/.\n"
                    f"If Safari warns about the certificate, install {PROFILE} and enable full trust.",
                    flush=True,
                )
                yield url
            finally:
                if proxy.poll() is None:
                    proxy.terminate()
                    try:
                        proxy.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proxy.kill()
                        proxy.wait()
