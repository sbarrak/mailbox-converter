# Changelog

## Unreleased

### Added

- Imported existing browser exporter and ZIP-to-PST helper with writer notices. Added development rules, baseline review and synthetic conversion checks (#1). No application logic changed.

### Fixed

- Repaired the launcher, documentation and tests referencing the previous server folder name after it was renamed locally (#5).

### Changed

- Renamed the browser page, command launcher and local native app to Mailbox Converter (#5). Added a repeatable native bundle rebranding script. Conversion directions, formats and output paths are unchanged.

### Added

- Recovered the original native SwiftUI app source and archive conversion and preview adapters from the prior development workspace. Added source compilation and asset generation scripts and native build instructions (#7).

### Changed

- Renamed the shared helper and bundle resource directory to Mailbox Converter Backend. Rebuilt the native app with the unified product name (#7).
