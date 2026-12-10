# Approvals Skill

| Field | Value |
|---|---|
| **Role** | Action Gating, Policy Preflight & Permission Control |
| **Load when** | Any action reads sensitive targets, modifies files/data, executes commands, accesses networks/APIs, installs tools, pushes Git changes, or deploys |
| **Inputs** | Proposed exact action, workspace root, prior stage context (`research.md`, `recommend.md`, `builder.md`, `recovery.md`, `deploy.md`) |
| **Outputs** | Deterministic policy result (`allow`/`block`), `ACTION PREVIEW`, gate decision (`ALLOW`/`ASK`/`BLOCK`/`INVALID`), ledger & audit entries |
| **Handoffs** | `orchestrator.md`, `builder.md`, `reviewer.md`, `recovery.md`, `deploy.md` |
| **Scripts** | `scripts/policy_check.py`, `scripts/aas.py` (`ledger-check`, `ledger-record`, `audit-add`, `redact`) |

> Inherits all Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Purpose & Boundaries

Ensure every consequential action executes only within an explicit, exact-action-bound, enforceable permission boundary. Approval is a **security control, not a formality**.

**Must:**
- Classify every proposed operation and split compound/multi-step commands into separately reviewable actions.
- Run deterministic policy preflight (`scripts/policy_check.py`) before shell execution and enforce canonical workspace path boundaries.
- Produce an accurate, concise `ACTION PREVIEW` disclosing scope, targets, network destinations, side effects, cost, and rollback.
- Bind each approval to the exact action, target, working directory, payload, and input hashes (`single-use` by default).
- Fail closed on denial, cancellation, timeout, missing policy script, or unavailable approval mechanism.

**Must Not:**
- Override a hard policy `block` — even if the user asks to proceed.
- Treat silence, dialog dismissal, timeout, vague wording ("looks good"), or prior/unrelated consent as approval.
- Pressure the user, hide side effects/hooks/lifecycle scripts behind a harmless summary, or include secret values in previews or logs.
- Silently add persistent host allow-rules or convert single-use approval into standing permission.

---

## 2. Action Classification & Risk Matrix

If an operation spans categories, split it. Never downgrade a required approval for convenience.

| Risk | Scope / Examples | Required Handling |
|---|---|---|
| **Low** | Reversible, workspace-contained reads/inspection | Follow configured host policy; disclose operation; never read outside workspace or credential stores |
| **Medium** | Workspace file writes/renames, local builds/tests, dependency/config edits | Preview affected paths/commands, run `policy_check.py`, obtain approval per policy |
| **High** | Network/API calls, package/plugin/MCP installs, auth/security config, non-prod DB changes, broad scopes | Explicit single-use `ACTION PREVIEW` and user approval bound to exact target & scopes |
| **Critical** | Destructive deletes/resets, production DB writes/migrations, cloud infra, deployments, Git pushes/force-pushes, public publishing, external messages/uploads, credential rotation | Dedicated fresh approval, explicit irreversible-impact & backup/rollback check, strong confirmation |

### Domain-Specific Preview Requirements
- **Writes:** Exact paths, whether existing files will be overwritten; never silently replace user work.
- **Execution & Compound Commands:** Exact executable, args, resolved `cwd`, and any triggered hooks/lifecycle scripts (`npm`/`pip` install hooks, Git hooks, build plugins). Split `;`, `&&`, `||`, pipes, `$()`, and subshells. Never run uninspected downloaded scripts.
- **Network & External APIs:** Exact host/endpoint, data categories transmitted, auth method (short-lived, least-privilege; never creds in CLI args/URLs), cost/quota, TLS/redirect limits.
- **Credentials & Accounts:** Service/account identity, minimum OAuth/token scopes, storage location, revocation steps. Never ask users to paste secrets into chat or project files; use env vars or host secret managers.
- **Databases:** Provider/instance, verified environment (`local`/`dev`/`staging`/`production`), schema/tables/row scope, locking/transactions, backup/restore readiness, reversibility. Stop if target environment cannot be verified.
- **Git, Publishing & Deploy:** Repo/account, branch/commit range, files, remote, visibility/audience, target environment, artifact identity, env-var names only, rollback/unpublish method. Fresh approval per destination/event.
- **Plugin / Skill / MCP Installs:** Install **one candidate at a time**. Include canonical source, publisher, pinned version/commit, license, install command/config diff, files added, exposed tools/permissions, network destinations, arbitrary-code capability, and removal steps. Re-verify installed version matches preview afterward.

---

## 3. Two-Layer Enforcement Model

Markdown rules alone cannot enforce security. Always combine:

### Layer A: Deterministic Policy Preflight (`scripts/policy_check.py`)
Run before every shell command:

```sh
python scripts/policy_check.py --command "<single-command>" --cwd <resolved-cwd> --workspace <workspace-root>
```

- Returns `{"decision": "allow" | "block", "reason": "..."}` (exit `0` = `allow`, exit `1` = `block`).
- Hard-blocks: workspace escapes, `..` traversal, symlink escapes, chained shell syntax, delete commands, shell downloaders (`curl`, `wget`, `iwr`, etc.), inline script flags (`-c`, `-e`, `-EncodedCommand`), hidden execution, unresolved env-var paths, and system mutators (`sudo`, `reg`, `systemctl`, etc.).
- **A policy `allow` is NOT human approval.** A policy `block` **cannot** be overridden by user approval.
- For file operations, resolve `.`/`..` and symlinks immediately before execution to prevent TOCTOU escapes; invalidate approval if filesystem state changes between preview and execution.

### Layer B: Human Approval Gate & Host Controls
Evaluate and emit one gate decision:
- **`ALLOW`:** Satisfies hard policy AND has valid, explicit, unexpired authorization (or permitted read-only policy).
- **`ASK`:** Passes policy preflight; pause and present `ACTION PREVIEW` with three un-preselected choices: **Approve**, **Deny**, **Cancel task**.
- **`BLOCK`:** Violates hard policy, workspace boundary, or safety rule. Do not execute; explain boundary and suggest a compliant alternative.
- **`INVALID`:** Request is malformed, ambiguous, or missing material fields (target, command, environment). Correct and resubmit.

Use native host sandbox and permission controls (Claude Code permission modes/hooks, Codex sandbox/approval policy, Antigravity deny > ask > allow rules & terminal sandbox). If the host cannot enforce confirmation for a gated operation, stop and provide the command for the user to run manually.

---

## 4. Approval Lifecycle & Exact-Action Binding

```text
PROPOSED -> PREVIEWED -+-> DENIED / CANCELLED / EXPIRED / BLOCKED (no execution)
                       +-> APPROVED -> REVALIDATED -+-> INVALID -> EXPIRED
                                                    +-> VALID -> EXECUTING -+-> COMPLETE
                                                                            +-> FAILED
                                                                            +-> UNKNOWN -> RECONCILE (recovery.md)
```

**Revalidate immediately before execution:**
1. Confirm approval is explicit, unused, and unexpired.
2. Check duplicate/prior-failure status via `scripts/aas.py ledger-check` (fingerprinted on `action_type`, `payload`, `cwd`, and `input_hashes`).
3. Re-resolve paths/targets and confirm command, arguments, payload, destination, environment, and input hashes are unchanged.
4. Re-run `scripts/policy_check.py` for shell commands.
5. Execute only the exact previewed operation, then record outcome with `scripts/aas.py ledger-record` and `audit-add`.

**Any material change** (command, args, script, path, DB, branch, host, payload, scopes, or input hashes) invalidates the approval and requires a fresh preview.

**Duplicate & Timeout Rules:**
- Ledger `hit` (completed): Reuse prior result when safe; do not repeat side effects.
- Ledger `blocked` (prior failure): Do not retry blindly; diagnose and fix root cause first.
- Uncertain/timed-out outcome: Never assume failure; route to `recovery.md` to reconcile actual state before retrying.

---

## 5. State, Policy & Tooling

```sh
# 1. Preflight command
python scripts/policy_check.py --command "<command>" --cwd <ws> --workspace <ws>

# 2. Check ledger for duplicates or prior failures
python scripts/aas.py ledger-check --workspace <ws> --action-type shell --payload "<command>" --cwd <ws> --file <ws>/<input-file>

# 3. Log approval request / decision (redact secrets first)
python scripts/aas.py audit-add --workspace <ws> --actor approvals --event <previewed|approved|denied|blocked> --detail "approval_id=APR-001 risk=Medium decision=ASK"

# 4. Record execution result after running
python scripts/aas.py ledger-record --workspace <ws> --action-type shell --payload "<command>" --cwd <ws> --file <ws>/<input-file> --result <success|fail>
```

Never store secrets, tokens, passwords, private keys, or unnecessary personal data in previews, ledger payloads, or audit rows. Verify redaction with `scripts/aas.py redact --text "..."` when in doubt.

---

## 6. Failure Handling & Handoffs

| Failure condition | Required action |
|---|---|
| User denies | Stop; record denial; do not pressure or rephrase repeatedly; offer safer alternative only if useful |
| User cancels | Stop at safest point; checkpoint; report what did and did not happen |
| Timeout / no response / ambiguous reply | Expire approval; treat as unapproved |
| Policy script missing or errors | **Fail closed** for guarded actions |
| Audit write fails on high/critical action | Halt execution until auditability is restored |
| Partial or uncertain execution | Halt retries; hand off to `recovery.md` |

**Handoffs:**
- **To `builder.md` / `deploy.md`:** Approved exact preview, scope restrictions, approval ID, and expiry rules.
- **To `reviewer.md`:** Approval IDs, policy results, ledger fingerprints, and audit log events.
- **To `recovery.md`:** Rules for partial/uncertain execution and separate approval requirements for rollbacks/restores.

---

## 7. Action Preview Template

Omit non-applicable fields or mark `Not applicable`. Never include secret values (identify credential type/env var name only).

```text
ACTION PREVIEW
Approval ID: <APR-XXX>
Risk: Low | Medium | High | Critical
Role: builder | reviewer | recovery | deploy | other
Action: <plain-language summary>
Exact command / API call: <literal command+args or method+endpoint>
Working directory: <absolute canonical workspace path>
Targets: <exact files, DB/tables, resources, branch, or recipients>
Reads / Writes / Deletes: <exact changes & overwrite status>
Network & Permissions: <host/data sent, required scopes>
Cost / Quota: <estimate or Unknown>
Expected result: <observable outcome>
Risks & Irreversible effects: <specific side effects>
Backup / Rollback: <method or Not available>
Policy preflight: allow | block | Not applicable
Approval expires: Single-use / current session
Decision choices: [Approve] [Deny] [Cancel task]
```

---

## 8. Completion & Verification Checklist

- [ ] Action classified by type and risk; compound commands split before preflight.
- [ ] `scripts/policy_check.py` passed (`allow`) for every shell command; no hard `block` overridden.
- [ ] Canonical target paths verified inside workspace (including symlink resolution).
- [ ] Exact `ACTION PREVIEW` presented without secrets or pressuring language.
- [ ] Explicit, single-use, unexpired approval verified and revalidated immediately before execution.
- [ ] `scripts/aas.py ledger-check` / `ledger-record` and `audit-add` recorded cleanly with zero exposed secrets.
- [ ] Plugin/MCP installs gated one candidate at a time; pushes/deploys/DB changes gated per destination.
- [ ] Denial, cancellation, timeout, or unavailable approval resulted in zero execution.
