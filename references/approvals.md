# Approvals Skill

| Field | Value |
|---|---|
| **Role** | Action Gating, Policy Preflight & Permission Control |
| **Load when** | Any action touches the user's environment (shell, file reads/writes, installs, network, git, DB, code-executing tests, deployments) |
| **Inputs** | Proposed exact action, workspace root, prior stage context (`research.md`, `recommend.md`, `contract.md`) |
| **Outputs** | Policy result (`allow`/`block`), `ACTION PREVIEW`, pending actions list, ledger & audit entries, final plan/contract approval |
| **Handoffs** | `orchestrator.md`, `builder.md`, `reviewer.md`, `recovery.md`, `deploy.md` |
| **Scripts** | `scripts/policy_check.py`, `scripts/aas.py` (`approve`, `ledger-check`, `ledger-record`, `audit-add`, `redact`, `grant`, `revoke`, `permissions`) |

> Inherits Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Scope: What Needs Approval

Send **every action that touches the user's environment** through the approval flow:
- Shell commands (including read-only commands)
- File reads and file writes
- Package, tool, or plugin installs
- Network requests and external API calls
- Git actions (commit, branch, push, etc.)
- Database work (queries, migrations, writes)
- Tests that execute code
- Deployments and uploads

**No approval needed:** Internal reasoning and plain text generation.

**One action, one approval:** Each action gets its own preview and its own approval, including read-only commands. Never bundle, imply, or reuse an approval.

---

## 2. Policy Preflight First (`scripts/policy_check.py`)

Before showing any preview for a shell command, run:

```sh
python scripts/policy_check.py --command "<single-command>" --cwd <resolved-cwd> --workspace <workspace-root>
```

- If `policy_check.py` returns `block` (exit `1`), **do not ask the user**; report the block and stop.
- **Policy blocks apply even when the user would approve.**
- Do not run chains (`;`, `&&`, `||`), pipes (`|`), loops, subshells (`$()`, `` `...` ``), or compound commands unless each part is previewed and approved on its own.
- If a script cannot be split, show the **whole script** and its **full behavior**, and run it only if the user knowingly approves that exact script.
- Show the result after each run and **ask again for every retry**.

---

## 3. Ledger Fingerprint & Exact-Action Binding

Bind each approval to the exact preview using the ledger fingerprint (`scripts/aas.py ledger-check`):
- Fingerprint covers `action_type`, `payload`, `working_folder`, and `input_hashes`.
- **Any change** to the command, arguments, folder, target, or environment invalidates the approval and requires a **new preview and new approval**.
- **Ledger `hit`:** Nothing runs, so nothing needs approving again. Never ask for the same approval twice in a row.
- **Ledger `blocked` (prior failure):** Do not retry blindly; diagnose root cause or route to `recovery.md`.

---

## 4. Action Preview Format

Present this exact preview for every gated action. Never preselect an option or use pressuring wording. Never show secret values; name the type of secret and redact it with `scripts/aas.py redact`.

```text
ACTION PREVIEW
Action ID: <APR-XXX>
Fingerprint: <ledger-fingerprint>
Exact command / action: <literal full command + args or exact file/API action>
Agent: <orchestrator | research | recommend | builder | reviewer | recovery | deploy>
Working folder: <absolute canonical workspace path>
Files & resources used: <exact paths/resources and how each is used>
Operation type: <reads | writes | deletes | installs | executes | connects | deploys>
Network destination: <exact host/endpoint or None (local only)>
Risk & impact: <Low | Medium | High | Critical — specific side effects>
Estimated cost & time: <estimate or Unknown>
Rollback plan: <concrete rollback steps or Not practical>
Reason: <one-line reason>

Choices: [Approve this action] [Deny] [Cancel task]
```

---

## 5. Permission Model & Least Privilege

- Each plugin declares the permissions it needs: `file_read`, `file_write`, `network`, `shell`.
- The user approves each permission **one by one**. Grant **least privilege** only.
- Use `scripts/aas.py grant` to record granted permissions and `scripts/aas.py revoke` to revoke them at any time.
- **Fresh confirmation is always required for:**
  1. Installing a plugin
  2. Running anything outside the workspace
  3. Using credentials
  4. Pushing to GitHub
  5. Deploying
- **Agents never approve on the user's behalf.**
- Install **only approved plugins**, pinned to an **exact version or commit** and verified by **checksum** where available. Never install from a moving branch (e.g., `main`, `latest`).

---

## 6. Fail Closed

- If the AI tool cannot show approval prompts, **do not run the action**.
- Offer the documented alternative: the user replies in chat with exactly `Approve <ACTION-ID>` (for example: `Approve APR-001`). Anything else — negations, other IDs, bundled IDs, "looks good" — is not approval.
- If even that is impossible (or on denial, cancellation, timeout, or ambiguous reply), **run nothing**.

---

## 7. Data Limits & Privacy

- Use **only** the user's prompt, the workspace folder, and the API keys the user provides through environment variables.
- **Never** read other files or personal data outside the workspace.
- Keep everything local unless the user approves otherwise.
- **Never** store the keys themselves in state, previews, ledger payloads, or audit logs.

---

## 8. Audit Logging & Pending Actions

- Log every **approved**, **denied**, and **cancelled** action, **install**, **grant**, **revoke**, and **policy block** with `scripts/aas.py audit-add`.
- Keep a visible list of pending actions (`pending_actions` / `ACTION PREVIEW` queue) until each is approved, denied, cancelled, or blocked.

```sh
# One call enforces policy preflight, ledger, the user's decision, fingerprint binding, and audit (exit 1 = do not run)
python scripts/aas.py approve --workspace <ws> --action-type shell --payload "<cmd>" --cwd <ws> --action-id APR-001 --decision <user's answer: approve|deny|cancel|timeout>
python scripts/aas.py approve --workspace <ws> --action-type shell --payload "<cmd>" --cwd <ws> --action-id APR-001 --method chat --chat-reply "<user's literal reply>"

# After running an approved action, record the outcome so it is never repeated blindly
python scripts/aas.py ledger-record --workspace <ws> --action-type shell --payload "<cmd>" --cwd <ws> --result <success|fail>

# Manual audit entries (installs, grants, revokes are logged automatically by grant/revoke)
python scripts/aas.py audit-add --workspace <ws> --actor approvals --event <install|policy_block|...> --detail "<redacted-detail>"
python scripts/aas.py revoke --workspace <ws> --subject <plugin-or-agent> [--permission <perm>]
```

Pass `--decision` only as the user's actual answer; the default (`unanswered`) fails closed.

---

## 9. Overall Plan & Contract Gate

Before building starts, end the planning/approvals phase by asking the user to approve the **overall plan**, including the **final `.aas/contract.md`** and the **token/reserve estimate**. Do not write implementation code until the user explicitly approves.
