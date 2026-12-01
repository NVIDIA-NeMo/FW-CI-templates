# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Authorize a manual freeze against current GitHub roles and reviewed branch histories."""

import argparse
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


RELEASE = re.compile(r"r(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")


def github(path):
    """Read metadata for the caller's repository with the job's scoped token."""
    url = (
        f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    )
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    request.add_unredirected_header("Authorization", f"Bearer {os.environ['GH_TOKEN']}")
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def pages(path):
    """Iterate through a paginated GitHub array."""
    separator = "&" if "?" in path else "?"
    page = 1
    while True:
        data = github(f"{path}{separator}per_page=100&page={page}")
        if not isinstance(data, list):
            raise ValueError("Expected a paginated GitHub array")
        yield from data
        if len(data) < 100:
            return
        page += 1


def authorize_actors():
    """Require the original actor and the actor starting this attempt to maintain the repo."""
    if (
        os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch"
        or os.environ["GITHUB_REF"] != "refs/heads/main"
    ):
        raise ValueError("Live freezes require a manual dispatch from main")
    actors = dict.fromkeys(
        (os.environ["GITHUB_ACTOR"], os.environ["GITHUB_TRIGGERING_ACTOR"])
    )
    for actor in actors:
        if not actor:
            raise ValueError("A freeze requires identifiable dispatch and rerun actors")
        metadata = github(f"collaborators/{quote(actor, safe='')}/permission")
        user = metadata["user"]
        if "permissions" in user:
            grants = user["permissions"]
            authorized = grants.get("admin") is True or grants.get("maintain") is True
        else:
            authorized = (metadata["role_name"], metadata["permission"]) in {
                ("maintain", "write"),
                ("admin", "admin"),
            }
        if user["login"].casefold() != actor.casefold() or not authorized:
            raise ValueError(
                "Both the original actor and the rerun actor must maintain this repository"
            )


def reviewed(branch):
    """Check effective approvals, status checks and controlled creation of release histories."""
    try:
        classic = github(f"branches/{branch}/protection")
    except HTTPError as error:
        if error.code != 404:
            raise
        classic = {}
    reviews = classic.get("required_pull_request_reviews") or {}
    checks = classic.get("required_status_checks") or {}
    approvals = reviews.get("required_approving_review_count", 0) > 0
    required_checks = bool(checks.get("contexts") or checks.get("checks"))
    creation = branch == "main" or (
        (classic.get("block_creations") or {}).get("enabled") is True
        and isinstance(classic.get("restrictions"), dict)
    )
    if not (approvals and required_checks and creation):
        for rule in pages(f"rules/branches/{branch}"):
            if rule["type"] == "pull_request":
                approvals |= rule["parameters"]["required_approving_review_count"] > 0
            elif rule["type"] == "required_status_checks":
                required_checks |= bool(rule["parameters"]["required_status_checks"])
            elif rule["type"] == "creation":
                creation = True
    return approvals and required_checks and creation


def contains(cutoff, tip):
    """Compare immutable commit IDs, accepting the tip itself and its ancestors."""
    if not SHA.fullmatch(tip):
        raise ValueError("GitHub returned an invalid branch tip")
    if tip == cutoff:
        return True
    comparison = github(f"compare/{cutoff}...{tip}?per_page=1")
    return (
        comparison["status"] in ("ahead", "identical")
        and comparison["merge_base_commit"]["sha"] == cutoff
    )


def authorize_source(cutoff, release):
    """Find the cutoff on main or a canonical release branch with effective review controls."""
    if not SHA.fullmatch(cutoff) or not RELEASE.fullmatch(release):
        raise ValueError(
            "Expected a full cutoff SHA and a canonical rX.Y.Z release branch"
        )
    main = github("branches/main")
    if main["name"] != "main" or main["protected"] is not True or not reviewed("main"):
        raise ValueError(
            "The main dispatch branch must require approvals and status checks"
        )
    if contains(cutoff, main["commit"]["sha"]):
        return "main"

    candidates = [
        branch
        for branch in pages("branches?protected=true")
        if branch["protected"] is True and RELEASE.fullmatch(branch["name"])
    ]
    series = release.rsplit(".", 1)[0] + "."
    candidates.sort(
        key=lambda branch: (
            branch["name"] != release,
            not branch["name"].startswith(series),
        )
    )
    for branch in candidates:
        if contains(cutoff, branch["commit"]["sha"]) and reviewed(branch["name"]):
            return branch["name"]
    raise ValueError(
        "The cutoff must belong to main or a reviewed, creation-restricted release branch"
    )


def main():
    """Run the metadata-only actor gate or the complete live-write gate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cutoff_or_actors")
    parser.add_argument("release_branch", nargs="?")
    args = parser.parse_args()
    if (args.cutoff_or_actors == "actors") != (args.release_branch is None):
        parser.error("supply 'actors' or CUTOFF_SHA RELEASE_BRANCH")
    authorize_actors()
    if args.release_branch is not None:
        source = authorize_source(args.cutoff_or_actors, args.release_branch)
        print(f"Verified cutoff {args.cutoff_or_actors} on {source}")


if __name__ == "__main__":
    main()
