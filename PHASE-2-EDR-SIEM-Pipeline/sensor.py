"""Live IPv4 UDP scoring using the existing Phase 1 flow features and AOC weights."""
from collections import defaultdict, deque
from queue import Empty
import socket
import struct
import time

from aoc_runtime import PCAP_RECORD, decode_packet, describe_flow
from lab_api import event_document, now_ms, publish

IDLE_SECONDS = 0.25
CAPTURE_HEADER = struct.Struct("<IHHIIII")


def read_packets(stream, destination, packets):
    """Preserve packet records and send byte-complete Ethernet frames to the scorer."""
    with destination.open("wb") as saved:
        header = stream.read(CAPTURE_HEADER.size)
        if len(header) != CAPTURE_HEADER.size:
            raise RuntimeError("The live capture did not produce a PCAP header")
        magic, major, minor, _, _, _, link_type = CAPTURE_HEADER.unpack(header)
        if (magic, major, minor, link_type) != (0xA1B2C3D4, 2, 4, 1):
            raise RuntimeError("Expected microsecond little-endian Ethernet PCAP")
        saved.write(header)
        while record := stream.read(PCAP_RECORD.size):
            if len(record) != PCAP_RECORD.size:
                raise RuntimeError("Incomplete PCAP record header")
            seconds, micros, captured, original = PCAP_RECORD.unpack(record)
            frame = stream.read(captured)
            if len(frame) != captured or captured != original:
                raise RuntimeError("Incomplete PCAP packet")
            saved.write(record + frame)
            packets.put((seconds * 1_000_000 + micros, frame, time.monotonic()))


def score_capture(scorer, packets, stopped, run_id, port_range, write_evidence):
    flows = {}
    recent = deque(maxlen=100)
    seen = defaultdict(int)
    while not stopped.is_set() or not packets.empty() or flows:
        try:
            timestamp, frame, received = packets.get(timeout=0.05)
        except Empty:
            pass
        else:
            key, direction, length, ttl = decode_packet(frame)
            if key[1] in port_range:
                entry = flows.setdefault(key, {"directions": ([], []), "last": received})
                entry["directions"][direction].append((timestamp, length, ttl))
                entry["last"] = received
        now = time.monotonic()
        # Drain packet bursts before closing flows so the model sees both directions.
        if not packets.empty():
            continue
        ready = [key for key, entry in flows.items() if now - entry["last"] >= IDLE_SECONDS]
        for key in ready:
            directions = flows.pop(key)["directions"]
            seen[key] += 1
            if seen[key] != 1:
                raise RuntimeError(f"Trial reused a flow key after idle expiry: {key[1]}")
            packet_count, row = describe_flow(key, *directions, recent)
            alert, = scorer.scores([row])
            event = event_document(
                run_id, key[1], "aoc_ids",
                min(item[0] for direction in directions for item in direction) // 1000,
                alert,
                {
                    "source_ip": socket.inet_ntoa(key[0]), "destination_ip": socket.inet_ntoa(key[2]),
                    "destination_port": key[3], "packet_count": packet_count,
                    "outbound_packets": int(row["spkts"]), "inbound_packets": int(row["dpkts"]),
                    "src_ttl": int(row["sttl"]), "duration_s": row["dur"],
                },
            )
            publish(event)
            write_evidence({**event, "index_ack_ms": now_ms()})
