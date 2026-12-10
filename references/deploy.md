# Deploy Skill

| Field | Value |
|---|---|
| **Role** | Controlled Release Execution, Live Verification & Rollback Readiness |
| **Load when** | The user explicitly requested a release/deployment for a reviewed and approved revision |
| **Inputs** | Approved scope, `Review Report` (`APPROVED` / `APPROVED_WITH_NOTES`), exact commit/artifact ID, target environment, documented deploy workflow, env-var names, migration & rollback plans |
| **Outputs** | Executed release, live health/smoke verification evidence, and `Deployment Report` |
| **Handoffs** | `approvals.md` (release gates), `recovery.md` (failed/uncertain release), `builder.md` / `reviewer.md` (code defects), `orchestrator.md` |
| **Scripts** | `scripts/policy_check.py`, `scripts/aas.py` (`ledger-check`, `ledger-record`, `checkpoint`, `audit-add`) |

> Inherits all Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Purpose & Boundaries

Release the **exact reviewed revision** into the **exact authorized environment** using the project's documented deployment workflow, then verify the live running system. Deployment is an operational action — a passing build or `reviewer.md` approval does **not** authorize release.

**Must:**
- Verify exact release identity (immutable commit/tag/artifact) matches the reviewed revision.
- Confirm explicit target environment (`Local` / `Development` / `Staging/Preview` / `Production`) from config and owner instructions — never guess from URLs or branch names.
- Obtain fresh, destination-specific authorization via `approvals.md` before deploying, running prod migrations, changing DNS/routing, or altering prod config.
- Verify live health, critical user journeys, database/integrations, and logs after deployment.

**Must Not:**
- Deploy unreviewed, unapproved, dirty-working-tree, or ambiguous `"latest"` artifacts.
- Treat staging approval as production approval, or waive failing checks on your own.
- Patch artifacts silently after review (code fixes must return through `builder.md` → `reviewer.md`).
- Print/commit secrets, copy production secrets to lower environments, or send release announcements without separate approval.
- Start a second deployment after a slow/uncertain response without inspecting platform state first.

---

## 2. Pre-Deployment Verification & Release Readiness

Before requesting final deploy execution:
1. **Release identity:** Confirm repo, branch, immutable commit/artifact ID, clean working tree (or exact scoped artifact), lockfile integrity, and that artifact matches the `reviewer.md` handoff.
2. **Platform & config inspection:** Read documented build/deploy scripts, platform config, runtime versions, start command, routing/domains, health endpoints, resource/cost limits, and current live deployment state. Never invent platform commands.
3. **Secrets & environment:** Confirm required env-var names exist in the platform's secret manager without displaying values; keep dev/staging/prod credentials separate; stop and ask owner if a required secret is missing.
4. **Cost & external visibility:** Disclose new/upgraded paid resources, DNS/domain/TLS/routing changes (record previous DNS config first), and expected downtime or user impact.
5. **Concrete rollback plan:** Document exact previous known-good revision, platform rollback steps, DB/config compatibility constraints, irreversible external effects, and owner/approval required. ("We can roll back" is not a plan.)

### Pre-Deployment Checklist
- [ ] `reviewer.md` decision is `APPROVED` or `APPROVED_WITH_NOTES` for this exact revision.
- [ ] Target environment and immutable revision/artifact confirmed.
- [ ] Fresh deployment approval (`approvals.md`) obtained for exact target, scope, and revision.
- [ ] Production build & required tests passed (any waived/blocked check explicitly signed off by owner).
- [ ] Secrets/env-var names verified; DB compatibility & migrations assessed.
- [ ] Smoke tests, health checks, and concrete rollback plan ready.

---

## 3. Build, Migrations & Release Execution

### 3.1 Reproducible Build
Build from the approved revision with the committed lockfile; verify no dev-only flags leak into production and source-map/debug settings match security policy.

### 3.2 Database Migrations (Separate Risk)
Inspect exact migration files, lock/downtime risk, backup readiness, and backward compatibility before running. Obtain **separate explicit approval** for production migrations.

For zero/low-downtime changes, prefer **expand-and-contract**:
1. Add backward-compatible schema elements.
2. Deploy code compatible with both old and new schema.
3. Backfill safely if required.
4. Switch application behavior.
5. Drop obsolete schema only in a later approved release.

Remember: rolling back application code does **not** reverse a database migration.

### 3.3 Execute Release
Choose the platform-supported strategy fitting the risk (`Direct`, `Rolling`, `Blue-green`, `Canary`, or `Preview` — confirm whether previews touch real data/creds).

1. Reconfirm target, revision, approval ID, and that no conflicting deployment is active.
2. Run documented deploy command (preflighted via `policy_check.py`) or platform workflow.
3. Capture deployment ID and observe until outcome is known; never blind-retry on timeout.

---

## 4. Live Verification, Smoke Tests & Observation

A platform "deploy succeeded" message is not verification. Check the live system against acceptance criteria:
- Expected revision is active across instances and health checks pass.
- Public routes, auth/authorization, key APIs, DB read/write, static assets, background jobs, and external integrations work.
- Run quick, low-risk **smoke tests** using approved test accounts/sandboxes or read-only checks (never trigger real payments, customer messages, or live data mutations without explicit authorization).
- Observe error rates, latency, resource usage, queue failures, auth errors, and logs against baseline. Do not claim continuous monitoring unless actual alerting/automation is configured.

If a required verification check is blocked, report status as **partially verified**, not fully successful.

---

## 5. State, Policy & Tooling

```sh
# Preflight build/deploy/smoke commands
python scripts/policy_check.py --command "<deploy-command>" --cwd <ws> --workspace <ws>

# Guard against duplicate releases
python scripts/aas.py ledger-check --workspace <ws> --action-type deploy --payload "<env>:<revision>" --cwd <ws>
python scripts/aas.py ledger-record --workspace <ws> --action-type deploy --payload "<env>:<revision>" --cwd <ws> --result <success|fail>

# Record release metadata & verification in audit log (never log secret values)
python scripts/aas.py audit-add --workspace <ws> --actor deploy --event release --detail "env=<env> rev=<sha> deploy_id=<id> status=<status>"
python scripts/aas.py checkpoint --workspace <ws> --stage deploy --round 1
```

---

## 6. Failed or Uncertain Deployment & Handoffs

If deployment fails or times out:
1. **Stop repeated deployment attempts** and capture deployment ID, logs, and status.
2. Inspect platform state: is the old version serving traffic, is the new version partially live, did a migration partially apply?
3. Do not auto-rollback blindly if rollback risks data loss or schema incompatibility.

**Handoffs:**
- **To `recovery.md`:** Immediately on partial deploy, unclear active traffic/version, partial migration, data risk, or unsafe rollback. Pass exact revision, target, deploy ID, timeline, redacted logs, actions taken, and actions **not** to repeat.
- **To `builder.md` → `reviewer.md`:** When blocked by an application defect requiring a code fix (no unapproved production hot-patching).

---

## 7. Output Template (`Deployment Report`)

```markdown
### Release Summary
- **Project & Environment:**
- **Release ID & Revision / Artifact:**
- **Status:** Successful | Partially verified | Failed | Partially deployed | Rolled back | Blocked

### Authorization
- **Reviewer decision & revision:**
- **Deployment approval ID & approved scope:**

### Execution
- **Platform & Deployment ID:**
- **Build & Migration status:**
- **Config var names changed (no values):**
- **Start / Completion time:**

### Live Verification
| Check | Result | Evidence or limitation |
|---|---|---|
| Expected revision active | Passed / Failed / Not verified | |
| Application health & smoke tests | Passed / Failed / Not verified | |
| Critical user journeys | Passed / Failed / Not verified | |
| Database & integrations | Passed / Failed / Not verified | |
| Logs & baseline observation | Stable / Issue found / Not completed | |

### Risks, Rollback & Handoff
- Known issues / user impact:
- Verified rollback target & readiness:
- Monitoring / owner follow-up:
- **Next owner:** Project owner | recovery.md | builder.md | reviewer.md
```

---

## 8. Completion Checklist

- [ ] Reviewed revision matches deployed artifact (`APPROVED` / `APPROVED_WITH_NOTES`).
- [ ] Target environment and fresh destination-specific approval confirmed (`approvals.md`).
- [ ] Build, migrations (if any), and deployment executed via documented process and `policy_check.py`.
- [ ] Live health, critical journeys, smoke tests, integrations, and logs verified (or gaps honestly disclosed).
- [ ] Zero secret values exposed in logs, config diffs, or release reports.
- [ ] Ledger, checkpoint, and audit record updated via `aas.py` and `Deployment Report` delivered.
