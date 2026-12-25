# Development

Read AGENTS.md. Install Python 3.10 or later, Node.js 22 or later and libpst with readpst on PATH. Run `bash scripts/check.sh`. No package download is required by the test script. Tests generate mail in temporary directories and exercise both real conversion tools. They do not test the native launcher, browser interactions or Outlook compatibility.

Use an issue and a short-lived branch. Review all staged paths, include test results and wait for owner approval before merging. See docs/ARCHITECTURE.md for open risks.
