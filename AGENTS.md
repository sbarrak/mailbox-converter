# Mailbox Converter development

## Before editing
- Read README.md and docs/ARCHITECTURE.md. Check status, open issues and PRs. Preserve unrelated work. If another writer owns overlapping changes, coordinate before editing. Never reset a synced folder to resolve a conflict.
- Use one GitHub issue and one branch per task, including docs. Record scope, branch, expected outcome and blockers. Reference the issue in commits and close via the PR. Keep private details out of GitHub. If Git access fails, report what is local and what reached GitHub.
- Keep changes scoped. Explain any compatibility break, new dependency or migration before implementing it. Obtain approval for destructive actions and external data transfers.

## Mail safety
- Only use generated synthetic messages for tests. Never commit mail, exports, keys, private paths or raw converter logs. Inspect the actual staged files even when ignored patterns exist.
- Treat inputs as read-only. Only pass disposable copies to code that unlinks its input. Use fresh output directories, reject unsafe paths and remove only files owned by the current job. Keep conversion offline and HTTP bound to loopback.
- Preserve hierarchy, headers, dates, Unicode, bodies and attachment bytes where supported. Document losses. Verify counts against a known inventory where possible. Distinguish incomplete, empty and failed jobs from success.
- Edit source outside the app bundle. Preserve upstream licenses. Never copy signing material or publish a binary without verifying provenance and redistribution terms.

## Verification and delivery
- Run bash scripts/check.sh before each commit. Stop on failure. Add a regression test for each fix. Exercise real converters with synthetic input for format changes. Record skips and untested platforms.
- For UI changes run the app and check selection, drag and drop, keyboard, progress, failure, retry and success at desktop and narrow widths. Observe transitions in motion. Report what was actually seen.
- Review git diff --stat and the staged diff before committing. For every fix add symptom, cause and resolution under Fixed in CHANGELOG.md in the same commit. Update affected docs and tests together.
- No version bump for docs, tests or tooling. Agree on the first release version with the owner. After that increment patch by default for fixes. Ask before minor or major changes. Keep release version, changelog, tag and notes consistent.
- Open a PR with Closes #N, validation and remaining risks. Never auto-merge. Require explicit permission per merge and release. After merge sync main and delete only the merged task branch after verifying no unique work remains. Tag only the tested main commit.
- Stop test processes and remove disposable fixtures. Hand off unresolved findings and verification limits explicitly.
