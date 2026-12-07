import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aas
import policy_check


def last_json(capsys):
    lines = capsys.readouterr().out.strip().splitlines()
    return json.loads(lines[-1])


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    aas.init(root)
    return root


def test_checkpoint_resume_after_forced_stop(workspace, tmp_path):
    source = workspace / "artifact.txt"
    source.write_text("reviewed", encoding="utf-8")
    args = type("Args", (), {"workspace": str(workspace), "stage": "review loop", "round": 3,
                              "file": [str(source)], "finding": ["fix typo"]})()
    aas.cmd_checkpoint(args)
    aas.state_write(workspace, {"stage": "build", "round": 99, "file_hashes": {}, "open_findings": []})
    aas.cmd_resume(type("Args", (), {"workspace": str(workspace)})())
    restored = aas.state_read(workspace)
    assert restored["stage"] == "review loop"
    assert restored["round"] == 3
    assert restored["open_findings"] == ["fix typo"]
    assert restored["file_hashes"][str(source.resolve())]


def test_init_status_checkpoint_resume_cli(workspace, capsys):
    assert aas.main(["init", "--workspace", str(workspace)]) == 0
    assert aas.main(["status", "--workspace", str(workspace)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["stage"] == "safety check"
    assert status["round"] == 0
    assert status["open_findings"] == 0
    assert status["estimate"] is None and status["reserve"] is None

    assert aas.main(["checkpoint", "--workspace", str(workspace), "--stage", "review loop", "--round", "2", "--finding", "check links"]) == 0
    aas.state_write(workspace, {"stage": "build", "round": 99, "file_hashes": {}, "open_findings": []})
    assert aas.main(["resume", "--workspace", str(workspace)]) == 0
    restored = aas.state_read(workspace)
    assert restored["stage"] == "review loop" and restored["round"] == 2
    assert restored["open_findings"] == ["check links"]


def test_state_and_input_paths_cannot_escape_workspace(workspace, tmp_path, monkeypatch):
    external = tmp_path / "outside.txt"
    external.write_text("private", encoding="utf-8")
    with pytest.raises(ValueError, match="outside workspace"):
        aas.input_hashes([str(external)], workspace)

    original_resolve = Path.resolve
    state_dir = workspace / ".aas"

    def resolve_escape(path, *args, **kwargs):
        if path == state_dir:
            return tmp_path / "escaped-aas"
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve_escape)
    with pytest.raises(ValueError, match="state path resolves outside workspace"):
        aas.paths(workspace)


def test_ledger_rejects_working_folder_outside_workspace(workspace, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    args = type("Args", (), {"workspace": str(workspace), "action_type": "shell", "payload": "echo", "cwd": str(outside), "file": []})()
    with pytest.raises(ValueError, match="working folder resolves outside workspace"):
        aas.cmd_ledger_check(args)


def test_ledger_hit_miss_and_failed_action_block(workspace, capsys):
    base = {"workspace": str(workspace), "action_type": "shell", "payload": "python build.py",
            "cwd": str(workspace), "file": []}
    aas.cmd_ledger_check(type("Args", (), base)())
    assert json.loads(capsys.readouterr().out)["result"] == "miss"
    aas.cmd_ledger_record(type("Args", (), {**base, "result": "success"})())
    aas.cmd_ledger_check(type("Args", (), base)())
    assert last_json(capsys)["result"] == "hit"
    aas.cmd_ledger_record(type("Args", (), {**base, "result": "fail"})())
    aas.cmd_ledger_check(type("Args", (), base)())
    assert last_json(capsys)["result"] == "blocked"
    changed = {**base, "payload": "python other.py"}
    aas.cmd_ledger_check(type("Args", (), changed)())
    assert last_json(capsys)["result"] == "miss"


def test_audit_chain_verification_and_tamper_detection(workspace, capsys):
    args = {"workspace": str(workspace), "actor": "tester", "event": "checkpoint", "detail": "round 1"}
    aas.cmd_audit_add(type("Args", (), args)())
    aas.cmd_audit_add(type("Args", (), {**args, "detail": "round 2"})())
    aas.cmd_audit_verify(type("Args", (), {"workspace": str(workspace)})())
    assert last_json(capsys)["valid"] is True
    with sqlite3.connect(workspace / ".aas" / "aas.db") as cx:
        cx.execute("UPDATE audit SET detail='edited' WHERE id=1")
    with pytest.raises(SystemExit):
        aas.cmd_audit_verify(type("Args", (), {"workspace": str(workspace)})())
    assert last_json(capsys)["valid"] is False


def test_policy_blocks_path_traversal_and_symlink_escape(workspace, tmp_path, monkeypatch):
    assert policy_check.check("type ..\\outside.txt", str(workspace), str(workspace))["decision"] == "block"
    outside = tmp_path / "outside"
    outside.mkdir()
    link = workspace / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        # Keep the escape-resolution assertion active when Windows policy forbids
        # creating a real symlink for this user.
        original_resolve = Path.resolve
        escaped_file = link / "secret.txt"

        def resolve_escape(path, *args, **kwargs):
            if path == escaped_file:
                return outside / "secret.txt"
            return original_resolve(path, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", resolve_escape)
    assert policy_check.check("type escape\\secret.txt", str(workspace), str(workspace))["decision"] == "block"


def test_policy_blocks_external_paths_and_deletes(workspace, tmp_path):
    outside = str(tmp_path / "outside.txt")
    assert policy_check.check(f"type {outside}", str(workspace), str(workspace))["decision"] == "block"
    assert policy_check.check(f"copy safe.txt --output={outside}", str(workspace), str(workspace))["decision"] == "block"
    assert policy_check.check(f"Remove-Item {outside}", str(workspace), str(workspace))["decision"] == "block"


@pytest.mark.parametrize("command", [
    "reg.exe add HKLM\\Software\\Example /v Setting /d value",
    "Set-ExecutionPolicy Unrestricted",
    "powershell -WindowStyle Hidden -File task.ps1",
    "powershell -EncodedCommand YQ==",
    "powershell -Command iex",
    "py -c print(1)",
    "node --eval process.exit(0)",
    "curl https://example.invalid/script.ps1 -o task.ps1",
    "certutil -urlcache -split -f https://example.invalid/task.ps1 task.ps1",
    "start /b powershell -File task.ps1",
    "type %TEMP%\\private.txt",
])
def test_policy_blocks_system_hidden_download_and_dynamic_path_commands(command, workspace):
    assert policy_check.check(command, str(workspace), str(workspace))["decision"] == "block"


@pytest.mark.parametrize("command", ["echo a; echo b", "echo a && echo b", "echo a | more", "echo `whoami`", "echo $(whoami)"])
def test_policy_blocks_command_chaining(command, workspace):
    assert policy_check.check(command, str(workspace), str(workspace))["decision"] == "block"


def test_estimate_scaling_and_reserve(workspace, capsys):
    for heaviness, expected, min_reserve in [("light", "1k-3k", 20), ("ordinary", "4k-12k", 20), ("heavy", "13k-40k", 10)]:
        aas.cmd_estimate(type("Args", (), {"workspace": str(workspace), "task_type": "build", "heaviness": heaviness})())
        result = json.loads(capsys.readouterr().out)
        assert result["token_range"] == expected
        assert int(result["reserve_percent_range"].split("-")[0]) >= min_reserve
    assert [1, 2, 3] != [4, 12, 40]


def test_redaction():
    text = "api_key=abc123 password: 'secret value' Bearer abc.def.ghi sk-12345678901234567890"
    result = aas.redact(text)
    assert "abc123" not in result
    assert "secret value" not in result
    assert "abc.def.ghi" not in result
    assert "sk-12345678901234567890" not in result
    assert "[REDACTED:api_key]" in result


def test_secrets_are_redacted_before_local_persistence(workspace, capsys):
    payload = "python tool.py --api-key=abc123"
    args = type("Args", (), {"workspace": str(workspace), "action_type": "shell", "payload": payload,
                              "cwd": str(workspace), "file": [], "result": "success"})()
    aas.cmd_ledger_record(args)
    with sqlite3.connect(workspace / ".aas" / "aas.db") as cx:
        assert "abc123" not in cx.execute("SELECT payload FROM ops").fetchone()[0]
    audit_args = type("Args", (), {"workspace": str(workspace), "actor": "tester", "event": "note",
                                   "detail": "password=abc123"})()
    aas.cmd_audit_add(audit_args)
    with sqlite3.connect(workspace / ".aas" / "aas.db") as cx:
        assert "abc123" not in cx.execute("SELECT detail FROM audit").fetchone()[0]
    aas.state_write(workspace, {"open_findings": ["api_key=abc123"]})
    assert "abc123" not in (workspace / ".aas" / "state.json").read_text(encoding="utf-8")
