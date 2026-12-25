#!/usr/bin/env bash
# Start a disposable Ubuntu endpoint using QEMU user-mode networking.
set -euo pipefail

lab=${AOC_LAB_DIR:-"$HOME/aoc-phase2"}
endpoint="$lab/endpoint"
download="$lab/downloads/ubuntu-minimal"
ssh_port=${AOC_SSH_PORT:-2222}
ubuntu_base=https://cloud-images.ubuntu.com/minimal/releases/noble/release
image=ubuntu-24.04-minimal-cloudimg-amd64.img
umask 077

mkdir -p "$endpoint" "$download"
endpoint=$(realpath "$endpoint")
download=$(realpath "$download")
if [[ -f "$endpoint/qemu.pid" ]] && kill -0 "$(cat "$endpoint/qemu.pid")" 2>/dev/null; then
  printf 'The lab guest recorded in %s is already running.\n' "$endpoint/qemu.pid"
  exit 0
fi
if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
  printf '%s\n' 'This user needs access to /dev/kvm. See the VM setup in SETUP.md.' >&2
  exit 1
fi

if [[ ! -e "$endpoint/guest.qcow2" ]]; then
  (
    cd "$download"
    if [[ ! -s "$image" || ! -s SHA256SUMS || ! -s SHA256SUMS.gpg ]]; then
      curl -fSLO "$ubuntu_base/SHA256SUMS"
      curl -fSLO "$ubuntu_base/SHA256SUMS.gpg"
      curl -fsSL --retry 3 "$ubuntu_base/$image" -o "$image.part"
      mv "$image.part" "$image"
    fi
    gpgv --keyring /usr/share/keyrings/ubuntu-cloudimage-keyring.gpg SHA256SUMS.gpg SHA256SUMS
    awk -v file="$image" '$2 == file || $2 == ("*" file)' SHA256SUMS | sha256sum -c
  )
  if [[ ! -f "$lab/endpoint-ssh" ]]; then
    ssh-keygen -q -t ed25519 -N '' -f "$lab/endpoint-ssh"
  fi
  public_key=$(<"$lab/endpoint-ssh.pub")
  cat > "$endpoint/user-data" <<YAML
#cloud-config
hostname: aoc-endpoint
manage_etc_hosts: true
ssh_pwauth: false
ssh_authorized_keys:
  - $public_key
YAML
  cat > "$endpoint/meta-data" <<'YAML'
instance-id: aoc-phase2-endpoint-v1
local-hostname: aoc-endpoint
YAML
  cloud-localds "$endpoint/seed.iso" "$endpoint/user-data" "$endpoint/meta-data"
  qemu-img create -f qcow2 -F qcow2 -b "$download/$image" "$endpoint/guest.qcow2" 16G
fi

qemu-system-x86_64 -accel kvm -m 2048 -smp 2 \
  -drive "file=$endpoint/guest.qcow2,if=virtio,format=qcow2" \
  -cdrom "$endpoint/seed.iso" \
  -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$ssh_port-:22" \
  -display none -serial "file:$endpoint/serial.log" -monitor none \
  -no-reboot -daemonize -pidfile "$endpoint/qemu.pid"
printf 'Ubuntu endpoint booting. SSH will listen on 127.0.0.1:%s.\n' "$ssh_port"
