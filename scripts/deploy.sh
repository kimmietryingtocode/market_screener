#!/usr/bin/env bash
# Deploy the stack to a single VM over SSH.
#
#   scripts/deploy.sh user@host
#
# Copies the repository (excluding git history, data, and local secrets),
# then builds and starts the production Compose stack on the remote host.
#
# Secrets are never copied. The remote /srv/fintech/.env is authored once on
# the VM and left alone by every later deploy, so a redeploy can't overwrite
# production credentials with a developer's local file.
set -euo pipefail

TARGET="${1:-}"
REMOTE_DIR="${REMOTE_DIR:-/srv/fintech}"

if [[ -z "$TARGET" ]]; then
	echo "usage: scripts/deploy.sh user@host" >&2
	exit 64
fi

echo "==> Checking the remote host has Docker and a production .env"
ssh "$TARGET" "command -v docker >/dev/null || { echo 'docker is not installed on the remote host' >&2; exit 1; }
	sudo mkdir -p '$REMOTE_DIR'
	sudo chown \"\$(id -u):\$(id -g)\" '$REMOTE_DIR'
	if [[ ! -f '$REMOTE_DIR/.env' ]]; then
		echo '' >&2
		echo 'No $REMOTE_DIR/.env on the remote host.' >&2
		echo 'Generate one there first:' >&2
		echo '  python3 scripts/generate_env.py   # then set SITE_ADDRESS, ACME_EMAIL, GOOGLE_CLIENT_ID, GOOGLE_API_KEY' >&2
		exit 1
	fi
	mkdir -p '$REMOTE_DIR/data/screener'
"

echo "==> Syncing source to $TARGET:$REMOTE_DIR"
# --exclude .env is the important one: the remote file is the real one.
# Keep runtime data out of this destructive sync. It is durable state owned by
# the server, not source code, and must never be removed by a laptop deploy.
rsync -az --delete \
	--exclude '.git' \
	--exclude '.env' \
	--exclude 'data' \
	--exclude 'reports' \
	--exclude 'graphify-out' \
	--exclude '.DS_Store' \
	--exclude '__pycache__' \
	--exclude '.pytest_cache' \
	--exclude 'node_modules' \
	--exclude 'backtest/build' \
	--exclude 'data/backtest/jobs' \
	./ "$TARGET:$REMOTE_DIR/"

echo "==> Validating the production environment"
ssh "$TARGET" "cd '$REMOTE_DIR' && python3 scripts/check-production-env.py .env"

echo "==> Detecting the remote architecture"
# Asked, not assumed. docker-compose.yml pins an explicit platform per
# service and defaults to linux/arm64, which is right for the Apple Silicon
# machines this was developed on and wrong for most rented x86 hosts.
# Getting it wrong does not fail loudly: Docker builds the whole stack under
# QEMU emulation instead, so the C++ compile stage crawls and every
# container runs emulated. An explicit override set in the environment still
# wins, for cross-building on purpose.
REMOTE_ARCH=$(ssh "$TARGET" "uname -m" | tr -d '\r')
case "$REMOTE_ARCH" in
	x86_64 | amd64) DETECTED_PLATFORM=linux/amd64 ;;
	aarch64 | arm64) DETECTED_PLATFORM=linux/arm64 ;;
	*)
		echo "Unrecognised remote architecture '$REMOTE_ARCH'." >&2
		echo "Set DOCKER_PLATFORM explicitly and re-run." >&2
		exit 1
		;;
esac
PLATFORM="${DOCKER_PLATFORM:-$DETECTED_PLATFORM}"
echo "    remote reports $REMOTE_ARCH, building for $PLATFORM"

echo "==> Building and starting"
ssh "$TARGET" "cd '$REMOTE_DIR' && \
	DOCKER_PLATFORM='$PLATFORM' \
	docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build"

echo "==> Waiting for readiness"
# /readyz, not /healthz: it confirms the backend can actually reach Postgres,
# so a deploy that starts but cannot see its database fails here rather than
# looking successful.
for attempt in $(seq 1 30); do
	if ssh "$TARGET" "cd '$REMOTE_DIR' && docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T caddy wget -qO- http://backend:8081/readyz >/dev/null" 2>/dev/null; then
		echo "==> Ready"
		ssh "$TARGET" "cd '$REMOTE_DIR' && docker compose -f docker-compose.yml -f docker-compose.prod.yml ps"
		exit 0
	fi
	sleep 5
done

echo "==> Did not become ready. Recent logs:" >&2
ssh "$TARGET" "cd '$REMOTE_DIR' && docker compose -f docker-compose.yml -f docker-compose.prod.yml logs --tail 40 backend caddy" >&2
exit 1
