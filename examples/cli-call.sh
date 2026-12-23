#!/usr/bin/env bash
# Runnable @apihubio/cli call to the APIHub Real Estate Listings API.
# The CLI reads APIHUB_API_KEY from the environment, otherwise the key saved by `apihub register`.
# Usage:
#   export APIHUB_API_KEY=ahk_...
#   bash examples/cli-call.sh
#   bash examples/cli-call.sh --dry-run
set -euo pipefail

CLI="npx --yes @apihubio/cli@0.6.0"
URL="https://proxy.apihub.io/real-estate-listings-data/benthepythondev~zumper-rental-scraper/run-sync-get-dataset-items"
BODY='{"locations":["austin-tx"],"maxListings":2,"includePhotos":false}'

if [ "${1:-}" = "--dry-run" ]; then
  printf '%s call -X POST %q -d %q --json\n' "$CLI" "$URL" "$BODY"
  exit 0
fi

$CLI call -X POST "$URL" -d "$BODY" --json | python3 -c 'import json, sys
data = json.load(sys.stdin)
if isinstance(data, list):
    print(f"{len(data)} rows returned")
    print(json.dumps(data[:1], indent=2))
else:
    print(json.dumps(data, indent=2))
    raise SystemExit(1)'
