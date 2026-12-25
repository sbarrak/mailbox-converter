# Native macOS development

The recovered source originated from the November 2026 Codex development session. The executable from that workspace matched the original installed executable byte for byte before rebranding. Swift sources, Python adapters and the MIT-licensed OLM/OST integration sources are now tracked. Generated base64 archive payloads are reconstructed during each build. Do not edit the generated Swift payloads.

## Local build

Requirements: Apple Silicon macOS 13 or later, Xcode command line tools, Homebrew Python 3.15 and Node.js. The current OST extension requires the matching Python ABI. The original local dependency directory has been copied into the ignored native/vendor directory. For a fresh checkout, prepare the dependencies from their pinned packages using a Python 3.15 virtual environment:

```sh
python3.15 -m venv .venv
.venv/bin/python -m pip install --target native/vendor -r native/requirements.txt
cp -R native/vendor-source/olm_support native/vendor-source/open_ost2pst native/vendor/
```

The two local adapter copies are based on MIT-licensed upstream projects:

- [olm-converter](https://github.com/MrNiceVibe/olm-converter/tree/3710a5d5cf44a981f120ef528a7d6cdb3534e29d), with the recovered local parser modifications.
- [open-ost2pst](https://github.com/Ajilis/open-ost2pst/tree/fc50e777aa5d5049f5619c1e2f95947560244f0d).

Keep dependency binaries out of the repository. The native build currently uses a verified local app bundle as a template for the icon, readpst executable, linked libraries, notices and app metadata. It builds a new executable from the tracked Swift source, regenerates both embedded backends, renames the copied resource directory and signs the new bundle ad hoc. It does not overwrite the template or destination.

```sh
mkdir -p build
bash scripts/build-native.sh "Mailbox Converter.app" "build/Mailbox Converter.app"
codesign --verify --deep --strict "build/Mailbox Converter.app"
bash scripts/check.sh
```

Do not distribute the rebuilt bundle without separately addressing all bundled dependency licenses, corresponding source obligations and signing/notarization. The existing bundle identifier is retained for compatibility. A seed-free packaging process is future work.
