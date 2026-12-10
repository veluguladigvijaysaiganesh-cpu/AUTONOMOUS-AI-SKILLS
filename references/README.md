# References Index

Start with [**GUIDE.md**](./GUIDE.md) for the full architecture overview, shared operating rules, canonical decision vocabulary, handoff contract, CLI reference (`scripts/aas.py` and `scripts/policy_check.py`), and worked examples.

Load only the specialist skill required for the current stage:

| File | Role / Stage | Load When | Primary Output |
|---|---|---|---|
| [`GUIDE.md`](./GUIDE.md) | Operator & Usage Guide | First-time setup, shared rules, handoff format, or CLI usage | Operating reference |
| [`orchestrator.md`](./orchestrator.md) | Orchestrator | Multi-stage task requiring routing, state tracking, and gates | Task Brief, Final Report |
| [`research.md`](./research.md) | Research | Investigation, safety triage, architecture, or scoping needed | `.aas/research.md` |
| [`recommend.md`](./recommend.md) | Recommend | Selecting a plugin, MCP server, API, SDK, skill, or tool | Candidate cards & comparison |
| [`approvals.md`](./approvals.md) | Approvals | Any action needing policy preflight or explicit user approval | Action Preview & Approval Record |
| [`builder.md`](./builder.md) | Builder | Implementing an approved change within workspace scope | Diff, validation evidence, Build Report |
| [`reviewer.md`](./reviewer.md) | Reviewer | Independently checking an implementation before next stage | Findings & Review Decision |
| [`recovery.md`](./recovery.md) | Recovery | Failed command, partial write, incident, or uncertain state | Timeline, Recovery Plan & Report |
| [`deploy.md`](./deploy.md) | Deploy | Releasing a reviewed, authorized revision to an environment | Release Record & Live Verification |
