#!/usr/bin/env python3
"""Deterministic check runner (cheapest first) with log trimming and approval/ledger integration."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aas  # noqa: E402

IGNORE_DIRS = {".git", ".aas", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}
TRACKED_EXTS = {".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".json", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".lock"}
CONTRACT_PATH_EXTS = {"py", "js", "jsx", "ts", "tsx", "mjs", "cjs", "json", "toml", "yaml", "yml", "sql", "html", "css", "md", "go", "rs", "java", "rb", "php", "sh"}
COMMAND_TIMEOUT_SECONDS = 900
ENV_READ_RE = re.compile(
    r"""(?:os\.environ(?:\.get)?\s*[\[(]\s*|os\.getenv\s*\(\s*|process\.env\.)['"]?([A-Z][A-Z0-9_]{1,})"""
)
ERROR_LINE_RE = re.compile(r"(?i)\b(error|failed|exception|traceback|fatal|syntaxerror|typeerror)\b")


def detect_project_type(workspace: str | Path) -> str:
    root = Path(workspace).expanduser().resolve()
    if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists() or any(root.glob("*.py")) or any((root / "tests").glob("*.py") if (root / "tests").is_dir() else []):
        return "python"
    if (root / "package.json").exists():
        return "node"
    return "generic"


def trim_log(output: str) -> str:
    lines = output.splitlines()
    if not lines:
        return ""
    first_err_idx = None
    for i, line in enumerate(lines):
        if ERROR_LINE_RE.search(line):
            first_err_idx = i
            break
    tail = lines[-30:]
    if first_err_idx is not None and first_err_idx < max(0, len(lines) - 30):
        return "\n".join([lines[first_err_idx], "..."] + tail)
    return "\n".join(tail)


def check_env_vars(workspace: str | Path) -> dict:
    root = Path(workspace).expanduser().resolve()
    env_example = root / ".env.example"
    declared: set[str] = set()
    if env_example.is_file():
        for line in env_example.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key = line.split("=", 1)[0].strip()
                declared.add(key[len("export "):].strip() if key.startswith("export ") else key)

    referenced: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in {".py", ".js", ".ts", ".jsx", ".tsx", ".mjs"}:
                text = p.read_text(encoding="utf-8", errors="replace")
                for m in ENV_READ_RE.finditer(text):
                    referenced.add(m.group(1))

    missing = sorted(v for v in referenced if v not in declared)
    passed = (len(missing) == 0) if referenced else True
    return {
        "name": "env_check",
        "status": "passed" if passed else "failed",
        "referenced": sorted(referenced),
        "declared": sorted(declared),
        "missing_in_env_example": missing,
    }


def check_contract(workspace: str | Path) -> dict:
    root = Path(workspace).expanduser().resolve()
    contract = root / ".aas" / "contract.md"
    if not contract.is_file():
        return {"name": "contract_check", "status": "skipped", "reason": "no .aas/contract.md"}
    text = contract.read_text(encoding="utf-8", errors="replace")
    # Check backticked relative file paths (known source/config extensions only, to avoid URLs/versions)
    mentioned = {
        m for m in re.findall(r"`([A-Za-z0-9_./-]+\.([A-Za-z0-9]+))`", text)
        if m[1].lower() in CONTRACT_PATH_EXTS
    }
    missing = sorted(p for p, _ in mentioned if not (root / p).exists() and not p.startswith(".env"))
    return {
        "name": "contract_check",
        "status": "passed" if not missing else "failed",
        "missing_files": missing,
    }


def run_gated_command(
    workspace: Path,
    name: str,
    command: str,
    *,
    exec_args: list[str] | None = None,
    files: list[str] | None = None,
    decision: str | None = None,
    approval_method: str = "prompt",
    chat_reply: str | None = None,
) -> dict:
    gate = aas.evaluate_approval(
        workspace,
        "shell",
        command,
        workspace,
        files=files,
        action_id=f"CHK-{name}",
        decision=decision,
        approval_method=approval_method,
        chat_reply=chat_reply,
    )
    if not gate["allowed"]:
        return {"name": name, "status": "blocked", "reason": gate.get("reason", gate["status"]), "command": command}
    if gate["status"] == "ledger_hit":
        return {"name": name, "status": "passed", "cached": True, "command": command}

    parts = list(exec_args if exec_args is not None else command.split())
    resolved = shutil.which(parts[0])  # resolves npm -> npm.cmd on Windows
    if not resolved:
        return {"name": name, "status": "skipped", "reason": f"tool not found: {parts[0]}"}
    parts[0] = resolved

    try:
        proc = subprocess.run(parts, cwd=workspace, capture_output=True, text=True,
                              errors="replace", timeout=COMMAND_TIMEOUT_SECONDS)
        returncode, combined = proc.returncode, (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    except subprocess.TimeoutExpired:
        returncode, combined = 124, f"timeout after {COMMAND_TIMEOUT_SECONDS}s"
    result_str = "success" if returncode == 0 else "fail"
    aas.cmd_ledger_record(type("Args", (), {
        "workspace": str(workspace), "action_type": "shell",
        "payload": command, "cwd": str(workspace), "file": files or [], "result": result_str,
    })())
    return {
        "name": name,
        "status": "passed" if returncode == 0 else "failed",
        "returncode": returncode,
        "output": aas.redact(trim_log(combined)),
    }


def _workspace_input_files(root: Path) -> list[str]:
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in TRACKED_EXTS or p.name == ".env.example":
                found.append(str(p))
    return sorted(found)


def planned_commands(workspace: str | Path) -> list[dict]:
    """Exact commands run_all_checks would execute, cheapest first (for ACTION PREVIEW)."""
    root = Path(workspace).expanduser().resolve()
    ptype = detect_project_type(root)
    cmds: list[dict] = []
    if ptype == "python":
        if shutil.which("ruff"):
            cmds.append({"name": "lint", "command": "ruff check .", "exec_args": None})
        if shutil.which("mypy"):
            cmds.append({"name": "typecheck", "command": "mypy .", "exec_args": None})
        cmds.append({"name": "tests", "command": "python -m pytest -q",
                     "exec_args": [sys.executable, "-B", "-m", "pytest", "-q"]})
    elif ptype == "node":
        scripts = json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        for name in ("lint", "typecheck", "test", "build"):
            if name in scripts:
                cmds.append({"name": name, "command": f"npm run {name}", "exec_args": None})
    return cmds


def run_all_checks(
    workspace: str | Path,
    *,
    decision: str | None = None,
    approval_method: str = "prompt",
    chat_reply: str | None = None,
    smoke_fn=None,
    only: list[str] | None = None,
) -> dict:
    """Run checks cheapest first. Fails closed: without the user's 'approve' decision, commands are blocked."""
    root = Path(workspace).expanduser().resolve()
    ptype = detect_project_type(root)
    results: list[dict] = []
    tracked_files = _workspace_input_files(root)

    for cmd in planned_commands(root):
        if only and cmd["name"] not in only:
            continue
        results.append(run_gated_command(
            root, cmd["name"], cmd["command"], exec_args=cmd["exec_args"], files=tracked_files,
            decision=decision, approval_method=approval_method, chat_reply=chat_reply,
        ))

    results.append(check_env_vars(root))
    results.append(check_contract(root))

    if smoke_fn is None:
        results.append({"name": "smoke_test", "status": "skipped",
                        "reason": "no smoke runner provided; start the app and call every route via approved commands"})
    else:
        try:
            smoke_res = smoke_fn(root)
            results.append({"name": "smoke_test", **smoke_res})
        except Exception as exc:
            results.append({"name": "smoke_test", "status": "failed", "output": trim_log(str(exc))})

    failing = [r for r in results if r["status"] in ("failed", "blocked")]
    skipped = [r["name"] for r in results if r["status"] == "skipped"]
    return {
        "project_type": ptype,
        "passed": len(failing) == 0,
        "failing_count": len(failing),
        "skipped": skipped,
        "checks": results,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", required=True)
    p.add_argument("--list", action="store_true", help="print the exact commands to preview; run nothing")
    p.add_argument("--decision", choices=["approve", "deny", "cancel", "timeout", "unanswered"], default="unanswered",
                   help="the user's actual decision for the previewed commands (default fails closed)")
    p.add_argument("--method", choices=["prompt", "chat", "none"], default="prompt")
    p.add_argument("--chat-reply")
    p.add_argument("--only", action="append", help="run only this named check (repeatable); one approval per command")
    a = p.parse_args(argv)
    if a.list:
        cmds = [{"name": c["name"], "command": c["command"]} for c in planned_commands(a.workspace)]
        print(json.dumps({"commands": cmds}, separators=(",", ":")))
        return 0
    out = run_all_checks(a.workspace, decision=a.decision, approval_method=a.method,
                         chat_reply=a.chat_reply, only=a.only)
    print(json.dumps(out, separators=(",", ":")))
    return 0 if out["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
