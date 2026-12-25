# Mailbox Converter

Local macOS tools for exporting PST messages to EML and building a PST from a ZIP of EML files. This is a source baseline. It does not build the native macOS app.

## Export PST to EML

Install Python 3 and libpst (Homebrew users can run `brew install libpst`). Run `python3 PST-to-EML/server.py` from the repository root or double-click the command file inside PST-to-EML if /usr/bin/python3 is available. The browser opens on loopback. Selecting a PST starts conversion immediately. Allow space for a temporary copy and the exported messages.

Find results in Downloads/export eml under the input name. Repeated names get a numbered folder. Press Control-C after jobs finish. Keep originals and verify the output before relying on it. Contacts and calendar items are excluded. A nonzero message count does not establish completeness.

## Build a PST from EML

With Python 3 and Node.js installed, use a fresh, empty output directory. For example, from the repository root run

```sh
out=$(mktemp -d) && python3 ZipToPST/convert.py input.zip "$out" "$(command -v node)" Example
```

Look for Mail.pst and summary.json in that directory. Move verified results to permanent storage before temporary files are cleared. Discard partial results after errors. See [limitations](docs/ARCHITECTURE.md) and [development](CONTRIBUTING.md).
