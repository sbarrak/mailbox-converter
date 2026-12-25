#!/bin/bash
# Compile the Windows x64 launcher using an installed MinGW-w64 compiler.
# The resulting local package requires Python/Tk; external converters are not bundled.
set -euo pipefail
cd "$(dirname "$0")/.."
dest="${1:-build/Mailbox Converter Windows}"
[[ ! -e "$dest" ]] || { echo "Destination already exists" >&2; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
x86_64-w64-mingw32-gcc -Wall -Wextra -Wno-unused-parameter -O2 -municode -mwindows \
  windows/launcher.c -lshell32 -o "$stage/Mailbox Converter.exe"
cp windows/app.py windows/drop.py "$stage/"
cp -R 'Mailbox Converter Backend' "$stage/"
mkdir -p "$stage/native"
cp -R native/vendor-source "$stage/native/"
cp -R native/ThirdPartyNotices "$stage/native/"
cp THIRD_PARTY_NOTICES.md "$stage/"
cp docs/WINDOWS_BUILD.md "$stage/README.md"
find "$stage" -name __pycache__ -type d -prune -exec rm -rf {} +
mkdir -p "$(dirname "$dest")"
mv "$stage" "$dest"
