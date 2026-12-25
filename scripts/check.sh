#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n "PST-to-EML/Open PST to EML.command"
node --check ZipToPST/write.mjs
python3 -B -m unittest discover -s tests -v
