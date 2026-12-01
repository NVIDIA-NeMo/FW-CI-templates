# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the reviewed freeze's reusable workflow credential and notification boundaries."""

import io
import json
import os
import runpy
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from test_release_identity import expression


WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
ENTRY = yaml.load((WORKFLOWS / "_code_freeze.yml").read_bytes(), Loader=yaml.BaseLoader)
REVIEWED = yaml.load(
    (WORKFLOWS / "_reviewed_code_freeze.yml").read_bytes(), Loader=yaml.BaseLoader
)
RESOLVER = yaml.load(
    (WORKFLOWS.parent / "actions/resolve-freeze-commit/action.yml").read_bytes(),
    Loader=yaml.BaseLoader,
)


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("release_environment", ["", "release"])
def test_freeze_signer_forwarding(dry_run, release_environment):
    """Forward the selected live identity by name at the nested reusable boundary."""
    nested = ENTRY["jobs"]["reviewed"]
    names = {"BOT_KEY", "RELEASE_APP_PRIVATE_KEY"}
    assert names <= ENTRY["on"]["workflow_call"]["secrets"].keys()
    assert (
        set(nested["secrets"])
        == names
        == REVIEWED["on"]["workflow_call"]["secrets"].keys()
    )
    context = {
        "inputs.release-environment": release_environment,
        "inputs.dry-run": dry_run,
        "secrets.BOT_KEY": "legacy",
        "secrets.RELEASE_APP_PRIVATE_KEY": "release",
    }
    forwarded = {
        name: expression(value, context) for name, value in nested["secrets"].items()
    }
    assert forwarded == {
        "BOT_KEY": "legacy" if not dry_run and not release_environment else "",
        "RELEASE_APP_PRIVATE_KEY": "release"
        if not dry_run and release_environment
        else "",
    }
    prepare = REVIEWED["jobs"]["prepare"]
    assert "environment" not in prepare
    assert "secrets" not in str(prepare) and "app-token" not in str(prepare)
    assert REVIEWED["permissions"] == {"contents": "read"}
    for name in ("create-release-branch", "bump-next-version"):
        job = REVIEWED["jobs"][name]
        protected = name == "create-release-branch"
        if protected:
            assert expression(job["if"], context) == (not dry_run)
        assert expression(
            job["environment"]["name"], {**context, "inputs.environment": "release"}
        ) == ("public" if dry_run and not protected else "release")
        for step in job["steps"]:
            if "create-github-app-token" not in step.get("uses", ""):
                continue
            assert (
                step["with"]["private-key"]
                == "${{ secrets[inputs.use-release-app && 'RELEASE_APP_PRIVATE_KEY' || 'BOT_KEY'] }}"
            )
            if not protected:
                assert expression(step["if"], context) == (not dry_run)


def test_live_authority_and_notification_jobs():
    """Authorize each separately rerunnable live effect and confine Slack to its notifier."""
    jobs = REVIEWED["jobs"]
    for name in ("create-release-branch", "bump-next-version"):
        first = jobs[name]["steps"][0]
        assert first["with"] == {"operation": "actors", "token": "${{ github.token }}"}
    notify = ENTRY["jobs"]["notify"]
    guard, sender = notify["steps"]
    assert guard["with"]["operation"] == "actors"
    assert guard["if"] == "inputs.reviewed-freeze && !inputs.dry-run"
    assert sender["uses"] == "$/.github/actions/send-slack-alert"
    assert "This is a dry-run" in sender["with"]["message"]
    assert sender["with"]["webhook"] == "${{ env.SLACK_WEBHOOK }}"
    assert "SLACK" not in str(REVIEWED)
    assert "needs.reviewed.result == 'success'" in notify["if"]
    assert (
        "jobs.reviewed.outputs.release-branch"
        in ENTRY["on"]["workflow_call"]["outputs"]["release-branch"]["value"]
    )


def test_reviewed_freeze_preserves_the_configured_source_and_dedicated_dispatch():
    """Use the same branch/dispatch policy in both entry points before checking out the cutoff."""
    caller = ENTRY["jobs"]["reviewed"]["with"]
    assert caller["freeze-source-branch"] == "${{ inputs.freeze-source-branch }}"
    assert caller["use-release-app"] == "${{ inputs.release-environment != '' }}"
    steps = REVIEWED["jobs"]["prepare"]["steps"]
    resolve = next(step for step in steps if step.get("id") == "resolve")
    checkout = next(step for step in steps if step["name"] == "Read cutoff")
    dispatch = next(step for step in steps if step.get("id") == "dispatch")
    assert steps.index(dispatch) < steps.index(resolve) < steps.index(checkout)
    assert resolve["uses"] == "$/.github/actions/resolve-freeze-commit"
    assert resolve["with"] == {
        "freeze-source-branch": "${{ inputs.freeze-source-branch }}",
        "freeze-commit": "${{ inputs.freeze-commit }}",
        "protected-dispatch": "${{ inputs.use-release-app }}",
    }
    guard, resolver = RESOLVER["runs"]["steps"]
    assert resolver["id"] == "resolve"
    assert RESOLVER["outputs"]["sha"]["value"] == "${{ steps.resolve.outputs.sha }}"
    assert "exit 1" in guard["run"]
    for source_branch in ("", "main", "release/trunk"):
        context = {
            "inputs.freeze-source-branch": source_branch,
            "inputs.freeze-commit": "mutable-name",
            "steps.resolve.outputs.sha": "a" * 40,
            "steps.dispatch.outputs.sha": "",
        }
        assert expression(checkout["with"]["ref"], context) == (
            "a" * 40 if source_branch else "mutable-name"
        )
        assert expression(resolve["if"], context) == bool(source_branch)
        assert expression(resolver["if"], context) == bool(source_branch)
        for dedicated in (False, True):
            assert expression(
                dispatch["if"], {**context, "inputs.use-release-app": dedicated}
            ) == (dedicated and not source_branch)
        for protected in ("false", "true"):
            for event in ("workflow_dispatch", "push"):
                assert expression(
                    guard["if"],
                    {
                        **context,
                        "inputs.protected-dispatch": protected,
                        "github.event_name": event,
                    },
                ) == (
                    protected == "true"
                    and (not source_branch or event != "workflow_dispatch")
                )


def test_reviewed_authentication_and_release_write_policy():
    """Reject PAT mode and retain the dedicated App's create-or-confirm contract."""
    caller = ENTRY["jobs"]["reviewed"]["with"]
    context = {
        "inputs.packaging": "setuptools",
        "inputs.release-branch-prefix": "",
        "inputs.next-pre-release": "",
        "inputs.next-dev": "",
    }
    for use_pat in (True, False):
        assert expression(
            caller["supported-configuration"], {**context, "inputs.use-pat": use_pat}
        ) == (not use_pat)
    steps = REVIEWED["jobs"]["prepare"]["steps"]
    assert "!inputs.supported-configuration" in steps[0]["if"]
    assert "exit 1" in steps[0]["run"]
    writer = REVIEWED["jobs"]["create-release-branch"]["steps"][-1]["with"]
    assert writer["operation"] == "publish"
    for dedicated in (True, False):
        assert expression(
            writer["allow-refreeze"], {"inputs.use-release-app": dedicated}
        ) == (not dedicated)


@pytest.mark.parametrize("cutoff", ["", "main", "refs/heads/main", "maintenance"])
def test_reviewed_history_dispatch_is_main_only(tmp_path, cutoff):
    """Use the immutable dispatch SHA for main and preserve other selected cutoffs."""
    dispatch = next(
        s for s in REVIEWED["jobs"]["prepare"]["steps"] if s.get("id") == "dispatch"
    )
    output = tmp_path / "output"
    for event, ref, allowed in (
        ("workflow_dispatch", "refs/heads/main", True),
        ("workflow_dispatch", "refs/heads/MAIN", False),
        ("workflow_dispatch", "refs/heads/maintenance", False),
        ("workflow_dispatch", "refs/tags/main", False),
        ("push", "refs/heads/main", False),
    ):
        output.write_text("")
        result = subprocess.run(
            ["bash", "-eu", "-c", dispatch["run"]],
            env={
                "PATH": os.defpath,
                "GITHUB_EVENT_NAME": event,
                "GITHUB_REF": ref,
                "GITHUB_SHA": "a" * 40,
                "GITHUB_OUTPUT": str(output),
                "CUTOFF": cutoff,
            },
            capture_output=True,
        )
        assert (result.returncode == 0) == allowed
        expected = (
            "sha=" + "a" * 40 + "\n" if allowed and cutoff != "maintenance" else ""
        )
        assert output.read_text() == expected


@pytest.fixture
def divergent_checkout(tmp_path):
    """Create independent main and maintenance histories with literal package metadata."""
    repo = tmp_path / "cutoff"
    repo.mkdir()
    env = {
        "PATH": os.defpath,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }

    def git(*args):
        """Run Git against the isolated checkout."""
        return subprocess.check_output(
            ["git", "-C", repo, *args], env=env, text=True
        ).strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    package = repo / "example" / "package_info.py"
    package.parent.mkdir()
    package.write_text("MAJOR = 1\nMINOR = 0\nPATCH = 1\n")
    git("add", "example")
    git("commit", "-qm", "shared history")
    git("branch", "r1.0.0")
    git("commit", "--allow-empty", "-qm", "main only")
    main = git("rev-parse", "HEAD")
    git("switch", "-q", "r1.0.0")
    git("commit", "--allow-empty", "-qm", "maintenance only")
    maintenance = git("rev-parse", "HEAD")
    merge_base = git("merge-base", main, maintenance)
    assert merge_base not in (main, maintenance)

    return git, main, maintenance, merge_base, env


@pytest.fixture
def prepared_maintenance(tmp_path, divergent_checkout):
    """Execute the production preparation steps against a diverged maintenance checkout."""
    git, main, maintenance, _, env = divergent_checkout
    steps = {s["name"]: s for s in REVIEWED["jobs"]["prepare"]["steps"]}
    context = {
        "inputs.freeze-source-branch": "",
        "inputs.freeze-commit": "r1.0.0",
        "inputs.use-release-app": True,
        "steps.resolve.outputs.sha": "",
        "steps.dispatch.outputs.sha": "",
    }
    dispatch = steps["Select reviewed history from a main dispatch"]
    assert expression(dispatch["if"], context)
    assert not expression(steps["Resolve freeze cutoff"]["if"], context)
    output = tmp_path / "output"
    output.touch()
    action = WORKFLOWS.parent / "actions/reviewed-code-freeze"
    env.update(
        {
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
            "CUTOFF": context["inputs.freeze-commit"],
            "GITHUB_SHA": main,
            "GITHUB_OUTPUT": str(output),
        }
    )
    subprocess.run(["bash", "-eu", "-c", dispatch["run"]], env=env, check=True)
    assert output.read_text() == ""
    git(
        "checkout",
        "--quiet",
        "--detach",
        expression(steps["Read cutoff"]["with"]["ref"], context),
    )
    operations = yaml.load((action / "action.yml").read_bytes(), Loader=yaml.BaseLoader)
    env.update(
        {
            "OPERATION": steps["Read release version"]["with"]["operation"],
            "PACKAGE": "example",
            "HAS_SRC_DIR": "false",
            "GITHUB_WORKSPACE": str(tmp_path),
            "GITHUB_ACTION_PATH": str(action),
        }
    )
    subprocess.run(
        ["bash", "-eu", "-c", operations["runs"]["steps"][0]["run"]],
        env=env,
        check=True,
    )
    prepared = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert prepared == {"sha": maintenance, "version": "r1.0.1"}

    writer = REVIEWED["jobs"]["create-release-branch"]["steps"][-1]["with"]
    assert REVIEWED["jobs"]["prepare"]["outputs"] == {
        "sha": "${{ steps.version.outputs.sha }}",
        "branch": "${{ steps.version.outputs.version }}",
    }
    assert writer["cutoff"] == "${{ needs.prepare.outputs.sha }}"
    assert writer["release-branch"] == "${{ needs.prepare.outputs.branch }}"
    return prepared


@pytest.fixture
def metadata(monkeypatch, divergent_checkout):
    """Serve the reviewed branch rules and maintainer grants at the GitHub HTTP boundary."""
    _, main, maintenance, merge_base, _ = divergent_checkout
    for key, value in {
        "GITHUB_ACTOR": "dispatch",
        "GITHUB_TRIGGERING_ACTOR": "rerun",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_API_URL": "https://fixture.invalid",
        "GITHUB_REPOSITORY": "org/repo",
        "GH_TOKEN": "fixture",
    }.items():
        monkeypatch.setenv(key, value)
    policy = {
        "required_pull_request_reviews": {"required_approving_review_count": 1},
        "required_status_checks": {"contexts": ["CI"]},
        "block_creations": {"enabled": True},
        "restrictions": {"users": [], "apps": []},
    }
    branches = [{"name": "r1.0.0", "protected": True, "commit": {"sha": maintenance}}]
    responses = {
        "branches/main": {"name": "main", "protected": True, "commit": {"sha": main}},
        "branches/main/protection": policy,
        f"compare/{maintenance}...{main}?per_page=1": {
            "status": "diverged",
            "merge_base_commit": {"sha": merge_base},
        },
        "branches?protected=true&per_page=100&page=1": branches,
        "branches/r1.0.0/protection": policy,
        "rules/branches/r1.0.0?per_page=100&page=1": [],
        **{
            f"collaborators/{actor}/permission": {
                "user": {"login": actor, "permissions": {"maintain": True}}
            }
            for actor in ("dispatch", "rerun")
        },
    }

    def github_response(request, timeout):
        """Return metadata only for the expected repository paths."""
        path = request.full_url.removeprefix("https://fixture.invalid/repos/org/repo/")
        return io.BytesIO(json.dumps(responses[path]).encode())

    monkeypatch.setattr("urllib.request.urlopen", github_response)
    return responses


def test_dedicated_freeze_uses_the_reviewed_maintenance_sha(
    monkeypatch, divergent_checkout, prepared_maintenance, metadata
):
    """Allow the published immutable cutoff only while its history and both actors are trusted."""
    action = WORKFLOWS.parent / "actions/reviewed-code-freeze"
    _, _, maintenance, _, _ = divergent_checkout
    prepared = prepared_maintenance
    destination = Mock()

    def publish():
        """Exercise the actual authorization entry point before recording a mock write."""
        monkeypatch.setattr(
            "sys.argv", ["authorize.py", prepared["sha"], prepared["version"]]
        )
        runpy.run_path(str(action / "authorize.py"), run_name="__main__")
        destination(prepared["sha"], prepared["version"])

    publish()
    destination.assert_called_once_with(maintenance, "r1.0.1")
    for actor in ("dispatch", "rerun"):
        permission = metadata[f"collaborators/{actor}/permission"]["user"][
            "permissions"
        ]
        permission["maintain"] = False
        with pytest.raises(
            ValueError, match="Both the original actor and the rerun actor"
        ):
            publish()
        permission["maintain"] = True
    branches = metadata["branches?protected=true&per_page=100&page=1"]
    for source in ("scratch", "r01.0.0"):
        branches[0]["name"] = source
        with pytest.raises(ValueError, match="reviewed, creation-restricted"):
            publish()
    branches[0]["name"] = "r1.0.0"
    metadata["branches/r1.0.0/protection"] = {
        **metadata["branches/r1.0.0/protection"],
        "block_creations": {"enabled": False},
    }
    with pytest.raises(ValueError, match="reviewed, creation-restricted"):
        publish()
    destination.assert_called_once()
