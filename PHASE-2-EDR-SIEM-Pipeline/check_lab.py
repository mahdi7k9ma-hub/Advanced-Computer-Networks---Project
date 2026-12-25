"""Verify SSH, the SIEM index, and endpoint marker delivery before collecting trial data."""
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from lab_api import (
    ARTIFACT, CAPTURE_INTERFACE, CLIENT_ID, ENDPOINT_SSH, INDEX,
    opensearch, require_endpoint_id, velo,
)
from shlex import quote


def main():
    require_endpoint_id()
    hostname = subprocess.run(
        ENDPOINT_SSH + [f"sudo -n true && command -v tcpdump >/dev/null && "
                        f"ip link show {quote(CAPTURE_INTERFACE)} >/dev/null && hostname"],
        check=True, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    clients = velo(f"SELECT os_info.hostname AS hostname FROM clients() WHERE client_id='{CLIENT_ID}'")
    if len(clients) != 1 or clients[0]["hostname"] != hostname:
        raise RuntimeError("The SSH endpoint hostname does not match the Velociraptor client")
    opensearch("GET", f"/{INDEX}/_count")
    prefix = f"preflight-{uuid4().hex[:12]}"
    started = int(time.time())
    for attempt in range(24):
        marker = Path("/var/tmp/aoc-phase2-markers") / f"{prefix}-{attempt}.flag"
        subprocess.run(
            ENDPOINT_SSH + [f"mkdir -p {marker.parent} && touch {marker}"],
            check=True, capture_output=True, timeout=12,
        )
        events = velo(
            f"SELECT Name FROM monitoring(client_id='{CLIENT_ID}', artifact='{ARTIFACT}', "
            f"start_time=timestamp(epoch={started - 1})) WHERE Name =~ '{prefix}' LIMIT 1"
        )
        if events:
            print(f"Ready: SSH, Wazuh and Velociraptor marker delivery on {hostname}")
            return
        time.sleep(3)
    raise RuntimeError("Velociraptor has not returned a preflight marker. Check Client Monitoring and try again.")


if __name__ == "__main__":
    main()
