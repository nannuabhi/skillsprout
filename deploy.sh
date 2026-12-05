#!/usr/bin/env bash
set -euo pipefail

# Deploy skillsprout to the production VPS (pebblestack.us).
#
# The frontend is built HERE, locally, not on the server: the droplet only
# has 1GB RAM. Vite's build is far lighter than CRA's, but there's no reason
# to risk it - only the backend (git pull + pip install + restart) runs on
# the server itself. The server's .env (ANTHROPIC_API_KEY) is never touched
# by this script.

SERVER=family-apps-vps
REMOTE_DIR=/home/deploy/apps/skillsprout

cd "$(dirname "$0")"

echo "==> Building frontend locally"
(cd frontend && VITE_API_BASE=/api npm run build)

echo "==> Syncing frontend build to server"
rsync -az --delete frontend/dist/ "$SERVER:$REMOTE_DIR/frontend/dist/"

echo "==> Pulling latest backend code and restarting service"
ssh "$SERVER" "
  cd $REMOTE_DIR &&
  git pull &&
  cd backend &&
  source venv/bin/activate &&
  pip install -q -r requirements.txt &&
  sudo systemctl restart skillsprout-backend &&
  for i in \$(seq 1 15); do curl -sf http://127.0.0.1:8010/settings >/dev/null && echo 'backend OK' && exit 0; sleep 1; done
  echo 'backend FAILED to come up within 15s - check: sudo journalctl -u skillsprout-backend -n 50'; exit 1
"

echo "==> Done. Verify at https://skillsprout.pebblestack.us"
