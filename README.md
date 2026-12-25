# Mailbox Converter

Local macOS tools for exporting PST messages to EML and building a PST from a ZIP of EML files. This is a source baseline. It does not build the native macOS app.

## Export messages as EML

Install Python 3 and libpst (Homebrew users can run `brew install libpst`). Run `python3 "Mailbox converter Server/server.py"` from the repository root or double-click `Open Mailbox Converter.command` inside `Mailbox converter Server` if /usr/bin/python3 is available. The browser opens on loopback. Selecting a PST starts conversion immediately. Allow space for a temporary copy and the exported messages.

Find results in Downloads/export eml under the input name. Repeated names get a numbered folder. Press Control-C after jobs finish. Keep originals and verify the output before relying on it. Contacts and calendar items are excluded. A nonzero message count does not establish completeness.

## Build a PST from EML

With Python 3 and Node.js installed, use a fresh, empty output directory. For example, from the repository root run

```sh
out=$(mktemp -d) && python3 ZipToPST/convert.py input.zip "$out" "$(command -v node)" Example
```

Look for Mail.pst and summary.json in that directory. Move verified results to permanent storage before temporary files are cleared. Discard partial results after errors. See [limitations](docs/ARCHITECTURE.md) and [development](CONTRIBUTING.md).

## Existing macOS app

The local app is named Mailbox Converter.app. Its native source is still unavailable. On macOS, `bash scripts/rename-native-app.sh "original.app" "Mailbox Converter.app"` creates a renamed copy of a verified ad-hoc signed bundle, updates its executable filename and display metadata, and re-signs it locally. Supply an original bundle and a new destination. The script does not overwrite the original or rebuild the executable. The existing bundle identifier, embedded Swift type names, helper resource paths and export folder are retained for compatibility.
