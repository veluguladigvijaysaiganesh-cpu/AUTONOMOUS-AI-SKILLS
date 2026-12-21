# Recovery Skill

| Field | Value |
|---|---|
| **Role** | Health Checks, Smart Retry, Checkpoints, Circuit Breaker & Safe Fallbacks |
| **Load when** | Before each stage, during the build-review loop, or when an operation fails, stalls, or hits a cap |
| **Inputs** | Workspace state (`.aas/state.json`, `.aas/aas.db`), error logs (redacted), round/finding history |
| **Outputs** | Health report, error fingerprint & retry decision, checkpoint/rollback, breaker report, safe fallback |
| **Handoffs** | `approvals.md`, `builder.md`, `reviewer.md`, `deploy.md`, `orchestrator.md` |
| **Scripts** | `scripts/aas.py` (`health_check`, `classify_error`, `smart_retry`, `check_circuit_breaker`, `checkpoint`, `resume`, `audit-add`) |

> Inherits Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Health Checks (Before Each Stage & During Loop)

Run `aas.health_check` before each stage and during the build-review loop to verify:
1. Workspace is writable
2. State (`.aas/state.json` and `.aas/aas.db`) is valid
3. Required tools are present
4. Dependencies are installed
5. Target ports are free (when starting a server)
6. Application answers health/smoke requests (when running)

---

## 2. Smart Retry & Error Fingerprinting

Fingerprint every error (`digest` of error class + normalized message) and classify it:
- **Transient errors** (network timeout, rate limit, locked file): retry with exponential backoff **2s, 4s, 8s** at most **3 times**.
- **Deterministic errors** (syntax error, type error, missing symbol, policy block, assertion failure): **never repeat the same action** — force a changed approach.

---

## 3. Checkpoint & Resume

- Save a checkpoint (`aas.py checkpoint`) after every step.
- Resume from the last known-good checkpoint (`aas.py resume`) after a forced stop or when a fix raises the number of failing checks.
- Optional `git commit` per checkpoint **only with explicit user approval** via `approvals.md`.

---

## 4. Circuit Breaker (Default Caps — User-Configurable)

Stop the loop immediately when any breaker condition triggers:
- The **same finding fails 3 fix attempts**
- **Findings do not drop for 3 consecutive rounds**
- **Round cap is reached:** `8` for `light` and `ordinary` work, `12` for `heavy` work
- A **token or money cap** set by the user is reached

When triggered, report clearly:
1. What failed
2. What was tried
3. A suggested next step

---

## 5. Safe Fallbacks

- **Reviewer unavailable:** run deterministic checks (`scripts/checks.py`, `scripts/secret_scan.py`) only and mark the result **not reviewed**.
- **Fix made things worse:** roll back to the last checkpoint (`aas.py resume`) and try a different approach.
- **Deployment fails:** deliver the working local project with clear run instructions.
- **Tool missing:** report the missing tool clearly and **never install it without explicit user approval**.
