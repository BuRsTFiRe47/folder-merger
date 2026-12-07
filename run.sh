#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv || exit 1
fi
.venv/bin/python -m pip install -q --no-cache-dir -r requirements.txt
exec .venv/bin/python main.py
