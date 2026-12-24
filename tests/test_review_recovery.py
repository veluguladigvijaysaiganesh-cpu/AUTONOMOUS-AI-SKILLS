import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas
import checks
import secret_scan


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    aas.init(ws)
    return ws


def test_deliberately_broken_part_detected_fixed_rechecked(workspace):
    (workspace / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (workspace / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8"
    )
    first = checks.run_all_checks(workspace, decision="approve")
    assert first["passed"] is False
    assert first["failing_count"] >= 1

    # Fix and recheck
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    second = checks.run_all_checks(workspace, decision="approve")
    assert second["passed"] is True, second
    assert second["failing_count"] == 0


def test_round_cap_and_circuit_breaker():
    assert aas.check_circuit_breaker(7, heaviness="ordinary")["tripped"] is False
    cap_ord = aas.check_circuit_breaker(8, heaviness="ordinary")
    assert cap_ord["tripped"] is True
    assert "round cap" in cap_ord["reason"]

    assert aas.check_circuit_breaker(11, heaviness="heavy")["tripped"] is False
    assert aas.check_circuit_breaker(12, heaviness="heavy")["tripped"] is True

    same_finding = aas.check_circuit_breaker(2, finding_attempts={"REV-001": 3})
    assert same_finding["tripped"] is True
    assert "REV-001" in same_finding["reason"]

    no_drop = aas.check_circuit_breaker(4, open_counts_history=[3, 3, 3])
    assert no_drop["tripped"] is True

    token_stop = aas.check_circuit_breaker(1, token_used=5000, token_cap=5000)
    assert token_stop["tripped"] is True


def test_rollback_of_worse_fix_and_resume_after_forced_stop(workspace):
    mod = workspace / "app.py"
    mod.write_text("def f():\n    return 1\n", encoding="utf-8")
    (workspace / "test_app.py").write_text(
        "from app import f\n\ndef test_one():\n    assert f() == 1\n\ndef test_two():\n    assert isinstance(f(), int)\n",
        encoding="utf-8",
    )
    baseline = checks.run_all_checks(workspace, decision="approve")
    assert baseline["passed"] is True

    # Save checkpoint before risky edit
    aas.cmd_checkpoint(type("Args", (), {
        "workspace": str(workspace), "stage": "review", "round": 1,
        "file": [str(mod)], "finding": ["REV-001: edge case"],
    })())
    good_snapshot = mod.read_text(encoding="utf-8")

    # Worse fix breaks everything; simulate forced stop / rollback
    mod.write_text("def f():\n    return 'broken'\n", encoding="utf-8")
    worse = checks.run_all_checks(workspace, decision="approve")
    assert worse["failing_count"] > baseline["failing_count"]

    aas.cmd_resume(type("Args", (), {"workspace": str(workspace)})())
    mod.write_text(good_snapshot, encoding="utf-8")
    restored = aas.state_read(workspace)
    assert restored["stage"] == "review"
    assert restored["round"] == 1
    assert checks.run_all_checks(workspace, decision="approve")["passed"] is True


def test_review_cache_skips_unchanged_and_clears(workspace):
    aas.cache_set(workspace, "app.py", "h1", {"dep.py": "d1"}, "v1", {"ok": True})
    hit = aas.cache_get(workspace, "app.py", "h1", {"dep.py": "d1"}, "v1")
    assert hit == {"ok": True}

    # Changed file hash or dependency hash misses cache
    assert aas.cache_get(workspace, "app.py", "h2", {"dep.py": "d1"}, "v1") is None
    assert aas.cache_get(workspace, "app.py", "h1", {"dep.py": "d2"}, "v1") is None

    cleared = aas.cache_clear(workspace)
    assert cleared == 1
    assert aas.cache_get(workspace, "app.py", "h1", {"dep.py": "d1"}, "v1") is None


def test_retry_classes_transient_vs_deterministic():
    sleeps = []
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise TimeoutError("network timeout")
        return "ok"

    assert aas.smart_retry(flaky, sleep_fn=sleeps.append) == "ok"
    assert sleeps == [2, 4]

    det_attempts = {"n": 0}

    def deterministic_fail():
        det_attempts["n"] += 1
        raise ValueError("syntax error in config")

    with pytest.raises(ValueError):
        aas.smart_retry(deterministic_fail, sleep_fn=sleeps.append)
    assert det_attempts["n"] == 1


def test_planted_secret_found_in_code_and_git_history(workspace):
    subprocess.run(["git", "init"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=workspace, check=True, capture_output=True)

    secret_file = workspace / "config.py"
    planted = "sk-live1234567890abcdef"
    secret_file.write_text(f"API_KEY = '{planted}'\n", encoding="utf-8")
    subprocess.run(["git", "add", "config.py"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "add config"], cwd=workspace, check=True, capture_output=True)

    # Remove secret from working tree so git history still has it, plus plant another in code
    secret_file.write_text("import os\nAPI_KEY = os.environ['API_KEY']\n", encoding="utf-8")
    (workspace / "app.log").write_text("Bearer tok_supersecret123456\n", encoding="utf-8")

    res = secret_scan.scan_all(workspace)
    assert res["clean"] is False
    assert res["git_history_scanned"] is True
    assert any(f["file"] == "app.log" for f in res["findings"])
    assert any(f.get("source") == "git_history" and f["file"] == "config.py" for f in res["findings"])
    # Secret values must never be printed in findings
    dumped = json.dumps(res)
    assert planted not in dumped
    assert "tok_supersecret123456" not in dumped
