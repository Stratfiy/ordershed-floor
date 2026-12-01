#!/usr/bin/env bash
# Fetch OCA 18.0 repos for modules that OCA has not yet released for 19.0 or 20.0.
# Input to: scripts/port_to_20.py --from 18 <repo>/<module>
set -euo pipefail
cd "$(dirname "$0")/.."
REPOS="server-ux purchase-workflow sale-workflow"
mkdir -p third_party/src18
for repo in $REPOS; do
  [ -d "third_party/src18/$repo" ] || git clone -q --depth 1 -b 18.0 "https://github.com/OCA/$repo" "third_party/src18/$repo"
done
echo "fetched: $REPOS"
