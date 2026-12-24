# Changelog

## 0.3.0

- Security: chat approval now requires the exact reply `Approve <ACTION-ID>`. Previously a substring match let "Do not Approve APR-1" or "Approve APR-10" approve `APR-1`.
- Fail closed: `checks.py` no longer auto-approves its own commands. Added `--list` (preview exact commands) and `--only <check>` (one approval per command).
- Every documented helper is now a CLI subcommand, so agents never need inline `python -c`, which the policy blocks: `aas.py approve`, `health`, `classify-error`, `breaker`, `cache-clear`, `bugtest-add`, `bugtest-list`, `findings`, `deploy-gate`; `index.py context-write`, `context-verify`.
- `deploy_gate` returns `release_approved` instead of `deployed`, because it gates a release and does not perform one.
- `index.py changed` no longer reports every file missing from the last checkpoint as "added". Impact search uses an adjacency map, and the DB path is workspace-checked.
- `secret_scan.py` skips git-ignored `.env*` files (listed in `skipped_gitignored_env`) instead of blocking every deploy, and reads git output as UTF-8.
- `checks.py`: resolves `npm` to `npm.cmd` on Windows, adds a 15-minute timeout, redacts output, reports the smoke test as `skipped` when no runner is supplied, accepts `export KEY=` in `.env.example`, and stops treating URLs and version strings in the contract as missing files.
- Docs: removed stale "Section N" cross-references, pointed role files at real CLI commands, mapped `APPROVED` to concrete check results, and corrected the README privacy statement (`checks.py` runs project commands; `secret_scan.py` reads git history).
- Added `tests/test_optimizations.py` (16 regression tests).

## 0.2.0

- Connected the full pipeline with `index.py`, `checks.py`, `secret_scan.py`, approvals, the review/recovery loop, and the deploy gate, plus tests.
- Restructured the role-based reference skills and added `references/GUIDE.md`.

## 0.1.0

- Initial workflow skill, local state/ledger/audit CLI, workspace policy checker, and pytest coverage.
