# Changelog

## Unreleased

### Added

- Imported existing browser exporter and ZIP-to-PST helper with writer notices. Added development rules, baseline review and synthetic conversion checks (#1). No application logic changed.

### Fixed

- Enclosing Apple Mail folders were rejected because detection only checked for an immediate mbox file. Detect nested mailbox packages and convert each while preserving its path (#15).
- Choosing a destination for every conversion interrupted the workflow. Display a remembered destination with a Change button and start only when Convert is selected (#15).
- Mailbox Preview reported no EML messages for zipped Apple Mail exports because it selected the reader by extension. Share conversion detection, decode mailbox ZIPs before indexing, and accept Finder file URL data in both drop areas (#13).

- Repaired the launcher, documentation and tests referencing the previous server folder name after it was renamed locally (#5).

### Changed

- Renamed the browser page, command launcher and local native app to Mailbox Converter (#5). Added a repeatable native bundle rebranding script. Conversion directions, formats and output paths are unchanged.

### Added

- Recovered the original native SwiftUI app source and archive conversion and preview adapters from the prior development workspace. Added source compilation and asset generation scripts and native build instructions (#7).

### Changed

- Renamed the shared helper and bundle resource directory to Mailbox Converter Backend. Rebuilt the native app with the unified product name (#7).

### Added

- Same-format batch conversion with separate source folder prefixes, single ZIP/PST output, uncompressed folder output and strict decimal MB/GB size-limited independent archive parts (#9).
- Experimental Windows x64 native launcher, local Python/Tk conversion UI and cross-build script; Windows runtime validation pending (#9).

### Fixed

- OLM member validation previously accepted drive-qualified or Windows device paths because it checked only slash traversal. Reject unsafe Windows member components before extraction (#9).
- Selected-file controls hugged the drop-zone border because the stack had no inner padding and the list expanded to its maximum height. Centered the compact filename block and reserved consistent interior spacing for the icon, list and actions (#9).
- Conversion identified every ZIP as EML from its extension, which could omit other mailbox types. Inspect ZIP inventories on selection and conversion, keep mailbox paths distinct, and reject mixed recognized formats (#11).

### Added

- Detect dropped mail files and folders in desktop Conversion, including loose EML files, same-format mailbox ZIPs and Windows Explorer drops (#11).
