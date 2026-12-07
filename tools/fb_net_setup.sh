#!/usr/bin/env bash
# fb_net_setup.sh: establish Harmony-900 network access (after config flash or replug).
#
# Background: after a config write the remote reboots and requests DHCP
# (in normal operation it answered statically at 169.254.1.2 without DHCP traffic).
# On the host side the IP must be set manually (does not survive USB re-enumeration,
# NM must be unmanaged, and dnsmasq must be started fresh, because
# an old instance loses the interface binding after re-enumerations and
# ignores the remote's DHCP requests (symptom: remote sends every ~4 to 16 s
# DHCP requests, tcpdump sees them, but no offer).
#
# Usage: bash ~/harmony-re/tools/fb_net_setup.sh [max_wait_seconds]
set -u
IF="${HARMONY_IF:-enp102s0u4}"
HOST_IP="169.254.1.1/16"
REMOTE="169.254.1.2"
WAIT="${1:-120}"

ip link show "$IF" >/dev/null 2>&1 || { echo "ERROR: interface $IF does not exist, is the remote plugged in?"; exit 1; }

nmcli dev set "$IF" managed no >/dev/null 2>&1
sudo -n ip addr replace "$HOST_IP" dev "$IF" || { echo "ERROR: ip addr add failed (sudo?)"; exit 1; }

sudo -n pkill -f "dnsmasq.*$IF" 2>/dev/null
sleep 1
sudo -n dnsmasq --port=0 --interface="$IF" --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=/home/stefan/harmony-re/logs/dnsmasq.log

echo "Waiting for DHCP lease + ping to $REMOTE (max ${WAIT}s)..."
for i in $(seq 1 "$WAIT"); do
  if ping -c 1 -W 1 "$REMOTE" >/dev/null 2>&1; then
    echo "OK: remote reachable at $REMOTE (after ~${i}s)"
    exit 0
  fi
  sleep 1
done
echo "TIMEOUT: $REMOTE not responding. Unplug and replug the remote once, then run again."
exit 2
