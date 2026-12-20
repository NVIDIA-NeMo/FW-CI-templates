# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

"""Exercise the single-attempt RL docs check and the shared retry defaults."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/_build_docs.yml"
MANIFEST = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
STEPS = {step["name"]: step for step in MANIFEST["jobs"]["main"]["steps"]}
INPUTS = MANIFEST["on"]["workflow_call"]["inputs"]
LINKCHECK = "Sphinx linkcheck"
CHECK_LINKS = "Check for unknown broken links"


def test_checkout_and_linkcheck_inputs():
    """Expose the checkout and retry settings with the shared workflow defaults."""
    assert (
        INPUTS["fetch-depth"]["type"]
        == INPUTS["linkcheck-attempts"]["type"]
        == "number"
    )
    assert INPUTS["fetch-depth"]["default"] == "0"
    assert INPUTS["linkcheck-attempts"]["default"] == "3"
    assert (
        STEPS["Checkout repository"]["with"]["fetch-depth"]
        == "${{ inputs.fetch-depth }}"
    )
    assert STEPS[LINKCHECK]["env"]["MAX_ATTEMPTS"] == "${{ inputs.linkcheck-attempts }}"


def test_linkcheck_artifacts_and_skip():
    """Keep both artifact contracts and the three linkcheck skip guards."""
    assert INPUTS["skip-linkcheck"]["default"] == "false"
    assert "if" not in STEPS["Upload docs as artifact"]
    for name in (LINKCHECK, "Upload linkcheck output", CHECK_LINKS):
        assert STEPS[name]["if"] == "inputs.skip-linkcheck == false"
    uploads = [
        step["with"]
        for step in STEPS.values()
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert [
        (
            upload["name"],
            Path(
                upload["path"]
                .replace("${{ inputs.root-dir }}", ".")
                .replace("${{ inputs.docs-directory }}", "docs")
            ),
            upload["retention-days"],
        )
        for upload in uploads
    ] == [
        ("docs-html", Path("docs/_build/html"), "7"),
        ("linkcheck-artifact", Path("docs/_build/linkcheck"), "7"),
    ]
    names = list(STEPS)
    assert (
        names.index(LINKCHECK)
        < names.index("Upload linkcheck output")
        < names.index(CHECK_LINKS)
    )


@pytest.fixture
def docs_checkout(tmp_path):
    """Create an offline Sphinx stand-in that records each invocation and emits normal linkcheck JSON."""
    (tmp_path / "docs").mkdir()
    venv_bin = tmp_path / ".venv/bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "activate").touch()
    sphinx = venv_bin / "sphinx-build"
    sphinx.write_text(
        "#!/bin/sh\n"
        'echo "$*" >> "$TRACE"\n'
        'status=$(head -1 "$PLAN")\n'
        "sed -i '1d' \"$PLAN\"\n"
        'mkdir -p "$4"\n'
        'printf \'{"status":"%s","uri":"https://example.invalid/test"}\\n\' "$status" > "$4/output.json"\n'
        'test "$status" = working\n'
    )
    sphinx.chmod(0o755)
    sleep = venv_bin / "sleep"
    sleep.write_text('#!/bin/sh\necho "sleep $*" >> "$TRACE"\n')
    sleep.chmod(0o755)
    return tmp_path


def run_step(script, checkout, attempts):
    """Run a workflow command in the prepared docs checkout."""
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        check=False,
        cwd=checkout,
        env={
            **os.environ,
            "PATH": f"{checkout / '.venv/bin'}:{os.environ['PATH']}",
            "DOCS_DIRECTORY": "docs",
            "PLAN": str(checkout / "plan"),
            "TRACE": str(checkout / "trace"),
            "MAX_ATTEMPTS": attempts,
        },
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "attempts", ["1", "2", INPUTS["linkcheck-attempts"]["default"]]
)
@pytest.mark.parametrize(
    "statuses, excluded",
    [
        (["working"], False),
        (["broken", "working"], False),
        (["broken", "broken", "broken"], False),
        (["broken", "broken", "broken"], True),
    ],
)
def test_linkcheck_verdict(docs_checkout, attempts, statuses, excluded):
    """Let the unknown-link checker decide the verdict after the final Sphinx attempt."""
    (docs_checkout / "plan").write_text("\n".join(statuses) + "\n")
    if excluded:
        (docs_checkout / "docs/broken_links_false_positives.json").write_text(
            '{"uri":"https://example.invalid/test"}\n'
        )

    result = run_step(STEPS[LINKCHECK]["run"], docs_checkout, attempts)
    assert result.returncode == 0, result.stderr
    used = statuses[: int(attempts)]
    trace = []
    for index in range(len(used)):
        if index:
            trace.append(f"sleep {10 * 2 ** (index - 1)}")
        trace.append("--builder linkcheck . _build/linkcheck")
    assert (docs_checkout / "trace").read_text().splitlines() == trace

    verdict = run_step(STEPS[CHECK_LINKS]["run"], docs_checkout, attempts)
    assert verdict.returncode == int(used[-1] == "broken" and not excluded), (
        verdict.stderr
    )


@pytest.mark.parametrize("attempts", ["0", "-1", "1.5", "4", "1000"])
def test_invalid_attempts(docs_checkout, attempts):
    """Bound link checking to the existing maximum backoff and require at least one attempt."""
    result = run_step(STEPS[LINKCHECK]["run"], docs_checkout, attempts)
    assert result.returncode == 1
    assert "integer from 1 to 3" in result.stdout
    assert not (docs_checkout / "trace").exists()
