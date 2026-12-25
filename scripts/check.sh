#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n "Mailbox converter Server/Open Mailbox Converter.command"
bash -n scripts/rename-native-app.sh
bash -n scripts/build-native.sh
bash -n scripts/build-windows.sh
python3 -B -c "import ast; ast.parse(open('windows/app.py').read())"
node --check "Mailbox Converter Backend/write.mjs"
python3 -B -m unittest discover -s tests -v
