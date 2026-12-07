#!/usr/bin/env python3
"""Local state, action ledger, checkpoints, estimates, and tamper-evident audit."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def paths(workspace: str | Path) -> tuple[Path, Path, Path]:
    root = Path(workspace).expanduser().resolve()
    aas = root / ".aas"
    for target in (aas, aas / "state.json", aas / "aas.db"):
        try:
            target.resolve(strict=False).relative_to(root)
        except ValueError as exc:
            raise ValueError(f"state path resolves outside workspace: {target}") from exc
    return root, aas / "state.json", aas / "aas.db"


def connect(workspace: str | Path) -> sqlite3.Connection:
    _, _, db = paths(workspace)
    if not db.exists():
        raise FileNotFoundError(f"state database not initialized: {db}")
    cx = sqlite3.connect(db)
    cx.row_factory = sqlite3.Row
    return cx


def init(workspace: str | Path) -> None:
    _, state, db = paths(workspace)
    state.parent.mkdir(parents=True, exist_ok=True)
    if not state.exists():
        state.write_text(json.dumps({"stage": "safety check", "round": 0,
                                     "file_hashes": {}, "open_findings": []}, indent=2) + "\n", encoding="utf-8")
    with sqlite3.connect(db) as cx:
        cx.executescript("""
        CREATE TABLE IF NOT EXISTS ops (
            id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, action_type TEXT NOT NULL,
            payload TEXT NOT NULL, working_folder TEXT NOT NULL, input_hashes TEXT NOT NULL,
            result TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ops_fingerprint_idx ON ops(fingerprint);
        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY, stage TEXT NOT NULL, round INTEGER NOT NULL,
            file_hashes TEXT NOT NULL, open_findings TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, actor TEXT NOT NULL, event TEXT NOT NULL,
            detail TEXT NOT NULL, previous_hash TEXT NOT NULL, row_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS findings (
            id INTEGER PRIMARY KEY, detail TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL
        );
        """)


def state_read(workspace: str | Path) -> dict:
    _, state, _ = paths(workspace)
    return json.loads(state.read_text(encoding="utf-8"))


def state_write(workspace: str | Path, value: dict) -> None:
    _, state, _ = paths(workspace)
    state.write_text(json.dumps(redact_tree(value), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def input_hashes(items: list[str], workspace: str | Path) -> dict[str, str]:
    root = Path(workspace).expanduser().resolve()
    result = {}
    for item in items or []:
        p = Path(item).expanduser().resolve()
        try:
            p.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"input file resolves outside workspace: {item}") from exc
        if not p.is_file():
            raise FileNotFoundError(f"input file not found: {item}")
        result[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def working_folder(folder: str | Path, workspace: str | Path) -> Path:
    root = Path(workspace).expanduser().resolve()
    resolved = Path(folder).expanduser().resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"working folder resolves outside workspace: {folder}") from exc
    return resolved


def cmd_checkpoint(a) -> None:
    s = state_read(a.workspace)
    stage = a.stage or s.get("stage", "safety check")
    rnd = a.round if a.round is not None else s.get("round", 0)
    hashes = input_hashes(a.file, a.workspace) if a.file else s.get("file_hashes", {})
    findings = redact_tree(a.finding if a.finding is not None else s.get("open_findings", []))
    with connect(a.workspace) as cx:
        cx.execute("INSERT INTO checkpoints(stage,round,file_hashes,open_findings,created_at) VALUES(?,?,?,?,?)",
                   (stage, rnd, canonical(hashes), canonical(findings), now()))
    state_write(a.workspace, {"stage": stage, "round": rnd, "file_hashes": hashes, "open_findings": findings})
    print(json.dumps({"saved": True, "stage": stage, "round": rnd, "files": len(hashes), "open_findings": len(findings)}))


def cmd_resume(a) -> None:
    with connect(a.workspace) as cx:
        row = cx.execute("SELECT * FROM checkpoints ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("no checkpoint available")
    value = {"stage": row["stage"], "round": row["round"],
             "file_hashes": json.loads(row["file_hashes"]), "open_findings": json.loads(row["open_findings"])}
    state_write(a.workspace, value)
    print(json.dumps({"restored": True, **value}))


def cmd_status(a) -> None:
    s = state_read(a.workspace)
    with connect(a.workspace) as cx:
        open_db = cx.execute("SELECT COUNT(*) FROM findings WHERE status='open'").fetchone()[0]
    findings = s.get("open_findings", [])
    print(json.dumps({"stage": s.get("stage"), "round": s.get("round", 0),
                      "open_findings": max(open_db, len(findings)),
                      "estimate": s.get("estimate"), "reserve": s.get("reserve")}, separators=(",", ":")))


def fingerprint(action_type: str, payload: str, folder: str, hashes: dict) -> str:
    return digest(canonical({"action_type": action_type, "payload": payload,
                             "working_folder": str(Path(folder).expanduser().resolve()), "input_hashes": hashes}))


def cmd_ledger_check(a) -> None:
    hashes = input_hashes(a.file, a.workspace)
    folder = working_folder(a.cwd, a.workspace)
    fp = fingerprint(a.action_type, a.payload, str(folder), hashes)
    with connect(a.workspace) as cx:
        rows = cx.execute("SELECT result FROM ops WHERE fingerprint=? ORDER BY id DESC", (fp,)).fetchall()
    result = "miss" if not rows else ("blocked" if any(r["result"] == "fail" for r in rows) else "hit")
    print(json.dumps({"result": result, "fingerprint": fp}))


def cmd_ledger_record(a) -> None:
    hashes = input_hashes(a.file, a.workspace)
    folder = working_folder(a.cwd, a.workspace)
    fp = fingerprint(a.action_type, a.payload, str(folder), hashes)
    with connect(a.workspace) as cx:
        cx.execute("INSERT INTO ops(fingerprint,action_type,payload,working_folder,input_hashes,result,created_at) VALUES(?,?,?,?,?,?,?)",
                   (fp, redact(a.action_type), redact(a.payload), str(folder), canonical(hashes), a.result, now()))
    print(json.dumps({"recorded": True, "fingerprint": fp, "result": a.result}))


def cmd_audit_add(a) -> None:
    with connect(a.workspace) as cx:
        row = cx.execute("SELECT row_hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        previous = row["row_hash"] if row else "0" * 64
        fields = {"timestamp": now(), "actor": redact(a.actor), "event": redact(a.event),
                  "detail": redact(a.detail), "previous_hash": previous}
        row_hash = digest(canonical(fields))
        cx.execute("INSERT INTO audit(timestamp,actor,event,detail,previous_hash,row_hash) VALUES(?,?,?,?,?,?)",
                   (fields["timestamp"], fields["actor"], fields["event"], fields["detail"], previous, row_hash))
    print(json.dumps({"added": True, "hash": row_hash}))


def cmd_audit_verify(a) -> None:
    expected = "0" * 64
    valid = True
    bad_row = None
    with connect(a.workspace) as cx:
        rows = cx.execute("SELECT * FROM audit ORDER BY id").fetchall()
    for row in rows:
        fields = {k: row[k] for k in ("timestamp", "actor", "event", "detail", "previous_hash")}
        check = digest(canonical(fields))
        if row["previous_hash"] != expected or row["row_hash"] != check:
            valid, bad_row = False, row["id"]
            break
        expected = row["row_hash"]
    print(json.dumps({"valid": valid, "rows": len(rows), "bad_row": bad_row}))
    if not valid:
        raise SystemExit(1)


def cmd_estimate(a) -> None:
    bases = {"light": ("1k-3k", 20, 25), "ordinary": ("4k-12k", 20, 25), "heavy": ("13k-40k", 10, 20)}
    if a.heaviness not in bases:
        raise ValueError("heaviness must be light, ordinary, or heavy")
    low, reserve_min, reserve_max = bases[a.heaviness]
    # Task type is intentionally retained in the response as classification context.
    result = {"task_type": a.task_type, "heaviness": a.heaviness, "token_range": low,
              "reserve_percent_range": f"{reserve_min}-{reserve_max}"}
    if a.workspace:
        s = state_read(a.workspace)
        s["estimate"] = low
        s["reserve"] = result["reserve_percent_range"]
        state_write(a.workspace, s)
    print(json.dumps(result, ensure_ascii=False))


SECRET_PATTERNS = [
    (re.compile(r"(?i)(\b(?:api[_-]?key|access[_-]?token|auth(?:orization)?|password|passwd|secret|client[_-]?secret)\b\s*[:=]\s*)(?:(['\"])(.*?)\2|([^\s,;]+))"), r"\1[REDACTED:api_key]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})\b"), "[REDACTED:token]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer [REDACTED:token]"),
]


def redact(text: str) -> str:
    value = text
    for pattern, replacement in SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    return value


def redact_tree(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [redact_tree(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_tree(item) for key, item in value.items()}
    return value


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    def add(name, fn, **opts):
        q = sub.add_parser(name)
        for flags, kw in opts.items():
            q.add_argument(*flags.split("|"), **kw)
        q.set_defaults(func=fn)
    add("init", lambda a: init(a.workspace), **{"--workspace": {"required": True}})
    add("status", cmd_status, **{"--workspace": {"required": True}})
    add("checkpoint", cmd_checkpoint, **{"--workspace": {"required": True}, "--stage": {}, "--round": {"type": int}, "--file": {"action": "append"}, "--finding": {"action": "append"}})
    add("resume", cmd_resume, **{"--workspace": {"required": True}})
    common = {"--workspace": {"required": True}, "--action-type": {"required": True}, "--payload": {"required": True, "help": "full command or arguments"}, "--cwd": {"required": True}, "--file": {"action": "append"}}
    add("ledger-check", cmd_ledger_check, **common)
    add("ledger-record", cmd_ledger_record, **{**common, "--result": {"choices": ["success", "fail"], "default": "success"}})
    add("audit-add", cmd_audit_add, **{"--workspace": {"required": True}, "--actor": {"required": True}, "--event": {"required": True}, "--detail": {"required": True}})
    add("audit-verify", cmd_audit_verify, **{"--workspace": {"required": True}})
    add("estimate", cmd_estimate, **{"--task-type": {"required": True}, "--heaviness": {"required": True}, "--workspace": {}})
    add("redact", lambda a: print(redact(a.text)), **{"--text": {"required": True}})
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        args.func(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
