#!/usr/bin/env bash
# fb_net_setup.sh: Harmony-900-Netzwerk für Zugriff herstellen (nach Config-Flash oder Replug).
#
# Hintergrund: Nach einem Config-Write rebootet die FB und requestet DHCP
# (im Normalbetrieb antwortete sie statisch auf 169.254.1.2 ohne DHCP-Traffic).
# Hostseitig muss die IP manuell gesetzt werden (überlebt USB-Re-Enumeration
# nicht), NM muss unmanaged sein, und dnsmasq muss frisch gestartet werden, denn
# eine alte Instanz verliert nach Re-Enumerationen die Interface-Bindung und
# ignoriert die DHCP-Requests der FB (Symptom: FB sendet alle ~4 bis 16 s
# DHCP-Requests, tcpdump sieht sie, aber kein Offer).
#
# Nutzung: bash ~/harmony-re/tools/fb_net_setup.sh [max_warte_sekunden]
set -u
IF="${HARMONY_IF:-enp102s0u4}"
HOST_IP="169.254.1.1/16"
REMOTE="169.254.1.2"
WAIT="${1:-120}"

ip link show "$IF" >/dev/null 2>&1 || { echo "FEHLER: Interface $IF existiert nicht, FB eingesteckt?"; exit 1; }

nmcli dev set "$IF" managed no >/dev/null 2>&1
sudo -n ip addr replace "$HOST_IP" dev "$IF" || { echo "FEHLER: ip addr add fehlgeschlagen (sudo?)"; exit 1; }

sudo -n pkill -f "dnsmasq.*$IF" 2>/dev/null
sleep 1
sudo -n dnsmasq --port=0 --interface="$IF" --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=/home/stefan/harmony-re/logs/dnsmasq.log

echo "Warte auf DHCP-Lease + Ping auf $REMOTE (max ${WAIT}s)..."
for i in $(seq 1 "$WAIT"); do
  if ping -c 1 -W 1 "$REMOTE" >/dev/null 2>&1; then
    echo "OK: FB erreichbar unter $REMOTE (nach ~${i}s)"
    exit 0
  fi
  sleep 1
done
echo "TIMEOUT: $REMOTE antwortet nicht. FB einmal abstecken und neu einstecken, dann erneut ausfuehren."
exit 2
