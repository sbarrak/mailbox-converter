# Development

Read AGENTS.md. Install Python 3.10 or later, Node.js 22 or later and libpst with readpst on PATH. Run `bash scripts/check.sh`. No package download is required by the test script. Tests generate mail in temporary directories and exercise both real conversion tools. They do not exercise native UI interaction, browser interactions or Outlook compatibility. For native development, see [native build instructions](docs/NATIVE_BUILD.md).

Use an issue and a short-lived branch. Review all staged paths, include test results and wait for owner approval before merging. See docs/ARCHITECTURE.md for open risks.
