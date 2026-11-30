# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Verify repository, workflow, mirror and PR identity before using the reviewer App."""

import json
import os
import re
import subprocess
from pathlib import Path

WORKFLOWS = {
    "reviewers": "suggest-reviewers.yml",
    "reviewer-handoff": "suggest-reviewers.yml",
    "membership": "validate-codeowners-membership.yml",
}
MIRROR_WORKFLOW = ".github/workflows/cicd-main.yml"
COPY_PR_BOT_ID = 138252374
HANDOFF_QUERY = """
query($owner:String!, $repo:String!, $file:String!) {
  repository(owner:$owner, name:$repo) {
    object(expression:$file) { __typename ... on Blob { isTruncated text } }
  }
}
"""


def github(path):
    """Read authoritative metadata with the current repository's job token."""
    return json.loads(subprocess.check_output(["gh", "api", path]))


def reviewer_workflow(repository, sha):
    """Read the reviewer declaration from the verified commit, allowing a missing file."""
    owner, repo = repository.split("/")
    path = f"{sha}:.github/workflows/{WORKFLOWS['reviewer-handoff']}"
    result = subprocess.check_output(
        [
            "gh",
            "api",
            "graphql",
            "-f",
            f"query={HANDOFF_QUERY}",
            "-f",
            f"owner={owner}",
            "-f",
            f"repo={repo}",
            "-f",
            f"file={path}",
        ]
    )
    obj = json.loads(result)["data"]["repository"]["object"]
    if obj is None:
        return ""
    if (
        obj["__typename"] != "Blob"
        or obj["isTruncated"]
        or not isinstance(obj["text"], str)
    ):
        raise ValueError("Could not read the reviewer handoff declaration")
    return obj["text"]


def protected_handoff(env, event, context, read_workflow):
    """Select the default writer only for manual runs or explicitly migrated mirror heads."""
    if env["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        return True
    if event["action"] != "requested" or event["workflow_run"]["run_attempt"] != 1:
        raise ValueError(
            "Reviewer handoff requires the first CI request for an approved push"
        )
    source = read_workflow(env["GITHUB_REPOSITORY"], context["head"]["sha"])
    if not source:
        return False
    parser = Path(__file__).with_name("reviewer_handoff.rb")
    result = subprocess.check_output(
        ["ruby", "--disable-gems", str(parser)], input=source, text=True
    )
    return {"true": True, "false": False}[result.strip()]


def mirror_context(event):
    """Identify a push to an approved mirror from the repository's CI workflow."""
    run = event["workflow_run"]
    workflow = event["workflow"]
    repo_id = event["repository"]["id"]
    if not (
        event["action"] in {"requested", "in_progress", "completed"}
        and run["event"] == "push"
        and run["actor"]["type"] == "Bot"
        and run["actor"]["id"] == COPY_PR_BOT_ID
        and run["repository"]["id"] == run["head_repository"]["id"] == repo_id
        and run["workflow_id"] == workflow["id"]
        and run["path"] == workflow["path"] == MIRROR_WORKFLOW
    ):
        raise ValueError(
            "Expected the copy-pr-bot CI mirror push in the caller repository"
        )
    mirror = re.fullmatch(r"pull-request/([1-9][0-9]*)", run["head_branch"])
    if not mirror or not re.fullmatch(r"[0-9a-f]{40}", run["head_sha"]):
        raise ValueError("Invalid mirror branch or commit")
    return mirror[1], run["head_sha"]


def verified_context(env, event, read):
    """Return only verified PR fields or None for scheduled membership validation."""
    repository = event["repository"]
    name = repository["full_name"]
    ref = f"refs/heads/{repository['default_branch']}"
    operation = env["OPERATION"]
    path = f".github/workflows/{WORKFLOWS[operation]}"
    if (
        name != env["GITHUB_REPOSITORY"]
        or str(repository["id"]) != env["GITHUB_REPOSITORY_ID"]
        or env["GITHUB_REF"] != ref
        or env["CALLER_WORKFLOW_REF"] != f"{name}/{path}@{ref}"
    ):
        raise ValueError("Expected the default-branch caller workflow")
    event_name = env["GITHUB_EVENT_NAME"]
    if operation == "membership" and event_name in {"schedule", "workflow_dispatch"}:
        return None
    if operation not in {"reviewers", "reviewer-handoff"}:
        raise ValueError("Membership validation requires a schedule or manual dispatch")
    number, mirror_sha = env["PR_NUMBER"], ""
    if event_name == "workflow_run" and not number:
        number, mirror_sha = mirror_context(event)
    elif event_name != "workflow_dispatch" or not re.fullmatch(r"[1-9][0-9]*", number):
        raise ValueError("Expected a mirror run or a manual dispatch with a PR number")
    root = f"repos/{name}"
    pr = read(f"{root}/pulls/{number}")
    head = pr["head"]["sha"]
    if not (
        pr["state"] == "open"
        and pr["number"] == int(number)
        and pr["base"]["repo"]["id"] == repository["id"]
        and re.fullmatch(r"[0-9a-f]{40}", head)
        and re.fullmatch(r"[0-9a-f]{40}", pr["base"]["sha"])
    ):
        raise ValueError("Expected an open pull request in the caller repository")
    if mirror_sha and (
        head != mirror_sha
        or read(f"{root}/git/ref/heads/pull-request/{number}")["object"]["sha"] != head
    ):
        raise ValueError(
            "The CI push, current approved mirror and current PR head must match"
        )
    if env["EXPECTED_HEAD"] and (env["EXPECTED_HEAD"] != head or pr["draft"]):
        raise ValueError("Pull request changed before reviewer publication")
    return {
        "number": pr["number"],
        "base": {"sha": pr["base"]["sha"]},
        "head": {"sha": head},
        "draft": pr["draft"],
        "user": {"login": pr["user"]["login"]},
        "html_url": pr["html_url"],
    }


def main():
    """Emit a single-line JSON record after validating the GitHub event."""
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    context = verified_context(os.environ, event, github)
    if context:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("pr-info=" + json.dumps(context, separators=(",", ":")), file=output)
            if os.environ["OPERATION"] == "reviewer-handoff":
                handoff = protected_handoff(
                    os.environ, event, context, reviewer_workflow
                )
                print(f"protected-handoff={str(handoff).lower()}", file=output)


if __name__ == "__main__":
    main()
