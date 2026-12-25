"""Verify reversible Velociraptor isolation on the single disposable lab endpoint."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
from threading import Thread
import time
from uuid import uuid4

from lab_api import (
    CLIENT_ID, ENDPOINT_SSH, GUEST_TARGET_IP, HOST_LISTEN_IP, PRIVATE, now_ms, opensearch,
    require_endpoint_id, velo,
)

ARTIFACT = "Linux.Remediation.Quarantine"
PROBE_URL = f"http://{GUEST_TARGET_IP}:8086/"
TABLE = "aoc_phase2_response"


class Probe(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"AOC lab connectivity check")

    def log_message(self, fmt, *args):
        pass


@contextmanager
def probe_service():
    with ThreadingHTTPServer((HOST_LISTEN_IP, 8086), Probe) as httpd:
        worker = Thread(target=httpd.serve_forever)
        worker.start()
        try:
            yield
        finally:
            httpd.shutdown()
            worker.join()


def command(script, check=True, timeout=12):
    return subprocess.run(ENDPOINT_SSH + [script], text=True, capture_output=True, timeout=timeout, check=check)


def submit(remove):
    truth = "TRUE" if remove else "FALSE"
    result = velo(
        f"SELECT collect_client(client_id='{CLIENT_ID}', artifacts='{ARTIFACT}', urgent=TRUE, "
        f"timeout=45, env=dict(TableName='{TABLE}', ForbiddenTestURL='{PROBE_URL}', RemovePolicy={truth})) AS Flow "
        "FROM scope()", operator=True,
    )
    return result[0]["Flow"]["flow_id"]


def wait_state(reachable):
    for _ in range(16):
        try:
            connected = command("true", check=False, timeout=3).returncode == 0
        except subprocess.TimeoutExpired:
            connected = False
        if connected == reachable:
            return now_ms()
        time.sleep(0.5)
    raise RuntimeError(f"SSH reachability did not become {reachable}")


def flow_result(flow_id):
    return velo(f"SELECT Time, Result FROM source(client_id='{CLIENT_ID}', flow_id='{flow_id}', artifact='{ARTIFACT}')")


def run(alert_id, output):
    require_endpoint_id()
    monitor = (PRIVATE / "monitor-id").read_text().strip()
    alerts = opensearch("GET", f"/_plugins/_alerting/monitors/alerts?monitorId={monitor}&size=500", admin=True)
    matching_alerts = [
        row for row in alerts["alerts"] if row["id"] == alert_id and any(
            f":{CLIENT_ID}:" in key for key in row.get("agg_alert_content", {}).get("bucket_keys", [])
        )
    ]
    if not matching_alerts:
        raise ValueError("Choose a persisted Phase 2 alert for the configured lab endpoint")
    ssh_hostname = command("hostname").stdout.strip()
    clients = velo(f"SELECT os_info.hostname AS hostname FROM clients() WHERE client_id='{CLIENT_ID}'")
    if len(clients) != 1 or clients[0]["hostname"] != ssh_hostname:
        raise ValueError("SSH and Velociraptor must address the same disposable lab endpoint")
    timer = f"aoc-response-rescue-{uuid4().hex[:6]}"
    evidence = {"alert_id": alert_id, "client_id": CLIENT_ID}
    try:
        with probe_service():
            command(f"curl -fsS --max-time 4 {PROBE_URL} >/dev/null")
            command(f"sudo systemd-run --unit={timer} --on-active=90s /usr/sbin/nft delete table inet {TABLE}")
            evidence["requested_ms"] = now_ms()
            try:
                evidence["isolate_flow"] = submit(remove=False)
                evidence["blocked_ms"] = wait_state(reachable=False)
                for _ in range(20):
                    result = flow_result(evidence["isolate_flow"])
                    if any("forbidden connection test successful" in str(row.get("Result")) for row in result):
                        evidence["isolate_results"] = result
                        break
                    time.sleep(1)
            finally:
                evidence["release_requested_ms"] = now_ms()
                evidence["release_flow"] = submit(remove=True)
            evidence["restored_ms"] = wait_state(reachable=True)
            command(f"curl -fsS --max-time 4 {PROBE_URL} >/dev/null")
            after = command(f"sudo nft list table inet {TABLE}", check=False)
            evidence["table_removed"] = after.returncode != 0 and "No such file" in after.stderr
            if evidence["table_removed"]:
                command(f"sudo systemctl stop {timer}.timer", check=False)
            evidence["release_results"] = flow_result(evidence["release_flow"])
    finally:
        output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Response evidence in {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alert-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.alert_id, args.out)
