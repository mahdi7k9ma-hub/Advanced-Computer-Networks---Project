# Set up the Phase 2 lab

The commands below start with a checkout containing only `phase2/`. Run commands on the Ubuntu host unless the section says **endpoint**. The setup uses a disposable Ubuntu guest with QEMU user-mode networking. The guest sees host services at `10.0.2.2`, and the host reaches guest SSH at `127.0.0.1:2222`.

## 1. Install host packages and the CPU runtime

The reference host uses Ubuntu 26.04 x86-64, Python 3.14, and about 16 GiB RAM. Allow at least 50 GB for the Wazuh containers and their data, plus space for the Ubuntu guest and Python environment. [Wazuh Docker sizing](https://documentation.wazuh.com/current/deployment-options/docker/wazuh-container.html)

```bash
sudo apt update
sudo apt install git curl jq gpgv openssh-client python3.14 python3.14-venv \
  docker.io docker-compose-v2 qemu-system-x86 qemu-utils cloud-image-utils \
  ubuntu-cloudimage-keyring fonts-dejavu-core
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
sysctl vm.max_map_count
```

Wazuh requires `vm.max_map_count` of at least `262144`. If your value is lower, run `sudo sysctl -w vm.max_map_count=262144` before starting Wazuh. The official guide shows how to persist that setting. [Wazuh host requirements](https://documentation.wazuh.com/current/deployment-options/docker/wazuh-container.html)

From inside the checked-out `phase2/` directory, set the paths and addresses. Keep these variables in the same shell for the remaining steps.

```bash
export AOC_PHASE2_SRC="$PWD"
export AOC_LAB_DIR="$HOME/aoc-phase2"
export AOC_HOST_LISTEN_IP=127.0.0.1
export AOC_GUEST_TARGET_IP=10.0.2.2
export AOC_SSH_PORT=2222
bash "$AOC_PHASE2_SRC/prepare-model.sh"
export AOC_PYTHON="$AOC_LAB_DIR/venv/bin/python"
```

The script verifies the bundled detector, downloads the pinned AOC-IDS `utils.py`, applies the included evaluation patch, and installs the CPU runtime from the PyTorch package index. The lab versions are pinned in [requirements.txt](requirements.txt) and [prepare-model.sh](prepare-model.sh). [AOC-IDS upstream](https://github.com/xinchen930/AOC-IDS) · [PyTorch CPU install](https://pytorch.org/get-started/previous-versions/#v2141)

## 2. Start Wazuh 5.0.0

Run this section once for a fresh single-node deployment. It exposes the dashboard and indexer only on the host loopback interface.

```bash
cd "$AOC_LAB_DIR"
git clone --branch v5.0.0 --depth 1 https://github.com/wazuh/wazuh-docker.git
cd wazuh-docker/single-node
cp "$AOC_PHASE2_SRC/wazuh-certificates.yml" config.yml
cp "$AOC_PHASE2_SRC/wazuh-compose.override.yml" docker-compose.override.yml

curl -fsSLo wazuh-certs-tool.sh \
  https://packages.wazuh.com/production/5.x/installation-assistant/wazuh-certs-tool-5.0.0.sh
sudo bash ../tools/utils/deployment/certificates-conf.sh \
  --agent-san 127.0.0.1 --cert --copy --priv
sudo bash ../tools/utils/deployment/credentials-conf.sh

sudo docker compose config --quiet
sudo docker compose up -d --wait --wait-timeout 360
sudo docker compose ps
```

Wait for the manager, indexer, and dashboard to report healthy. The dashboard is at `https://127.0.0.1:8443`. Use the `admin` username. Step 5 copies the generated password to your private lab directory. The local dashboard certificate is signed by the Wazuh lab CA. [Wazuh Docker deployment](https://documentation.wazuh.com/current/deployment-options/docker/wazuh-container.html)

If you already operate a Wazuh 5.0.0 single-node stack, use its existing stack and configure the indexer to publish port 9200 on `127.0.0.1`. The setup script expects the stack at `$AOC_LAB_DIR/wazuh-docker/single-node`. The Phase 2 adapters write directly to the Wazuh-managed indexer. A Wazuh endpoint agent is optional for standard host telemetry. [Wazuh Linux agent installation](https://documentation.wazuh.com/current/installation-guide/wazuh-agent/wazuh-agent-package-linux.html)

## 3. Create and prepare the Ubuntu endpoint

Check that your user can access `/dev/kvm`. On an Ubuntu host using the `kvm` group, you can add your account with `sudo usermod -aG kvm "$USER"` and sign out and back in. Hardware virtualization must be enabled. [Ubuntu virtualization guide](https://ubuntu.com/server/docs/how-to/virtualisation/libvirt/)

```bash
bash "$AOC_PHASE2_SRC/start-endpoint.sh"

phase2_ssh=(-p "$AOC_SSH_PORT" -i "$AOC_LAB_DIR/endpoint-ssh"
  -o "UserKnownHostsFile=$AOC_LAB_DIR/endpoint-local-known-hosts")
ssh "${phase2_ssh[@]}" ubuntu@127.0.0.1 \
  'cloud-init status --wait && sudo -n apt-get update && sudo -n apt-get install -y tcpdump curl nftables'
ssh "${phase2_ssh[@]}" ubuntu@127.0.0.1 'hostname; ip -br -4 addr show scope global'
```

The script downloads and verifies Canonical’s signed Ubuntu 24.04 minimal image, creates a local guest disk, and provisions a dedicated SSH key. First boot can take a minute. Accept the new SSH host key for your own newly created VM. The default capture interface is `ens3`. If your guest displays a different interface name, set `AOC_CAPTURE_INTERFACE` to that value. [Canonical public images documentation](https://documentation.ubuntu.com/public-images/) · [QEMU networking](https://www.qemu.org/docs/master/system/devices/net.html)

You can use an existing disposable Ubuntu endpoint if it has SSH key authentication and can reach the Velociraptor frontend and UDP listener on a private lab network. Set `AOC_SSH_HOST`, `AOC_SSH_PORT`, `AOC_SSH_USER`, `AOC_SSH_KEY`, and `AOC_SSH_KNOWN_HOSTS` to the guest access settings. Set `AOC_HOST_LISTEN_IP` to the host interface address and `AOC_GUEST_TARGET_IP` to the address the endpoint uses to reach that interface. The capture requires non-interactive sudo for `tcpdump` on the test guest. The optional response test also requires guest-local sudo for its rollback timer and firewall checks.

## 4. Install Velociraptor server and client

Download the two official release builds on the host. The server build targets Ubuntu 26.04, and the static client build runs on Ubuntu 24.04. Continue once both checksum checks print `OK`. [Velociraptor downloads](https://docs.velociraptor.app/downloads/)

```bash
install -d -m 700 "$AOC_LAB_DIR/velociraptor-build"
cd "$AOC_LAB_DIR/velociraptor-build"
umask 077
velo_release=https://github.com/Velocidex/velociraptor/releases/download/v0.77.6
curl -fsSLo server.gz "$velo_release/velociraptor-v0.77.6-linux-amd64.gz"
curl -fsSLo client.gz "$velo_release/velociraptor-v0.77.6-linux-amd64-musl.gz"
sha256sum -c <<'HASHES'
6ee4889530aa4fff2d333e6908d0fa67b72c40f6a95782d4d7721dd25c3fea49  server.gz
468ad9e708e30155d3616d02ab50d9e5031d2b28b42cf6c456cc6761b43fbf5d  client.gz
HASHES
gzip -dc server.gz > velociraptor
gzip -dc client.gz > velociraptor-client
chmod 700 velociraptor velociraptor-client
./velociraptor config generate -i
```

In the wizard, choose **Self Signed SSL**, use `10.0.2.2` as the frontend hostname, set the frontend to port `8000` and the GUI to port `8889`, create a GUI admin account, and save `server.config.yaml`. Open the generated file and check these settings. The frontend hostname should match `AOC_GUEST_TARGET_IP`. The frontend bind address should match `AOC_HOST_LISTEN_IP`. Keep the GUI and API bound to `127.0.0.1` and ensure `API.hostname` is `127.0.0.1` so generated API credentials connect locally. The API port is `8001`.

For the Debian service, use `/var/lib/velociraptor` for both `Datastore.location` and `Datastore.filestore_directory`. Set `Logging.output_directory` to `/var/lib/velociraptor/logs`. The service can then write the logs beneath its datastore. [Velociraptor server quickstart](https://docs.velociraptor.app/docs/deployment/quickstart/) · [API setup](https://docs.velociraptor.app/docs/server_automation/server_api/)

```bash
./velociraptor debian server --config server.config.yaml --output "$PWD"
sudo apt install ./velociraptor-server-0.77.6.amd64.deb
systemctl is-active velociraptor_server

sudo -u velociraptor /usr/local/bin/velociraptor \
  --config /etc/velociraptor/server.config.yaml config client > client.config.yaml
./velociraptor debian client --config client.config.yaml \
  --binary "$PWD/velociraptor-client" --output "$PWD"

scp -P "$AOC_SSH_PORT" -i "$AOC_LAB_DIR/endpoint-ssh" \
  -o "UserKnownHostsFile=$AOC_LAB_DIR/endpoint-local-known-hosts" \
  velociraptor_client_0.77.6_amd64.deb ubuntu@127.0.0.1:/tmp/
ssh "${phase2_ssh[@]}" ubuntu@127.0.0.1 \
  'sudo -n dpkg -i /tmp/velociraptor_client_0.77.6_amd64.deb && systemctl is-active velociraptor_client'
```

Open `https://127.0.0.1:8889` on the host, log in with the GUI account from the wizard, and check that the endpoint appears under **Search Clients**. Copy its client ID starting with `C.`. The server package and its YAML contain private key material and belong in the private lab directory. [Velociraptor Linux client deployment](https://docs.velociraptor.app/docs/deployment/clients/)

## 5. Provision and run Phase 2

```bash
cd "$AOC_PHASE2_SRC"
sudo bash prepare-host.sh "$AOC_LAB_DIR"
export AOC_ENDPOINT_ID='REPLACE_WITH_THE_ENROLLED_CLIENT_ID'
"$AOC_PYTHON" provision.py
"$AOC_PYTHON" check_lab.py
```

`prepare-host.sh` creates local Wazuh and Velociraptor API credentials. Wazuh’s dashboard password is in `$AOC_LAB_DIR/integration/wazuh-admin-password`. The Wazuh writer created by `provision.py` is scoped to the lab index. Velociraptor uses separate reader and operator credentials. `check_lab.py` waits for a real harmless endpoint marker to reach Velociraptor and verifies the Wazuh index before you run the [trial commands](README.md#run-the-experiment).

In Wazuh **Discover**, create or select a data view named `aoc-phase2-events` with `event_ts` as its time field. Select the time range for your run. In **Alerting → Alerts**, filter for **AOC Phase 2 network and endpoint correlation**. Velociraptor’s **Client Monitoring** view shows `Custom.AOC.EndpointMarker`. [OpenSearch data views](https://docs.opensearch.org/latest/dashboards/management/index-patterns/) · [Wazuh correlation](https://documentation.wazuh.com/current/user-manual/data-analysis/detection-workflow.html)

For the supervised response test, choose a newly persisted alert ID for the enrolled disposable endpoint and run this outside a measurement run. It measures failed and restored access, and uses a guest-local recovery timer.

```bash
"$AOC_PYTHON" test_response.py --alert-id YOUR_ALERT_ID \
  --out "$AOC_LAB_DIR/evaluation/response.json"
```

To stop the local test guest when finished, run `ssh "${phase2_ssh[@]}" ubuntu@127.0.0.1 'sudo -n poweroff'`. The VM disk remains in the lab directory for later runs.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Wazuh dashboard or indexer is unreachable | Run `sudo docker compose ps` in the single-node stack directory. Confirm the dashboard listens on 8443, the indexer on 9200, and both are bound to loopback. |
| Velociraptor client is missing | Check the guest service, frontend hostname and bind address, and the API/client connection addresses. A QEMU guest reaches the host through `10.0.2.2`. |
| Endpoint preflight times out | Check the selected client ID, the SSH endpoint’s hostname, the label-specific `Custom.AOC.EndpointMarker` artifact, and guest/client clocks. |
| The packet capture fails | Check `capture.log` in the printed run directory. Verify `tcpdump`, non-interactive guest sudo, and `AOC_CAPTURE_INTERFACE`. The scorer expects Ethernet IPv4 UDP on port 9000. |
| Documents exist but alerts have not appeared yet | Wait for the next one-minute monitor cycle and confirm that the events contain matching correlation keys and a positive decision from each sensor within the five-second event window. |
