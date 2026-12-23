#!/usr/bin/env bash
# Build & install WireGuard tools (wg, wg-quick) from the official source tree.
# Use this only when your distribution does not ship wireguard-tools.
set -euo pipefail

VERSION="${1:-master}"
BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$BUILD_DIR"' EXIT

echo "==> cloning WireGuard/wireguard-tools ($VERSION)"
git clone --depth 1 --branch "$VERSION" https://github.com/WireGuard/wireguard-tools.git "$BUILD_DIR/tools" \
  || git clone --depth 1 https://github.com/WireGuard/wireguard-tools.git "$BUILD_DIR/tools"

echo "==> building"
make -C "$BUILD_DIR/tools/src" -j"$(nproc)"

echo "==> installing to /usr/local/bin (requires root)"
install -m 0755 "$BUILD_DIR/tools/src/wg" /usr/local/bin/wg
install -m 0755 "$BUILD_DIR/tools/src/wg-quick/wg-quick" /usr/local/bin/wg-quick
# make sure /usr/local/bin wins over any distro copy
hash -r
wg --version
echo "==> done"
