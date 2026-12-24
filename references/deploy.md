# Deploy & Delivery Skill

| Field | Value |
|---|---|
| **Role** | Final Security Gate, Delivery Summary, Documentation Pass & Controlled Deployment |
| **Load when** | Build and review loop has passed with zero failing checks and work is ready for delivery or deployment |
| **Inputs** | `.aas/contract.md`, `.aas/state.json`, `checks.py` & `secret_scan.py` results, target destination |
| **Outputs** | Security-gated delivery report, rewritten docs, pre-commit secret scan, deployment & audit entries |
| **Handoffs** | `approvals.md` (fresh approval per push/deploy/upload), `recovery.md` (failed deploy), `orchestrator.md` |
| **Scripts** | `scripts/secret_scan.py`, `scripts/checks.py`, `scripts/aas.py` (`deploy-gate`, `approve`, `audit-add`, `ledger-record`), `scripts/policy_check.py` |

> Inherits Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Final Security Gate & Delivery

Before delivering or deploying, run a **final full security check**:
1. Secret scan of code, config, logs, and git history (`python scripts/secret_scan.py --workspace <ws>`)
2. Dependency vulnerability scan (when tools exist and approved)
3. Common code flaw scan (injection, unsafe file access, unvalidated input)

**Block delivery and deployment if anything fails.**

When the security gate is clean, give the user:
- Project location
- Short summary of what was built
- How to run it
- Test results
- Remaining risks
- Final token and reserve report

### Documentation Rewriting Pass
Before delivering documentation, run **one short rewriting pass**:
- Plain everyday words, varied sentence length, natural and friendly voice
- Concrete examples taken from the actual project
- Remove filler, stock phrases, repeated sentence patterns, and over-formatting
- Keep every fact, command, and code sample exact; never invent details
- **Never claim the text will pass any AI detector**

---

## 2. Controlled Deployment & Pre-Commit Secret Scan

- Ask the user where to deploy or publish based on what was built:
  - **Code:** GitHub, Docker, or another host
  - **Video:** YouTube
- **Do nothing until the user explicitly confirms.**
- Credentials come **only** from environment variables or the tool's secret store — never from code. Use short-lived, minimal-scope tokens.
- Every `git push`, deployment, upload, and external data transfer requires its own **fresh approval** (`approvals.md`) showing exact scope and destination.
- Gate each release with `python scripts/aas.py deploy-gate --workspace <ws> --destination <e.g. github:main> --action-type <git_push|deploy|upload> --confirmed --decision <user's answer>`. It runs the pre-commit secret scan, requires the explicit confirmation, applies the approval, and returns `release_approved` (exit `1` otherwise). It does **not** deploy.
- After the real release, log the actual outcome: `aas.py audit-add --actor deploy --event release --detail "destination=... status=<succeeded|failed>"`.

---

## 3. YouTube Publishing Flow

- Use the official **YouTube Data API** with **Google OAuth sign-in by the user** — never ask for or use their password.
- In **one short model call**, draft:
  - Catchy, accurate title
  - Full description with timestamps where useful
  - Relevant tags and hashtags
  - Category
  - Thumbnail suggestion
  - Suggested privacy setting
- Keep all metadata honest and matched to the video (no misleading titles or tags).
- Show everything to the user for **approval and editing** before uploading.
- Confirm only that the `reviewer.md` **copyright and policy check passed** (never claim guaranteed platform clearance).
- Ask whether to **publish now** or **schedule** for a date, time, and time zone of the user's choice:
  - Use YouTube's scheduled publishing
  - Show the scheduled time for confirmation
  - Allow changing or cancelling it before it goes live

---

## 4. Cleanup Note

Tell the user how to remove everything the skill created:
- Delete `<workspace>/.aas/` (removes all local state, ledger, index, and audit data)
- Delete the project folder if they no longer want the generated project
