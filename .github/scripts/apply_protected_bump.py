# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Apply a verified release edit as a linear commit and confirm its GitHub PR."""

import json
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import NamedTuple

PUSH_ATTEMPTS = 3


class BumpPR(NamedTuple):
    """Identify the immutable topic, version commit and authorized target tip."""

    tip: str
    commit: str
    branch: str
    number: int


def git(*args: str) -> str:
    """Return output from Git in the caller repository."""
    return subprocess.check_output(["git", *args], text=True).strip()


def ancestor(older: str, newer: str) -> bool:
    """Check reachability and raise on errors distinct from a missing ancestor."""
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", older, newer], check=False
    )
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def equal_paths(left: str, right: str, paths: list[str]) -> bool:
    """Compare Git tree entries, including exact blob IDs and executable modes."""
    result = subprocess.run(
        [
            "git",
            "diff",
            "--quiet",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "--ignore-submodules=none",
            left,
            right,
            "--",
            *paths,
        ],
        check=False,
    )
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def fetch_tip(target: str) -> str:
    """Read the current tip of the exact authorized branch."""
    git("fetch", "--no-tags", "origin", f"refs/heads/{target}")
    return git("rev-parse", "FETCH_HEAD")


def candidate_tree(tip: str, bump: str, paths: list[str]) -> str:
    """Keep the selected bump bytes and all other files from the verified target."""
    source = git("rev-parse", f"{bump}^")
    if tip == source:
        return git("rev-parse", f"{bump}^{{tree}}")
    if not ancestor(source, tip):
        raise ValueError("The release commit is no longer on the target branch.")
    selected = [f":(top,literal){path}" for path in paths]
    if not equal_paths(source, tip, selected):
        raise ValueError(
            "The target changed a version path since the selected release."
        )
    tree = git("merge-tree", "--write-tree", tip, bump)
    excluded = [f":(top,exclude,literal){path}" for path in paths]
    if not equal_paths(bump, tree, selected) or not equal_paths(
        tip, tree, [".", *excluded]
    ):
        raise ValueError(
            "The merge does not contain exactly the generated version edit."
        )
    return tree


def linear_candidate(tip: str, bump: str, paths: list[str]) -> str:
    """Build one commit for a fresh target, retaining the original bump when possible."""
    if tip == git("rev-parse", f"{bump}^"):
        return bump
    tree = candidate_tree(tip, bump, paths)
    message = subprocess.check_output(["git", "show", "-s", "--format=%B", bump])
    commit = subprocess.check_output(
        ["git", "commit-tree", tree, "-p", tip], input=message
    )
    return commit.decode("ascii").strip()


def read_pr(pr: BumpPR, repository: str, target: str) -> dict:
    """Verify the release App opened the numbered PR on this run's head and base."""
    info = json.loads(
        subprocess.check_output(["gh", "api", f"repos/{repository}/pulls/{pr.number}"])
    )
    repository_id = int(os.environ["GITHUB_REPOSITORY_ID"])
    opener = info.get("user") or {}
    if (
        opener.get("type") != "Bot"
        or opener.get("login") != f"{os.environ['RELEASE_APP_SLUG']}[bot]"
    ):
        raise ValueError("The version bump PR was not opened by the release App.")
    if (
        info["number"] != pr.number
        or (info["base"]["repo"] or {}).get("id") != repository_id
        or (info["head"]["repo"] or {}).get("id") != repository_id
        or info["base"]["ref"] != target
        or info["head"]["ref"] != pr.branch
        or info["head"]["sha"] != pr.commit
    ):
        raise ValueError(
            "The bump PR no longer matches its authorized repository, branches or head."
        )
    return info


def topic_name(namespace: uuid.UUID, run_attempt: int, slot: int) -> str:
    """Address a single immutable PR from one attempt of this release run."""
    topic_id = uuid.uuid5(namespace, f"{run_attempt}/{slot}")
    return f"deploy-release/{topic_id}"


def find_topic_pr(
    repository: str, target: str, branch: str
) -> tuple[BumpPR, dict] | None:
    """Find the native PR for an exact topic, including deleted branches and closed PRs."""
    owner = repository.split("/")[0]
    matches = json.loads(
        subprocess.check_output(
            [
                "gh",
                "api",
                "--method",
                "GET",
                f"repos/{repository}/pulls",
                "-f",
                "state=all",
                "-f",
                f"head={owner}:{branch}",
                "-F",
                "per_page=2",
            ]
        )
    )
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("Multiple PRs claim the same release run topic.")
    head = matches[0]["head"]["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("Invalid head SHA on the recovered version bump PR.")
    pr = BumpPR("", head, branch, matches[0]["number"])
    return pr, read_pr(pr, repository, target)


def recover_pr(
    namespace: uuid.UUID,
    run_attempt: int,
    repository: str,
    target: str,
    bump: str,
    paths: list[str],
) -> tuple[BumpPR | None, bool]:
    """Reconcile previous attempts of this run before opening another bump PR."""
    for previous in range(1, run_attempt):
        for slot in range(PUSH_ATTEMPTS):
            found = find_topic_pr(
                repository, target, topic_name(namespace, previous, slot)
            )
            if found is None:
                break
            pr, info = found
            if info["state"] == "closed" and not info["merged"]:
                continue
            git("fetch", "--no-tags", "origin", pr.commit)
            parents = git("show", "-s", "--format=%P", pr.commit).split()
            if len(parents) != 1 or candidate_tree(parents[0], bump, paths) != git(
                "rev-parse", f"{pr.commit}^{{tree}}"
            ):
                raise ValueError(
                    "The recovered PR commit does not contain exactly the selected version bump."
                )
            return pr._replace(tip=parents[0]), info["merged"]
    return None, False


def open_pr(tip: str, commit: str, branch: str, repository: str, target: str) -> BumpPR:
    """Create a unique immutable topic and open its version bump PR."""
    ref = f"refs/heads/{branch}"
    git("push", f"--force-with-lease={ref}:", "origin", f"{commit}:{ref}")
    create = subprocess.run(
        [
            "gh",
            "pr",
            "create",
            "--repo",
            repository,
            "--base",
            target,
            "--head",
            branch,
            "--title",
            os.environ["BUMP_TITLE"],
            "--body",
            os.environ["BUMP_BODY"],
        ],
        text=True,
        stdout=subprocess.PIPE,
        check=False,
    )
    url = create.stdout.strip()
    if create.returncode or not url.rpartition("/")[2].isdigit():
        print(
            f"Checking the PR for the created scratch ref {repository}:{branch} at {commit}.",
            flush=True,
        )
        matches = json.loads(
            subprocess.check_output(
                [
                    "gh",
                    "pr",
                    "list",
                    "--repo",
                    repository,
                    "--state",
                    "open",
                    "--base",
                    target,
                    "--head",
                    branch,
                    "--json",
                    "number,url",
                ]
            )
        )
        if len(matches) != 1:
            raise ValueError(
                f"Could not verify a unique bump PR; retained {repository}:{branch} at {commit}."
            )
        number, url = matches[0]["number"], matches[0]["url"]
    else:
        number = int(url.rpartition("/")[2])
    pr = BumpPR(tip, commit, branch, number)
    read_pr(pr, repository, target)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        print(f"Version bump pull request: {url}", file=summary)
    return pr


def cleanup_topic(pr: BumpPR, repository: str, target: str) -> None:
    """Attempt historical scratch cleanup only at the exact run-owned ref and OID."""
    try:
        read_pr(pr, repository, target)
        ref = f"refs/heads/{pr.branch}"
        git("push", f"--force-with-lease={ref}:{pr.commit}", "origin", f":{ref}")
    except (subprocess.CalledProcessError, KeyError, ValueError) as exc:
        print(f"::warning::Could not remove {pr.branch}: {exc}", flush=True)


def close_superseded(pr: BumpPR, repository: str, target: str) -> None:
    """Close the old attempt only after validating its native PR and identity."""
    info = read_pr(pr, repository, target)
    if info["state"] != "open" or info["merged"]:
        raise ValueError("The superseded bump PR is no longer open.")
    subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "PATCH",
            f"repos/{repository}/pulls/{pr.number}",
            "-f",
            "state=closed",
            "--silent",
        ],
        check=True,
    )
    info = read_pr(pr, repository, target)
    if info["state"] != "closed" or info["merged"]:
        raise ValueError(
            "GitHub did not confirm the closure of the superseded bump PR."
        )
    cleanup_topic(pr, repository, target)


def confirm_landed(
    pr: BumpPR, repository: str, target: str, bump: str, paths: list[str]
) -> None:
    """Wait for native merged status and verify the published version bytes on the target."""
    for attempt in range(30):
        info = read_pr(pr, repository, target)
        if info["merged"]:
            if info["state"] != "closed" or info["merge_commit_sha"] != pr.commit:
                raise ValueError("GitHub recorded a different version bump merge.")
            tip = fetch_tip(target)
            selected = [f":(top,literal){path}" for path in paths]
            if not ancestor(pr.commit, tip) or not equal_paths(bump, tip, selected):
                raise ValueError(
                    "The target no longer contains the expected version bump."
                )
            return
        if info["state"] != "open":
            raise ValueError("The bump PR closed without merging.")
        if attempt < 29:
            subprocess.run(["sleep", "2"], check=True)
    raise ValueError("GitHub did not confirm the version bump PR was merged.")


def main() -> None:
    """Retry target movement under an explicit lease, reusing the PR for a stable tip."""
    bump, target = os.environ["BUMP_COMMIT"], os.environ["VERSION_BUMP_BRANCH"]
    repository = os.environ["GITHUB_REPOSITORY"]
    if not os.environ.get("RELEASE_APP_SLUG"):
        raise ValueError("Missing App slug from the protected release token.")
    names = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", f"{bump}^", bump]
    )
    paths = [os.fsdecode(name) for name in names.split(b"\0") if name]
    if not paths:
        raise ValueError("The verified version bump is empty.")
    ref = f"refs/heads/{target}"
    namespace = uuid.uuid5(
        uuid.NAMESPACE_URL,
        json.dumps(
            [
                os.environ["GITHUB_REPOSITORY_ID"],
                os.environ["GITHUB_RUN_ID"],
                target,
                git("rev-parse", f"{bump}^"),
                git("rev-parse", f"{bump}^{{tree}}"),
            ]
        ),
    )
    run_attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    slot = 0
    pr, merged = recover_pr(namespace, run_attempt, repository, target, bump, paths)
    if pr is not None and merged:
        confirm_landed(pr, repository, target, bump, paths)
        print(
            f"Confirmed previously merged version bump {repository}#{pr.number} at {pr.commit}."
        )
        return
    try:
        for attempt in range(1, PUSH_ATTEMPTS + 1):
            tip = fetch_tip(target)
            if pr is not None and ancestor(pr.commit, tip):
                confirm_landed(pr, repository, target, bump, paths)
                return
            if pr is None or tip != pr.tip:
                candidate = linear_candidate(tip, bump, paths)
                if pr is not None:
                    if not ancestor(pr.tip, tip):
                        raise ValueError(
                            "The target history was rewritten after the previous bump attempt."
                        )
                    close_superseded(pr, repository, target)
                    pr = None
                pr = open_pr(
                    tip,
                    candidate,
                    topic_name(namespace, run_attempt, slot),
                    repository,
                    target,
                )
                slot += 1
            info = read_pr(pr, repository, target)
            if info["state"] != "open" or info["merged"]:
                raise ValueError(
                    "The version bump PR is no longer open for this attempt."
                )
            if git("show", "-s", "--format=%P", pr.commit) != tip:
                raise ValueError(
                    "The candidate is not a linear child of the verified tip."
                )
            result = subprocess.run(
                [
                    "git",
                    "push",
                    f"--force-with-lease={ref}:{tip}",
                    "origin",
                    f"{pr.commit}:{ref}",
                ],
                check=False,
            )
            if result.returncode == 0:
                print(
                    f"Git push to {target} succeeded on attempt {attempt}", flush=True
                )
                confirm_landed(pr, repository, target, bump, paths)
                return
            print(f"Git push to {target} failed on attempt {attempt}", flush=True)
            if attempt < PUSH_ATTEMPTS:
                subprocess.run(["sleep", "2"], check=True)
        if pr is not None and ancestor(pr.commit, fetch_tip(target)):
            confirm_landed(pr, repository, target, bump, paths)
            return
        raise ValueError(f"Git push to {target} failed after {PUSH_ATTEMPTS} attempts.")
    finally:
        if pr is not None:
            cleanup_topic(pr, repository, target)


if __name__ == "__main__":
    main()
