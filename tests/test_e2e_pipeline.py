import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas
import checks
import index as idx
import secret_scan


def test_end_to_end_pipeline_from_plain_prompt(tmp_path, capsys):
    """Single plain prompt flows through Sections 1-7 with approvals, estimate, caps, and checkpoints."""
    ws = tmp_path / "sample_app"
    ws.mkdir()

    # 1. Init & estimate (Section 1 / 3)
    aas.init(ws)
    assert aas.main(["estimate", "--task-type", "cli-app", "--heaviness", "light", "--workspace", str(ws)]) == 0
    capsys.readouterr()
    assert aas.state_read(ws)["estimate"] == "1k-3k"

    # 2. Safety check & research
    (ws / ".aas" / "research.md").write_text("# Research\nPrompt: build a tiny greeter module.\nSafety: safe.\n", encoding="utf-8")
    aas.cmd_checkpoint(type("Args", (), {
        "workspace": str(ws), "stage": "research", "round": 0, "file": [str(ws / ".aas" / "research.md")], "finding": [],
    })())

    # 3. Recommendations & least-privilege permission grant (Section 3 / 4)
    assert aas.main(["grant", "--workspace", str(ws), "--subject", "builder", "--permission", "file_write"]) == 0
    capsys.readouterr()

    # 4. Plan, contract, context, and overall plan approval (Section 4 / 5)
    contract = ws / ".aas" / "contract.md"
    contract.write_text("# Contract\n- `greeter.py`: `greet(name) -> str`\n- `test_greeter.py`: unit test\n", encoding="utf-8")
    idx.write_context(ws, "# Context\nGoal: greeter\nStack: Python\nContract: .aas/contract.md")
    assert idx.verify_context(ws)["valid"] is True

    plan_gate = aas.evaluate_approval(
        ws, "plan", "approve overall plan and contract", ws, action_id="PLAN-001", decision="approve"
    )
    assert plan_gate["allowed"] is True

    # 5. Build step (Section 5)
    health = aas.health_check(ws)
    assert health["healthy"] is True

    greeter = ws / "greeter.py"
    greeter.write_text("def greet(name: str) -> str:\n    return f'Hello, {name}!'\n", encoding="utf-8")
    test_file = ws / "test_greeter.py"
    test_file.write_text("from greeter import greet\n\ndef test_greet():\n    assert greet('World') == 'Hello, World!'\n", encoding="utf-8")

    scan = idx.scan_workspace(ws)
    assert scan["scanned"] >= 2
    idx.record_change(ws, "step-1", "greeter.py", "", idx.file_hash(greeter), "implement greet")
    aas.cmd_checkpoint(type("Args", (), {
        "workspace": str(ws), "stage": "build", "round": 1, "file": [str(greeter), str(test_file)], "finding": [],
    })())

    # 6. Review & recovery loop (Section 6)
    breaker = aas.check_circuit_breaker(1, heaviness="light")
    assert breaker["tripped"] is False

    chk = checks.run_all_checks(ws, decision="approve")
    assert chk["passed"] is True
    assert chk["failing_count"] == 0

    sec = secret_scan.scan_all(ws)
    assert sec["clean"] is True
    aas.cache_set(ws, "greeter.py", idx.file_hash(greeter), {}, "v1", {"ok": True})

    # 7. Delivery & deployment (Section 7)
    dep = aas.deploy_gate(ws, "github:main", action_type="git_push", confirmed=True, decision="approve")
    assert dep["allowed"] is True
    assert dep["status"] == "release_approved"

    capsys.readouterr()
    assert aas.main(["audit-verify", "--workspace", str(ws)]) == 0
    audit_res = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert audit_res["valid"] is True
    assert audit_res["rows"] >= 3
