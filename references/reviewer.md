# Reviewer Skill

| Field | Value |
|---|---|
| **Role** | One Independent Reviewer Agent (Verification, Regression & Quality Gate) |
| **Load when** | Builder completes a step/round and deterministic checks are ready for review |
| **Inputs** | `.aas/contract.md`, `changes` table, `checks.py` & `secret_scan.py` outputs, `index.py changed` & `impact` |
| **Outputs** | Compact findings (`<= 5` per round), `review_cache` & `bugtests` rows, pass/fail gate decision |
| **Handoffs** | `builder.md` (fixes), `deploy.md` (zero failing checks), `recovery.md` (breaker/rollback), `orchestrator.md` |
| **Scripts** | `scripts/checks.py`, `scripts/secret_scan.py`, `scripts/index.py`, `scripts/aas.py`, `scripts/policy_check.py` |

> Inherits Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. One Reviewer Agent (Fresh Context)

- There is **one** reviewer agent. It **never writes features**; it may write a **failing test that proves a bug**.
- Start from a **fresh context** made of `.aas/contract.md`, the list of changes (`changes` table), and the script results — **not** the builder's reasoning.
- Load only **changed hunks** and the **files they affect** (`index.py changed` and `index.py impact`), plus **one full pass** near the end.

---

## 2. Deterministic Checks (`scripts/checks.py` & `scripts/secret_scan.py`)

Run `scripts/checks.py` in order, **cheapest first**:
1. Linters
2. Type checks
3. Unit and integration tests
4. Build
5. Environment-variable check (compare code reads against `.env.example`)
6. Contract check (where possible)
7. Smoke test (start the real app, call every route, load every page)

Output is compact JSON with logs trimmed to the **first error plus the last 30 lines**. Every command goes through the `approvals.md` flow and the ledger:

```sh
python scripts/checks.py --workspace <ws> --list                              # exact commands for the ACTION PREVIEW; runs nothing
python scripts/checks.py --workspace <ws> --only tests --decision approve     # one approved command at a time
```

Without the user's `approve`, commands report `blocked` (fail closed). `skipped` means the tool or a smoke runner is missing — report it, never count it as passed.

Run `scripts/secret_scan.py` to scan code, config, logs, and git history for API keys, tokens, and passwords (file and line only; never print secret values). Keys must come only from environment variables or a secret store, never hard-coded, logged, or sent to client-side code. Also run dependency vulnerability scans and static flaw scans (injection, unsafe file access, unvalidated input) when the tools exist and the user approves.

---

## 3. Media Copyright & Policy Risk Check (Every Round)

For video and other media, run the copyright and policy risk check **every round**:
- **Audio:** check for copyrighted music.
- **Visuals:** check clips, images, and footage for likely third-party content.
- **Metadata:** check titles and metadata for misleading or restricted material.

Each finding carries its **exact timestamp** and **reason** and goes to the builder to replace the track, trim/remove the clip, or use royalty-free/licensed material. Recheck until nothing is flagged.

> **Honest disclosure:** No check can guarantee a platform will not flag the video; the risk is lowered, not removed.

---

## 4. Compact Error Report & Result Cache

Format one line per finding:

```text
id | check | file:line | expected | actual | snippet (<=20 lines) | likely scope
```

- Merge duplicates.
- Send **at most 5 findings per round**, highest severity first (`python scripts/aas.py findings --workspace <ws> --file <findings.json>` merges, sorts, and caps them).
- Never send raw logs.
- **Result cache (`review_cache` table):** key results by file hash and check version. Skip files whose own hash and dependency hashes are unchanged. Clear the cache when the plan or contract changes (`aas.py cache-clear`).

---

## 5. Regression Prevention & Test Quality

- Write a **failing test for each bug before fixing it** and keep it in the suite (`aas.py bugtest-add --finding-id REV-001 --test-path <path> --description "..."`).
- After a fix, run the **affected tests first**, then the **full suite**. Always run the **full suite before exit**.
- If a fix **raises the number of failing checks**, roll back to the last checkpoint (`aas.py resume`) and try a different approach.
- Check test quality: every contract route covered, every fixed bug pinned, no trivially passing tests.

---

## 6. Loop & Exit Gate

Loop: **Builder fixes → deterministic checks run → Reviewer checks → findings go back → repeat.**

- **Exit only when every check passes with zero failing checks:** tests, linters, builds, connections between parts, full end-to-end run, all security checks, and (for media) copyright/policy check. That state is the `APPROVED` review decision: `checks.py` reports `passed: true`, `secret_scan.py` reports `clean: true`, and no finding is open. Any `skipped` check must be named in the report.
- Never exit early on partial success and never deliver a project with a known failing check.
- If a round cap or circuit breaker triggers first (`recovery.md`, `aas.py breaker`), stop and report clearly what is still failing.
