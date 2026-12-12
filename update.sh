#!/usr/bin/env bash
# Get the newest Molab (Windows: double-click "Update Molab.bat")
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Molab is not installed yet. Run ./install.sh first."
  exit 1
fi
exec .venv/bin/python molab/molab.py update "$@"
