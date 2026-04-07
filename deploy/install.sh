#!/usr/bin/env bash
set -euo pipefail

APP_DIR=${APP_DIR:-/opt/frpc-lite-manager}
SERVICE_NAME=${SERVICE_NAME:-frpc-lite-manager}
PYTHON_BIN=${PYTHON_BIN:-python3}

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[ERR] python3 not found"
  exit 1
fi

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
ROOT_DIR=$(cd "$SCRIPT_DIR/.." && pwd)

mkdir -p "$APP_DIR"
rsync -a --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  "$ROOT_DIR/" "$APP_DIR/"

cd "$APP_DIR"
$PYTHON_BIN -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

install -m 0644 "$APP_DIR/deploy/frpc-lite-manager.service" "/etc/systemd/system/${SERVICE_NAME}.service"
systemctl daemon-reload
systemctl enable --now "${SERVICE_NAME}.service"

cat <<EOF
[OK] deployed
app_dir: $APP_DIR
service: ${SERVICE_NAME}.service
url: http://127.0.0.1:9080
EOF
