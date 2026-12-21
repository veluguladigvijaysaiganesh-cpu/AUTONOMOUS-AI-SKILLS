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
                declared.add(line.split("=", 1)[0].strip())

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
    # Check backticked relative file paths mentioned in contract
    mentioned = set(re.findall(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]+)`", text))
    missing = sorted(p for p in mentioned if not (root / p).exists() and not p.startswith(".env"))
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
    decision: str = "approve",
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

    parts = exec_args if exec_args is not None else command.split()
    if not shutil.which(parts[0]) and parts[0] not in ("python", "python3"):
        return {"name": name, "status": "skipped", "reason": f"tool not found: {parts[0]}"}

    proc = subprocess.run(parts, cwd=workspace, capture_output=True, text=True)
    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    result_str = "success" if proc.returncode == 0 else "fail"
    aas.cmd_ledger_record(type("Args", (), {
        "workspace": str(workspace), "action_type": "shell",
        "payload": command, "cwd": str(workspace), "file": files or [], "result": result_str,
    })())
    return {
        "name": name,
        "status": "passed" if proc.returncode == 0 else "failed",
        "returncode": proc.returncode,
        "output": trim_log(combined),
    }


def _workspace_input_files(root: Path) -> list[str]:
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() in {".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".toml"}:
                found.append(str(p))
    return sorted(found)


def run_all_checks(
    workspace: str | Path,
    *,
    decision: str = "approve",
    approval_method: str = "prompt",
    chat_reply: str | None = None,
    smoke_fn=None,
) -> dict:
    root = Path(workspace).expanduser().resolve()
    ptype = detect_project_type(root)
    results: list[dict] = []
    tracked_files = _workspace_input_files(root)

    if ptype == "python":
        cmds: list[tuple[str, str, list[str] | None]] = []
        if shutil.which("ruff"):
            cmds.append(("lint", "ruff check .", None))
        if shutil.which("mypy"):
            cmds.append(("typecheck", "mypy .", None))
        cmds.append(("tests", "python -m pytest -q", [sys.executable, "-B", "-m", "pytest", "-q"]))
        for name, cmd, exec_args in cmds:
            results.append(run_gated_command(
                root, name, cmd, exec_args=exec_args, files=tracked_files,
                decision=decision, approval_method=approval_method, chat_reply=chat_reply,
            ))
    elif ptype == "node":
        pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
        scripts = pkg.get("scripts", {})
        for name in ("lint", "typecheck", "test", "build"):
            if name in scripts:
                results.append(run_gated_command(
                    root, name, f"npm run {name}", files=tracked_files,
                    decision=decision, approval_method=approval_method, chat_reply=chat_reply,
                ))

    results.append(check_env_vars(root))
    results.append(check_contract(root))

    if smoke_fn is not None:
        try:
            smoke_res = smoke_fn(root)
            results.append({"name": "smoke_test", **smoke_res})
        except Exception as exc:
            results.append({"name": "smoke_test", "status": "failed", "output": trim_log(str(exc))})

    failing = [r for r in results if r["status"] in ("failed", "blocked")]
    return {
        "project_type": ptype,
        "passed": len(failing) == 0,
        "failing_count": len(failing),
        "checks": results,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", required=True)
    p.add_argument("--decision", default="approve")
    a = p.parse_args(argv)
    out = run_all_checks(a.workspace, decision=a.decision)
    print(json.dumps(out, separators=(",", ":")))
    return 0 if out["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
