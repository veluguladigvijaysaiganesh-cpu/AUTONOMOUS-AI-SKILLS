import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    aas.init(ws)
    (ws / "app.py").write_text("import os\nPORT = os.getenv('PORT', '8000')\n", encoding="utf-8")
    return ws


def test_confirmation_enforcement_blocks_unconfirmed_deploy_and_push(workspace):
    res_unconfirmed = aas.deploy_gate(
        workspace, "github:main", action_type="git_push", confirmed=False, decision="approve"
    )
    assert res_unconfirmed["allowed"] is False
    assert res_unconfirmed["status"] == "confirmation_required"
    assert res_unconfirmed["ran"] is False

    res_denied = aas.deploy_gate(
        workspace, "docker:prod", action_type="deploy", confirmed=True, decision="deny"
    )
    assert res_denied["allowed"] is False
    assert res_denied["ran"] is False


def test_secret_scan_blocks_delivery_and_push(workspace):
    (workspace / "leak.py").write_text("API_KEY = 'sk-secretkey1234567890'\n", encoding="utf-8")

    scan = aas.pre_commit_secret_scan(workspace)
    assert scan["clean"] is False

    res_push = aas.deploy_gate(
        workspace, "github:main", action_type="git_push", confirmed=True, decision="approve"
    )
    assert res_push["allowed"] is False
    assert res_push["status"] == "secret_blocked"
    assert res_push["ran"] is False


def test_audit_entry_logged_for_each_deployment(workspace, capsys):
    res = aas.deploy_gate(
        workspace, "youtube:public", action_type="upload", confirmed=True, decision="approve"
    )
    assert res["allowed"] is True
    assert res["status"] == "release_approved"

    with aas.connect(workspace) as cx:
        rows = cx.execute("SELECT actor, event, detail FROM audit WHERE event='release_approved'").fetchall()
    assert len(rows) == 1
    assert rows[0]["actor"] == "deploy"
    assert "youtube:public" in rows[0]["detail"]

    assert aas.main(["audit-verify", "--workspace", str(workspace)]) == 0
    verify = json.loads(capsys.readouterr().out)
    assert verify["valid"] is True

