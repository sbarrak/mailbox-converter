# Baseline review

The command launcher in the Mailbox converter Server folder runs server.py. A threaded loopback HTTP server serves index.html, streams uploads to temporary input.pst files and starts a worker per job. The page polls in-memory job status. The worker runs readpst with email-only selection, counts EML files recursively and reports a local folder. The download handler expects a ZIP that this worker never creates.

Mailbox Converter Backend contains the shared conversion and preview sources. Python inventories ZIP entries and parses MIME. Node receives JSON lines and writes a new PST and count summary. The browser does not call this helper.

The native SwiftUI app source is in native/. The conversion controller dispatches to ArchiveExport or ZipExport. Export uses readpst; ArchiveExport generates isolated temporary copies and calls the Python format adapters. MailboxView uses the Python preview adapter to index and read selected messages. Source inputs stay separate from temporary working copies. The build generates Swift payloads directly from the backend and local runtime dependencies. The build script reuses the existing app icon, readpst helper and libraries, compiles the Swift sources, replaces the backend resource folder and signs the result. See [native build instructions](NATIVE_BUILD.md). The compiled app and dependency binaries are excluded from GitHub.

## Priorities before release

1. Restrict cleanup to job-owned output. The worker unconditionally unlinks the path passed as source. Only supply a disposable copy. Interrupted uploads may remain until shutdown. Failed ZIP writes may leave partial files.
2. Bound concurrent jobs, upload size and aggregate decompressed data. The ZIP helper currently limits each message to 128 MiB. Test cancellation, low disk space and shutdown during conversion.
3. Reconcile expected and exported inventories. The ZIP summary checks writer counts, while the PST exporter only checks for nonempty output. Validate folder names, recipients, Unicode, inline and nested attachments, headers and dates using independent readers.
4. Distinguish received time from sent time. The writer copies sent time to both fields and substitutes the Unix epoch for missing dates. Decoding can replace invalid characters. Document fidelity per format.
5. Review error redaction and local request validation. Resolve the unused ZIP download path and test browser retry and progress states.

## Batch conversion

The native Conversion tab creates a job manifest for the shared batch backend. The backend validates all source types, snapshots each source without following symlinks/junctions, normalizes messages via existing format readers and spools each message to a private temporary directory. When multiple archives are selected, unique source-name prefixes preserve their separate hierarchies. Empty or failed inputs fail the complete batch.

The existing writer handles actual destination formats. For non-PST archive output, ZIPs contain the destination folder tree. Size-limited parts use raw-byte grouping and then verify the actual finished archive length, recursively retrying at message boundaries when necessary. Folder metadata is included in each independent part; overhead can make a very small limit infeasible. ZIP integrity and the PST header/file size are checked, but a PST header is not a complete independent interoperability check. Existing format fidelity limitations apply. Temporary job data is cleaned after failure, and the UI publishes only fully converted jobs. A failed save can be retried without reconversion. The legacy browser exporter is unchanged.

Windows has a separate Tk frontend and native MinGW launcher using this same backend; the launcher requires installed Python and external format adapters as documented. Windows runtime has not been verified.

## Desktop format detection

The macOS Conversion and Mailbox Preview views share MailFormat.detect and run detect.py on selection and batch.py checks the disposable snapshot again. The detector checks signatures, paths and folder structure. For ZIPs it examines member names and samples a representative header where applicable. Full decoding happens during conversion. Wrapped mailbox files are streamed individually to generated private paths. Original member names become logical folders. No recursive ZIP unpacking is supported. A recognized OLM internal tree is passed directly to the OLM reader. Windows uses a native shell drop callback and the same detector.

An enclosing folder can contain multiple Apple Mail .mbox packages. The batch reader snapshots the enclosing folder, discovers its mailbox files and retains their relative package paths. The macOS destination setting stores a local folder path and is checked before each conversion.


Finder drops request the file URL representation first and fall back to URL objects. Preview indexes EML ZIP snapshots directly. Other detected formats, including zipped Apple Mail packages, use the batch folder exporter in private staging before indexing. Closing the preview releases its temporary files. Apple Mail table_of_contents and Finder metadata are excluded from the message inventory.
