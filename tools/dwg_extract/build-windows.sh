#!/bin/sh
# Cross-build the Windows DWG sidecar on this Linux workstation.
# The Rust std target, Zig linker/dlltool and mingw import libraries live
# under .toolchains/. They are local toolchains: do not delete them.
set -eu
HERE=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH='' cd -- "$HERE/../.." && pwd)
ZIG="$ROOT/.toolchains/zig-x86_64-linux-0.15.2/zig"
export RUSTUP_HOME="$ROOT/.rustup"
export CARGO_HOME="$ROOT/.cargo-home"
export CARGO_TARGET_DIR="$ROOT/.cargo-target"
export PATH="$ROOT/.toolchains/bin:$PATH"
export CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER="$ROOT/.toolchains/zigcc-windows.sh"
export ZIG_GLOBAL_CACHE_DIR="$ROOT/.zig-cache"
export ZIG_LOCAL_CACHE_DIR="$ROOT/.zig-cache"
[ -x "$ZIG" ] || { echo "missing $ZIG; restore .toolchains" >&2; exit 1; }
cargo build --locked --manifest-path "$HERE/Cargo.toml" --release --target x86_64-pc-windows-gnu
cp "$CARGO_TARGET_DIR/x86_64-pc-windows-gnu/release/dds-dwg-extract.exe" "$HERE/bin/dds-dwg-extract.exe"
sha256sum "$HERE/bin/dds-dwg-extract.exe"
