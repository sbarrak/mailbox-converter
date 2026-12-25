# Windows x64 (experimental)

The macOS SwiftUI interface cannot run on Windows. The separate Windows interface uses Python 3 with standard-library Tcl/Tk and the same batch engine. The MinGW-w64 build produces a native x64 PE launcher, **not** a self-contained executable. Python 3 for Windows (including the Python launcher and Tk) must already be installed. Keep the executable, app.py and backend directory together. Double-click Mailbox Converter.exe.

On macOS/Linux with MinGW-w64 installed, run:

    bash scripts/build-windows.sh

The resulting folder is local build output, not a released binary. No external converters are included. PST export needs Node.js on PATH; PST import needs a compatible readpst on PATH. MSG requires aspose-email-foss, OST requires a compatible libpff Python binding, OLM uses the included MIT adapter. Availability and compatibility of these dependencies on Windows must be verified before relying on them. ZIP/EML, MBOX and Maildir use Python's standard library. The Windows conversion view accepts Explorer drops through the Windows shell API and supports file selection. Mailbox preview remains macOS-only. Windows runtime and third-party format interoperability remain unverified.

Use only synthetic test archives when validating the build. Do not publish without reviewing dependency provenance, licenses and signing requirements.
