# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the copyright workflow's Git comparison and filename transport."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1] / ".github"
ACTION = ROOT / "actions/copyright-checker"
CHECK = yaml.safe_load((ACTION / "action.yml").read_text())["runs"]["steps"][0]["run"]
STEPS = yaml.safe_load((ROOT / "workflows/_copyright_check.yml").read_text())["jobs"][
    "main"
]["steps"]
FIND = next(step["run"] for step in STEPS if step.get("id") == "changed-files")


@pytest.mark.parametrize("mirror", [False, True])
def test_changed_python_paths_arrive_intact(tmp_path, mirror):
    """Check the merged PR or push delta, including renamed and removed files."""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"),
        "GITHUB_ACTION_PATH": str(ACTION),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "RUNNER_TEMP": str(tmp_path),
        "IS_PR": str(mirror).lower(),
        "BASE_REF": "release/next.1",
    }

    def git(*args):
        """Run local Git using an isolated identity and configuration."""
        subprocess.run(
            ["git", *args], cwd=tmp_path, env=env, check=True, capture_output=True
        )

    git("init", "-b", "release/next.1")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.org")
    git("remote", "add", "origin", ".")
    for name in ("old.py", "removed.py"):
        (tmp_path / name).write_text(f"# Copyright\n# {name}\n")
    git("add", "--", "*.py")
    git("commit", "-m", "base")
    git("checkout", "-b", "feature")
    git("mv", "old.py", "renamed module.py")
    git("rm", "removed.py")
    names = ["renamed module.py", 'double"quote.py', "-leading.py", "two\nlines.py"]
    for name in names[1:]:
        (tmp_path / name).write_text("# Copyright\n")
    git("add", "--", "*.py")
    git("commit", "-m", "feature")
    if mirror:
        git("checkout", "release/next.1")
        (tmp_path / "base only.py").write_text("base only\n")
        git("add", "--", "base only.py")
        git("commit", "-m", "update base")
        git("checkout", "feature")
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", FIND], cwd=tmp_path, env=env, check=True
    )
    file_list = Path(
        Path(env["GITHUB_OUTPUT"]).read_text().strip().removeprefix("file_list=")
    )
    assert set(file_list.read_bytes().split(b"\0")) == {b"", *map(os.fsencode, names)}
    env.update(CHANGED_FILES_LIST=str(file_list), CHANGED_FILES="")
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", CHECK], cwd=tmp_path, env=env, check=True
    )
    (tmp_path / "renamed module.py").write_text("missing header\n")
    checked = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", CHECK],
        cwd=tmp_path,
        env=env,
        capture_output=True,
    )
    assert checked.returncode != 0
    assert b"renamed module.py" in checked.stdout


def test_legacy_quoted_file_list(tmp_path):
    """Continue accepting shell-quoted filenames from direct composite action callers."""
    (tmp_path / "one module.py").write_text("missing header\n")
    env = {
        **os.environ,
        "GITHUB_ACTION_PATH": str(ACTION),
        "CHANGED_FILES_LIST": "",
        "CHANGED_FILES": "'one module.py'",
    }
    checked = subprocess.run(
        ["bash", "-c", CHECK], cwd=tmp_path, env=env, capture_output=True
    )
    assert checked.returncode != 0
    assert b"one module.py" in checked.stdout


def test_bash_quoted_file_list(tmp_path):
    """Accept literal paths from an existing caller's Bash printf %q formatter."""
    names = [
        "one module.py",
        "-option.py",
        "quote'and\tspace.py",
        'double"quote.py',
        "two\nlines.py",
        "café.py",
        "cost$5.py",
        "literal\\backslash.py",
    ]
    for name in names:
        (tmp_path / name).write_text("missing header\n")
    quoted = subprocess.check_output(
        ["bash", "-c", 'printf "%q " "$@"', "_", *names],
        env={**os.environ, "LC_ALL": "C"},
        text=True,
    )
    env = {
        **os.environ,
        "GITHUB_ACTION_PATH": str(ACTION),
        "CHANGED_FILES_LIST": "",
        "CHANGED_FILES": quoted,
    }
    checked = subprocess.run(
        ["bash", "-c", CHECK], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    assert checked.returncode == 1
    for name in names:
        assert f"Header missing: {name!r}" in checked.stdout


def test_legacy_filename_globs_preserve_quoted_patterns(tmp_path):
    """Expand unquoted patterns and keep quoted or escaped pattern characters literal."""
    for name in [
        "example a.py",
        "example b.py",
        "module[1].py",
        "module1.py",
        "bracket*.py",
        "brackets.py",
    ]:
        (tmp_path / name).write_text("missing header\n")
    env = {
        **os.environ,
        "GITHUB_ACTION_PATH": str(ACTION),
        "CHANGED_FILES_LIST": "",
        "CHANGED_FILES": r"""'example '*.py "module[1].py" bracket\*.py""",
    }
    checked = subprocess.run(
        ["bash", "-c", CHECK], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    assert checked.returncode == 1
    assert "4 file(s) missing copyright header" in checked.stdout
    for name in ("example a.py", "example b.py", "module[1].py", "bracket*.py"):
        assert f"Header missing: {name!r}" in checked.stdout


def test_full_tree_runs_independently_of_changed_python_files():
    """Keep full-tree consumers independent of PR metadata, merges and Git diffs."""
    workflow = yaml.load(
        (ROOT / "workflows/_copyright_check.yml").read_text(), Loader=yaml.BaseLoader
    )
    option = workflow["on"]["workflow_call"]["inputs"]["full-tree"]
    assert option["type"] == "boolean"
    assert option["default"] == "false"
    full_tree = next(step for step in STEPS if step.get("if") == "inputs.full-tree")
    assert full_tree["shell"] == "python -I {0}"
    changed = next(step for step in STEPS if step.get("id") == "changed-files")
    assert changed["if"] == "inputs.full-tree == false"
    for step in STEPS:
        if step.get("id") == "get-pr-info" or step["name"] == "Validate PR mirror ref":
            assert step["if"].startswith("inputs.full-tree == false && ")
    for step in STEPS[-2:]:
        assert step["if"] == "steps.changed-files.outputs.file_list != ''"


def full_tree_check(checkout):
    """Run the shipped isolated Python step on a checkout."""
    script = next(step["run"] for step in STEPS if step.get("if") == "inputs.full-tree")
    return subprocess.run(
        [sys.executable, "-I", "-c", script],
        cwd=checkout,
        capture_output=True,
        text=True,
    )


def test_full_tree_accepts_legacy_notices_and_reports_untouched_files(tmp_path):
    """Check the full-tree notice policy even when the only staged change is a README."""
    fixtures = {
        "clevr.py": "## Copyright (c) 2026, NVIDIA CORPORATION.\n",
        "download_swe_images.py": "\n" * 8
        + "# Copyright (c) 2026 NVIDIA CORPORATION\n",
        "package/upstream.py": "# MIT License\n",
        "package/apache.py": "# Apache\n# License\n",
        "package/at_limit.py": "\n" * 9 + "# Copyright from Apache Contributors\n",
        "package/__init__.py": "pass\n",
        "MIT-License/foreign.py": "pass\n",
        "copyright-from-apache.py": "pass\n",
        "copyright-external.py": "# NVIDIA CORPORATION\n",
        "module with spaces.py": "# MIT License\n",
        "literal*.py": "# MIT License\n",
        "package/sub__init__.py": "pass\n",
        "notice.txt": "plain\n",
        "package/unchanged.py": "missing\n",
        "package/late.py": "\n" * 10 + "# MIT License\n",
        "wrong header.py": "missing\n",
        "wrong\nheader.py": "missing\n",
    }
    for name, content in fixtures.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    ignored_directory = tmp_path / ".git"
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (ignored_directory / "ignored.py").write_text("pass\n")
    (tmp_path / "symlink.py").symlink_to(tmp_path / "notice.txt")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    baseline = subprocess.check_output(
        ["git", "write-tree"], cwd=tmp_path, text=True
    ).strip()
    (tmp_path / "README.md").write_text("docs only\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    assert subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", baseline], cwd=tmp_path, text=True
    ).splitlines() == ["README.md"]
    result = full_tree_check(tmp_path)
    assert result.returncode == 1
    assert set(result.stdout.splitlines()[1:]) == {
        "path= ./package/unchanged.py",
        "path= ./package/late.py",
        "path= ./wrong header.py",
        r"path= ./wrong\nheader.py",
    }
    for name in (
        "package/unchanged.py",
        "package/late.py",
        "wrong header.py",
        "wrong\nheader.py",
    ):
        (tmp_path / name).write_text("# MIT License\n")
    result = full_tree_check(tmp_path)
    assert result.returncode == 0
    assert result.stdout == "Ok: All (Python) files start with copyright notice\n"


@pytest.mark.parametrize("names", [("a.py", "z.py"), ("pkg/a.py", "z.py")])
@pytest.mark.parametrize(
    "contents, missing",
    [
        ((b"", b""), (0, 1)),
        ((b"", b"# MIT License\n"), ()),
        ((b"# MIT License\n", b""), (1,)),
        ((b"pass", b"# MIT License\n"), ()),
        ((b"# MIT License", b"pass\n"), ()),
        ((b"pass", b"pass\n"), (0, 1)),
        ((b"pass\t", b"# MIT License\n"), (0,)),
    ],
)
def test_full_tree_record_boundaries(tmp_path, names, contents, missing):
    """Preserve find's record boundaries and identify every member of a failed record."""
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    traversal = subprocess.check_output(
        ["find", ".", "-type", "f", "-print0"], cwd=tmp_path
    )
    paths = [os.fsdecode(path) for path in traversal.split(b"\0") if path]
    assert len(paths) == len(contents)
    for name, content in zip(paths, contents, strict=True):
        (tmp_path / name).write_bytes(content)

    result = full_tree_check(tmp_path)
    assert result.returncode == int(bool(missing)), result.stderr
    assert set(result.stdout.splitlines()[1:]) == {
        f"path= {paths[index]}" for index in missing
    }
