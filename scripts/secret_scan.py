#!/usr/bin/env python3
"""Secret scanner for code, config, logs, and git history (never prints secret values)."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

IGNORE_DIRS = {".git", ".aas", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache"}
SCAN_EXTS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".json", ".yaml", ".yml",
    ".toml", ".env", ".ini", ".cfg", ".conf", ".log", ".txt", ".sh", ".ps1",
}

SECRET_DETECTORS = [
    ("openai_or_sk_key", re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[A-Z0-9]{16}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}=*")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("hardcoded_secret", re.compile(
        r"""(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret|password|passwd)\b\s*[:=]\s*['"](?!\[REDACTED)(?!<)([^'"]{6,})['"]"""
    )),
]


def scan_text(text: str, location: str, commit: str | None = None) -> list[dict]:
    findings: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for kind, pat in SECRET_DETECTORS:
            if pat.search(line):
                entry = {"kind": kind, "file": location, "line": lineno}
                if commit:
                    entry["commit"] = commit
                findings.append(entry)
                break
    return findings


def _git_ignored(root: Path, rel: str) -> bool:
    """True when the path is ignored by git (so it will not be committed or pushed)."""
    if not (root / ".git").exists():
        return False
    try:
        proc = subprocess.run(["git", "check-ignore", "-q", rel], cwd=root, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def scan_workspace_files(workspace: str | Path, skipped: list[str] | None = None) -> tuple[list[dict], int]:
    root = Path(workspace).expanduser().resolve()
    findings: list[dict] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.name == ".env.example":
                continue
            if p.suffix.lower() in SCAN_EXTS or p.name.startswith(".env") or p.name.endswith(".log"):
                rel = p.relative_to(root).as_posix()
                # Local, git-ignored .env files are the intended home for secrets; never committed.
                if p.name.startswith(".env") and _git_ignored(root, rel):
                    if skipped is not None:
                        skipped.append(rel)
                    continue
                scanned += 1
                text = p.read_text(encoding="utf-8", errors="replace")
                findings.extend(scan_text(text, rel))
    return findings, scanned


def scan_git_history(workspace: str | Path) -> tuple[list[dict], bool]:
    root = Path(workspace).expanduser().resolve()
    if not (root / ".git").exists():
        return [], False
    proc = subprocess.run(
        ["git", "log", "-p", "--all", "--no-color"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return [], False

    findings: list[dict] = []
    current_commit = "unknown"
    current_file = "unknown"
    for line in proc.stdout.splitlines():
        if line.startswith("commit "):
            current_commit = line.split()[1][:12]
        elif line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            content = line[1:]
            for kind, pat in SECRET_DETECTORS:
                if pat.search(content):
                    findings.append({
                        "kind": kind,
                        "file": current_file,
                        "line": 0,
                        "commit": current_commit,
                        "source": "git_history",
                    })
                    break
    return findings, True


def scan_all(workspace: str | Path) -> dict:
    skipped: list[str] = []
    file_findings, scanned = scan_workspace_files(workspace, skipped)
    git_findings, git_scanned = scan_git_history(workspace)
    all_findings = file_findings + git_findings
    return {
        "clean": len(all_findings) == 0,
        "findings": all_findings,
        "scanned_files": scanned,
        "skipped_gitignored_env": skipped,
        "git_history_scanned": git_scanned,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", required=True)
    a = p.parse_args(argv)
    out = scan_all(a.workspace)
    print(json.dumps(out, separators=(",", ":")))
    return 0 if out["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

