#!/usr/bin/env bash
# Deploy the latest main branch to the VM: ssh, back up, pull, build, restart.
# Migrations run when the app starts. Used by .github/workflows/deploy.yml and
# can be run by hand from your laptop:
#
#   DEPLOY_HOST=203.0.113.7 DEPLOY_USER=azureuser scripts/deploy.sh
#
# Needs an ssh key that can log in to the VM (ssh-agent or ~/.ssh).
set -euo pipefail

host="${DEPLOY_HOST:?set DEPLOY_HOST to the VM address}"
user="${DEPLOY_USER:-azureuser}"
path="${DEPLOY_PATH:-heatshield}"
branch="${DEPLOY_BRANCH:-main}"

ssh -o BatchMode=yes "$user@$host" bash -s -- "$path" "$branch" <<'REMOTE'
set -euo pipefail
cd "$1"
branch="$2"
echo "== backup before deploy"
docker compose run --rm -T backup now || echo "warning: pre-deploy backup failed" >&2
echo "== pull $branch"
git fetch --quiet origin "$branch"
git checkout --quiet "$branch"
git merge --ff-only --quiet "origin/$branch"
git log -1 --format='   now at %h %s'
echo "== build and restart"
docker compose up -d --build --remove-orphans
echo "== wait for the app"
for i in $(seq 1 30); do
	if docker compose exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/stats', timeout=3)" >/dev/null 2>&1; then
		echo "   app is up"
		docker image prune -f >/dev/null
		exit 0
	fi
	sleep 3
done
echo "app did not come up; last log lines:" >&2
docker compose logs --tail 40 app >&2
exit 1
REMOTE
