#!/usr/bin/env bash
# Start the toMarkdown HTTP server
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PYTHON="$SCRIPT_DIR/venv/bin/python3"

if [ ! -f "$VENV_PYTHON" ]; then
    echo "venv not found. Run setup.sh first."
    exit 1
fi

echo "Starting toMarkdown server..."
"$VENV_PYTHON" "$SCRIPT_DIR/server.py" --host 0.0.0.0 --port 8099
