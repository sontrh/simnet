#!/usr/bin/env bash
# Build the SDK's Rust core for the browser, from its source on PyPI: tools/build-core.sh WORK_DIR OUT_DIR
# Needs Rust 1.93.0 with the wasm32-unknown-emscripten target, and Emscripten 5.0.3 on PATH.
set -euo pipefail
tools=$(dirname "$(readlink -f "$0")")
work=$(mkdir -p "$1" && cd "$1" && pwd); out=$(mkdir -p "$2" && cd "$2" && pwd)
url=https://files.pythonhosted.org/packages/5e/4a/30f8ee942eb55bef410ab010b5f09ce711d19c7a7337c340a1f94dfd5b49/bittensor_core-0.1.24.tar.gz
sha=586db32039dbe46b49be81b56086d3d402b3c7793bd07a713ab45def88e623c3

curl -sSfL "$url" -o "$work/core.tar.gz"
echo "$sha  $work/core.tar.gz" | sha256sum -c --quiet
rm -rf "$work/bittensor_core-0.1.24"
tar -xzf "$work/core.tar.gz" -C "$work"
cd "$work/bittensor_core-0.1.24"
patch -s -p1 < "$tools/core-browser.patch"

# the paths of the machine that builds stay out of the binary
RUSTFLAGS="-C link-arg=-sSIDE_MODULE=2 --remap-path-prefix=$PWD=/bittensor-core"
RUSTFLAGS+=" --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$(rustc --print sysroot)=/rust"
export RUSTFLAGS PYO3_NO_PYTHON=1 RUSTC_WRAPPER="$tools/rustc-wrapper"
export CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_OPT_LEVEL=0 CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_CODEGEN_UNITS=16
export CARGO_TARGET_DIR="$work/target"
cargo build --locked --release --target wasm32-unknown-emscripten -p bittensor-core-py --features pyo3/extension-module
python3 "$tools/wheel.py" "$CARGO_TARGET_DIR/wasm32-unknown-emscripten/release/bittensor_core.wasm" "$out"
