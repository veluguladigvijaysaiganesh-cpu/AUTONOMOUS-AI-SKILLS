# Builder Skill

| Field | Value |
|---|---|
| **Role** | Single Full-Stack Implementation Agent (Frontend, Backend, APIs, DB, Wiring, Tests, Docs) |
| **Load when** | Overall plan, `.aas/contract.md`, and estimate are approved |
| **Inputs** | `.aas/contract.md`, `.aas/context.md`, `.aas/research.md`, `index.py impact` output |
| **Outputs** | Small diffs, `.aas/contract.md`, `.aas/context.md` (with content hash), `changes` rows, checkpoints |
| **Handoffs** | `reviewer.md`, `approvals.md`, `recovery.md`, `orchestrator.md` |
| **Scripts** | `scripts/index.py` (`scan`, `impact`, `changed`, `record-change`, `context-write`, `context-verify`), `scripts/aas.py` (`approve`, `checkpoint`, `ledger-check`, `ledger-record`, `audit-add`), `scripts/policy_check.py` |

> Inherits Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. One Builder Agent

There is **one** builder agent for the entire project: frontend, backend, APIs, database, wiring, tests, and documentation. Keep output short and documentation terse.

---

## 2. Mandatory Pre-Code Artifacts

1. **`.aas/contract.md` first (before any code):**
   - Routes, request and response shapes
   - Shared types
   - Database schema
   - Required environment variables (names only, never values)
   - Exact file path where each part lives
2. **`.aas/context.md` (with content hash):**
   - Goal, stack, structure, key decisions, and pointer to `.aas/contract.md`
   - Write it with `python scripts/index.py context-write --workspace <ws> --body-file <draft.md>`; it stores a SHA-256 content hash (`<!-- context-hash: <sha256> -->`).
   - Both Builder and Reviewer read `.aas/context.md` first instead of replaying conversation history; `index.py context-verify` exits `1` if it was edited without refreshing the hash.
   - Rebuild `.aas/context.md` and refresh its hash **only** when the plan or structure changes.

---

## 3. Minimal Context & Targeted Edits

- **Load only what the step needs:** the files being changed plus their direct dependencies from `python scripts/index.py impact`.
- **Never re-read unchanged files:** skip files whose hash in `.aas/state.json` or `index.py` has not changed. Never read the whole project.
- **Impact check before editing:** before editing a function or file, run `index.py impact` to see what depends on it. Change the minimum needed. Do not improve or refactor unrelated code in the same step.
- **Small diffs only:** return small diffs, not whole files.
- **Workspace boundary:** write **only** inside the canonical workspace root.

---

## 4. Approval, Ledger, Checkpoint & Verification Rules

- **Approval flow:** every command and file action goes through `approvals.md` (exact `ACTION PREVIEW`, then `aas.py approve` with the user's decision). The ledger inside `approve` stops identical actions from repeating; record each outcome with `aas.py ledger-record`.
- **After every step:**
  1. Run `python scripts/aas.py checkpoint --workspace <ws> --stage build --round <n> --file <changed-file>`
  2. Record the edit in the `changes` table via `python scripts/index.py record-change`
- **Never mark your own work as passed.** Verification and pass/fail decisions belong to `reviewer.md` and the check scripts (`scripts/checks.py`, `scripts/secret_scan.py`).

---

## 5. Model & Effort Selection

- Use the **stronger model** for architecture, contract design, and hard bugs.
- Use the **cheaper model** or **lower reasoning effort** for formatting, documentation, and routine steps.
- If the host tool cannot switch models mid-session, state that explicitly and adjust reasoning effort instead.

---

## 6. CLI Quick Reference

```sh
python scripts/index.py scan --workspace <ws>
python scripts/index.py impact --workspace <ws> --target <file-or-symbol>
python scripts/index.py changed --workspace <ws>
python scripts/index.py record-change --workspace <ws> --step <step> --path <file> --hash-before <h1_or_empty> --hash-after <h2_or_empty> --summary "<terse summary>"
python scripts/index.py context-write --workspace <ws> --body-file <draft.md>
python scripts/index.py context-verify --workspace <ws>
python scripts/aas.py checkpoint --workspace <ws> --stage build --round <n> --file <ws>/<file>
```
