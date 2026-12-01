#!/bin/sh
# Runs inside the "backup" container (docker-compose.yml). Once a day at 21:00 UTC
# (02:30 IST) it writes /backups/heatshield-YYYYMMDD-HHMM.dump (pg_dump custom
# format) and deletes dumps older than BACKUP_KEEP_DAYS. Restore with
# scripts/restore.sh. A dump is written to a .part file first and renamed only
# when complete, so a half-written file is never mistaken for a backup.
set -eu
KEEP="${BACKUP_KEEP_DAYS:-14}"

backup_now() {
	name="/backups/heatshield-$(date -u +%Y%m%d-%H%M).dump"
	if pg_dump --format=custom --no-owner --file="$name.part"; then
		mv "$name.part" "$name"
		echo "backup ok: $name ($(du -h "$name" | cut -f1))"
	else
		rm -f "$name.part"
		echo "backup FAILED" >&2
	fi
	find /backups -name 'heatshield-*.dump' -mtime +"$((KEEP - 1))" -delete
}

if [ "${1:-}" = "now" ]; then
	backup_now
	exit 0
fi

while true; do
	now=$(date -u +%s)
	next=$(date -u -d "$(date -u +%Y-%m-%d) 21:00" +%s)
	[ "$next" -le "$now" ] && next=$((next + 86400))
	echo "next backup in $(((next - now) / 60)) minutes"
	sleep $((next - now))
	backup_now
done
