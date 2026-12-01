#!/usr/bin/env bash
# Restore the database from a backup made by the "backup" service.
# Run on the VM, in the heatshield folder:
#
#   scripts/restore.sh backups/heatshield-20261201-2100.dump
#
# It stops the app, replaces everything in the database with the dump, and
# starts the app again (which runs any newer migrations). The current data is
# saved to backups/before-restore-*.dump first, so a wrong restore can be undone.
set -euo pipefail
cd "$(dirname "$0")/.."

dump="${1:-}"
if [[ -z "$dump" || ! -f "$dump" ]]; then
	echo "usage: scripts/restore.sh backups/heatshield-YYYYMMDD-HHMM.dump" >&2
	ls -1t backups/heatshield-*.dump 2>/dev/null | head -5 | sed 's/^/  available: /' >&2
	exit 2
fi

echo "Stopping the app so nothing writes during the restore..."
docker compose stop app

safety="backups/before-restore-$(date -u +%Y%m%d-%H%M%S).dump"
echo "Saving the current database to $safety ..."
docker compose exec -T db pg_dump -U heatshield -d heatshield --format=custom --no-owner >"$safety"

echo "Restoring $dump ..."
docker compose exec -T db pg_restore -U heatshield -d heatshield --clean --if-exists --no-owner --single-transaction <"$dump"

echo "Starting the app..."
docker compose start app
echo "Done. Check: curl -s https://\$HEATSHIELD_DOMAIN/api/stats"
