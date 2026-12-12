#!/usr/bin/env bash
# Start Molab on Linux / macOS (Windows: double-click "Start Molab.bat")
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Molab is not installed yet. Run ./install.sh first."
  exit 1
fi
exec .venv/bin/python molab/molab.py start "$@"
