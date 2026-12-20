#!/usr/bin/env bash
# Build the focused hot-reload MVP artifacts (probe + unit tests) on POSIX.
# Mirrors tools/build_hot_reload_mvp.ps1; does not run compile.bat (which kills
# all phoenix_main.exe processes).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CXX="${CXX:-g++}"
JSON_INC="$(ls -d "$ROOT"/build/conan_home/p/nlohm*/p/include 2>/dev/null | head -n1 || true)"
GTEST_INC="$(ls -d "$ROOT"/build/conan_home/p/b/gtest*/p/include 2>/dev/null | head -n1 || true)"
GTEST_MAIN="$(ls "$ROOT"/build/conan_home/p/b/gtest*/p/lib/libgtest_main.a 2>/dev/null | head -n1 || true)"
GTEST_LIB="$(ls "$ROOT"/build/conan_home/p/b/gtest*/p/lib/libgtest.a 2>/dev/null | head -n1 || true)"
if [[ -z "$JSON_INC" || -z "$GTEST_INC" || -z "$GTEST_MAIN" || -z "$GTEST_LIB" ]]; then
  echo "missing Conan-cached nlohmann_json or gtest under build/conan_home" >&2
  exit 1
fi

mkdir -p "$ROOT/build"

echo "[hot-reload-mvp] compiling probe"
"$CXX" -std=c++20 -O2 -pthread -I"$ROOT" -I"$JSON_INC" \
  "$ROOT/tools/hot_reload_probe.cpp" "$ROOT/meme_lineage_host_hook.cpp" \
  -o "$ROOT/build/hot_reload_probe"

echo "[hot-reload-mvp] compiling gtest"
"$CXX" -std=c++20 -O2 -pthread -I"$ROOT" -I"$JSON_INC" -I"$GTEST_INC" \
  "$ROOT/tests/gtest/unit/runtime/test_config_hot_reload.cpp" \
  "$ROOT/meme_lineage_host_hook.cpp" "$GTEST_MAIN" "$GTEST_LIB" \
  -o "$ROOT/build/hot_reload_gtest"

echo "[hot-reload-mvp] build OK"
