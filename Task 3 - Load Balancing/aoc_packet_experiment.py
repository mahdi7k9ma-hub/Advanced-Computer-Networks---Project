"""Create packet-only UDP captures and measure AOC-IDS accuracy after packet sharding."""

import argparse
import csv
import ipaddress
import json
import random
import struct
from collections import defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import MinMaxScaler

from aoc_shards import prepare_detector, score_rows
from evaluate_aoc_pytorch import REPO, ROOT, TEST_DATA


PCAP_HEADER = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
PCAP_RECORD = struct.Struct("<IIII")
ETHERNET_IPV4 = bytes.fromhex("0200000000020200000000010800")
REVERSE_ETHERNET_IPV4 = ETHERNET_IPV4[6:12] + ETHERNET_IPV4[:6] + ETHERNET_IPV4[12:]
SERVICE_PORT = 9000
EPOCH_US = 1_760_000_000_000_000


def udp_frame(source, destination, sport, dport, ttl, payload_size):
    udp_length = 8 + payload_size
    ip_length = 20 + udp_length
    ip_header = struct.pack("!BBHHHBBH4s4s", 0x45, 0, ip_length, 0, 0, ttl, 17, 0, source, destination)
    checksum = sum(struct.unpack("!10H", ip_header))
    checksum = (checksum >> 16) + (checksum & 0xFFFF)
    checksum = (~((checksum >> 16) + checksum)) & 0xFFFF
    ip_header = ip_header[:10] + struct.pack("!H", checksum) + ip_header[12:]
    udp_header = struct.pack("!HHHH", sport, dport, udp_length, 0)
    ethernet_header = REVERSE_ETHERNET_IPV4 if sport == SERVICE_PORT else ETHERNET_IPV4
    return (ethernet_header + ip_header + udp_header + bytes(payload_size)).ljust(60, b"\x00")


def synthetic_traffic(flow_count, positive_count, seed):
    randomizer = random.Random(seed)
    labels = [((index + 1) * positive_count) // flow_count - (index * positive_count) // flow_count
              for index in range(flow_count)]
    randomizer.shuffle(labels)
    packets = []
    truth = {}
    for index, label in enumerate(labels):
        client = bytes((192, 0, 2, randomizer.randint(1, 30)))
        server = bytes((198, 51, 100, randomizer.randint(1, 8)))
        client_port = 40000 + index
        truth[client, client_port, server, SERVICE_PORT] = label
        start = EPOCH_US + index * 2300 + randomizer.randrange(2300)

        # Positive labels model short unanswered UDP bursts using zero-filled payloads.
        if label == 1:
            directions = [0] * randomizer.randint(2, 5)
            gap = randomizer.randint(3, 40)
            client_ttl = randomizer.choices((31, 64, 254), (2, 3, 95))[0]
        else:
            directions = [0, 1, 0, 1] if randomizer.random() < 0.9 else [0, 0]
            gap = randomizer.randint(300, 2500)
            if randomizer.random() < 0.08:
                gap *= 20
            client_ttl = randomizer.choices((31, 64, 254), (75, 5, 20))[0]
        for offset, reverse in enumerate(directions):
            if reverse:
                frame = udp_frame(server, client, SERVICE_PORT, client_port, 29, randomizer.randint(30, 160))
            else:
                frame = udp_frame(client, server, client_port, SERVICE_PORT, client_ttl, randomizer.randint(24, 120))
            packets.append((start + offset * gap, frame))
    return sorted(packets), truth


def write_capture(path, packets):
    with path.open("wb") as stream:
        stream.write(PCAP_HEADER)
        for timestamp, frame in packets:
            seconds, micros = divmod(timestamp, 1_000_000)
            stream.write(PCAP_RECORD.pack(seconds, micros, len(frame), len(frame)))
            stream.write(frame)


def read_capture(path):
    with path.open("rb") as stream:
        if stream.read(len(PCAP_HEADER)) != PCAP_HEADER:
            raise ValueError(f"Unexpected PCAP header in {path}")
        while record := stream.read(PCAP_RECORD.size):
            seconds, micros, captured_size, original_size = PCAP_RECORD.unpack(record)
            frame = stream.read(captured_size)
            if len(frame) != captured_size or original_size != captured_size:
                raise ValueError(f"Truncated packet in {path}")
            yield seconds * 1_000_000 + micros, frame


def decode_packet(frame):
    if len(frame) < 42 or frame[12:15] != b"\x08\x00\x45" or frame[23] != 17:
        raise ValueError("Expected an Ethernet frame with IPv4 and UDP")
    src, dst = frame[26:30], frame[30:34]
    sport, dport = struct.unpack_from("!HH", frame, 34)
    ip_length, = struct.unpack_from("!H", frame, 16)
    # Preserve request/reply orientation even if the shard only contains a reply.
    reverse = sport == SERVICE_PORT
    key = (dst, dport, src, sport) if reverse else (src, sport, dst, dport)
    return key, int(reverse), ip_length, frame[22]


def direction_stats(packets, prefix):
    times = np.array([timestamp for timestamp, _, _ in packets], dtype=np.int64)
    gaps = np.diff(times) / 1_000
    byte_count = sum(size for _, size, _ in packets)
    duration = (times[-1] - times[0]) / 1_000_000 if len(times) > 1 else 0
    return {
        f"{prefix}pkts": len(packets),
        f"{prefix}bytes": byte_count,
        f"{prefix}ttl": packets[0][2] if packets else 0,
        f"{prefix}mean": byte_count / len(packets) if packets else 0,
        f"{prefix}inpkt": gaps.mean() if len(gaps) else 0,
        f"{prefix}jit": gaps.std() if len(gaps) else 0,
        f"{prefix}load": 8 * (byte_count - packets[-1][1]) / duration if duration else 0,
    }


def extract_flows(path):
    flows = {}
    for timestamp, frame in read_capture(path):
        key, direction, ip_length, ttl = decode_packet(frame)
        flows.setdefault(key, ([], []))[direction].append((timestamp, ip_length, ttl))

    records = {}
    recent = deque(maxlen=100)
    for key, (outbound, inbound) in flows.items():
        source, sport, destination, dport = key
        combined = outbound + inbound
        timestamps = [timestamp for timestamp, _, _ in combined]
        duration = (max(timestamps) - min(timestamps)) / 1_000_000
        both_directions = bool(outbound and inbound)
        row = direction_stats(outbound, "s") | direction_stats(inbound, "d")
        row.update({
            "dur": duration,
            "rate": (len(combined) - 1) / duration if duration else 0,
            "proto_udp": 1,
            "service_-": 1,
            "state_CON" if both_directions else "state_INT": 1,
            "ct_state_ttl": 2 if row["sttl"] >= 128 and row["dttl"] == 0 else 0,
        })
        recent.append(key)
        row.update({
            "ct_dst_ltm": sum(dst == destination for _, _, dst, _ in recent),
            "ct_src_ltm": sum(src == source for src, _, _, _ in recent),
            "ct_src_dport_ltm": sum((src, port) == (source, dport) for src, _, _, port in recent),
            "ct_dst_sport_ltm": sum((dst, port) == (destination, sport) for _, port, dst, _ in recent),
            "ct_dst_src_ltm": sum((dst, src) == (destination, source) for src, _, dst, _ in recent),
            "ct_srv_src": sum(src == source for src, _, _, _ in recent),
            "ct_srv_dst": sum(dst == destination for _, _, dst, _ in recent),
        })
        records[key] = (len(combined), row)
    return records


def split_packets(packets, method, count):
    shards = [[] for _ in range(count)]
    for index, packet in enumerate(packets):
        if method == "time":
            shard = index * count // len(packets)
        elif method == "round_robin":
            shard = index % count
        else:
            key, _, _, _ = decode_packet(packet[1])
            shard = key[1] % count
        shards[shard].append(packet)
    return shards


def run_case(paths, truth, scaler, columns, model, decision):
    packets_seen = defaultdict(int)
    fragments_seen = defaultdict(int)
    positive_packets = defaultdict(int)
    packet_counts = []
    for path in paths:
        records = extract_flows(path)
        if not records:
            packet_counts.append(0)
            continue
        rows = pd.DataFrame([row for _, row in records.values()]).reindex(columns=columns).fillna(0.0)
        features = torch.as_tensor(scaler.transform(rows), dtype=torch.float32)
        predictions = score_rows(features, model, decision).tolist()
        packet_counts.append(sum(count for count, _ in records.values()))
        for (key, (count, _)), prediction in zip(records.items(), predictions, strict=True):
            fragments_seen[key] += 1
            packets_seen[key] += count
            positive_packets[key] += count * prediction
    if packets_seen.keys() != truth.keys():
        raise ValueError("The set of reconstructed flows differs from the labeled flow set")
    # Resolve fragment predictions with one packet-weighted vote per labeled flow.
    predictions = np.array([2 * positive_packets[key] >= packets_seen[key] for key in truth])
    actual = np.array(list(truth.values()), dtype=bool)
    tn, fp, fn, tp = np.bincount(2 * actual.astype(int) + predictions, minlength=4).tolist()
    result = {
        "packets_per_shard": packet_counts,
        "reconstructed_rows": sum(fragments_seen.values()),
        "fragmented_original_flows": sum(count > 1 for count in fragments_seen.values()),
        "vote_ties": sum(2 * positive_packets[key] == packets_seen[key] for key in truth),
        "correct_flows": tn + tp,
        "accuracy_percent": 100 * (tn + tp) / len(truth),
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }
    return result, predictions, dict(packets_seen)


def experiment(output, checkpoint, flow_count, positive_count, seed):
    output.mkdir(parents=True)
    full_capture = output / "full.pcap"
    packets, truth = synthetic_traffic(flow_count, positive_count, seed)
    write_capture(full_capture, packets)
    packets = list(read_capture(full_capture))
    with (output / "flow_labels.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("source_ip", "source_port", "destination_ip", "destination_port", "label"))
        for (src, sport, dst, dport), label in truth.items():
            writer.writerow((ipaddress.IPv4Address(src), sport, ipaddress.IPv4Address(dst), dport, label))

    test_file, label_column = TEST_DATA["unsw"]
    reference = pd.read_csv(REPO / test_file).drop(columns=label_column)
    scaler = MinMaxScaler().fit(reference)
    torch.set_num_threads(2)
    detector, model = prepare_detector(checkpoint)
    if detector["dataset"] != "unsw" or len(reference.columns) != detector["input_dim"]:
        raise ValueError("This experiment requires an UNSW-NB15 checkpoint")

    def classify(paths):
        return run_case(paths, truth, scaler, reference.columns, model, detector["decision"])

    baseline, expected_predictions, expected_packets = classify([full_capture])
    cases = {"full": baseline}
    for method, count in (("time", 2), ("time", 4), ("round_robin", 2), ("round_robin", 4), ("flow", 4)):
        name = f"{method}_{count}"
        paths = []
        for index, shard in enumerate(split_packets(packets, method, count)):
            path = output / f"{name}_part_{index + 1}.pcap"
            write_capture(path, shard)
            paths.append(path)
        result, predictions, packet_counts = classify(paths)
        if packet_counts != expected_packets:
            raise ValueError(f"Packet counts per flow changed after {name} splitting")
        reassembled = sorted(packet for path in paths for packet in read_capture(path))
        if reassembled != packets:
            raise ValueError(f"Reassembled packet records differ from the original for {name}")
        result["changed_flow_predictions"] = int(np.count_nonzero(predictions != expected_predictions))
        result["accuracy_change_percentage_points"] = result["accuracy_percent"] - baseline["accuracy_percent"]
        cases[name] = result
        if name == "round_robin_4":
            with TemporaryDirectory(prefix="aoc_reassembled_") as temp:
                reassembled_capture = Path(temp) / "reassembled.pcap"
                write_capture(reassembled_capture, reassembled)
                restored, restored_predictions, _ = classify([reassembled_capture])
            if not np.array_equal(restored_predictions, expected_predictions):
                raise ValueError("Reassembled capture did not reproduce the baseline predictions")
            restored.update(changed_flow_predictions=0, accuracy_change_percentage_points=0.0)
            cases["round_robin_4_reassembled"] = restored

    report = {
        "generator_seed": seed,
        "checkpoint_seed": detector["seed"],
        "packets": len(packets),
        "flows": len(truth),
        "positive_flows": sum(truth.values()),
        "labels": {"0": "synthetic reference traffic", "1": "synthetic short unanswered UDP burst"},
        "feature_extraction": "Approximate UDP flow and recent-flow features in repository UNSW column order. "
                              "Unavailable fields are zero-filled. Each shard has its own recent-flow history.",
        "scaling": "The same scaler fitted to the repository UNSW test features is used for every case.",
        "aggregation": "One packet-weighted vote per original flow. Ties favor the positive label.",
        "confusion_matrix_order": [["true negative", "false positive"], ["false negative", "true positive"]],
        "cases": cases,
    }
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{len(packets):,} packets in {len(truth):,} labeled flows")
    for name, result in cases.items():
        print(f"{name:<25} {result['accuracy_percent']:6.2f}% accuracy  "
              f"({result.get('accuracy_change_percentage_points', 0):+.2f} pp), "
              f"{result['fragmented_original_flows']:,} fragmented flows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for captures and results")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--flows", type=int, default=2400)
    parser.add_argument("--positive-fraction", type=float, default=0.5,
                        help="Fraction of flows labeled as synthetic positive traffic")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    if not 2 <= args.flows <= 25_536:
        parser.error("--flows must be between 2 and 25536")
    if not 0 < args.positive_fraction < 1:
        parser.error("--positive-fraction must be between 0 and 1")
    positive_count = round(args.flows * args.positive_fraction)
    if not 0 < positive_count < args.flows:
        parser.error("--positive-fraction must produce at least one flow of each class")
    checkpoint = args.checkpoint
    if checkpoint is None:
        checkpoints = sorted(ROOT.glob("2026*_unsw/seed_*_latest.pt"))
        if len(checkpoints) != 1:
            parser.error("provide --checkpoint to select an UNSW-NB15 checkpoint")
        checkpoint = checkpoints[0]
    experiment(args.output, checkpoint, args.flows, positive_count, args.seed)


if __name__ == "__main__":
    main()
