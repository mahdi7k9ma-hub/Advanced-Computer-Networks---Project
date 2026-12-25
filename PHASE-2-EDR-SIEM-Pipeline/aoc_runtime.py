"""The Phase 1 UDP feature and checkpoint-scoring routines used by Phase 2.

The academic implementation and its CSVs are obtained separately at the pinned
upstream revision with the evaluation patch applied.
"""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import struct

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler
import torch
import torch.nn.functional as F

from lab_api import HERE, LAB

DETECTOR_FORMAT = "aoc-phase2-detector-v1"
SERVICE_PORT = 9000
PCAP_RECORD = struct.Struct("<IIII")


def upstream_path():
    default = LAB / "vendor" / "AOC-IDS"
    sibling = HERE.parent / "AOC-IDS"
    if not default.exists() and (sibling / "utils.py").is_file():
        default = sibling
    return Path(os.environ.get("AOC_UPSTREAM_DIR", default)).expanduser()


def default_checkpoint():
    bundled = HERE / "model" / "unsw-seed-5009-inference.pt"
    return Path(os.environ.get("AOC_CHECKPOINT", bundled)).expanduser()


def upstream_utils(path):
    if not (path / "utils.py").is_file():
        raise FileNotFoundError(f"AOC-IDS sources missing at {path}. Run prepare-model.sh.")
    spec = spec_from_file_location("aoc_upstream_utils", path / "utils.py")
    implementation = module_from_spec(spec)
    spec.loader.exec_module(implementation)
    if not all(hasattr(implementation, name) for name in ("fit_decision_model", "predict_labels")):
        raise RuntimeError(f"The AOC-IDS evaluation patch is missing at {path}. Run prepare-model.sh.")
    return implementation


def load_checkpoint(path):
    if not path.is_file():
        raise FileNotFoundError(f"AOC-IDS model missing at {path}. See SETUP.md.")
    rng_types = [np._core.multiarray._reconstruct, np.ndarray, np.dtype, np.dtypes.UInt32DType]
    with torch.serialization.safe_globals(rng_types):
        return torch.load(path, map_location="cpu", weights_only=True)


@torch.inference_mode()
def fit_detector(state, upstream, implementation):
    if state["dataset"] != "unsw" or state["remaining_x"].shape[0]:
        raise ValueError("Export requires a completed UNSW training checkpoint")
    train_csv = upstream / "UNSW_pre_data" / "UNSWTrain.csv"
    reference = pd.read_csv(train_csv).drop(columns="label")
    scaler = MinMaxScaler().fit(reference)

    model = implementation.AE(state["input_dim"])
    model.load_state_dict(state["model_state_dict"])
    model.eval()
    normal = state["initial_x"][state["initial_y"] == 0]
    encoded, decoded = model(normal)
    centroids = [F.normalize(layer, p=2, dim=1).mean(dim=0) for layer in (encoded, decoded)]
    with np.errstate(divide="ignore", invalid="ignore"):
        decision = implementation.fit_decision_model(
            *centroids, state["expanded_x"], state["expanded_detection_y"], model,
        )
    return {
        "format": DETECTOR_FORMAT,
        "seed": state["seed"],
        "input_dim": state["input_dim"],
        "weights": model.state_dict(),
        "decision": decision,
        "feature_columns": reference.columns.tolist(),
        "scaler_min": torch.from_numpy(scaler.min_),
        "scaler_scale": torch.from_numpy(scaler.scale_),
    }


class FlowScorer:
    def __init__(self, checkpoint):
        upstream = upstream_path()
        self.implementation = upstream_utils(upstream)
        detector = load_checkpoint(checkpoint)
        if detector.get("format") != DETECTOR_FORMAT:
            detector = fit_detector(detector, upstream, self.implementation)

        self.columns = detector["feature_columns"]
        self.scaler = MinMaxScaler()
        self.scaler.min_ = detector["scaler_min"].numpy()
        self.scaler.scale_ = detector["scaler_scale"].numpy()
        self.scaler.n_features_in_ = len(self.columns)
        self.scaler.feature_names_in_ = np.asarray(self.columns, dtype=object)
        self.model = self.implementation.AE(detector["input_dim"])
        self.model.load_state_dict(detector["weights"])
        self.model.eval()
        self.decision = detector["decision"]

    @torch.inference_mode()
    def scores(self, rows):
        table = pd.DataFrame(rows).reindex(columns=self.columns).fillna(0.0)
        features = torch.as_tensor(self.scaler.transform(table), dtype=torch.float32)
        return torch.cat([
            self.implementation.predict_labels(batch, self.model, self.decision)[2]
            for batch in features.split(1024)
        ]).tolist()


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


def describe_flow(key, outbound, inbound, recent):
    """Build the Phase 1 feature row for a complete observed flow."""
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
    return len(combined), row
