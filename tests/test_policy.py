from pathlib import Path
import os
import pytest

from scripts.policy_check import check as policy_check_command

@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "project").mkdir()
    return tmp_path

def check(command, workspace, folder="project"):
    return policy_check_command(command, str(workspace / folder), str(workspace))

def test_allows_simple_workspace_command(workspace):
    result = check("python app.py", workspace)
    assert result["decision"] == "allow"

@pytest.mark.parametrize("command", [
    "python app.py | more", "python app.py; echo done",
    "python app.py && pytest", "echo `whoami`", "echo $(whoami)"
])
def test_blocks_command_chaining(workspace, command):
    assert check(command, workspace)["decision"] == "block"

def test_blocks_parent_path_escape(workspace):
    result = check("python ../outside.py", workspace)
    assert result["decision"] == "block"

def test_blocks_windows_parent_traversal_even_when_it_resolves_inside(workspace):
    result = check(r"python ..\project\safe.py", workspace)
    assert result["decision"] == "block"

@pytest.mark.parametrize("option", ["--output=../outside.txt", '--output="../outside.txt' + '"'])
def test_blocks_path_outside_workspace_in_option_value(workspace, option):
    result = check(f"tool {option}", workspace)
    assert result["decision"] == "block"

def test_blocks_absolute_outside_path(workspace):
    outside = str((workspace.parent / "secret.txt").resolve())
    result = check(f"cat {outside}", workspace)
    assert result["decision"] == "block"

def test_blocks_symlink_escape(workspace, monkeypatch):
    outside = workspace.parent / "outside"
    outside.mkdir()
    link = workspace / "project" / "escape"
    target = link / "secret.txt"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        original_resolve = Path.resolve

        def fake_resolve(self, *args, **kwargs):
            if self == target or str(self).endswith(("escape/secret.txt", "escape\\secret.txt")):
                return outside / "secret.txt"
            return original_resolve(self, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", fake_resolve)
    result = check("cat escape/secret.txt", workspace)
    assert result["decision"] == "block"

def test_blocks_system_and_delete_commands(workspace):
    assert check("sudo apt install package", workspace)["decision"] == "block"
    assert check("rm -rf project", workspace)["decision"] == "block"

def test_blocks_working_folder_outside_workspace(workspace):
    result = policy_check_command("python app.py", str(workspace.parent), str(workspace))
    assert result["decision"] == "block"

def test_allow_is_not_approval(workspace):
    result = check("python app.py", workspace)
    assert "human approval is still required" in result["reason"]
