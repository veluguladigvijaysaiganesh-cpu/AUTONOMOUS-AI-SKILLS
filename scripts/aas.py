#!/usr/bin/env python3
"""Local state, action ledger, checkpoints, approvals, recovery helpers, and tamper-evident audit."""
from __future__ import annotations

import argparse
import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


@functools.lru_cache(maxsize=None)
def _sibling(name: str):
    """Load a sibling script module once (policy_check, secret_scan)."""
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"aas_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def chat_approves(reply: str | None, action_id: str) -> bool:
    """True only for an exact 'Approve <ACTION-ID>' reply (no negation, no prefix matches)."""
    if not reply:
        return False
    return re.fullmatch(rf"\s*approve\s+{re.escape(action_id)}\s*[.!]?\s*", reply, re.IGNORECASE) is not None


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
        CREATE TABLE IF NOT EXISTS permissions (
            id INTEGER PRIMARY KEY, subject TEXT NOT NULL, permission TEXT NOT NULL,
            scope TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'granted',
            created_at TEXT NOT NULL, revoked_at TEXT
        );
        CREATE TABLE IF NOT EXISTS review_cache (
            file_path TEXT NOT NULL, file_hash TEXT NOT NULL, dep_hashes TEXT NOT NULL,
            check_version TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY (file_path, check_version)
        );
        CREATE TABLE IF NOT EXISTS bugtests (
            id INTEGER PRIMARY KEY, finding_id TEXT NOT NULL, test_path TEXT NOT NULL,
            description TEXT NOT NULL, created_at TEXT NOT NULL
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


def audit_log(workspace: str | Path, actor: str, event: str, detail: str) -> str:
    with connect(workspace) as cx:
        row = cx.execute("SELECT row_hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        previous = row["row_hash"] if row else "0" * 64
        fields = {"timestamp": now(), "actor": redact(actor), "event": redact(event),
                  "detail": redact(detail), "previous_hash": previous}
        row_hash = digest(canonical(fields))
        cx.execute("INSERT INTO audit(timestamp,actor,event,detail,previous_hash,row_hash) VALUES(?,?,?,?,?,?)",
                   (fields["timestamp"], fields["actor"], fields["event"], fields["detail"], previous, row_hash))
    return row_hash


def cmd_audit_add(a) -> None:
    row_hash = audit_log(a.workspace, a.actor, a.event, a.detail)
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


VALID_PERMISSIONS = ("file_read", "file_write", "network", "shell")


def cmd_grant(a) -> None:
    perm = a.permission.strip()
    if perm not in VALID_PERMISSIONS:
        raise ValueError(f"permission must be one of {VALID_PERMISSIONS}")
    scope = str(working_folder(a.scope or a.workspace, a.workspace)) if perm in ("file_read", "file_write", "shell") else (a.scope or "least-privilege")
    with connect(a.workspace) as cx:
        cx.execute(
            "INSERT INTO permissions(subject,permission,scope,status,created_at) VALUES(?,?,?,'granted',?)",
            (redact(a.subject), perm, redact(scope), now()),
        )
    audit_log(a.workspace, "approvals", "grant", f"subject={a.subject} permission={perm} scope={scope}")
    print(json.dumps({"granted": True, "subject": a.subject, "permission": perm, "scope": scope}))


def cmd_revoke(a) -> None:
    with connect(a.workspace) as cx:
        if a.permission:
            cur = cx.execute(
                "UPDATE permissions SET status='revoked', revoked_at=? WHERE subject=? AND permission=? AND status='granted'",
                (now(), a.subject, a.permission),
            )
        else:
            cur = cx.execute(
                "UPDATE permissions SET status='revoked', revoked_at=? WHERE subject=? AND status='granted'",
                (now(), a.subject),
            )
        count = cur.rowcount
    detail = f"subject={a.subject} permission={a.permission or 'all'} count={count}"
    if getattr(a, "reason", None):
        detail += f" reason={a.reason}"
    audit_log(a.workspace, "approvals", "revoke", detail)
    print(json.dumps({"revoked": count, "subject": a.subject, "permission": a.permission or "all"}))


def cmd_permissions(a) -> None:
    with connect(a.workspace) as cx:
        if a.subject:
            rows = cx.execute(
                "SELECT subject, permission, scope, status, created_at, revoked_at FROM permissions WHERE subject=? ORDER BY id",
                (a.subject,),
            ).fetchall()
        else:
            rows = cx.execute(
                "SELECT subject, permission, scope, status, created_at, revoked_at FROM permissions ORDER BY id"
            ).fetchall()
    print(json.dumps({"permissions": [dict(r) for r in rows]}))


def evaluate_approval(
    workspace: str | Path,
    action_type: str,
    payload: str,
    cwd: str | Path,
    files: list[str] | None = None,
    *,
    action_id: str = "APR-001",
    approved_fingerprint: str | None = None,
    decision: str | None = None,
    approval_method: str = "prompt",
    chat_reply: str | None = None,
) -> dict:
    """Enforce policy preflight, ledger binding, and fail-closed approval rules."""
    if action_type == "shell":
        policy = _sibling("policy_check").check(payload, str(cwd), str(workspace))
        if policy["decision"] == "block":
            audit_log(workspace, "approvals", "policy_block", f"action_id={action_id} reason={policy['reason']}")
            return {"allowed": False, "status": "policy_blocked", "reason": policy["reason"], "ran": False}

    folder = working_folder(cwd, workspace)
    hashes = input_hashes(files or [], workspace)
    fp = fingerprint(action_type, payload, str(folder), hashes)

    with connect(workspace) as cx:
        rows = cx.execute("SELECT result FROM ops WHERE fingerprint=? ORDER BY id DESC", (fp,)).fetchall()
    if rows:
        if any(r["result"] == "fail" for r in rows):
            return {"allowed": False, "status": "ledger_blocked", "fingerprint": fp, "ran": False}
        return {"allowed": True, "status": "ledger_hit", "fingerprint": fp, "ran": False}

    if approval_method == "none":
        audit_log(workspace, "approvals", "denied", f"action_id={action_id} reason=no_approval_method")
        return {"allowed": False, "status": "fail_closed", "reason": "no approval method available", "fingerprint": fp, "ran": False}

    if approval_method == "chat":
        expected_phrase = f"Approve {action_id}"
        if not chat_approves(chat_reply, action_id):
            audit_log(workspace, "approvals", "denied", f"action_id={action_id} reason=missing_chat_approval_phrase")
            return {"allowed": False, "status": "unapproved", "reason": f"reply with '{expected_phrase}' to approve", "fingerprint": fp, "ran": False}
        decision = "approve"

    if decision in ("deny", "cancel", "timeout", "unanswered", None):
        event = "cancelled" if decision == "cancel" else "denied"
        audit_log(workspace, "approvals", event, f"action_id={action_id} decision={decision or 'unanswered'} payload={payload}")
        return {"allowed": False, "status": decision or "unanswered", "fingerprint": fp, "ran": False}

    if approved_fingerprint is not None and approved_fingerprint != fp:
        audit_log(workspace, "approvals", "denied", f"action_id={action_id} reason=fingerprint_mismatch")
        return {"allowed": False, "status": "fingerprint_mismatch", "reason": "action changed after preview", "fingerprint": fp, "ran": False}

    if decision == "approve":
        audit_log(workspace, "approvals", "approved", f"action_id={action_id} payload={payload}")
        return {"allowed": True, "status": "approved", "fingerprint": fp, "ran": True}

    return {"allowed": False, "status": "invalid_decision", "fingerprint": fp, "ran": False}


def cache_get(
    workspace: str | Path, file_path: str, file_hash: str, dep_hashes: dict, check_version: str
) -> dict | None:
    with connect(workspace) as cx:
        row = cx.execute(
            "SELECT file_hash, dep_hashes, result FROM review_cache WHERE file_path=? AND check_version=?",
            (file_path, check_version),
        ).fetchone()
    if not row:
        return None
    if row["file_hash"] == file_hash and row["dep_hashes"] == canonical(dep_hashes):
        return json.loads(row["result"])
    return None


def cache_set(
    workspace: str | Path, file_path: str, file_hash: str, dep_hashes: dict, check_version: str, result: dict
) -> None:
    with connect(workspace) as cx:
        cx.execute(
            "INSERT OR REPLACE INTO review_cache(file_path,file_hash,dep_hashes,check_version,result,created_at) VALUES(?,?,?,?,?,?)",
            (file_path, file_hash, canonical(dep_hashes), check_version, canonical(redact_tree(result)), now()),
        )


def cache_clear(workspace: str | Path) -> int:
    with connect(workspace) as cx:
        cur = cx.execute("DELETE FROM review_cache")
        return cur.rowcount


def bugtest_add(workspace: str | Path, finding_id: str, test_path: str, description: str) -> None:
    with connect(workspace) as cx:
        cx.execute(
            "INSERT INTO bugtests(finding_id,test_path,description,created_at) VALUES(?,?,?,?)",
            (finding_id, test_path, redact(description), now()),
        )


def bugtest_list(workspace: str | Path) -> list[dict]:
    with connect(workspace) as cx:
        rows = cx.execute("SELECT * FROM bugtests ORDER BY id").fetchall()
    return [dict(r) for r in rows]


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}


def format_findings(findings: list[dict], limit: int = 5) -> list[str]:
    """Merge duplicates, sort highest severity first, cap at limit, one compact line each."""
    seen: set[tuple] = set()
    unique: list[dict] = []
    for f in sorted(findings, key=lambda x: SEVERITY_ORDER.get(str(x.get("severity", "medium")).lower(), 2)):
        key = (f.get("check"), f.get("location"), f.get("expected"), f.get("actual"))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    lines: list[str] = []
    for f in unique[:limit]:
        snippet_lines = str(f.get("snippet", "")).splitlines()[:20]
        snippet = "\\n".join(snippet_lines)
        lines.append(
            f"{f.get('id', 'REV-000')} | {f.get('check', 'review')} | {f.get('location', '?')} | "
            f"{f.get('expected', '')} | {f.get('actual', '')} | {snippet} | {f.get('scope', 'local')}"
        )
    return lines


TRANSIENT_RE = re.compile(r"(?i)\b(timeout|timed out|rate limit|429|503|temporarily unavailable|connection reset|locked|ebusy|eagain)\b")


def classify_error(message: str) -> dict:
    kind = "transient" if TRANSIENT_RE.search(message) else "deterministic"
    fp = digest(re.sub(r"\d+", "#", message.strip().lower()))
    return {"class": kind, "fingerprint": fp}


def smart_retry(fn, *, sleep_fn=time.sleep, max_attempts: int = 3):
    backoffs = [2, 4, 8]
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            info = classify_error(str(exc))
            if info["class"] == "deterministic" or attempt == max_attempts - 1:
                raise
            sleep_fn(backoffs[min(attempt, len(backoffs) - 1)])
    raise last_exc


def health_check(workspace: str | Path, required_tools: list[str] | None = None, port: int | None = None) -> dict:
    root = Path(workspace).expanduser().resolve()
    writable = root.is_dir() and os.access(root, os.W_OK)
    state_ok = False
    try:
        state_read(root)
        with connect(root) as cx:
            cx.execute("SELECT 1").fetchone()
        state_ok = True
    except Exception:
        state_ok = False
    missing_tools = [t for t in (required_tools or []) if not shutil.which(t)]
    port_free = True
    if port is not None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            port_free = s.connect_ex(("127.0.0.1", port)) != 0
    healthy = writable and state_ok and not missing_tools and port_free
    return {
        "healthy": healthy,
        "workspace_writable": writable,
        "state_valid": state_ok,
        "missing_tools": missing_tools,
        "port_free": port_free,
    }


def check_circuit_breaker(
    round_num: int,
    *,
    heaviness: str = "ordinary",
    finding_attempts: dict[str, int] | None = None,
    open_counts_history: list[int] | None = None,
    token_used: int = 0,
    token_cap: int | None = None,
    money_used: float = 0.0,
    money_cap: float | None = None,
    round_cap: int | None = None,
) -> dict:
    cap = round_cap if round_cap is not None else (12 if heaviness == "heavy" else 8)
    if round_num >= cap:
        return {"tripped": True, "reason": f"round cap reached ({round_num}/{cap})", "suggested_next_step": "Review open findings and adjust scope or cap."}
    for fid, attempts in (finding_attempts or {}).items():
        if attempts >= 3:
            return {"tripped": True, "reason": f"finding {fid} failed {attempts} fix attempts", "suggested_next_step": f"Inspect root cause of {fid} manually."}
    hist = open_counts_history or []
    if len(hist) >= 3 and hist[-1] >= hist[-2] >= hist[-3] and hist[-1] > 0:
        return {"tripped": True, "reason": "findings did not drop for 3 consecutive rounds", "suggested_next_step": "Change approach or roll back to last checkpoint."}
    if token_cap is not None and token_used >= token_cap:
        return {"tripped": True, "reason": f"token cap reached ({token_used}/{token_cap})", "suggested_next_step": "Increase token cap or summarize remaining work."}
    if money_cap is not None and money_used >= money_cap:
        return {"tripped": True, "reason": f"money cap reached ({money_used}/{money_cap})", "suggested_next_step": "Increase budget cap or deliver current checkpoint."}
    return {"tripped": False, "reason": None, "suggested_next_step": None}


def pre_commit_secret_scan(workspace: str | Path) -> dict:
    return _sibling("secret_scan").scan_all(workspace)


def deploy_gate(
    workspace: str | Path,
    destination: str,
    *,
    action_type: str = "deploy",
    confirmed: bool = False,
    decision: str = "deny",
    approval_method: str = "prompt",
    chat_reply: str | None = None,
) -> dict:
    """Gate (not perform) a delivery/deploy/push: secret scan, explicit confirmation, approval, audit.

    Returns status 'release_approved'. The agent performs the release afterwards and logs the
    real outcome with `audit-add --actor deploy --event release`.
    """
    scan = pre_commit_secret_scan(workspace)
    if not scan["clean"]:
        audit_log(workspace, "deploy", "deploy_blocked", f"destination={destination} reason=secret_scan_failed count={len(scan['findings'])}")
        return {"allowed": False, "status": "secret_blocked", "findings": scan["findings"], "ran": False}

    if not confirmed:
        audit_log(workspace, "deploy", "denied", f"destination={destination} reason=no_explicit_confirmation")
        return {"allowed": False, "status": "confirmation_required", "ran": False}

    gate = evaluate_approval(
        workspace,
        action_type,
        f"{action_type}:{destination}",
        workspace,
        action_id=f"DEP-{destination}",
        decision=decision,
        approval_method=approval_method,
        chat_reply=chat_reply,
    )
    if not gate["allowed"]:
        return gate

    audit_log(workspace, "deploy", "release_approved", f"destination={destination} action_type={action_type}")
    return {"allowed": True, "status": "release_approved", "destination": destination, "ran": True}


# --- CLI wrappers so every documented helper is reachable without inline `python -c` (blocked by policy) ---

def _emit(obj: dict, ok: bool = True) -> int:
    print(json.dumps(obj, separators=(",", ":")))
    return 0 if ok else 1


def cmd_approve(a) -> int:
    res = evaluate_approval(
        a.workspace, a.action_type, a.payload, a.cwd, a.file or [],
        action_id=a.action_id, approved_fingerprint=a.approved_fingerprint,
        decision=a.decision, approval_method=a.method, chat_reply=a.chat_reply,
    )
    return _emit(res, res["allowed"])


def cmd_health(a) -> int:
    res = health_check(a.workspace, a.tool or [], a.port)
    return _emit(res, res["healthy"])


def cmd_classify_error(a) -> int:
    res = classify_error(redact(a.message))
    res["retry_backoff_seconds"] = [2, 4, 8] if res["class"] == "transient" else []
    res["advice"] = ("retry with backoff, max 3 attempts" if res["class"] == "transient"
                     else "do not repeat the same action; change approach")
    return _emit(res)


def cmd_breaker(a) -> int:
    attempts = {}
    for item in a.attempt or []:
        fid, _, n = item.partition("=")
        attempts[fid] = int(n or 0)
    history = [int(x) for x in a.history.split(",") if x.strip()] if a.history else []
    res = check_circuit_breaker(
        a.round, heaviness=a.heaviness, finding_attempts=attempts, open_counts_history=history,
        token_used=a.token_used, token_cap=a.token_cap, money_used=a.money_used,
        money_cap=a.money_cap, round_cap=a.round_cap,
    )
    return _emit(res, not res["tripped"])


def cmd_findings(a) -> int:
    data = json.loads(Path(working_folder(a.file, a.workspace)).read_text(encoding="utf-8"))
    return _emit({"findings": [redact(line) for line in format_findings(data, a.limit)]})


def cmd_deploy_gate(a) -> int:
    res = deploy_gate(
        a.workspace, a.destination, action_type=a.action_type, confirmed=a.confirmed,
        decision=a.decision, approval_method=a.method, chat_reply=a.chat_reply,
    )
    return _emit(res, res["allowed"])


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
    add("grant", cmd_grant, **{"--workspace": {"required": True}, "--subject": {"required": True}, "--permission": {"required": True}, "--scope": {}})
    add("revoke", cmd_revoke, **{"--workspace": {"required": True}, "--subject": {"required": True}, "--permission": {}, "--reason": {}})
    add("permissions", cmd_permissions, **{"--workspace": {"required": True}, "--subject": {}})
    decisions = {"choices": ["approve", "deny", "cancel", "timeout", "unanswered"], "default": "unanswered",
                 "help": "the user's actual decision; never chosen by the agent"}
    methods = {"choices": ["prompt", "chat", "none"], "default": "prompt"}
    add("approve", cmd_approve, **{**common, "--action-id": {"required": True}, "--decision": decisions,
                                   "--method": methods, "--chat-reply": {}, "--approved-fingerprint": {}})
    add("health", cmd_health, **{"--workspace": {"required": True}, "--tool": {"action": "append"}, "--port": {"type": int}})
    add("classify-error", cmd_classify_error, **{"--message": {"required": True}})
    add("breaker", cmd_breaker, **{"--round": {"type": int, "required": True},
                                   "--heaviness": {"choices": ["light", "ordinary", "heavy"], "default": "ordinary"},
                                   "--attempt": {"action": "append", "help": "FINDING_ID=N fix attempts"},
                                   "--history": {"help": "comma-separated open-finding counts per round"},
                                   "--token-used": {"type": int, "default": 0}, "--token-cap": {"type": int},
                                   "--money-used": {"type": float, "default": 0.0}, "--money-cap": {"type": float},
                                   "--round-cap": {"type": int}})
    add("cache-clear", lambda a: _emit({"cleared": cache_clear(a.workspace)}), **{"--workspace": {"required": True}})
    add("bugtest-add", lambda a: (bugtest_add(a.workspace, a.finding_id, a.test_path, a.description), _emit({"added": True}))[1],
        **{"--workspace": {"required": True}, "--finding-id": {"required": True}, "--test-path": {"required": True}, "--description": {"required": True}})
    add("bugtest-list", lambda a: _emit({"bugtests": bugtest_list(a.workspace)}), **{"--workspace": {"required": True}})
    add("findings", cmd_findings, **{"--workspace": {"required": True}, "--file": {"required": True, "help": "JSON list of findings inside the workspace"},
                                     "--limit": {"type": int, "default": 5}})
    add("deploy-gate", cmd_deploy_gate, **{"--workspace": {"required": True}, "--destination": {"required": True},
                                           "--action-type": {"default": "deploy"}, "--confirmed": {"action": "store_true"},
                                           "--decision": decisions, "--method": methods, "--chat-reply": {}})
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        rc = args.func(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return rc if isinstance(rc, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
