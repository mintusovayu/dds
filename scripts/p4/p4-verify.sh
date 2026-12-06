#!/usr/bin/env bash
# P4 canary from the deployment host (Linux).
# Usage: ./p4-verify.sh [-k] [HOST] [ROOT_CA]
#   default HOST=192.168.0.151, ROOT_CA optional
set -euo pipefail
insecure=0
if [ "${1:-}" = "-k" ]; then insecure=1; shift; fi
host="${1:-192.168.0.151}"
ca="${2:-}"
curl_opts=(-sS --max-time 20)
if [ "$insecure" = 1 ]; then curl_opts+=(-k); elif [ -n "$ca" ]; then curl_opts+=(--cacert "$ca"); fi
code="$(curl "${curl_opts[@]}" -o /tmp/dds-ready.json -w '%{http_code}' "https://$host/api/readyz")"
echo "HTTPS readyz: $code"
cat /tmp/dds-ready.json; echo
[ "$code" = 200 ] || exit 1
if nc -z -w 2 "$host" 8000 2>/dev/null; then
  echo "FAIL: direct 8000 is open" >&2; exit 1
fi
echo "OK: direct 8000 closed"
if nc -z -w 2 "$host" 443 2>/dev/null; then echo "OK: 443 open"; else echo "FAIL: 443 closed"; exit 1; fi
