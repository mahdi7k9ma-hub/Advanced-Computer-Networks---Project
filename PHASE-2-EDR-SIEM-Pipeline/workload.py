"""Generate isolated UDP and inert file-marker events on the Ubuntu endpoint."""
import argparse
import json
from pathlib import Path
import random
import socket
import time

MARKER_DIR = Path("/var/tmp/aoc-phase2-markers")
CASES = (
    ("routine", False, False),
    ("network_only", True, False),
    ("endpoint_only", False, True),
    ("dual", True, True),
)


def exercise(sock, destination, network_anomaly, randomizer):
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 254 if network_anomaly else 31)
    sock.settimeout(0.10)
    replies = 0
    repeat = randomizer.randint(2, 5) if network_anomaly else 2
    mode = b"D" if network_anomaly else b"N"
    for _ in range(repeat):
        data = b"AOC2" + mode + randomizer.randbytes(randomizer.randint(19, 110))
        sock.sendto(data, destination)
        if not network_anomaly:
            try:
                reply, _ = sock.recvfrom(1024)
                replies += reply == data
            except TimeoutError:
                pass
            time.sleep(randomizer.uniform(0.001, 0.003))
        else:
            time.sleep(randomizer.uniform(0.00002, 0.00008))
    return repeat, replies


def run(run_id, seed, count, first_port, guest_target):
    destination = (guest_target, 9000)
    randomizer = random.Random(seed)
    MARKER_DIR.mkdir(mode=0o700, exist_ok=True)
    order = list(CASES) * count
    randomizer.shuffle(order)
    for position, (case, net, host) in enumerate(order):
        port = first_port + position
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0", port))
            start_ms = time.time_ns() // 1_000_000
            if host:
                (MARKER_DIR / f"{run_id}-{port}.flag").touch(exist_ok=False)
            sent, replies = exercise(sock, destination, net, randomizer)
        print(json.dumps({
            "run_id": run_id, "source_port": port, "case": case,
            "network_expected": net, "endpoint_expected": host,
            "trial_start_ms": start_ms, "outbound_sent": sent, "replies_received": replies,
        }), flush=True)
        time.sleep(0.58)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("seed", type=int)
    parser.add_argument("count", type=int)
    parser.add_argument("first_port", type=int)
    parser.add_argument("guest_target")
    args = parser.parse_args()
    run(args.run_id, args.seed, args.count, args.first_port, args.guest_target)
