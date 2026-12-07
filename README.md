<<<<<<< HEAD
# autonomous-ai-skills

A workspace-scoped workflow skill for taking a plain prompt or idea through research, recommendations, planning, implementation, review, delivery, and (when approved) deployment. It includes local checkpoints, an action ledger, a hash-chained audit trail, token-range estimates, redaction, and a conservative shell policy check.

## Install

Copy this folder into the location used for custom agent skills, preserving its name and subfolders.

- **Claude:** install as a Claude skill by placing the folder in the applicable Claude skills directory (for Claude Code, `.claude/skills/autonomous-ai-skills/` in the project or user skill directory). Claude discovers the `SKILL.md` entry point.
- **Antigravity:** add the folder to the agent skills directory configured by your Antigravity installation and keep `SKILL.md`, `scripts/`, and `references/` together.
- **Codex:** place the folder under `$CODEX_HOME/skills/autonomous-ai-skills/` (or the user skills directory configured for Codex). Restart or refresh the agent if the skill list is cached.

From the skill folder, initialize state for a workspace:

```sh
python scripts/aas.py init --workspace /path/to/workspace
```

Run all tests from this folder with one command:

```sh
python -m pytest -q
```

Install the pinned test dependency with `python -m pip install -r requirements-test.lock`.

## Privacy

This skill has no telemetry or network upload code. The state and ledger utilities read and write only inside the selected workspace, and hash contents only for workspace-local input files. The policy checker resolves paths to decide whether to block them, but does not read contents outside the workspace or write there. The tools do not read environment variables, retrieve credentials, or manage secret stores. Common secret-looking strings are redacted before local state, ledger, and audit persistence; pattern matching is not exhaustive, so keep secrets out of supplied paths and text.

The `.aas/` directory stores `state.json` (current stage, round, estimate/reserve, file hashes, and open findings) and `aas.db` (action fingerprints and redacted payloads, checkpoints, decisions, redacted audit rows, and findings). These are local. To delete all skill-created state, remove the workspace's `.aas/` directory.

## Commands

See `python scripts/aas.py --help` and `python scripts/policy_check.py --help`. Policy checks are conservative: split shell chains, review commands, and run each part through the checker. A policy block cannot be overridden by user approval.
=======
# AUTONOMOUS-AI-SKILLS
>>>>>>> 6090cae681cf412b15d77fa3650b64b11488bb54
