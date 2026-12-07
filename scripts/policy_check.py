#!/usr/bin/env python3
"""Conservative preflight policy for shell commands inside one workspace."""
from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path, PureWindowsPath

CHAIN_RE = re.compile(r"(?:\||;|&&|\|\||`|\$\(|\n|\r|(?<!&)&(?!&))")
TRAVERSAL_RE = re.compile(r"(?:^|[\s\"'=])\.\.(?:[\\/]|$)")
DOWNLOADERS = {"curl", "wget", "irm", "iwr", "invoke-webrequest", "invoke-restmethod", "certutil", "bitsadmin", "start-bitstransfer", "ftp", "aria2c"}
RUNNERS = {"sh", "bash", "zsh", "powershell", "pwsh", "python", "python3", "py", "node", "ruby", "perl", "php", "deno", "bun", "cmd"}
SYSTEM_MUTATORS = {"reg", "regedit", "sc", "services", "bcdedit", "diskpart", "format", "shutdown", "netsh", "systemctl", "launchctl", "set-executionpolicy", "set-itemproperty", "new-itemproperty", "remove-itemproperty", "setx", "sudo", "sysctl"}
DELETE_CMDS = {"rm", "del", "erase", "rmdir", "rd", "remove-item"}
SYSTEM_SETTING_RE = re.compile(r"(?i)(?:\bHK(?:LM|CU|CR|U|CC)[:\\]|\bSet-ExecutionPolicy\b|\b(?:defaults\s+write|reg\s+(?:add|delete)|systemctl\s+(?:enable|disable|set-property))\b|(?:^|\s)/etc/)")
HIDDEN_EXEC_RE = re.compile(r"(?i)(?:(?:^|\s)-(?:windowstyle|w)\s+hidden\b|\bstart-process\b[^\r\n]*\b-(?:windowstyle\s+hidden|hidden)\b|\b(?:iex|invoke-expression)\b|--%)")


def within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def check(command: str, cwd: str, workspace: str) -> dict:
    root = Path(workspace).expanduser().resolve()
    work = Path(cwd).expanduser().resolve()
    def block(reason):
        return {"decision": "block", "reason": reason}
    if not within(work, root):
        return block("working folder resolves outside workspace")
    if CHAIN_RE.search(command):
        return block("chained or hidden shell syntax is not allowed; split into separately checked commands")
    if HIDDEN_EXEC_RE.search(command):
        return block("hidden, encoded, or dynamically evaluated command execution is blocked")
    if SYSTEM_SETTING_RE.search(command):
        return block("system setting or system state changes are blocked")
    if TRAVERSAL_RE.search(command):
        return block("path traversal is not allowed")
    try:
        tokens = shlex.split(command, posix=False)
    except ValueError as exc:
        return block(f"command parsing failed: {exc}")
    if not tokens:
        return block("empty command")
    command_token = tokens[0].strip("\"'")
    command_name = command_token.replace("\\", "/").split("/")[-1].lower()
    if command_name.endswith(".exe"):
        command_name = command_name[:-4]
    if command_name in DELETE_CMDS:
        return block("delete commands are blocked by workspace policy")
    if command_name in {"iex", "invoke-expression", "start-process", "saps", "start"}:
        return block("dynamic or hidden command execution is blocked")
    if command_name in SYSTEM_MUTATORS:
        return block("system setting or system state changes are blocked")
    if command_name in DOWNLOADERS:
        return block("shell-based downloads are blocked; retrieve reviewed inputs through an approved channel")
    if command_name in RUNNERS and any(t.lower() in ("-c", "--command", "-command", "-encodedcommand", "-e", "--eval", "-enc", "-ec", "-r", "/c", "/k") for t in tokens[1:]):
        return block("inline script execution is blocked; use a reviewed workspace file")
    deleting = command_name in DELETE_CMDS
    for token in tokens:
        raw = token.strip('"\'')
        if not raw:
            continue
        if re.search(r"(?:%[^%]+%|\$env:|\$\{?[A-Za-z_][A-Za-z0-9_]*)", raw, re.IGNORECASE):
            return block("unresolved environment-variable paths cannot be verified safely")
        if raw.startswith("-"):
            if "=" not in raw:
                continue
            raw = raw.split("=", 1)[1].strip('"\'')
            if not raw:
                continue
        elif re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", raw):
            raw = raw.split("=", 1)[1].strip('"\'')
            if not raw:
                continue
        win = PureWindowsPath(raw)
        candidate = Path(raw).expanduser()
        if win.is_absolute() and not candidate.is_absolute():
            return block("Windows absolute paths cannot be safely resolved on this platform")
        if not candidate.is_absolute():
            candidate = work / candidate
        resolved = candidate.resolve(strict=False)
        if not within(resolved, root):
            return block("path resolves outside workspace (including symlink escapes)")
        if deleting and not within(resolved, root):
            return block("deleting outside workspace is blocked")
    return {"decision": "allow", "reason": "command and paths pass workspace policy; human approval is still required before execution"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--command", required=True)
    p.add_argument("--cwd", required=True)
    p.add_argument("--workspace", required=True)
    a = p.parse_args(argv)
    result = check(a.command, a.cwd, a.workspace)
    print(json.dumps(result))
    return 0 if result["decision"] == "allow" else 1


if __name__ == "__main__":
    raise SystemExit(main())
