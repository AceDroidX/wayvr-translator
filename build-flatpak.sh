#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

BUILD_DIR="$SCRIPT_DIR/.flatpak-build"
REPO_DIR="$SCRIPT_DIR/.flatpak-repo"

flatpak run org.flatpak.Builder \
  --user \
  --install \
  --install-deps-from=flathub \
  --force-clean \
  --repo="$REPO_DIR" \
  "$BUILD_DIR" \
  io.github.acedroidx.WayVRTranslator.yml

echo "Built and installed io.github.acedroidx.WayVRTranslator (user)."
echo "Run with: flatpak run io.github.acedroidx.WayVRTranslator"
