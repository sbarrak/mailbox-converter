# Mailbox Converter

Mailbox Converter is a local macOS native app and browser-based exporter. The native app converts and previews supported PST, EML, MBOX, MSG, OLM, OST and Maildir archives. OLM and OST are import-only formats.

## Supported conversions and preview

The native app converts between different supported input and output formats using the conversion selector. Files are processed locally. Mailbox Preview can browse the supported input archives, including folder hierarchy and message content.

| Format | Import | Export |
|---|---|---|
| Outlook PST (.pst) | Yes | Single PST or size-limited PST parts |
| EML (.eml) | Individual EML files or ZIP containing EML files, including nested folders | ZIP(s) or folder of EML files |
| MBOX (.mbox) | Yes | ZIP(s) or folder with MBOX files |
| Outlook MSG (.msg) | Yes | ZIP(s) or folder of MSG files |
| Outlook for Mac OLM (.olm) | Yes | — |
| Outlook OST (.ost) | Yes | — |
| Maildir | Folder | ZIP(s) or Maildir folder |

The app exports email messages and attempts to preserve folder structure, headers, dates, message bodies and attachments where the formats support them. Conversion fidelity depends on the source archive, runtime dependencies and format limitations. Full interoperability with every mail client and archive variant is unverified. Keep originals and validate results before deleting or migrating any mail.

The separate browser-based server exports PST messages to EML only.

## Export messages as EML

Install Python 3 and libpst (Homebrew users can run `brew install libpst`). Run `python3 "Mailbox converter Server/server.py"` from the repository root or double-click `Open Mailbox Converter.command` inside `Mailbox converter Server` if /usr/bin/python3 is available. The browser opens on loopback. Selecting a PST starts conversion immediately. Allow space for a temporary copy and the exported messages.

Find results in Downloads/export eml under the input name. Repeated names get a numbered folder. Press Control-C after jobs finish. Keep originals and verify the output before relying on it. Contacts and calendar items are excluded. A nonzero message count does not establish completeness.

## Build a PST from EML

With Python 3 and Node.js installed, use a fresh, empty output directory. For example, from the repository root run

```sh
out=$(mktemp -d) && python3 "Mailbox Converter Backend/convert.py" input.zip "$out" "$(command -v node)" Example
```

Look for Mail.pst and summary.json in that directory. Move verified results to permanent storage before temporary files are cleared. Discard partial results after errors. See [limitations](docs/ARCHITECTURE.md) and [development](CONTRIBUTING.md).

## Native macOS app

The recovered Swift source is in `native/`. Shared Python and JavaScript conversion sources are in `Mailbox Converter Backend/`. See [native build instructions](docs/NATIVE_BUILD.md) for installing local dependencies, compiling a fresh app from source and checking the signature. The original bundle identifier is retained to preserve preferences. No binary distribution is published here.

## Batch conversion and output sizes

In the native Conversion tab, select or drop multiple archives of the same format, choose the target, and select **Convert**. Each source receives a distinct top-level folder when combining archives (duplicate names are numbered). Original files are read-only.

The destination folder is shown below the drop area. It defaults to Downloads and is remembered between sessions. Select **Change…** to choose another folder. Dropping an input only detects and selects it. Select **Convert** to start.

- **Single ZIP/PST:** one archive containing all converted messages. Non-PST destinations use ZIP to preserve their folder structure.
- **Limit file size:** enter a positive number and select MB (1,000,000 bytes) or GB (1,000,000,000 bytes). Output parts are independent ZIP or PST files, not fragments of one file. Each finished file is measured; a message that cannot fit with its archive overhead causes the entire conversion to fail.
- **Uncompressed folder:** retains the previous non-PST folder export option.

Size-limited outputs may be smaller than the selected maximum; the grouping prioritizes safe limits over optimal compression. The original 128 MiB per-message bound remains. Allow disk space for temporary copies, intermediate EML records, and final output. A failed conversion is not published as success.

An experimental Windows x64 launcher and separate Python/Tk interface can be built locally; see [Windows build instructions](docs/WINDOWS_BUILD.md). Windows support is not yet a standalone installation or a validated release.


## Detecting dropped mail

Drop files or folders in the desktop Conversion view. The source selector updates after local inspection. ZIPs can contain multiple PST, OST, MBOX, MSG or OLM files of one type, EML trees or Maildir messages. Paths distinguish mailboxes inside a ZIP. Mixed recognized types, nested ZIPs and unknown archives are rejected. Unrecognized sidecar files are ignored. Separate mixed batches before converting.

Detection is a format hint. PST and OST share a signature, so keep their original extensions. MSG also relies on its extension. Keep standard extensions inside ZIPs. On macOS, Mailbox Preview uses the same detector for ZIPs. Open one ZIP at a time. Apple Mail exports can be zipped as an enclosing folder, a .mbox package, or the inner file named mbox. Preview converts wrapped mailboxes to temporary EML files before displaying the message list, so large archives require free disk space and processing time. Loose EML files still require a ZIP for Preview. The browser exporter is unchanged.
