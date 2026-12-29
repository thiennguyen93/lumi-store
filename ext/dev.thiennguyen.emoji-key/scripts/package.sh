#!/usr/bin/env bash
# Build the extension for wasm32-wasip2 and pack it as <id>.tar.gz in the
# project root: manifest.toml + extension.wasm, plus icon.svg, CHANGELOG.md
# and ui/ when they exist. Prints the absolute path of the package.
#
#   scripts/package.sh            # release build
#
# Honours CARGO_TARGET_DIR. Needs: cargo, the wasm32-wasip2 target, tar.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

# The id from [extension] in manifest.toml.
id="$(awk '
  /^\[/ { in_ext = ($0 ~ /^\[extension\][[:space:]]*$/) }
  in_ext && /^[[:space:]]*id[[:space:]]*=/ {
    sub(/^[^=]*=[[:space:]]*"/, ""); sub(/".*$/, ""); print; exit
  }' manifest.toml)"
if [ -z "$id" ]; then
  echo "package.sh: no id under [extension] in manifest.toml" >&2
  exit 1
fi

# The crate name from [package] in Cargo.toml; cargo writes it with _ for -.
crate="$(awk '
  /^\[/ { in_pkg = ($0 ~ /^\[package\][[:space:]]*$/) }
  in_pkg && /^[[:space:]]*name[[:space:]]*=/ {
    sub(/^[^=]*=[[:space:]]*"/, ""); sub(/".*$/, ""); print; exit
  }' Cargo.toml)"
wasm_name="$(printf '%s' "$crate" | tr '-' '_').wasm"

cargo build --release --target wasm32-wasip2

target_dir="${CARGO_TARGET_DIR:-}"
if [ -z "$target_dir" ]; then
  target_dir="$(cargo metadata --no-deps --format-version 1 \
    | sed -n 's/.*"target_directory":"\([^"]*\)".*/\1/p')"
fi
wasm="$target_dir/wasm32-wasip2/release/$wasm_name"
if [ ! -f "$wasm" ]; then
  echo "package.sh: built wasm not found at $wasm" >&2
  exit 1
fi

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

cp manifest.toml "$stage/manifest.toml"
cp "$wasm" "$stage/extension.wasm"
[ -f icon.svg ] && cp icon.svg "$stage/icon.svg"
[ -f CHANGELOG.md ] && cp CHANGELOG.md "$stage/CHANGELOG.md"
[ -d ui ] && cp -R ui "$stage/ui"

out="$root/$id.tar.gz"
# COPYFILE_DISABLE keeps macOS tar from adding ._ files (Lumi ignores them anyway).
COPYFILE_DISABLE=1 tar -czf "$out" -C "$stage" .
echo "$out"
