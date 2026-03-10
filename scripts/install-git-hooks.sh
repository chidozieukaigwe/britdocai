#!/usr/bin/env bash
set -euo pipefail

echo "Installing git hooks (setting core.hooksPath to .githooks)..."

git config core.hooksPath .githooks
chmod +x .githooks/pre-push || true

echo "Done. To uninstall hooks, run: git config --unset core.hooksPath"
