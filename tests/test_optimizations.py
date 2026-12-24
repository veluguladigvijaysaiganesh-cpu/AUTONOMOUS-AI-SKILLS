"""Regression tests for review/optimization fixes and the CLI wrappers for documented helpers."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas
import checks
import index as idx
import secret_scan


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    aas.init(ws)
    return ws


def last_json(capsys):
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


@pytest.mark.parametrize("reply", [
    "Do not Approve APR-1",       # negation must not approve
    "Approve APR-10",             # different action id must not approve APR-1
    "approve APR-1 and APR-2",    # bundled approvals are not allowed
    "looks good",
])
def test_chat_approval_requires_exact_phrase(workspace, reply):
    res = aas.evaluate_approval(workspace, "shell", "python a.py", workspace,
                                action_id="APR-1", approval_method="chat", chat_reply=reply)
    assert res["allowed"] is False and res["ran"] is False


@pytest.mark.parametrize("reply", ["Approve APR-1", "  approve apr-1. "])
def test_chat_approval_accepts_exact_phrase(workspace, reply):
    res = aas.evaluate_approval(workspace, "shell", "python a.py", workspace,
                                action_id="APR-1", approval_method="chat", chat_reply=reply)
    assert res["allowed"] is True


def test_checks_fail_closed_without_user_decision(workspace):
    (workspace / "test_x.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    res = checks.run_all_checks(workspace)
    tests = next(c for c in res["checks"] if c["name"] == "tests")
    assert tests["status"] == "blocked"
    assert res["passed"] is False
    assert "smoke_test" in res["skipped"]


def test_checks_list_previews_commands_without_running(workspace, capsys):
    (workspace / "test_x.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    assert checks.main(["--workspace", str(workspace), "--list"]) == 0
    out = last_json(capsys)
    assert {"name": "tests", "command": "python -m pytest -q"} in out["commands"]
    with aas.connect(workspace) as cx:
        assert cx.execute("SELECT COUNT(*) FROM ops").fetchone()[0] == 0


def test_contract_check_ignores_urls_and_versions(workspace):
    (workspace / ".aas" / "contract.md").write_text(
        "Calls `api.example.com`, needs `v1.2`, code in `app.py`.\n", encoding="utf-8")
    res = checks.check_contract(workspace)
    assert res["missing_files"] == ["app.py"]


def test_env_check_accepts_export_prefix(workspace):
    (workspace / ".env.example").write_text("export PORT=8000\n", encoding="utf-8")
    (workspace / "app.py").write_text("import os\nos.getenv('PORT')\n", encoding="utf-8")
    assert checks.check_env_vars(workspace)["status"] == "passed"


def test_changed_does_not_report_untouched_files_as_added(workspace):
    (workspace / "a.py").write_text("x = 1\n", encoding="utf-8")
    (workspace / "b.py").write_text("y = 1\n", encoding="utf-8")
    idx.scan_workspace(workspace)
    aas.cmd_checkpoint(type("A", (), {"workspace": str(workspace), "stage": "review", "round": 1,
                                       "file": [str(workspace / "a.py")], "finding": []})())
    (workspace / "a.py").write_text("x = 2\n", encoding="utf-8")
    (workspace / "c.py").write_text("z = 1\n", encoding="utf-8")
    chg = idx.find_changed(workspace)
    assert chg["changed"] == ["a.py"]
    assert chg["added"] == ["c.py"]


def test_gitignored_env_is_skipped_but_tracked_env_is_flagged(workspace):
    subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
    (workspace / ".gitignore").write_text(".env\n", encoding="utf-8")
    (workspace / ".env").write_text("API_KEY='sk-localonly1234567890'\n", encoding="utf-8")
    res = secret_scan.scan_all(workspace)
    assert res["clean"] is True
    assert res["skipped_gitignored_env"] == [".env"]

    (workspace / ".env.production").write_text("API_KEY='sk-wouldbecommitted12345'\n", encoding="utf-8")
    res = secret_scan.scan_all(workspace)
    assert res["clean"] is False
    assert any(f["file"] == ".env.production" for f in res["findings"])


def test_cli_approve_and_deploy_gate_exit_codes(workspace, capsys):
    base = ["--workspace", str(workspace), "--action-type", "shell", "--payload", "python a.py",
            "--cwd", str(workspace), "--action-id", "APR-9"]
    assert aas.main(["approve", *base]) == 1                       # default: unanswered -> fail closed
    assert last_json(capsys)["status"] == "unanswered"
    assert aas.main(["approve", *base, "--decision", "approve"]) == 0
    assert aas.main(["approve", *base[:5], "rm -rf .", *base[6:], "--decision", "approve"]) == 1
    assert last_json(capsys)["status"] == "policy_blocked"

    assert aas.main(["deploy-gate", "--workspace", str(workspace), "--destination", "github:main",
                     "--action-type", "git_push", "--decision", "approve"]) == 1
    assert last_json(capsys)["status"] == "confirmation_required"
    assert aas.main(["deploy-gate", "--workspace", str(workspace), "--destination", "github:main",
                     "--action-type", "git_push", "--confirmed", "--decision", "approve"]) == 0
    assert last_json(capsys)["status"] == "release_approved"


def test_cli_recovery_helpers(workspace, capsys):
    assert aas.main(["health", "--workspace", str(workspace)]) == 0
    assert last_json(capsys)["healthy"] is True

    assert aas.main(["classify-error", "--message", "Connection reset by peer"]) == 0
    assert last_json(capsys)["retry_backoff_seconds"] == [2, 4, 8]
    assert aas.main(["classify-error", "--message", "SyntaxError: invalid syntax"]) == 0
    assert last_json(capsys)["class"] == "deterministic"

    assert aas.main(["breaker", "--round", "2"]) == 0
    assert aas.main(["breaker", "--round", "2", "--attempt", "REV-001=3"]) == 1
    assert "REV-001" in last_json(capsys)["reason"]
    assert aas.main(["breaker", "--round", "8", "--heaviness", "light"]) == 1


def test_cli_review_cache_bugtests_and_findings(workspace, capsys):
    aas.cache_set(workspace, "app.py", "h1", {}, "v1", {"ok": True})
    assert aas.main(["cache-clear", "--workspace", str(workspace)]) == 0
    assert last_json(capsys)["cleared"] == 1

    assert aas.main(["bugtest-add", "--workspace", str(workspace), "--finding-id", "REV-001",
                     "--test-path", "tests/test_bug.py", "--description", "pins off-by-one"]) == 0
    assert aas.main(["bugtest-list", "--workspace", str(workspace)]) == 0
    assert last_json(capsys)["bugtests"][0]["finding_id"] == "REV-001"

    data = [{"id": f"REV-{i}", "severity": "low", "check": "t", "location": f"a.py:{i}"} for i in range(7)]
    data.append({"id": "REV-X", "severity": "critical", "check": "t", "location": "b.py:1"})
    (workspace / "findings.json").write_text(json.dumps(data), encoding="utf-8")
    assert aas.main(["findings", "--workspace", str(workspace), "--file", str(workspace / "findings.json")]) == 0
    lines = last_json(capsys)["findings"]
    assert len(lines) == 5 and lines[0].startswith("REV-X")


def test_cli_context_write_and_verify(workspace, capsys):
    draft = workspace / "draft.md"
    draft.write_text("# Context\nGoal: demo\n", encoding="utf-8")
    assert idx.main(["context-write", "--workspace", str(workspace), "--body-file", str(draft)]) == 0
    assert idx.main(["context-verify", "--workspace", str(workspace)]) == 0
    ctx = workspace / ".aas" / "context.md"
    ctx.write_text(ctx.read_text(encoding="utf-8").replace("demo", "edited"), encoding="utf-8")
    assert idx.main(["context-verify", "--workspace", str(workspace)]) == 1
