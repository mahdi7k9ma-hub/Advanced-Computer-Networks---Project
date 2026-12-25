#!/usr/bin/env bash
# Run with sudo after the single-node Wazuh stack and Velociraptor server are installed.
set -Eeuo pipefail

if (( EUID != 0 )) || [[ -z "${SUDO_USER:-}" || "$SUDO_USER" == root ]]; then
  printf '%s\n' 'Run this script with sudo from the account that will operate the lab.' >&2
  exit 2
fi
owner=$SUDO_USER
owner_home=$(getent passwd "$owner" | cut -d: -f6)
lab=${1:-"$owner_home/aoc-phase2"}
private="$lab/integration"
stack="$lab/wazuh-docker/single-node"
umask 077
cd "$stack"

if ! docker compose config --format json | jq -e '
  [.services["wazuh.indexer"].ports[]? | select((.published | tostring) == "9200")] |
  length == 1 and .[0].host_ip == "127.0.0.1" and .[0].target == 9200
' >/dev/null; then
  printf '%s\n' 'Publish Wazuh indexer port 9200 on 127.0.0.1. See SETUP.md.' >&2
  exit 1
fi

install -d -m 700 -o "$owner" "$private"
awk '/^WAZUH_INDEXER_ADMIN_PASSWORD=/{sub(/^[^=]*=/, ""); print; exit}' \
  config/credentials/indexer.env > "$private/wazuh-admin-password"
test -s "$private/wazuh-admin-password"
chmod 600 "$private/wazuh-admin-password"
chown "$owner" "$private/wazuh-admin-password"
install -m 600 -o "$owner" config/root-ca/certs/root-ca.pem "$private/wazuh-ca.pem"

temporary=$(mktemp -d /var/tmp/aoc-velociraptor-api.XXXXXX)
chown velociraptor:velociraptor "$temporary"
cleanup() {
  for identity in operator reader; do
    if [[ -e "$temporary/$identity.yaml" ]]; then unlink "$temporary/$identity.yaml"; fi
  done
  rmdir "$temporary"
}
trap cleanup EXIT

created_profile=false
for identity in operator reader; do
  if [[ -s "$private/velo-$identity.yaml" ]]; then continue; fi
  case "$identity" in
    operator) roles=administrator,api ;;
    reader) roles=reader,api ;;
  esac
  runuser -u velociraptor -- /usr/local/bin/velociraptor \
    --config /etc/velociraptor/server.config.yaml config api_client \
    --name "aoc-phase2-$identity" --role "$roles" "$temporary/$identity.yaml"
  install -m 600 -o "$owner" "$temporary/$identity.yaml" "$private/velo-$identity.yaml"
  created_profile=true
done
if "$created_profile"; then systemctl restart velociraptor_server.service; fi
systemctl is-active velociraptor_server.service
printf 'Local API credentials are ready in %s\n' "$private"
