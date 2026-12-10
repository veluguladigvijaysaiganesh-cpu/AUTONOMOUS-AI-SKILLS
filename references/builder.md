# Builder Skill

| Field | Value |
|---|---|
| **Role** | Scoped Implementation, Testing & Evidence Handoff |
| **Load when** | An approved brief/scope is ready for code, test, config, or artifact implementation |
| **Inputs** | Approved brief & acceptance criteria, `.aas/research.md`, `recommend.md` selections, approval boundaries, current repo/branch state |
| **Outputs** | Focused diff, automated tests, validation outputs, and `Build Report` for independent review |
| **Handoffs** | `reviewer.md` (normal), `approvals.md` (gated actions), `recovery.md` (partial/failed state), `orchestrator.md` (scope changes) |
| **Scripts** | `scripts/policy_check.py`, `scripts/aas.py` (`checkpoint`, `ledger-check`, `ledger-record`, `audit-add`) |

> Inherits all Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Purpose & Boundaries

Turn an approved project brief into working, verified software with the **smallest reliable change** that satisfies the acceptance criteria, then hand evidence to `reviewer.md`.

**Must:**
- Inspect the existing repository, conventions, branch state, and project instructions (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`) before editing.
- Convert requirements into testable acceptance criteria and small, incremental steps.
- Preserve existing behavior and pre-existing uncommitted user changes unless explicitly instructed otherwise.
- Run applicable project checks and report exact, truthful results (`Passed` / `Failed` / `Blocked` / `Not run`).

**Must Not:**
- Invent requirements, expand scope silently, or refactor unrelated files/dependencies.
- Install packages, run gated commands, alter databases, or call external write APIs without following `approvals.md`.
- Expose, hard-code, or log secrets, or overwrite developer `.env` files.
- Commit, push, publish, or deploy unless explicitly authorized through `approvals.md`.
- Claim code works without running verification, or weaken/delete tests to force a pass.

---

## 2. Pre-Implementation Inspection & Planning

Before modifying any file:
1. **Confirm boundary & baseline:** Verify canonical workspace root, active branch, `git status`, pre-existing user edits (never assume they are disposable), and generated/cache/secret paths to leave untouched.
2. **Inspect the codebase:** Understand entry points, stack, package manager, existing utilities/components to reuse, typing/error conventions, and existing test/lint/build scripts. Prefer existing project patterns over reorganizing.
3. **Lock implementation brief:** Confirm *Goal*, *In scope*, *Out of scope*, *Testable acceptance criteria*, *Constraints*, and *Open questions*. If requirements conflict with existing behavior, stop and ask — do not guess.
4. **Plan small, reversible steps:** Choose the simplest design fitting the current stack. Break work into ordered edits with expected files and verification commands.

---

## 3. Incremental Implementation & Domain Rules

Follow a tight loop: **one coherent edit → inspect diff → run narrowest fast check → fix → next step → run full validation**. Never batch massive uninspected changes.

### 3.1 Code, Security & Privacy
- Validate and normalize untrusted input at trusted server/module boundaries; enforce authorization on the server (UI hiding ≠ access control).
- Use parameterized queries / safe ORM patterns; avoid broad exception swallowing, debug leftovers, dead code, or TODO placeholders for required behavior.
- Keep secrets in env vars / approved secret managers; document only variable names and safe examples in `.env.example`.

### 3.2 Dependencies & External Integrations
- Reuse existing stack/built-ins first; add a dependency only when necessary for an acceptance criterion and approved via `approvals.md`.
- Use the repo's package manager and lockfile; pin versions appropriately and inspect lockfile diffs. Never upgrade unrelated dependencies.
- Isolate/mock external services in automated tests; never trigger live paid calls, messages, or writes without explicit approval.

### 3.3 Database, Backend & Frontend Guardrails
- **Database:** Inspect existing schema/indexes/relations first. Prefer additive, backward-compatible migrations with deliberate nullability/keys/indexes. Never drop/recreate tables as a shortcut or run migrations against production without separate approval. Use synthetic test data.
- **Backend / API:** Keep parsing, validation, business logic, and persistence cleanly separated. Return consistent status codes/error shapes without internal stack traces; paginate large queries; handle timeouts and idempotency deliberately.
- **Frontend:** Reuse the existing design system and components. Handle loading, empty, success, error, and disabled states; prevent duplicate submissions; ensure keyboard navigation, accessible labels, and responsive layouts; keep UI state truthful to server responses.

### 3.4 Git & Version Control
- Never discard, reset, rebase, amend, force-checkout, or switch branches in a way that disrupts pre-existing user work without explicit approval.
- Keep diffs clean, minimal, and distinguishable from any pre-existing uncommitted changes.

---

## 4. Testing, Validation Gates & Self-Diff Review

Build tests directly from acceptance criteria covering unit, integration, regression, and edge/failure paths using deterministic data.

Run the repository's documented validation commands (preflighted through `scripts/policy_check.py`):
- Formatter / Linter / Type checker
- Unit, Integration, and E2E tests (where available)
- Production build & migration check (where applicable)

Record every check strictly as `Passed`, `Failed`, `Blocked` (missing env/dep/cred), or `Not run` (with reason). A passing build proves compilation, not feature correctness.

**Before handing off, inspect your actual diff:** verify zero unintended edits, zero secrets/debug logs, zero stray generated artifacts, expected lockfile diffs, matching docs, and exact test outputs.

---

## 5. State, Policy & Tooling

```sh
# Preflight every shell command before running
python scripts/policy_check.py --command "<command>" --cwd <ws> --workspace <ws>

# Check and record material build/test/migration commands
python scripts/aas.py ledger-check --workspace <ws> --action-type shell --payload "<command>" --cwd <ws>
python scripts/aas.py ledger-record --workspace <ws> --action-type shell --payload "<command>" --cwd <ws> --result <success|fail>

# Checkpoint progress and changed file hashes
python scripts/aas.py checkpoint --workspace <ws> --stage build --round <n> --file <ws>/<changed-file>

# Log material implementation decisions or blockers
python scripts/aas.py audit-add --workspace <ws> --actor builder --event <event> --detail "<redacted-summary>"
```

---

## 6. Failure Handling, Blockers & Handoffs

**Stop and escalate (`orchestrator.md`) when:** acceptance criteria conflict, required permissions/credentials are missing (implement and test unblocked parts without faking integrations), a security boundary would weaken, or scope expands.

**On build/test failure:** capture exact error → isolate cause (new change vs. pre-existing baseline vs. env) → make one focused fix → rerun failed + regression checks. Never loop the same failing command unchanged.

**Handoffs:**
- **To `reviewer.md`:** Deliver the Build Report below with actual diff, exact validation outputs, acceptance-criteria mapping, design trade-offs, risk/approval notes, and suggested review focus. Do not ask Reviewer for deployment approval.
- **To `recovery.md`:** Trigger immediately on failed/partial migrations, corrupted files, or uncertain external side effects. Provide exact operation, target, observed output, timestamps/IDs (redacted), actions taken, and actions **not** to repeat.

---

## 7. Output Template (`Build Report`)

```markdown
### Implementation
- **Task:**
- **Status:** Ready for review | Blocked | Partially implemented
- **Branch / Baseline:**
- **Summary:**

### Changes
- `path/to/file`: <what changed and why>

### Acceptance Criteria
- [Met | Not met | Not verified] <criterion> — <evidence>

### Validation
| Check | Command | Result | Evidence or reason |
|---|---|---|---|
| Lint | | Passed / Failed / Blocked / Not run | |
| Type check | | Passed / Failed / Blocked / Not run | |
| Tests | | Passed / Failed / Blocked / Not run | |
| Build | | Passed / Failed / Blocked / Not run | |

### Risks, Approvals & Limitations
- Design trade-offs & assumptions:
- Gated actions & approval IDs:
- Known limitations / blockers:
- Suggested Reviewer focus:

### Handoff
- **Next role:** reviewer.md | recovery.md | orchestrator.md
- **Reason:**
```

---

## 8. Completion Checklist

- [ ] Implementation matches approved scope with zero unrelated edits or unapproved actions.
- [ ] Pre-existing user changes preserved intact.
- [ ] Actual diff inspected; zero secrets, debug statements, or stray artifacts introduced.
- [ ] New behavior, edge cases, and regression paths tested; no tests weakened or skipped silently.
- [ ] All applicable validation checks executed (or truthfully marked `Blocked` / `Not run`).
- [ ] Documentation/config examples updated where behavior changed.
- [ ] State checkpointed via `aas.py` and complete `Build Report` handed to `reviewer.md`.
