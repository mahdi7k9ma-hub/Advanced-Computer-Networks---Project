"""Run a controlled UDP and endpoint-marker experiment against the deployed stack."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
from queue import Queue
import shlex
import socket
import subprocess
from threading import Event, Lock, Thread
import time
from uuid import uuid4

import torch

from aoc_runtime import FlowScorer, default_checkpoint
from lab_api import (
    ARTIFACT, CAPTURE_INTERFACE, CLIENT_ID, ENDPOINT_SSH, GUEST_TARGET_IP, HERE, HOST_LISTEN_IP,
    LAB, event_document, now_ms, publish, require_endpoint_id, velo,
)
from sensor import read_packets, score_capture


def echo_loop(sock, stopped):
    sock.settimeout(0.25)
    while not stopped.is_set():
        try:
            payload, address = sock.recvfrom(256)
        except TimeoutError:
            continue
        if payload.startswith(b"AOC2N"):
            sock.sendto(payload, address)


@contextmanager
def echo_service(stopped):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 29)
        sock.bind((HOST_LISTEN_IP, 9000))
        runner = Thread(target=echo_loop, args=(sock, stopped))
        runner.start()
        try:
            yield
        finally:
            stopped.set()
            runner.join()


def poll_endpoint(run_id, start_ms, expected, write_evidence, deadline):
    sent = set()
    query = (
        f"SELECT * FROM monitoring(client_id='{CLIENT_ID}', artifact='{ARTIFACT}', "
        f"start_time=timestamp(epoch={start_ms // 1000 - 1}))"
    )
    while time.monotonic() < deadline:
        for record in velo(query):
            name = record.get("Name", "")
            if not name.startswith(run_id + "-") or not name.endswith(".flag"):
                continue
            port = int(name[len(run_id) + 1:-5])
            if port in sent:
                continue
            occurred_ms = round(datetime.fromisoformat(record["Mtime"]).timestamp() * 1000)
            event = event_document(
                run_id, port, "velociraptor", occurred_ms, True,
                {"artifact": ARTIFACT, "filename": name, "endpoint_observed_unix": record["ObservedUnix"]},
            )
            publish(event)
            write_evidence({**event, "index_ack_ms": now_ms()})
            sent.add(port)
        if len(sent) >= expected:
            return len(sent)
        time.sleep(1)
    return len(sent)


def run(args):
    require_endpoint_id()
    torch.set_num_threads(2)
    run_id = uuid4().hex[:12]
    output = args.output / run_id
    output.mkdir(parents=True)
    print(f"Experiment {run_id}, evidence in {output}", flush=True)
    print("Preparing the frozen AOC-IDS checkpoint", flush=True)
    fit_started = time.monotonic()
    scorer = FlowScorer(args.checkpoint)
    fit_ms = round((time.monotonic() - fit_started) * 1000)
    ports = range(args.first_port, args.first_port + args.per_case * 4)
    stopped = Event()
    packets = Queue()
    lock = Lock()
    with (output / "indexed-events.jsonl").open("w") as evidence, \
         (output / "capture.log").open("wb") as errors, \
         echo_service(stopped), ThreadPoolExecutor(max_workers=3) as pool:
        def save(event):
            with lock:
                evidence.write(json.dumps(event) + "\n")
                evidence.flush()

        capture_command = shlex.join([
            "sudo", "-n", "timeout", "--signal=INT", "150", "tcpdump",
            "-i", CAPTURE_INTERFACE, "--immediate-mode", "-n", "-s", "65535", "-U",
            "-w", "-", "ip and udp port 9000",
        ])
        command = ENDPOINT_SSH + [capture_command]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors) as capture:
            reader = pool.submit(read_packets, capture.stdout, output / "guest-udp.pcap", packets)
            sensor = pool.submit(score_capture, scorer, packets, stopped, run_id, ports, save)
            try:
                for _ in range(50):
                    if b"listening on" in (output / "capture.log").read_bytes():
                        break
                    if reader.done():
                        reader.result()
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Guest tcpdump did not become ready")
                start_ms = now_ms()
                (output / "run.json").write_text(json.dumps({
                    "run_id": run_id, "seed": args.seed, "per_case": args.per_case,
                    "first_port": args.first_port, "checkpoint": args.checkpoint.name,
                    "model_setup_ms": fit_ms, "start_ms": start_ms, "client_id": CLIENT_ID,
                }, indent=2) + "\n")
                endpoint = pool.submit(
                    poll_endpoint, run_id, start_ms, args.per_case * 2, save, time.monotonic() + 140,
                )
                with (output / "trials.jsonl").open("w") as trials:
                    subprocess.run(
                        ENDPOINT_SSH + [f"python3 - {run_id} {args.seed} {args.per_case} {args.first_port} {GUEST_TARGET_IP}"],
                        input=(HERE / "workload.py").read_text(), stdout=trials,
                        text=True, timeout=100, check=True,
                    )
                print("Traffic complete. Waiting for Velociraptor event delivery.", flush=True)
                host_count = endpoint.result()
                print(f"{host_count} Velociraptor findings indexed for {run_id}", flush=True)
            finally:
                capture.terminate()
                capture.wait(timeout=10)
                try:
                    reader.result()
                finally:
                    stopped.set()
            sensor.result()
    print(f"Evidence saved to {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--per-case", type=int, default=12)
    parser.add_argument("--first-port", type=int, default=44000)
    parser.add_argument("--checkpoint", type=Path, default=default_checkpoint())
    parser.add_argument("--output", type=Path, default=LAB / "evaluation")
    arguments = parser.parse_args()
    if not 1 <= arguments.per_case <= 20 or not 1024 <= arguments.first_port <= 65000:
        parser.error("Choose 1–20 trials per case and a first port between 1024 and 65000")
    run(arguments)
