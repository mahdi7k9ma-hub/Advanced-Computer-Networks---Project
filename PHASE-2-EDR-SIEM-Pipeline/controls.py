"""Check the real monitor on synthetic positive, time-window, and key-mismatch cases."""
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

from lab_api import INDEX, PRIVATE, event_document, now_ms, opensearch, publish, require_endpoint_id


def main():
    require_endpoint_id()
    run_id = "control-" + uuid4().hex[:8]
    now = now_ms()
    cases = (
        (45100, "aoc_ids", 0), (45100, "velociraptor", 100),
        (45101, "aoc_ids", -8000), (45101, "velociraptor", 0),
        (45102, "aoc_ids", 0), (45103, "velociraptor", 0),
    )
    for port, sensor, offset in cases:
        row = event_document(run_id, port, sensor, now + offset, True, {"fixture": True})
        publish(row)
        if port == 45100 and sensor == "velociraptor":
            publish(row)
    opensearch("POST", f"/{INDEX}/_refresh", admin=True)
    count = opensearch("POST", f"/{INDEX}/_count", {"query": {"term": {"run_id": run_id}}})
    monitor = (PRIVATE / "monitor-id").read_text().strip()
    path = f"/_plugins/_alerting/monitors/{monitor}/_execute?dryrun=true"
    result = opensearch("POST", path, admin=True)
    trigger = next(iter(result["trigger_results"].values()))
    if result.get("error") or trigger.get("error"):
        raise RuntimeError(f"Native monitor error: {result.get('error')} {trigger.get('error')}")
    matched = [bucket["agg_alert_content"] for key, bucket in trigger["agg_result_buckets"].items()
               if key.startswith(run_id + ":")]
    if count["count"] != 6 or len(matched) != 1 or not matched[0]["bucket_keys"][0].endswith(":45100"):
        raise RuntimeError(f"Control failure: {count} {matched}")
    details = {
        "run_id": run_id, "written_documents": 7, "distinct_documents": count["count"],
        "expected_correlations": 1, "matched_buckets": matched,
        "negative_controls": ["same key outside the 5 s window", "different flow keys"],
    }
    monitor_alerts = f"/_plugins/_alerting/monitors/alerts?monitorId={monitor}&size=100"
    for _ in range(25):
        alerts = opensearch("GET", monitor_alerts, admin=True)["alerts"]
        matching = [a for a in alerts if run_id in json.dumps(a.get("agg_alert_content", {}))]
        if matching:
            details["scheduled_alerts"] = matching
            break
        time.sleep(3)
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(details, indent=2) + "\n")
    print(f"Native monitor passed. Evidence written to {output}", flush=True)


if __name__ == "__main__":
    main()
