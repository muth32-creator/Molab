#!/usr/bin/env bash
# Molab installer for Linux / macOS (Windows: double-click "Install Molab.bat")
set -e
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "Getting uv ..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
exec uv run --no-project --managed-python --python 3.12 molab/molab.py install "$@"
