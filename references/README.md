# References Index

Start with [**GUIDE.md**](./GUIDE.md) for the architecture overview, shared operating rules, canonical status vocabulary, handoff contract, and the CLI reference for all five scripts.

Load only the file for the current stage:

| File | Role / Stage | Load When | Primary Output |
|---|---|---|---|
| [`GUIDE.md`](./GUIDE.md) | Operator & Usage Guide | First-time setup, shared rules, handoff format, or CLI usage | Operating reference |
| [`orchestrator.md`](./orchestrator.md) | Orchestrator | Multi-stage task requiring routing, state tracking, and gates | Task Brief, Final Report |
| [`research.md`](./research.md) | Safety Check & Research | Safety triage, investigation, architecture, or scoping | `.aas/research.md` |
| [`recommend.md`](./recommend.md) | Recommendations | Choosing a plugin, MCP server, API, SDK, skill, or tool | Candidate cards; user decision per candidate |
| [`approvals.md`](./approvals.md) | Approvals & Plan Gate | Any action touching the user's environment; final plan/contract approval | `ACTION PREVIEW`, `aas.py approve` result, audit entries |
| [`builder.md`](./builder.md) | Build | Plan, `.aas/contract.md`, and estimate approved | Small diffs, `.aas/context.md`, `changes` rows, checkpoints |
| [`reviewer.md`](./reviewer.md) | Review Loop | After each build step/round | `checks.py` / `secret_scan.py` results, ≤ 5 findings, exit gate |
| [`recovery.md`](./recovery.md) | Recovery | Before stages, during the loop, or on failure/stall/cap | Health report, retry decision, rollback, breaker report |
| [`deploy.md`](./deploy.md) | Delivery & Deployment | Zero failing checks; ready to deliver or publish | Delivery report, `deploy-gate` result, release audit entry |
