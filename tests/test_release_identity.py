# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Keep the release workflows credential-free: the release writer performs every write."""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from release_writer_stub import load_client

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
ACTIONS = ROOT / ".github/actions/release-writer"
CLIENT = load_client()


def expression(value, context):
    """Evaluate the release conditions' boolean and string operators."""
    source = value.strip().removeprefix("${{").removesuffix("}}").strip()
    source = re.sub(
        r"(?:inputs|env|github|secrets|steps)(?:\.[\w-]+)+",
        lambda m: repr(context[m[0]]),
        source,
    )
    source = re.sub(
        r"!(?!=)", "not ", source.replace("&&", " and ").replace("||", " or ")
    ).strip()
    return eval(source, {"__builtins__": {}}, {})


def load(name):
    """Read a workflow or action manifest with every scalar as a string."""
    return yaml.load((ROOT / name).read_text(), Loader=yaml.BaseLoader)


BUMP_WORKFLOW = load(".github/workflows/_release_bump.yml")
FINALIZE_WORKFLOW = load(".github/workflows/_release_finalize.yml")
LIBRARY_WORKFLOW = load(".github/workflows/_release_library.yml")
BUMP = BUMP_WORKFLOW["jobs"]["bump-next-version"]
FINALIZE = FINALIZE_WORKFLOW["jobs"]["create-gh-release"]
MODES = [
    (environment, validate, dry)
    for environment in ("", "gym-release")
    for validate in (False, True)
    for dry in (False, True)
]
RETIRED_STEPS = {
    "Create caller-supplied App token",
    "Create protected release token",
    "Verify protected release source and destination",
    "Validate release config",
    "Resolve version-bump-branch",
    "Create and push deployment branch",
    "Merge deploy-release branch into target",
    "Delete temporary branch",
    "Require protected release dispatch",
    "Pin protected release tag",
    "Publish GitHub release",
}


def step(job, name):
    """Return the job's step with this name."""
    return next(s for s in job["steps"] if s.get("name") == name)


def context(environment, validate, dry):
    """Build the expression context of one release mode."""
    return {
        "inputs.release-environment": environment,
        "inputs.validate-only": validate,
        "inputs.dry-run": dry,
        "env.IS_INERT": str(validate or dry).lower(),
    }


def contract(workflow):
    """Return the workflow_call contract of a workflow read with BaseLoader."""
    return workflow["on"]["workflow_call"]


@pytest.mark.parametrize(
    "path",
    ["_release_bump.yml", "_release_finalize.yml", "_release_library.yml"],
)
def test_release_workflows_hold_no_release_credential(path):
    """Drop the App inputs, keys and token mints; checkouts use the job token only."""
    text = (WORKFLOWS / path).read_text()
    for retired in (
        "create-github-app-token",
        "app-id",
        "BOT_KEY",
        "RELEASE_APP",
        "vars.BOT_ID",
        "secrets.PAT",
        "steps.app-token",
        "steps.release-token",
        "git push",
        "gh pr create",
        "gh api --method POST",
    ):
        assert retired not in text, retired
    workflow = load(f".github/workflows/{path}")
    secrets = contract(workflow).get("secrets", {})
    assert secrets["OIDC_EXCHANGE_URL"]["required"] == "false"
    for job in workflow["jobs"].values():
        for checkout in job.get("steps", []):
            if checkout.get("uses", "").startswith("actions/checkout@"):
                assert "token" not in checkout["with"]
                assert checkout["with"]["persist-credentials"] == "false"
        assert RETIRED_STEPS.isdisjoint(s.get("name") for s in job.get("steps", []))


def test_jobs_grant_only_read_access_and_an_oidc_token():
    """Request the writer with an OIDC token; read the repository with the job token."""
    assert BUMP_WORKFLOW["permissions"] == {"contents": "read"}
    assert BUMP["permissions"] == {"contents": "read", "id-token": "write"}
    assert "permissions" not in FINALIZE_WORKFLOW
    assert FINALIZE["permissions"] == {
        "contents": "read",
        "pull-requests": "read",
        "id-token": "write",
    }
    builder = step(FINALIZE, "Build Changelog")
    assert builder["env"] == {"GITHUB_TOKEN": "${{ github.token }}"}


def secrets_read(name):
    """Return the secrets a workflow and the workflows it calls in this repository read."""
    text = (WORKFLOWS / name).read_text()
    names = set(re.findall(r"secrets\.(\w+)", text))
    for called in re.findall(r"uses: [.$]/\.github/workflows/(\S+)", text):
        names |= secrets_read(called)
    return names


def test_library_grants_each_job_what_its_workflow_needs():
    """Replace the workflow-wide write grant with per-job read and OIDC grants."""
    assert "permissions" not in LIBRARY_WORKFLOW
    jobs = LIBRARY_WORKFLOW["jobs"]
    assert jobs["validate-inputs"]["permissions"] == {}
    assert jobs["bump"]["permissions"] == BUMP["permissions"]
    assert jobs["build-test-publish-wheel"]["permissions"] == {"contents": "read"}
    assert jobs["finalize"]["permissions"] == FINALIZE["permissions"]
    declared = contract(LIBRARY_WORKFLOW)["secrets"]
    for name in ("bump", "build-test-publish-wheel", "finalize"):
        called = jobs[name]["uses"].removeprefix("$/.github/workflows/")
        read = secrets_read(called)
        assert jobs[name]["secrets"] == {s: f"${{{{ secrets.{s} }}}}" for s in read}
        assert read <= set(declared)
        assert "app-id" not in jobs[name]["with"]
    assert "OIDC_EXCHANGE_URL" in declared


@pytest.mark.parametrize(("environment", "validate", "dry"), MODES)
def test_environments_follow_todays_selection(environment, validate, dry):
    """Keep each mode's environment; the writer policy names the live one."""
    values = context(environment, validate, dry)
    bump = expression(BUMP["environment"]["name"], values)
    finalize = expression(FINALIZE["environment"]["name"], values)
    if validate or (environment and dry):
        assert bump == "public"
    else:
        assert bump == (environment or "main")
    assert finalize == ("public" if validate or dry else environment or "main")
    assert BUMP["environment"]["deployment"] == "false"
    assert FINALIZE["environment"]["deployment"] == "false"


@pytest.mark.parametrize(("environment", "validate", "dry"), MODES)
def test_only_dispatches_ask_the_writer(environment, validate, dry):
    """A validate-only rehearsal computes locally; a dry run plans; a live run writes."""
    values = context(environment, validate, dry)
    inert = validate or dry
    for name in ("Checkout repository", "Bump version(s)", "Record computed versions"):
        assert expression(step(BUMP, name)["if"], values) is inert, name
    bump_request = step(BUMP, "Request the version bump")
    assert expression(bump_request["if"], values) is (not validate)
    release_request = step(FINALIZE, "Request the GitHub release")
    assert expression(release_request["if"], values) is (not inert)


def test_bump_outputs_prefer_the_writers_answer():
    """Report the writer's versions when it answered, the local rehearsal's otherwise."""
    assert BUMP["outputs"] == {
        name: f"${{{{ steps.writer.outputs.{name} || steps.bump.outputs.{name} }}}}"
        for name in ("release-version", "next-version")
    }
    assert contract(BUMP_WORKFLOW)["outputs"]["release-version"]["value"] == (
        "${{ jobs.bump-next-version.outputs.release-version }}"
    )


def action_environment(name, operation):
    """Check an action passes each input as data and return its input names."""
    action = load(f".github/actions/release-writer/{name}/action.yml")
    (run,) = action["runs"]["steps"]
    assert action["runs"]["using"] == "composite"
    assert run["run"] == (
        f'python3 -I "$GITHUB_ACTION_PATH/../release_writer.py" {operation}'
    )
    variables = CLIENT.OPERATIONS[operation].variables
    assert run["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        **{
            variable: f"${{{{ inputs.{variable.lower().replace('_', '-')} }}}}"
            for variable in variables
        },
    }
    assert set(action["inputs"]) == {"url"} | {
        variable.lower().replace("_", "-") for variable in variables
    }
    return action


def test_bump_request_passes_every_input():
    """Hand the bump workflow's inputs and the exchange URL to the version bump action."""
    action = action_environment("version-bump", "version-bump")
    request = step(BUMP, "Request the version bump")
    assert request["id"] == "writer"
    assert request["uses"] == "$/.github/actions/release-writer/version-bump"
    expected = {name: f"${{{{ inputs.{name} }}}}" for name in action["inputs"]}
    expected["url"] = "${{ secrets.OIDC_EXCHANGE_URL }}"
    assert request["with"] == expected
    assert set(request["with"]) - {"url"} <= set(contract(BUMP_WORKFLOW)["inputs"])
    assert set(action["outputs"]) >= {"release-version", "next-version"}


def test_release_request_sends_the_rendered_payload():
    """Send the payload the render step wrote, under the names the template uses."""
    action = action_environment("publish-release", "publish-release")
    request = step(FINALIZE, "Request the GitHub release")
    assert request["uses"] == "$/.github/actions/release-writer/publish-release"
    assert set(request["with"]) == set(action["inputs"])
    assert request["with"] == {
        "url": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "release-ref": "${{ inputs.release-ref }}",
        "release-version": "${{ inputs.release-version }}",
        "library-name": "${{ inputs.library-name }}",
        "tag-prefix": "${{ inputs.gh-release-tag-prefix }}",
        "payload-file": "${{ github.run_id }}/${{ inputs.root-dir }}/payload.txt",
    }
    render = step(FINALIZE, "Create release")["run"]
    assert render.startswith('cd -- "$GITHUB_RUN_ID"\ncd -- "$ROOT_DIR"\n')
    assert render.rstrip().endswith("printf '%s\\n' \"$PAYLOAD\" > payload.txt")
    steps = FINALIZE["steps"]
    assert steps.index(request) == len(steps) - 1


def test_local_rehearsal_computes_the_bump_without_side_effects(tmp_path):
    """Run the rehearsal bump on a package and read back its versions."""
    package = tmp_path / "run" / "src" / "pkg"
    package.mkdir(parents=True)
    info = package / "package_info.py"
    info.write_text('MAJOR = 0\nMINOR = 12\nPATCH = 1\nPRE_RELEASE = "rc2"\n')
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", step(BUMP, "Bump version(s)")["run"]],
        cwd=tmp_path,
        env=dict(
            os.environ,
            GITHUB_RUN_ID="run",
            GITHUB_OUTPUT=str(output),
            ROOT_DIR="./",
            PACKAGING="uv",
            BUMP_TARGETS="",
            FALLBACK_PYPROJECT_NAME="pkg",
            FALLBACK_SRC_DIR="src/",
        ),
        capture_output=True,
        check=True,
    )
    assert output.read_text() == "release-version=0.12.1rc2\nnext-version=0.12.1rc3\n"
    assert info.read_text() == 'MAJOR = 0\nMINOR = 12\nPATCH = 1\nPRE_RELEASE = "rc3"\n'
    assert sorted(path.name for path in tmp_path.iterdir()) == ["output", "run"]
