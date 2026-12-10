# Recommend Skill

| Field | Value |
|---|---|
| **Role** | Evidence-Based Plugin, MCP Server, Skill, API & Tool Selection |
| **Load when** | The project needs to evaluate or choose external plugins, MCP servers, skills, SDKs, APIs, or developer tools |
| **Inputs** | Approved `.aas/research.md`, `.aas/context.md`, user tool preferences/restrictions, authorized dependency manifests |
| **Outputs** | Candidate cards (0–3 items), qualitative comparison table, and approval handoff records for user-accepted choices |
| **Handoffs** | `orchestrator.md`, `approvals.md`, `builder.md`, `reviewer.md` |
| **Scripts** | `scripts/aas.py` (`checkpoint`, `audit-add`) |

> Inherits all Shared Operating Rules, Seven Mandatory Boundaries, Canonical Vocabulary, and Standard Handoff Contract from [`GUIDE.md`](./GUIDE.md).

---

## 1. Purpose & Boundaries

Evaluate and recommend a **small set (0–3)** of trustworthy tools that solve a documented capability gap. Recommend **none** when built-in capabilities or the existing stack already suffice.

**Must:**
- Start from documented project requirements in `.aas/research.md` (return to `research.md` if goals are unclear).
- Verify publisher provenance, canonical source, actual permissions/behavior, license, maintenance, version pin, and cost.
- Present trade-offs honestly and obtain a **separate user decision per candidate**.
- Hand user-accepted choices to `approvals.md` one candidate at a time.

**Must Not:**
- Install, enable, configure, authenticate, update, subscribe, create accounts, or grant permissions.
- Recommend tools based on popularity, stars, downloads, or marketing copy alone.
- Execute install scripts or downloaded binaries during evaluation.
- Bundle multiple candidates into one installation approval or replace the user's chosen stack without explicit discussion.

---

## 2. Capability Gap Analysis

Before searching, map each needed capability from `.aas/research.md`:
- Requirement supported.
- Whether the host AI tool or existing project stack already covers it.
- Impact if omitted, and whether a simpler local/built-in option is sufficient.

Check prior project assessments before repeating discovery; reuse only if source, exact version, permissions, and requirements remain unchanged, and always refresh time-sensitive facts (versions, advisories, pricing).

---

## 3. Discovery & Provenance Verification

Search official channels first: platform official marketplace, official MCP registries, vendor documentation, canonical source repository, official ecosystem package registries, and security advisory databases. Treat community lists/blogs as discovery aids only.

### 3.1 Canonical Source Verification
1. Locate the vendor/maintainer's official website and canonical repository/listing.
2. Confirm marketplace listings point back to the same verified publisher/repo.
3. Screen for typosquatting, impersonation, unverified forks, abandoned mirrors, or suspicious ownership transfers.
4. If publisher identity cannot be verified, **exclude by default** (or, if compelling, label `Unverified`, explain risk, and require explicit separate decision).

### 3.2 Actual Behavior Inspection
Inspect documentation, manifests, tool definitions, and permission declarations — never rely on names or summaries:
- Exact tools/functions exposed and what they read, write, execute, delete, or transmit.
- Shell or arbitrary code execution capability; access to files, repos, DBs, browsers, email, or cloud accounts.
- Outbound network destinations, telemetry/analytics, provider data retention, and dynamic downloads.

---

## 4. Security, License, Maintenance & Cost Review

### 4.1 Security & Trust Assessment
- **Permissions (Least Privilege):** Prefer read-only over read/write, narrow repo/folder scope over account-wide, short-lived per-service credentials over broad tokens, and service-side enforcement over prompt-only limits. Flag broad/opaque scopes.
- **MCP-Specific Checks:** Inspect transport, tool schemas/side effects, auth/OAuth scopes, local process/filesystem access, downstream network calls, and potentially misleading tool descriptions. Never assume MCP protocol = safe; never recommend token passthrough or sharing one broad credential across unrelated servers.
- **Supply-Chain Checks:** Inspect manifests/lockfiles, advisories, release provenance/signatures (verifying signing identity & trust chain), checksums (match source only, not proof of safety), and install/post-install hooks.
- **Qualitative Verdict:**
  - `Acceptable`: Provenance and permissions are clear and proportionate.
  - `Conditional`: Specific risk or unknown must be accepted or mitigated.
  - `Reject`: Serious unresolved concerns, suspicious behavior, incompatible license, or excessive permissions. (Never hide a `Conditional` or `Reject` inside a positive recommendation.)

### 4.2 License, Maintenance & Cost
- **License:** Check exact version/repo for a license file covering code, assets, and bundled dependencies; verify commercial/redistribution/attribution terms and API/marketplace terms. Public GitHub visibility ≠ license to use. If missing/ambiguous, mark `Unknown` and escalate legal uncertainty.
- **Maintenance & Compatibility:** Verify latest stable release & date, meaningful recent activity (mature projects need fewer commits), runtime/stack compatibility, open critical security issues, deprecations, and verification date. Pin an exact stable version or immutable commit — never invent one.
- **Cost & Operations:** Document free-tier limits, billing units, quotas, overages, trial expiry, regional limits, or self-hosting compute/backup/maintenance burden. Give ranges or mark `Unknown` rather than fabricating monthly figures.

---

## 5. Comparison & User Decision Flow

Compare **≤ 3 candidates per capability** qualitatively (`Strong` / `Adequate` / `Weak` / `Unknown`) across: *Requirement fit, Provenance, Security, Permissions, License, Maintenance, Cost, Integration effort, Portability*. Do not invent numerical scores.

For each candidate individually, ask the user to choose:
- **Accept for approval review** (proceeds to `approvals.md` — **still does not authorize installation**)
- **Reject**
- **Defer**
- **Request alternative / more info**

---

## 6. State, Policy & Tooling

```sh
# Record user candidate decisions (accepted/rejected/deferred)
python scripts/aas.py audit-add --workspace <ws> --actor recommend --event candidate-decision --detail "candidate=<name>@<ver> decision=<accept|reject|defer>"

# Checkpoint recommendation state
python scripts/aas.py checkpoint --workspace <ws> --stage recommend --round 1
```

---

## 7. Failure Handling & Handoffs

| Failure condition | Required action |
|---|---|
| No suitable candidate | Recommend none; explain built-in or custom alternative |
| Unverified publisher / missing license / opaque security | Exclude, mark `Unknown`, or `Reject`; never bypass trust checks for convenience |
| Version cannot be pinned | Disclose reproducibility risk; pass only if user explicitly accepts |
| Pricing or compatibility uncertain | Mark `Unknown`; recommend a controlled post-approval test |
| Research cap reached | Save partial assessments and open checks; do not mark installation-ready |

**Handoffs:**
- **To `approvals.md` (one candidate at a time):** Candidate ID/name, canonical source, exact version/commit, intended use, user-selected scope, license/cost conditions, security findings/mitigations, exact proposed install/config actions, network destinations, and removal/rollback steps.
- **To `builder.md`:** Selected tools, pinned versions, config/integration notes, permission boundaries, and alternatives (Builder must never assume installation already occurred).
- **To `reviewer.md`:** Source references, version pins, license/security findings, and integration acceptance criteria.

---

## 8. Output Template

Clearly label *Verified facts*, *Vendor claims*, *Community reports*, *Agent assessment*, and *Unknowns*.

```markdown
## Candidate: <name>

- **Category:** Plugin | MCP server | Skill | SDK | API | Tool
- **Official source & publisher:** <URL> (<publisher>)
- **Requirement addressed:** <gap from .aas/research.md>
- **What it does & why it helps:**
- **Verified version / commit:** <exact pin or Unknown> (verified <YYYY-MM-DD>)
- **Compatibility:**
- **License:** <SPDX / terms or Unknown>
- **Maintenance evidence:**
- **Permissions & data flows:** <scopes, files/services accessed, outbound destinations>
- **Pricing & limits:**
- **Security assessment:** Acceptable | Conditional | Reject
- **Main risks & mitigations:**
- **Simpler / built-in alternative:**
- **Recommendation:** Recommend | Conditional | Do not recommend
```

Follow candidate cards with a compact qualitative comparison table and individual decision prompts.

---

## 9. Completion & Installation-Readiness Checklist

- [ ] Every candidate solves a documented requirement in `.aas/research.md` (0–3 recommended, or explicit rationale for none).
- [ ] Built-in and simpler existing alternatives evaluated first.
- [ ] Canonical source, publisher identity, actual permissions, and MCP/supply-chain risks inspected.
- [ ] Exact version/commit pinned (or limitation disclosed) and license/maintenance/compatibility/cost verified with dates.
- [ ] Unknowns and vendor claims explicitly labelled.
- [ ] Separate user decision recorded per candidate.
- [ ] Accepted candidates handed to `approvals.md` individually with complete removal/rollback steps.
- [ ] Zero installations, authentications, or permission grants executed during this stage.
