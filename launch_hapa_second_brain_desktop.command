#!/bin/zsh
set -euo pipefail

APP_DIR="${0:A:h}"
LOG_DIR="$HOME/.hapa-second-brain/logs"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/desktop-launcher.log"

{
  echo "==== Hapa Second Brain desktop launch $(date) ===="
  cd "$APP_DIR"

  if ! command -v npm >/dev/null 2>&1; then
    echo "ERROR: npm was not found on PATH. Install Node.js/npm, then run this launcher again."
    read -r "?Press Enter to close..."
    exit 1
  fi

  if [ ! -d node_modules ]; then
    echo "Installing Electron dependencies because node_modules is missing..."
    npm install
  fi

  export HAPA_SECOND_BRAIN_ROOT="$APP_DIR"
  export HAPA_SECOND_BRAIN_HOST="${HAPA_SECOND_BRAIN_HOST:-127.0.0.1}"
  export HAPA_SECOND_BRAIN_PORT="${HAPA_SECOND_BRAIN_PORT:-8767}"

  echo "Project: $APP_DIR"
  echo "URL: http://${HAPA_SECOND_BRAIN_HOST}:${HAPA_SECOND_BRAIN_PORT}"
  echo "Launching Electron shell..."
  npm start
} 2>&1 | tee -a "$LOG_FILE"

echo ""
echo "Hapa Second Brain exited. Log: $LOG_FILE"
read -r "?Press Enter to close..."
