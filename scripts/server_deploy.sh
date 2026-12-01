#!/usr/bin/env bash
# Bring a Floor server up to date with the repo. Run as root from the repo folder.
#   scripts/server_deploy.sh            # new code, restart
#   scripts/server_deploy.sh --demos    # and rebuild the demo databases on the new code
# Factory databases: update their modules afterwards with
#   docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm --no-deps odoo odoo -d <db> -u <modules> --stop-after-init
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
scripts/fetch_oca20.sh
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
$COMPOSE build
$COMPOSE up -d
[ "${1:-}" = "--demos" ] && scripts/demo_reset.sh
$COMPOSE ps
