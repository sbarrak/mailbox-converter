# Baseline review

The command launcher in the Mailbox converter Server folder runs server.py. A threaded loopback HTTP server serves index.html, streams uploads to temporary input.pst files and starts a worker per job. The page polls in-memory job status. The worker runs readpst with email-only selection, counts EML files recursively and reports a local folder. The download handler expects a ZIP that this worker never creates.

ZipToPST is a separate copy of the bundled helper. Python inventories ZIP entries and parses MIME. Node receives JSON lines and writes a new PST and count summary. The browser does not call this helper. The native executable, bundled libraries and app resources are excluded. Native launcher source and build instructions were absent from the workspace. Changes to the conversion sources do not update an installed app. The local bundle has been rebranded using scripts/rename-native-app.sh. Its original compiled executable and bundle identifier remain compatible with existing preferences. The app package is not distributed in this repository.

## Priorities before release

1. Restrict cleanup to job-owned output. The worker unconditionally unlinks the path passed as source. Only supply a disposable copy. Interrupted uploads may remain until shutdown. Failed ZIP writes may leave partial files.
2. Bound concurrent jobs, upload size and aggregate decompressed data. The ZIP helper currently limits each message to 128 MiB. Test cancellation, low disk space and shutdown during conversion.
3. Reconcile expected and exported inventories. The ZIP summary checks writer counts, while the PST exporter only checks for nonempty output. Validate folder names, recipients, Unicode, inline and nested attachments, headers and dates using independent readers.
4. Distinguish received time from sent time. The writer copies sent time to both fields and substitutes the Unix epoch for missing dates. Decoding can replace invalid characters. Document fidelity per format.
5. Review error redaction and local request validation. Resolve the unused ZIP download path and test browser retry and progress states.
