import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    aas.init(root)
    return root


@pytest.mark.parametrize("decision", ["deny", "cancel", "timeout", "unanswered", None])
def test_enforcement_nothing_runs_when_not_approved(workspace, decision):
    res = aas.evaluate_approval(
        workspace, "shell", "python -m pytest -q", workspace,
        action_id="APR-101", decision=decision,
    )
    assert res["allowed"] is False
    assert res["ran"] is False


def test_approval_reuse_via_ledger_hit(workspace):
    fp = aas.fingerprint("shell", "python -m pytest -q", str(workspace), {})
    aas.cmd_ledger_record(type("Args", (), {
        "workspace": str(workspace), "action_type": "shell",
        "payload": "python -m pytest -q", "cwd": str(workspace),
        "file": [], "result": "success",
    })())
    res = aas.evaluate_approval(
        workspace, "shell", "python -m pytest -q", workspace,
        action_id="APR-102", approved_fingerprint=fp, decision="approve",
    )
    assert res["allowed"] is True
    assert res["status"] == "ledger_hit"
    assert res["ran"] is False


def test_changed_arguments_invalidate_approval(workspace):
    preview_fp = aas.fingerprint("shell", "python app.py --dry-run", str(workspace), {})
    res = aas.evaluate_approval(
        workspace, "shell", "python app.py --live", workspace,
        action_id="APR-103", approved_fingerprint=preview_fp, decision="approve",
    )
    assert res["allowed"] is False
    assert res["status"] == "fingerprint_mismatch"
    assert res["ran"] is False


@pytest.mark.parametrize("cmd", [
    "python a.py && python b.py",
    "python a.py | grep ok",
    "python a.py; echo done",
])
def test_command_chaining_blocked_even_when_approved(workspace, cmd):
    res = aas.evaluate_approval(
        workspace, "shell", cmd, workspace,
        action_id="APR-104", decision="approve",
    )
    assert res["allowed"] is False
    assert res["status"] == "policy_blocked"
    assert res["ran"] is False


def test_policy_blocks_even_when_user_approves(workspace):
    res = aas.evaluate_approval(
        workspace, "shell", "rm -rf .", workspace,
        action_id="APR-105", decision="approve",
    )
    assert res["allowed"] is False
    assert res["status"] == "policy_blocked"
    assert res["ran"] is False


def test_secret_redaction_in_approvals_and_audit(workspace, capsys):
    raw = "api_key=sk-proj-secret1234567890 Bearer tok_abc123456789"
    redacted = aas.redact(raw)
    assert "sk-proj-secret1234567890" not in redacted
    assert "tok_abc123456789" not in redacted
    assert "[REDACTED:" in redacted

    aas.evaluate_approval(
        workspace, "shell", f"python run.py --token={raw}", workspace,
        action_id="APR-106", decision="deny",
    )
    with aas.connect(workspace) as cx:
        rows = cx.execute("SELECT detail FROM audit").fetchall()
    assert rows
    for row in rows:
        assert "sk-proj-secret1234567890" not in row["detail"]
        assert "tok_abc123456789" not in row["detail"]


def test_grant_and_revoke_permissions(workspace, capsys):
    assert aas.main(["grant", "--workspace", str(workspace), "--subject", "demo-plugin", "--permission", "file_read"]) == 0
    assert aas.main(["grant", "--workspace", str(workspace), "--subject", "demo-plugin", "--permission", "network", "--scope", "api.example.com"]) == 0
    capsys.readouterr()

    assert aas.main(["revoke", "--workspace", str(workspace), "--subject", "demo-plugin", "--permission", "network", "--reason", "least privilege"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["revoked"] == 1

    assert aas.main(["permissions", "--workspace", str(workspace), "--subject", "demo-plugin"]) == 0
    perms = json.loads(capsys.readouterr().out)["permissions"]
    statuses = {p["permission"]: p["status"] for p in perms}
    assert statuses["file_read"] == "granted"
    assert statuses["network"] == "revoked"

    assert aas.main(["revoke", "--workspace", str(workspace), "--subject", "demo-plugin"]) == 0
    out_all = json.loads(capsys.readouterr().out)
    assert out_all["revoked"] == 1


def test_fail_closed_with_no_approval_method_and_chat_fallback(workspace):
    res_none = aas.evaluate_approval(
        workspace, "shell", "python -m pytest -q", workspace,
        action_id="APR-107", approval_method="none", decision="approve",
    )
    assert res_none["allowed"] is False
    assert res_none["status"] == "fail_closed"
    assert res_none["ran"] is False

    res_chat_bad = aas.evaluate_approval(
        workspace, "shell", "python -m pytest -q", workspace,
        action_id="APR-108", approval_method="chat", chat_reply="looks good",
    )
    assert res_chat_bad["allowed"] is False
    assert res_chat_bad["ran"] is False

    res_chat_ok = aas.evaluate_approval(
        workspace, "shell", "python -m pytest -q", workspace,
        action_id="APR-108", approval_method="chat", chat_reply="Approve APR-108",
    )
    assert res_chat_ok["allowed"] is True
    assert res_chat_ok["ran"] is True

