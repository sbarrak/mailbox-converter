#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n "Mailbox converter Server/Open Mailbox Converter.command"
bash -n scripts/rename-native-app.sh
node --check ZipToPST/write.mjs
python3 -B -m unittest discover -s tests -v
