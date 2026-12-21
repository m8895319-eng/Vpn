#!/usr/bin/env bash
# Compile and run the WireGate crypto/protocol core tests.
#
#   Part A — differential tests vs Python (hashlib/hmac/cryptography)
#   Part B — LIVE handshake + traffic against the local kernel WireGuard
#            interface (needs sudo + wg; skipped when unavailable)
#
# Requirements: kotlin compiler (kotlinc), java runtime, python3 with
# the `cryptography` package (project venv: .venv/bin/python).
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

KOTLINC="${KOTLINC:-kotlinc}"

# auto-detect the sandbox toolchain (JDK from PyPI jdk4py + Kotlin from npm)
if ! command -v "$KOTLINC" >/dev/null 2>&1; then
  for candidate in /home/user/.toolchain/kc/package/bin/kotlinc; do
    if [[ -x "$candidate" ]]; then
      KOTLINC="$candidate"
      if [[ -z "${JAVA_HOME:-}" && -x /home/user/.toolchain/jdk4py/jdk4py/java-runtime/bin/java ]]; then
        export JAVA_HOME=/home/user/.toolchain/jdk4py/jdk4py/java-runtime
        export PATH="$JAVA_HOME/bin:$PATH"
      fi
      break
    fi
  done
fi

export WIREGATE_PY="${WIREGATE_PY:-$REPO_DIR/.venv/bin/python}"
export WIREGATE_ORACLE="$REPO_DIR/tools/wg_oracle.py"
export WG_INTERFACE="${WG_INTERFACE:-wg0}"
export WG_PORT="${WG_PORT:-51820}"

command -v "$KOTLINC" >/dev/null || { echo "SKIP: kotlinc not found (install Kotlin compiler)"; exit 0; }
[[ -x "$WIREGATE_PY" ]] || WIREGATE_PY=python3
"$WIREGATE_PY" -c "import cryptography" 2>/dev/null || { echo "SKIP: python 'cryptography' package missing"; exit 0; }

OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

echo "==> compiling wgcore + harness"
"$KOTLINC" \
  android/wgcore/src/main/kotlin/com/wiregate/wgcore/*.kt \
  android/wgcore/src/test/kotlin/com/wiregate/wgcore/Harness.kt \
  -d "$OUT" || exit 1

echo "==> running tests"
STDLIB="$(dirname "$KOTLINC")/../lib/kotlin-stdlib.jar"
java -cp "$OUT:$STDLIB" com.wiregate.wgcore.HarnessKt "${1:-all}"
