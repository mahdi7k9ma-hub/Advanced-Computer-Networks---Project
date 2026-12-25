"""Reconcile endpoint trials, indexed sensor events, and actual native SIEM alerts."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import time

from lab_api import INDEX, PRIVATE, opensearch


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def quantile(values, p):
    if not values:
        return None
    samples = sorted(values)
    position = (len(samples) - 1) * p
    lo = int(position)
    hi = min(lo + 1, len(samples) - 1)
    return samples[lo] + (samples[hi] - samples[lo]) * (position - lo)


def latency(values):
    if not values:
        return {"n": 0, "median_ms": None, "p95_ms": None, "min_ms": None, "max_ms": None}
    return {
        "n": len(values), "median_ms": statistics.median(values), "p95_ms": quantile(values, 0.95),
        "min_ms": min(values), "max_ms": max(values),
    }


def classify(target, predictions):
    counts = Counter(zip(map(bool, target), map(bool, predictions), strict=True))
    tn, fp, fn, tp = [counts[entry] for entry in ((False, False), (False, True), (True, False), (True, True))]
    return {
        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "accuracy": (tp + tn) / (tp + tn + fp + fn),
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


def export_run(run, wait_seconds):
    metadata = json.loads((run / "run.json").read_text())
    run_id = metadata["run_id"]
    result = opensearch("POST", f"/{INDEX}/_search", {
        "size": 500, "query": {"term": {"run_id": run_id}},
    })
    indexed = [hit["_source"] for hit in result["hits"]["hits"]]
    groups = {}
    for item in indexed:
        groups.setdefault(item["correlation_key"], {})[item["sensor"]] = item
    expected = set()
    for key, events in groups.items():
        net = events.get("aoc_ids")
        host = events.get("velociraptor")
        if net and host and net["detect"] and host["detect"] and abs(net["event_ts"] - host["event_ts"]) <= 5000:
            expected.add(key)
    monitor = (PRIVATE / "monitor-id").read_text().strip()
    alerts_path = f"/_plugins/_alerting/monitors/alerts?monitorId={monitor}&size=500"
    started = time.monotonic()
    alerts = {}
    while True:
        response = opensearch("GET", alerts_path, admin=True)
        for alert in response["alerts"]:
            for key in alert.get("agg_alert_content", {}).get("bucket_keys", []):
                if key.startswith(run_id + ":"):
                    alerts[key] = alert
        if expected <= alerts.keys() or time.monotonic() - started >= wait_seconds:
            break
        time.sleep(3)
    if expected != set(alerts):
        print(f"Monitor mismatch for {run_id}: expected {expected - alerts.keys()}, extra {alerts.keys() - expected}")
    trial_records = jsonl(run / "trials.jsonl")
    rows = []
    for trial in trial_records:
        port = trial["source_port"]
        key = f"{run_id}:{metadata['client_id']}:{port}"
        pair = groups.get(key, {})
        network = pair.get("aoc_ids")
        host = pair.get("velociraptor")
        record = alerts.get(key)
        rows.append({
            **trial, "network_indexed": network is not None, "network_detected": bool(network and network["detect"]),
            "host_detected": host is not None, "correlated": record is not None,
            "network_ingest_delay_ms": network["ingest_ts"] - network["event_ts"] if network else None,
            "endpoint_ingest_delay_ms": host["ingest_ts"] - host["event_ts"] if host else None,
            "alert_delay_ms": record["start_time"] - trial["trial_start_ms"] if record else None,
            "network_packet_count": network["details"]["packet_count"] if network else None,
            "alert_id": record["id"] if record else None,
        })
    for name, value in (("siem-events.json", indexed), ("siem-alerts.json", list(alerts.values()))):
        (run / name).write_text(json.dumps(value, indent=2) + "\n")
    return metadata, rows, {
        "expected_native_alerts": len(expected), "observed_native_alerts": len(alerts),
        "missing_monitor_groups": sorted(expected - alerts.keys()), "extra_monitor_groups": sorted(alerts.keys() - expected),
        "documents": len(indexed),
    }


def summarize(runs, out):
    rows = [row for run in runs for row in run["trials"]]
    network_target = [row["network_expected"] for row in rows]
    host_target = [row["endpoint_expected"] for row in rows]
    network = [row["network_detected"] for row in rows]
    host = [row["host_detected"] for row in rows]
    union = [n or h for n, h in zip(network, host)]
    correlation = [row["correlated"] for row in rows]
    incident_target = [n or h for n, h in zip(network_target, host_target)]
    dual_target = [n and h for n, h in zip(network_target, host_target)]
    cases = {}
    for case in ("routine", "network_only", "endpoint_only", "dual"):
        subset = [row for row in rows if row["case"] == case]
        cases[case] = {
            "trials": len(subset), "network_alerts": sum(r["network_detected"] for r in subset),
            "endpoint_alerts": sum(r["host_detected"] for r in subset),
            "correlated_alerts": sum(r["correlated"] for r in subset),
        }
    summary = {
        "runs": runs, "trials": len(rows), "cases": cases,
        "network_sensor": classify(network_target, network),
        "endpoint_sensor": classify(host_target, host),
        "any_anomaly": {
            name: classify(incident_target, pred) for name, pred in (
                ("ids", network), ("edr", host), ("union", union), ("correlated", correlation),
            )
        },
        "dual_anomaly": {
            name: classify(dual_target, pred) for name, pred in (
                ("ids", network), ("edr", host), ("union", union), ("correlated", correlation),
            )
        },
        "latency": {
            field: latency([row[field] for row in rows if row[field] is not None])
            for field in ("network_ingest_delay_ms", "endpoint_ingest_delay_ms", "alert_delay_ms")
        },
        "sensor_alerts": sum(network) + sum(host), "union_alerts": sum(union), "correlated_alerts": sum(correlation),
        "network_flows_indexed": sum(row["network_indexed"] for row in rows),
    }
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Measured {len(rows)} trials. Summary in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--wait", type=float, default=75)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    measured = []
    for run_path in args.runs:
        metadata, trials, monitor_counts = export_run(run_path, args.wait)
        measured.append({"metadata": metadata, "trials": trials, "monitor": monitor_counts})
    summarize(measured, args.out)
