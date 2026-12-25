"""Local API clients for the Phase 2 lab."""
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import subprocess
import time

HERE = Path(__file__).resolve().parent
LAB = Path(os.environ.get("AOC_LAB_DIR", Path.home() / "aoc-phase2")).expanduser()
PRIVATE = LAB / "integration"
endpoint_id_file = PRIVATE / "endpoint-id"
CLIENT_ID = os.environ.get("AOC_ENDPOINT_ID") or (
    endpoint_id_file.read_text().strip() if endpoint_id_file.is_file() else ""
)
HOST_LISTEN_IP = str(IPv4Address(os.environ.get("AOC_HOST_LISTEN_IP", "192.168.122.1")))
GUEST_TARGET_IP = str(IPv4Address(os.environ.get("AOC_GUEST_TARGET_IP", HOST_LISTEN_IP)))
CAPTURE_INTERFACE = os.environ.get("AOC_CAPTURE_INTERFACE", "ens3")
SSH_PORT = os.environ.get("AOC_SSH_PORT", "2222")
SSH_HOST = os.environ.get("AOC_SSH_HOST", "127.0.0.1")
SSH_USER = os.environ.get("AOC_SSH_USER", "ubuntu")
SSH_KEY = Path(os.environ.get("AOC_SSH_KEY", LAB / "endpoint-ssh")).expanduser()
SSH_KNOWN_HOSTS = Path(os.environ.get(
    "AOC_SSH_KNOWN_HOSTS", LAB / "endpoint-local-known-hosts",
)).expanduser()
SSH_OPTIONS = [
    "-i", str(SSH_KEY), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
    "-o", f"UserKnownHostsFile={SSH_KNOWN_HOSTS}",
]
SSH_TARGET = f"{SSH_USER}@{SSH_HOST}"
ENDPOINT_SSH = ["ssh", "-p", SSH_PORT, *SSH_OPTIONS, SSH_TARGET]
INDEX = "aoc-phase2-events"
ARTIFACT = "Custom.AOC.EndpointMarker"
MONITOR_NAME = "AOC Phase 2 network and endpoint correlation"


def require_endpoint_id():
    if not re.fullmatch(r"C\.[0-9a-f]{16}", CLIENT_ID):
        raise ValueError("Set AOC_ENDPOINT_ID to the enrolled Velociraptor client ID. See SETUP.md.")
    return CLIENT_ID


def now_ms():
    return time.time_ns() // 1_000_000


def opensearch(method, path, body=None, admin=False):
    """Use the Wazuh CA and avoid placing credentials on the process command line."""
    user = "admin" if admin else "aoc_pipeline"
    password_path = PRIVATE / ("wazuh-admin-password" if admin else "wazuh-writer-password")
    config = f'user = "{user}:{password_path.read_text().strip()}"\n'
    cmd = [
        "curl", "--silent", "--show-error", "--max-time", "25", "--noproxy", "*",
        "--resolve", "wazuh.indexer:9200:127.0.0.1", "--cacert", str(PRIVATE / "wazuh-ca.pem"),
        "--request", method, "--config", "-", "--write-out", "\n%{http_code}",
    ]
    if body is not None:
        cmd.extend(["--header", "Content-Type: application/json", "--data-binary", json.dumps(body)])
    cmd.append(f"https://wazuh.indexer:9200{path}")
    result = subprocess.run(cmd, input=config, text=True, capture_output=True, check=True)
    data, status = result.stdout.rsplit("\n", 1)
    if int(status) >= 300:
        raise RuntimeError(f"OpenSearch {method} {path}: HTTP {status} {data[:1600]}")
    return json.loads(data)


def velo(query, operator=False):
    profile = PRIVATE / ("velo-operator.yaml" if operator else "velo-reader.yaml")
    cmd = [
        "/usr/local/bin/velociraptor", "--nobanner", "--api_config", str(profile),
        "query", "--format", "jsonl", "--timeout", "30", query,
    ]
    result = subprocess.run(cmd, text=True, capture_output=True, timeout=40)
    if result.returncode:
        raise RuntimeError(f"Velociraptor query failed: {result.stderr[-1800:]}")
    if "ERROR" in result.stderr or "Permission denied" in result.stderr:
        raise RuntimeError(f"Velociraptor query error: {result.stderr[-1800:]}")
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def event_document(run_id, port, source, occurred_ms, detection, details):
    event_key = f"{run_id}:{CLIENT_ID}:{port}"
    return {
        "event_id": f"{event_key}:{source}",
        "correlation_key": event_key,
        "run_id": run_id,
        "endpoint_id": CLIENT_ID,
        "source_port": port,
        "sensor": source,
        "event_ts": occurred_ms,
        "ingest_ts": now_ms(),
        "detect": int(detection),
        "details": details,
    }


def publish(document):
    opensearch("PUT", f"/{INDEX}/_doc/{document['event_id']}", document)
