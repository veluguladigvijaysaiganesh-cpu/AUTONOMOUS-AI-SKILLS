# Autonomous AI Skills

A modular, workspace-scoped agent skill pack for taking a plain prompt or engineering task through research, tool recommendations, policy/approval gates, scoped implementation, independent review, incident recovery, and controlled deployment.

It pairs eight on-demand specialist role skills in `references/` with deterministic local tooling in `scripts/`: workspace checkpoints, an action ledger, an approval gate, a hash-chained audit log, a static dependency index, a fail-closed check runner, a secret scanner, recovery helpers (health, retry classification, circuit breaker), and a conservative shell policy checker.

## Repository Structure

```text
autonomous-ai-skills/
├── SKILL.md                  # Main agent entry point (five rules + role routing)
├── references/
│   ├── GUIDE.md              # Full operator guide, shared rules, handoffs & CLI usage
│   ├── README.md             # Quick directory index for references/
│   ├── orchestrator.md       # Multi-stage workflow routing, state machine & gates
│   ├── research.md           # Discovery, safety triage, architecture & scoping
│   ├── recommend.md          # Evidence-based plugin, MCP, skill & tool evaluation
│   ├── approvals.md          # Action previews, exact-action binding & policy preflight
│   ├── builder.md            # Incremental implementation, testing & Build Report
│   ├── reviewer.md           # Independent diff inspection, findings & Review Decision
│   ├── recovery.md           # Incident containment, state reconciliation & recovery
│   └── deploy.md             # Release identity verification, rollout & live checks
├── scripts/
│   ├── aas.py                # Local state, checkpoints, ledger, audit chain, permissions & recovery
│   ├── policy_check.py       # Conservative workspace shell-command preflight guard
│   ├── index.py              # Static SQLite file/dependency index and change tracker
│   ├── checks.py             # Deterministic check runner (lint, types, tests, build, env, contract, smoke)
│   └── secret_scan.py        # Secret scanner for code, config, logs, and git history
└── tests/                    # Automated pytest coverage for scripts
```

Read [**references/GUIDE.md**](./references/GUIDE.md) for how the roles fit together, shared rules, canonical decision states, and worked examples.

## Install

Copy this repository folder into your agent platform's skills directory, keeping `SKILL.md`, `references/`, and `scripts/` together:

- **Claude Code:** Place under `.claude/skills/autonomous-ai-skills/` (project or user skills directory). Claude discovers `SKILL.md` automatically.
- **Google Antigravity:** Place under `.agents/skills/autonomous-ai-skills/` (workspace) or `~/.gemini/config/skills/autonomous-ai-skills/` (global).
- **OpenAI Codex:** Place under `$CODEX_HOME/skills/autonomous-ai-skills/` and refresh/restart if the skill list is cached.

## Quick Start & Testing

Initialize local state for a target workspace:

```sh
python scripts/aas.py init --workspace /path/to/workspace
```

Preflight a shell command against workspace policy:

```sh
python scripts/policy_check.py --command "python -m pytest -q" --cwd /path/to/workspace --workspace /path/to/workspace
```

Install the pinned test dependency and run all tests from the repository root:

```sh
python -m pip install -r requirements-test.lock
python -m pytest -q
```

## Privacy & Local State

This skill has no telemetry or network upload code. What each script touches:

- `aas.py` and `index.py` read workspace files and write only inside `<workspace>/.aas/` (`state.json`, `aas.db`, `context.md`).
- `policy_check.py` only resolves paths; it never reads or writes file contents.
- `secret_scan.py` reads workspace text files and runs `git log -p` / `git check-ignore` locally. It reports kind, file, and line — never secret values.
- `checks.py` **executes the project's own lint/test/build commands** in the workspace, and only after the user's approval (it fails closed by default). Those commands may do whatever the project's code does, so preview them with `--list` first.

Common secret patterns are redacted before state, ledger, audit, and check output are stored, though pattern matching is not exhaustive — supply secrets via environment variables and keep them out of CLI arguments and tracked files. To remove all skill-created state from a project, delete `<workspace>/.aas/`.

## Commands

See `python scripts/<script>.py --help` and [**references/GUIDE.md**](./references/GUIDE.md) §6 for full CLI usage. A `policy_check.py` block cannot be overridden by user approval.
