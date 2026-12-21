import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas
import index as idx


@pytest.fixture
def sample_project(tmp_path):
    ws = tmp_path / "proj"
    ws.mkdir()
    aas.init(ws)
    (ws / "app").mkdir()
    (ws / "tests").mkdir()
    (ws / "web").mkdir()

    (ws / "app" / "__init__.py").write_text("", encoding="utf-8")
    (ws / "app" / "core.py").write_text("def compute(x):\n    return x + 1\n", encoding="utf-8")
    (ws / "app" / "api.py").write_text("from app.core import compute\n\ndef handle():\n    return compute(1)\n", encoding="utf-8")
    (ws / "tests" / "test_api.py").write_text("from app.api import handle\n\ndef test_handle():\n    assert handle() == 2\n", encoding="utf-8")
    (ws / "web" / "util.ts").write_text("export const fmt = (v: string) => v.trim();\n", encoding="utf-8")
    (ws / "web" / "page.ts").write_text("import { fmt } from './util';\nconsole.log(fmt('hi'));\n", encoding="utf-8")
    return ws


def test_index_scan_sample_project(sample_project, capsys):
    assert idx.main(["scan", "--workspace", str(sample_project)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scanned"] == 6
    assert out["deps"] >= 3
    assert "static" in out["note"].lower()

    with idx.connect_db(sample_project) as cx:
        files = {r["path"]: r for r in cx.execute("SELECT * FROM files").fetchall()}
    assert files["app/core.py"]["language"] == "python"
    assert files["web/page.ts"]["language"] == "typescript"
    assert files["tests/test_api.py"]["purpose"] == "test"


def test_impact_returns_right_dependents_and_tests(sample_project, capsys):
    idx.scan_workspace(sample_project)
    assert idx.main(["impact", "--workspace", str(sample_project), "--target", "app/core.py"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "app/api.py" in out["dependents"]
    assert "tests/test_api.py" in out["tests"]
    assert "static" in out["note"].lower()

    js_imp = idx.find_impact(sample_project, "web/util.ts")
    assert "web/page.ts" in js_imp["dependents"]


def test_changed_detects_edits_and_stale_hash(sample_project):
    idx.scan_workspace(sample_project)
    core = sample_project / "app" / "core.py"
    aas.cmd_checkpoint(type("Args", (), {
        "workspace": str(sample_project), "stage": "review", "round": 1,
        "file": [str(core)], "finding": [],
    })())

    core.write_text("def compute(x):\n    return x + 2\n", encoding="utf-8")
    chg = idx.find_changed(sample_project)
    assert "app/core.py" in chg["changed"]
    assert "app/core.py" in chg["stale_index"]


def test_context_hash_refresh_and_stale_detection(sample_project):
    res = idx.write_context(sample_project, "# Context\nGoal: sample app\nContract: .aas/contract.md")
    assert res["written"] is True
    assert idx.verify_context(sample_project)["valid"] is True

    # Tamper without refreshing hash -> stale
    ctx_file = sample_project / ".aas" / "context.md"
    ctx_file.write_text(ctx_file.read_text(encoding="utf-8").replace("sample app", "changed app"), encoding="utf-8")
    check = idx.verify_context(sample_project)
    assert check["valid"] is False
    assert check["stale"] is True

    # Refresh hash -> valid again
    idx.write_context(sample_project, "# Context\nGoal: changed app\nContract: .aas/contract.md")
    assert idx.verify_context(sample_project)["valid"] is True


def test_rejects_writes_outside_workspace(sample_project, tmp_path):
    outside = tmp_path / "escape.py"
    with pytest.raises(ValueError, match="outside workspace"):
        idx.record_change(sample_project, "step-1", str(outside), "", "abc", "escape")


def test_checkpoint_and_record_change_per_step(sample_project):
    core = sample_project / "app" / "core.py"
    before = idx.file_hash(core)
    core.write_text("def compute(x):\n    return x * 2\n", encoding="utf-8")
    after = idx.file_hash(core)

    idx.record_change(sample_project, "step-1", "app/core.py", before, after, "double compute")
    aas.cmd_checkpoint(type("Args", (), {
        "workspace": str(sample_project), "stage": "build", "round": 1,
        "file": [str(core)], "finding": [],
    })())

    with idx.connect_db(sample_project) as cx:
        rows = cx.execute("SELECT * FROM changes").fetchall()
    assert len(rows) == 1
    assert rows[0]["step"] == "step-1"
    assert rows[0]["hash_before"] == before
    assert rows[0]["hash_after"] == after
    assert aas.state_read(sample_project)["stage"] == "build"

