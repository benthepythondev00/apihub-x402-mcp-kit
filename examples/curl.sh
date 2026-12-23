#!/usr/bin/env bash
# Runnable curl call to the APIHub Real Estate Listings API.
# Usage:
#   export APIHUB_API_KEY=ahk_...
#   bash examples/curl.sh
#   bash examples/curl.sh --dry-run
set -euo pipefail

URL="https://proxy.apihub.io/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items"
BODY='{"locations":["austin-tx"],"maxListings":2,"includePhotos":false}'
KEY="${APIHUB_API_KEY:-}"

if [ "${1:-}" = "--dry-run" ]; then
  printf 'curl -sS -X POST %q \\\n  -H "Authorization: Bearer $APIHUB_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -H "User-Agent: apihub-x402-mcp-kit/1.0" \\\n  -d %q\n' "$URL" "$BODY"
  exit 0
fi

if [ -z "$KEY" ]; then
  echo "Set APIHUB_API_KEY to your APIHub key from https://apihub.io/login?role=agent" >&2
  exit 1
fi

curl -sS -X POST "$URL" \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -H "User-Agent: apihub-x402-mcp-kit/1.0" \
  -d "$BODY" | python3 -c 'import json, sys
data = json.load(sys.stdin)
if isinstance(data, list):
    print(f"{len(data)} rows returned")
    print(json.dumps(data[:1], indent=2))
else:
    print(json.dumps(data, indent=2))
    raise SystemExit(1)'
