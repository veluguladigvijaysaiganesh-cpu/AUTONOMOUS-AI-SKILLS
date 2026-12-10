# Recovery Skill

| Field | Value |
|---|---|
| **Role** | Incident Containment, State Reconciliation & Safe Recovery |
| **Load when** | An operation fails, interrupts mid-flight, corrupts/loses state, or leaves an uncertain external/database/deployment outcome |
| **Inputs** | Incident/failure report, exact attempted command/operation, timestamps/IDs, logs (redacted), prior checkpoints/backups, approval rules |
| **Outputs** | Incident severity, timeline, outcome classification, approved recovery execution, verification evidence, and `Recovery Report` |
| **Handoffs** | `approvals.md` (recovery actions), `builder.md` (code fix), `reviewer.md` (fix verification), `deploy.md` (corrective release), `orchestrator.md` |
| **Scripts** | `scripts/policy_check.py`, `scripts/aas.py` (`status`, `resume`, `ledger-check`, `audit-add`, `audit-verify`, `redact`) |

> Inherits all Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Purpose & Boundaries

Restore a damaged, failed, or uncertain system to a **known, safe, consistent state** while preventing additional harm and preserving evidence. Do not activate Recovery for ordinary local coding errors handled by `builder.md`; activate whenever state may be corrupted, duplicated, exposed, lost, or unknown.

**Must:**
- Stop ongoing damage and preserve logs, state, and diagnostics before attempting repairs.
- Establish the **actual state** through read-only inspection — never guess from an error message or timeout.
- Choose the narrowest, least-risky recovery strategy and obtain separate approvals (`approvals.md`) for gated recovery actions.
- Independently verify data integrity and behavior after recovery; escalate when safe recovery cannot be established.

**Must Not:**
- Blindly retry non-idempotent operations (payments, messages, account/order creation, publishing, paid provisioning, writes, migrations, deployments).
- Delete or rewrite logs/clocks/evidence, or restore an old backup without checking what newer data will be lost.
- Force-reset repos (`git reset --hard`, `git clean -fd`), mutate production to test a theory, or expose secrets in diagnostics.
- Stack multiple rollback/restore/repair attempts without verifying the outcome of each step.

---

## 2. Severity & First Response

### 2.1 Classify Severity (escalate immediately if impact grows)
- **`Critical`:** Ongoing data loss, active unauthorized access, exposed credentials, severe production outage, destructive action in progress, privacy/safety breach → Stop safely where authorized, preserve evidence, escalate immediately to owner.
- **`High`:** Significant data inconsistency, failed prod migration, widespread outage, uncertain financial/external side effect, major deploy failure → Contain, establish state, agree on recovery plan before acting.
- **`Medium`:** Limited workflow broken, damaged local dev env, narrow recoverable impact → Narrow verified repair.
- **`Low`:** Minor local issue with no persistent data/external impact → Simplest safe fix.

### 2.2 Stop, Preserve & Contain
1. Halt repeated failing attempts; identify automated jobs/retries that could worsen impact and pause them only if safe and authorized (use documented safe-stop procedures to avoid corrupting active transactions).
2. Preserve logs, error outputs, timestamps, request/transaction/deployment/migration IDs, and current state via read-only checks.
3. Apply **minimal containment** (e.g., disable broken integration, pause faulty job, block affected writes, shift traffic to healthy version, revoke confirmed-exposed credential) following `approvals.md`. Record exactly what was contained and when.

---

## 3. Reconstruct Timeline & Classify Actual State

Build a chronological timeline (last known good state → preceding change → commands/IDs → errors/timeouts → retries/interventions → observed state), separating facts from assumptions.

**Inspect read-only first:**
- **Files / Git:** File sizes/timestamps, `git status`, diffs, untracked/pre-existing user files vs. generated output.
- **Databases:** Schema/migration history, transaction state, record counts, duplicates, broken relations.
- **APIs / External:** Provider status/transaction lookup by request/idempotency ID, webhook/callback logs.
- **Deployments:** Active revision, traffic split, health checks, logs, schema/config compatibility across instances.

**Classify every uncertain operation strictly as:**

| Outcome | Meaning | Allowed Next Step |
|---|---|---|
| `Not started` | Evidence proves it never began | Safe to evaluate retry |
| `Failed before effect` | Stopped before mutating target | Diagnose cause, then decide retry |
| `Succeeded` | Intended effect completed | Verify correctness; **do not** duplicate |
| `Partially succeeded` | Subset of effects occurred | Map completed vs. missing parts; targeted repair/compensation |
| `Unknown` | Evidence cannot establish outcome | Continue read-only reconciliation or escalate — **never** convert `Unknown` into `Failed` to justify a retry |

---

## 4. Select Narrowest Strategy & Domain Playbooks

Choose the smallest safe strategy (document target state, data-loss risk, dependencies, reversibility, and verification first):
`No action` · `Retry` (confirmed unapplied or verified idempotent) · `Resume` (from verified checkpoint) · `Compensate` (deliberate inverse business action when irreversible) · `Rollback` · `Restore` (verified backup) · `Repair` (targeted forward fix) · `Escalate`.

### Domain Playbooks
- **Files & Git:** Preserve current state before editing; identify whether edits are user work, Builder work, or generated output; restore targeted paths instead of broad resets (`git reset --hard` / `git clean -fd` require explicit approval). Never overwrite uncommitted user work.
- **Database:** Confirm exact environment (`prod`/`staging`/`local`) and active writes; verify backup timestamp/scope and post-backup data loss; prefer targeted repair or forward migration over full restore. If restoring, preserve current DB state, test restore in isolation when practical, validate schema/records/permissions, reconcile post-backup writes, and never claim zero data loss without proof.
- **Migrations:** Stop reruns; inspect exact executed statements and transaction behavior; never mark a failed migration applied to bypass errors. Choose documented corrective migration or restore.
- **Deployments:** Check if code rollback is compatible with current DB schema/data (code rollback does not undo migrations or external side effects). Verify service health after any rollback/traffic shift.
- **Exposed Credentials / Sensitive Data:** Never copy secret values into reports (record identity/location only). Contain exposure, follow owner rotation/revocation process, check access logs, update dependent services, verify old credential fails. Escalate any suspected personal/regulated data exposure immediately to the owner (never make legal/notification decisions independently).
- **Irreversible External Side Effects** (emails, payments, published content, 3rd-party accounts): Verify provider state, identify affected users/resources, obtain approval for compensating action, and record original + compensation separately in the audit trail.

**If a recovery action itself fails:** Stop immediately, record what changed, reassess state, preserve new evidence, and escalate — never stack destructive repairs.

---

## 5. Recovery Approvals, Verification & Monitoring

- **Approvals:** Emergencies do not bypass `approvals.md`. Obtain fresh, action-specific approval for prod changes, destructive ops, restores/rollbacks, credential rotation, external compensations, or downtime-causing steps.
- **Post-Recovery Verification:** Independently verify files/builds/tests, DB schema/records/integrity, live service health/logs/critical journeys, and external provider state. Mark any unchecked item `Not verified` with remaining risk.
- **Monitoring:** Define concrete signals (error rate, latency, queue depth, retries, data consistency) and observation window; remove temporary containment only with authorization. Do not promise continuous monitoring unless actual alerting/automation is configured.

---

## 6. State, Policy & Tooling

```sh
# Check current state and audit-chain integrity
python scripts/aas.py status --workspace <ws>
python scripts/aas.py audit-verify --workspace <ws>

# Inspect ledger before any retry
python scripts/aas.py ledger-check --workspace <ws> --action-type <type> --payload "<payload>" --cwd <ws>

# Restore last known-good local state checkpoint (if appropriate)
python scripts/aas.py resume --workspace <ws>

# Preflight every recovery shell command
python scripts/policy_check.py --command "<recovery-command>" --cwd <ws> --workspace <ws>

# Log containment, reconciliation, and recovery actions (no secrets!)
python scripts/aas.py audit-add --workspace <ws> --actor recovery --event <contained|reconciled|recovered|escalated> --detail "<redacted-summary>"
```

---

## 7. Handoffs & Closure Criteria

- **To `builder.md`:** Only once environment is stable and no partial operation remains unreconciled. Pass root cause/hypothesis, affected files, reproduction steps, safe baseline, and constraints.
- **To `reviewer.md`:** Required for any code/config changes made during recovery (recovery ≠ independent review).
- **To `deploy.md`:** If a corrective release is needed, pass service state, target, compatibility/migration notes, env-var names only, health checks, and required approvals.

**Close only when:** actual state is known, damage is contained, approved recovery completed (or explicitly transferred to owner), integrity/behavior verified, uncertain external actions reconciled or escalated, remaining risks/data loss disclosed, and next owner accepted handoff. Keep open or `Escalated` if any critical question remains unanswered.

---

## 8. Output Template (`Recovery Report`)

```markdown
### Incident Summary
- **Incident ID:**
- **Severity:** Critical | High | Medium | Low
- **Affected project & environment:**
- **Status:** Investigating | Contained | Recovering | Monitoring | Escalated | Closed

### Impact & Operation State
- **Observed / potential impact & affected resources:**
- **Operation attempted:**
- **Outcome:** Not started | Failed before effect | Succeeded | Partially succeeded | Unknown
- **Evidence:**

### Timeline
| Time | Event | Evidence |
|---|---|---|

### Containment & Recovery
- **Containment applied:**
- **Strategy selected & rationale:**
- **Approval IDs:**
- **Actions executed & restore/rollback point:**

### Verification
| Check | Result | Evidence or limitation |
|---|---|---|
| Data integrity | Passed / Failed / Not verified | |
| Application behavior | Passed / Failed / Not verified | |
| External state | Passed / Failed / Not verified / Not applicable | |
| Monitoring | Stable / Issue remains / Not completed | |

### Remaining Risks & Handoff
- Possible data loss / unresolved questions / owner decisions:
- **Next owner:** builder.md | reviewer.md | deploy.md | Project owner
- **Required next action:**
```

---

## 9. Completion Checklist

- [ ] Repeated failing operations halted and logs/evidence preserved (secrets redacted).
- [ ] Actual state established via read-only inspection; uncertain outcomes never guessed as failed.
- [ ] Separate approvals (`approvals.md`) obtained for all gated containment/recovery actions.
- [ ] Narrowest safe recovery action executed; `policy_check.py` passed for all shell commands.
- [ ] Data integrity, application behavior, and external state independently verified.
- [ ] Audit trail recorded via `aas.py` and verified; remaining risks/data loss honestly disclosed.
