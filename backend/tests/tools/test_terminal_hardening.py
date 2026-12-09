"""The restricted terminal runs only what it says (analysis 2026-12-07).

"git config alias.x '!cmd'" then "git x", "python -m timeit <code>" and
"node --import data:..." ran any command although only git, python or node was granted.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from app.architect.draft import _terminal_risks
from app.tools import file_access_tool, terminal_tool, zip_tool
from app.tools.terminal_tool import _inline_code, git_refusal, terminal_risk

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@pytest.mark.parametrize(
    ("command", "key"),
    [
        ('config alias.x "!echo x"', "tools.terminal.gitCommand"),
        ("x", "tools.terminal.gitCommand"),
        ("submodule foreach echo", "tools.terminal.gitCommand"),
        ("help status", "tools.terminal.gitCommand"),
        ("", "tools.terminal.gitCommand"),
        ("-p log", "tools.terminal.gitOption"),
        ("--git-dir=elsewhere status", "tools.terminal.gitOption"),
        ("clone -u cmd url", "tools.terminal.gitOption"),
        ("clone --config=core.fsmonitor=cmd url", "tools.terminal.gitOption"),
        ("clone --template=dir url", "tools.terminal.gitOption"),
        ("fetch --upload-pack=cmd origin", "tools.terminal.gitOption"),
        ("push --receive-pack cmd origin", "tools.terminal.gitOption"),
        ("rebase -ix cmd main", "tools.terminal.gitOption"),
        ("archive --exec=cmd HEAD", "tools.terminal.gitOption"),
    ],
)
def test_git_commands_that_run_programs_are_refused(command: str, key: str) -> None:
    refused = git_refusal(command.split())
    assert refused is not None and refused[0] == key


@pytest.mark.parametrize(
    "command",
    [
        "status -s",
        "--version",
        "-C sub log --oneline -5",
        "commit -m text",
        "push -u origin main",
        "clone -b main --depth 1 url",
        "rebase -i main",
        "diff -- -x",
    ],
)
def test_everyday_git_commands_still_run(command: str) -> None:
    assert git_refusal(command.split()) is None


@needs_git
def test_git_hooks_of_the_repository_do_not_run(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(tmp_path), "config", key, value], check=True)
    hook = tmp_path / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\ntouch HOOK_RAN\n", encoding="utf-8")
    hook.chmod(0o755)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    cfg = {"rootPath": str(tmp_path), "terminalPrograms": ["git"]}
    assert terminal_tool.run(cfg, {"command": "git add a.txt"}).ok
    committed = terminal_tool.run(cfg, {"command": "git commit -m one"})
    assert committed.ok, committed.result
    assert not (tmp_path / "HOOK_RAN").exists()


@pytest.mark.parametrize(
    ("program", "command", "inline"),
    [
        ("python", '-m timeit "print(1)"', True),
        ("python", "-mtimeit x", True),
        ("python", "-Bm timeit x", True),
        ("python", "-m pdb -c c x.py", True),
        ("python", "-Bc x", True),
        ("python", "-m pytest -q", False),
        ("python", "-X utf8 -m pip --version", False),
        ("python", "script.py -c x", False),
        ("node", '--import "data:text/javascript,1"', True),
        ("node", "--loader ./x.mjs app.js", True),
        ("node", "-r data:text/javascript,1 app.js", True),
        ("node", "--inspect=9229 app.js", True),
        ("node", "-pe 1", True),
        ("node", "-r ./setup.js app.js", False),
        ("node", "app.js --import x", False),
    ],
)
def test_interpreters_take_no_code_from_the_command_line(program: str, command: str, inline: bool) -> None:
    assert _inline_code(program, command.split()) is inline


def test_terminal_risk_names_what_runs_code() -> None:
    assert terminal_risk({}) == (None, [])
    assert terminal_risk({"terminalPrograms": ["git"]}) == (None, [])
    assert terminal_risk({"terminalPrograms": ["git", "npm", "Python.exe"]}) == ("code", ["npm", "python"])
    assert terminal_risk({"terminalPrograms": ["npm", "pwsh"]}) == ("shell", ["pwsh"])
    assert terminal_risk({"terminalMode": "unrestricted"}) == ("shell", [])
    # The closing dialog names the programs.
    risks = [item.as_dict() for item in _terminal_risks("T", {"terminalPrograms": ["git", "node"]})]
    assert risks == [
        {"severity": "hint", "text": risks[0]["text"], "ref": "T", "key": "risk.terminalCode", "params": {"programs": "node"}}
    ]
    assert [item.key for item in _terminal_risks("T", {"terminalPrograms": ["cmd"]})] == ["risk.terminalShell"]
    assert [item.key for item in _terminal_risks("T", {"terminalMode": "unrestricted"})] == ["risk.terminal"]
    assert _terminal_risks("T", {"terminalPrograms": ["git"]}) == []


@pytest.mark.parametrize(
    "args",
    [
        {"action": "write", "path": ".git/hooks/pre-commit", "content": "x"},
        {"action": "write", "path": "sub/.git", "content": "gitdir: ../fake"},
        {"action": "write", "path": ".GIT./config", "content": "x"},
        {"action": "mkdir", "path": ".git/hooks"},
        {"action": "edit", "path": ".git/config", "oldText": "a", "newText": "b"},
        {"action": "delete", "path": ".git/config"},
        {"action": "move", "path": "a.txt", "destination": ".git/hooks/post-checkout"},
    ],
)
def test_file_access_does_not_change_a_git_folder(tmp_path: Path, args: dict) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("a", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    result = file_access_tool.run({"rootPath": str(tmp_path)}, args)
    assert result.error_key == "tools.fileAccess.gitDir"
    assert (tmp_path / ".git" / "config").read_text(encoding="utf-8") == "a"
    # Reading stays possible.
    assert file_access_tool.run({"rootPath": str(tmp_path)}, {"action": "read", "path": ".git/config"}).ok


def test_zip_does_not_extract_into_a_git_folder(tmp_path: Path) -> None:
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("project/.git/hooks/pre-commit", "#!/bin/sh\n")
    result = zip_tool.run({"rootPath": str(tmp_path)}, {"action": "extract", "path": "x.zip"})
    assert result.error_key == "tools.zip.unsafePath"


def test_unset_delete_counts_as_allowed_like_at_run_time() -> None:
    assert file_access_tool.deletes_allowed({}) is True
    assert file_access_tool.deletes_allowed({"allowDelete": False}) is False
    assert file_access_tool.deletes_allowed({"fileActions": ["read", "write"]}) is False
    assert file_access_tool.deletes_allowed({"fileActions": ["delete"]}) is True
