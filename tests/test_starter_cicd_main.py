# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Check that the starter repository's CI starts without the retired test approval queue."""

import json
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "github_repo_template"
WORKFLOWS = TEMPLATE / "{{cookiecutter.project_slug}}" / ".github" / "workflows"


def rendered_workflow(name):
    """Render one starter repository workflow with the default configuration.

    Args:
        name: File name of the workflow in the starter repository's workflow directory.

    Returns:
        The rendered workflow, parsed with every scalar kept as a string.
    """
    environment = Environment(undefined=StrictUndefined)
    context = {}
    for key, value in json.loads((TEMPLATE / "cookiecutter.json").read_text()).items():
        context[key] = environment.from_string(value).render(cookiecutter=context)
    rendered = environment.from_string((WORKFLOWS / name).read_text()).render(cookiecutter=context)
    return yaml.load(rendered, Loader=yaml.BaseLoader)


def job_needs(job):
    """Return the jobs one job waits for.

    Args:
        job: A parsed workflow job.

    Returns:
        The names in the job's ``needs``, as a list.
    """
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def test_starter_ci_does_not_wait_for_the_retired_approval_queue():
    """No starter CI job is gated on `test`, which only the removed approval queue released."""
    jobs = rendered_workflow("cicd-main.yml")["jobs"]
    assert [name for name, job in jobs.items() if job.get("environment") == "test"] == []
    names = set(jobs)
    assert [name for name, job in jobs.items() if not set(job_needs(job)) <= names] == []
    for path in WORKFLOWS.glob("*.y*ml"):
        assert "_test_approval_queue.yml" not in path.read_text(), path.name
