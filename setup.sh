#!/usr/bin/env bash
# toMarkdown Server — one-command deploy
# Run on any Ubuntu/Debian machine with internet access.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$SCRIPT_DIR/venv"
MARKER_REPO="/home/vdmc34/my/toMarkdown/marker"

echo "=== toMarkdown Server Setup ==="

# ── 1. System deps ──
echo "[1/3] Installing system packages..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3-pip python3-venv libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libcairo2

# ── 2. Python venv ──
echo "[2/3] Creating venv..."
python3 -m venv "$VENV_DIR"

# ── 3. Install packages ──
echo "[3/3] Installing Python dependencies..."
if [ -d "$MARKER_REPO" ]; then
    "$VENV_DIR/bin/pip" install -e "$MARKER_REPO[full]"
else
    "$VENV_DIR/bin/pip" install marker-pdf[full]
fi
"$VENV_DIR/bin/pip" install fastapi uvicorn python-multipart

echo ""
echo "=== Setup complete ==="
echo "Start server:  $SCRIPT_DIR/start.sh"
echo "                $VENV_DIR/bin/python3 $SCRIPT_DIR/server.py --host 0.0.0.0 --port 8099"
