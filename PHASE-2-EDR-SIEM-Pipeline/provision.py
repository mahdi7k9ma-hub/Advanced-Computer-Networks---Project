"""Install the Velociraptor artifact and the Wazuh indexer correlation monitor."""
import json
import secrets

from lab_api import ARTIFACT, CLIENT_ID, HERE, INDEX, MONITOR_NAME, PRIVATE, opensearch, require_endpoint_id, velo

ROLE = "aoc_pipeline"


def setup_index():
    password_path = PRIVATE / "wazuh-writer-password"
    if not password_path.exists():
        password_path.touch(mode=0o600)
        password_path.write_text(secrets.token_hex(24))
    opensearch("PUT", f"/_plugins/_security/api/roles/{ROLE}", {
        "cluster_permissions": ["indices:data/write/bulk"],
        "index_permissions": [{
            "index_patterns": [INDEX], "allowed_actions": ["read", "write"],
        }],
    }, admin=True)
    opensearch("PUT", f"/_plugins/_security/api/internalusers/{ROLE}", {
        "password": password_path.read_text().strip(), "opendistro_security_roles": [ROLE],
    }, admin=True)
    try:
        opensearch("GET", f"/{INDEX}", admin=True)
    except RuntimeError as err:
        if "HTTP 404" not in str(err):
            raise
        properties = {
            field: {"type": "keyword"}
            for field in ("event_id", "correlation_key", "run_id", "endpoint_id", "sensor")
        }
        properties.update({
            "source_port": {"type": "integer"}, "detect": {"type": "byte"},
            "event_ts": {"type": "date", "format": "epoch_millis"},
            "ingest_ts": {"type": "date", "format": "epoch_millis"},
            "details": {"type": "object", "enabled": False},
        })
        opensearch("PUT", f"/{INDEX}", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0},
            "mappings": {"dynamic": "strict", "properties": properties},
        }, admin=True)
    print("Index and restricted writer ready")


def monitor_definition():
    return {
        "type": "monitor", "name": MONITOR_NAME, "monitor_type": "bucket_level_monitor",
        "enabled": True, "schedule": {"period": {"interval": 1, "unit": "MINUTES"}},
        "inputs": [{"search": {"indices": [INDEX], "query": {
            "size": 0,
            "query": {"bool": {"filter": [
                {"term": {"detect": 1}},
                {"range": {"ingest_ts": {"gte": "{{period_end}}||-15m", "lte": "{{period_end}}",
                                         "format": "epoch_millis"}}},
            ]}},
            "aggs": {"episodes": {
                "composite": {"size": 100, "sources": [
                    {"episode": {"terms": {"field": "correlation_key"}}},
                ]},
                "aggs": {
                    "network": {"filter": {"term": {"sensor": "aoc_ids"}}},
                    "endpoint": {"filter": {"term": {"sensor": "velociraptor"}}},
                    "first_seen": {"min": {"field": "event_ts"}},
                    "last_seen": {"max": {"field": "event_ts"}},
                },
            }},
        }}}],
        "triggers": [{"bucket_level_trigger": {
            "name": "Network and endpoint detections within 5 seconds", "severity": "2",
            "condition": {
                "buckets_path": {
                    "network": "network>_count", "endpoint": "endpoint>_count",
                    "first": "first_seen", "last": "last_seen",
                },
                "parent_bucket_path": "episodes",
                "script": {"lang": "painless",
                           "source": "params.network > 0 && params.endpoint > 0 && params.last - params.first <= 5000"},
            },
            "actions": [],
        }}],
    }


def setup_monitor():
    endpoint = "/_plugins/_alerting/monitors"
    existing = opensearch("POST", f"{endpoint}/_search", {
        "query": {"match_phrase": {"monitor.name": MONITOR_NAME}},
    }, admin=True)
    ids = [row["_id"] for row in existing["hits"]["hits"]
           if row["_source"].get("monitor", {}).get("name") == MONITOR_NAME]
    method, path = ("PUT", f"{endpoint}/{ids[0]}") if ids else ("POST", endpoint)
    monitor = opensearch(method, path, monitor_definition(), admin=True)
    (PRIVATE / "monitor-id").write_text(monitor["_id"] + "\n")
    print(f"Native Wazuh indexer monitor ready: {monitor['_id']}")


def setup_velo():
    require_endpoint_id()
    definition = (HERE / "endpoint-marker.yaml").read_text()
    # JSON string quoting is valid for VQL strings.
    artifact = velo(f"SELECT artifact_set(definition={json.dumps(definition)}) AS Applied FROM scope()",
                    operator=True)
    if not artifact or not artifact[0].get("Applied"):
        raise RuntimeError(f"Artifact was not applied: {artifact}")
    label = velo(f"SELECT label(client_id='{CLIENT_ID}', labels='AOC-Phase2', op='set') AS Applied FROM scope()",
                 operator=True)
    monitoring = velo(f"SELECT add_client_monitoring(label='AOC-Phase2', artifact='{ARTIFACT}') AS Applied FROM scope()",
                      operator=True)
    if not label or not label[0].get("Applied") or not monitoring or not monitoring[0].get("Applied"):
        raise RuntimeError(f"Velociraptor setup returned {label}, {monitoring}")
    print("Velociraptor lab client monitoring configured")


if __name__ == "__main__":
    require_endpoint_id()
    setup_index()
    setup_monitor()
    setup_velo()
