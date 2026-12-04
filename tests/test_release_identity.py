# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the protected release workflows without contacting GitHub."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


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


class ReleaseIdentityTests(unittest.TestCase):
    """Keep App use and branch authorization within production publication."""

    @classmethod
    def setUpClass(cls):
        """Read the actual shared workflows."""
        bump_jobs = yaml.safe_load((WORKFLOWS / "_release_bump.yml").read_text())[
            "jobs"
        ]
        cls.bump = bump_jobs["bump-next-version"]
        cls.admin_preflight = bump_jobs["check-admin-permission"]["steps"][0]["with"][
            "script"
        ]
        cls.finalize = yaml.safe_load(
            (WORKFLOWS / "_release_finalize.yml").read_text()
        )["jobs"]["create-gh-release"]

    def test_production_only_mints_environment_token(self):
        """Both rehearsal modes use the job token, while legacy callers retain their App."""
        for job in (self.bump, self.finalize):
            for environment in ("", "gym-release"):
                for validate, dry in (
                    (False, False),
                    (True, False),
                    (False, True),
                    (True, True),
                ):
                    context = {
                        "inputs.release-environment": environment,
                        "inputs.validate-only": validate,
                        "inputs.dry-run": dry,
                        "env.IS_INERT": str(validate or dry).lower(),
                    }
                    with self.subTest(
                        environment=environment, validate=validate, dry=dry
                    ):
                        mints = [
                            step
                            for step in job["steps"]
                            if "create-github-app-token" in step.get("uses", "")
                            and expression(step["if"], context)
                        ]
                        if not environment:
                            self.assertEqual(
                                [s["with"]["private-key"] for s in mints],
                                ["${{ secrets.BOT_KEY }}"],
                            )
                        elif validate or dry:
                            self.assertEqual(mints, [])
                            self.assertEqual(
                                expression(job["environment"]["name"], context),
                                "public",
                            )
                        else:
                            self.assertEqual(
                                expression(job["environment"]["name"], context),
                                environment,
                            )
                            self.assertEqual(
                                [s["with"]["private-key"] for s in mints],
                                ["${{ secrets.RELEASE_APP_PRIVATE_KEY }}"],
                            )
                            self.assertEqual(
                                mints[0]["with"]["app-id"], "${{ vars.RELEASE_APP_ID }}"
                            )
                            self.assertEqual(
                                mints[0]["with"]["permission-contents"], "write"
                            )

    def test_guard_accepts_only_authorized_source(self):
        """Run the protected bump guard with the same API responses as production."""
        step = next(
            s
            for s in self.bump["steps"]
            if s.get("name") == "Verify protected release source and destination"
        )
        mocks = """
gh() {
  case "$2" in
    graphql) [[ -n "$BRANCH_REPLY" ]] && printf '%s\n' "$BRANCH_REPLY" ;;
    "repos/org/repo/compare/$RELEASE_SHA...$TIP") [[ -n "$COMPARE_REPLY" ]] && printf '%s\n' "$COMPARE_REPLY" ;;
    *) return 1 ;;
  esac
}
"""
        pattern = "[rv][0-9].[0-9].[0-9]"
        rule = {
            "pattern": pattern,
            "restrictsPushes": True,
            "blocksCreations": True,
            "requiresApprovingReviews": True,
            "requiresCodeOwnerReviews": True,
        }
        tip = "b" * 40
        for target, changes, status, event_ref, accepted in (
            ("r1.2.3", {}, "ahead", "main", True),
            ("r1.2.3", {}, "identical", "main", True),
            ("v0.2.0", {}, "identical", "main", True),
            ("maintenance/stable", {"pattern": "maintenance/*"}, "ahead", "main", True),
            ("maintenance/stable", {"pattern": "other/*"}, "ahead", "main", False),
            (
                "main",
                {"pattern": "main", "restrictsPushes": False},
                "ahead",
                "main",
                True,
            ),
            ("r1.2.3", {"pattern": "*"}, "ahead", "main", False),
            ("r1.2.3", {"restrictsPushes": False}, "ahead", "main", False),
            ("r1.2.3", {"blocksCreations": False}, "ahead", "main", False),
            (
                "main",
                {"pattern": "main", "requiresCodeOwnerReviews": False},
                "ahead",
                "main",
                False,
            ),
            ("r1.2.3", {}, "diverged", "main", False),
            ("r1.2.3", {}, "ahead", "feature", False),
            ("r1.2.3", {}, "", "main", False),
        ):
            with self.subTest(
                target=target, changes=changes, status=status, ref=event_ref
            ):
                env = dict(
                    os.environ,
                    GITHUB_EVENT_NAME="workflow_dispatch",
                    GITHUB_REF="refs/heads/" + event_ref,
                    DEFAULT_BRANCH="main",
                    GITHUB_REPOSITORY="org/repo",
                    GITHUB_REPOSITORY_OWNER="org",
                    BRANCH_QUERY=step["env"]["BRANCH_QUERY"],
                    RELEASE_SHA="a" * 40,
                    RELEASE_PATTERN="maintenance/*"
                    if target == "maintenance/stable"
                    else pattern,
                    BUMP_BRANCH=target,
                    COMPARE_REPLY=status,
                    TIP=tip,
                    BRANCH_REPLY=json.dumps(
                        {"branchProtectionRule": rule | changes, "target": {"oid": tip}}
                    ),
                )
                run = subprocess.run(
                    ["bash", "-euo", "pipefail", "-c", mocks + step["run"]],
                    env=env,
                    check=False,
                    capture_output=True,
                )
                self.assertEqual(run.returncode == 0, accepted, run.stderr)

    def test_automatic_bump_requires_protected_configuration(self):
        """Require the protected environment and existing admin authorization when opted in."""
        definition = yaml.load(
            (WORKFLOWS / "_release_bump.yml").read_text(), Loader=yaml.BaseLoader
        )
        option = definition["on"]["workflow_call"]["inputs"]["merge-protected-bump"]
        self.assertEqual(option["default"], "false")
        first = self.bump["steps"][0]
        self.assertEqual(first["name"], "Check protected automatic bump configuration")
        self.assertIn("exit 1", first["run"])
        for opt_in in (True, False):
            for environment in ("", "rl-release"):
                for admins in (True, False):
                    context = {
                        "inputs.merge-protected-bump": opt_in,
                        "inputs.release-environment": environment,
                        "inputs.restrict-to-admins": admins,
                    }
                    self.assertEqual(
                        expression(first["if"], context),
                        opt_in and not (environment and admins),
                    )

    @property
    def actor_guard(self):
        """Read the authorization step from the actual protected bump writer."""
        return next(
            step
            for step in self.bump["steps"]
            if step.get("name")
            == "Verify administrators for this protected bump attempt"
        )

    def test_only_live_protected_bumps_check_actors_before_minting(self):
        """Default clients and rehearsals keep their existing authorization paths."""
        steps = self.bump["steps"]
        guard = self.actor_guard
        for mint in (
            s for s in steps if "create-github-app-token" in s.get("uses", "")
        ):
            self.assertLess(steps.index(guard), steps.index(mint))
        self.assertEqual(guard["env"]["GH_TOKEN"], "${{ github.token }}")
        for opt_in in (False, True):
            for inert in (False, True):
                context = {
                    "inputs.merge-protected-bump": opt_in,
                    "env.IS_INERT": str(inert).lower(),
                }
                self.assertEqual(expression(guard["if"], context), opt_in and not inert)

    def test_protected_bump_rechecks_current_admins_on_full_and_partial_retries(self):
        """Run the upstream authorization on full retries and just the writer on partial retries."""
        preflight_api = """
const context = {actor: 'original', repo: {owner: 'example', repo: 'release'}};
const core = {setFailed: () => { process.exitCode = 1; }};
const github = {rest: {repos: {getCollaboratorPermissionLevel: async ({username}) => ({
  data: {permission: username === 'original' ? process.env.ORIGINAL_PERMISSION : process.env.RETRY_PERMISSION}
})}}};
"""
        api = """
gh() {
  [[ $# == 4 && $1 == api && $3 == --jq && $4 == .permission ]] || return 64
  printf '%s\\n' "$2" >&2
  case "$2" in
    repos/example/release/collaborators/original/permission) permission=$ORIGINAL_PERMISSION ;;
    repos/example/release/collaborators/retry/permission) permission=$RETRY_PERMISSION ;;
    *) return 64 ;;
  esac
  [[ "$permission" != api-error ]] || return 42
  printf '%s\\n' "$permission"
}
"""
        cases = (
            ("dispatch", "original", "admin", "", True, ["original"]),
            ("full", "retry", "admin", "write", False, ["original", "retry"]),
            ("full", "retry", "admin", "admin", True, ["original", "retry"]),
            ("partial", "Original", "admin", "", True, ["original"]),
            ("partial", "original", "write", "", False, ["original"]),
            ("partial", "retry", "admin", "write", False, ["original", "retry"]),
            ("partial", "retry", "write", "admin", False, ["original"]),
            ("partial", "retry", "admin", "admin", True, ["original", "retry"]),
            ("partial", "retry", "admin", "api-error", False, ["original", "retry"]),
            ("partial", "", "admin", "", False, ["original"]),
        )
        for scope, trigger, original, retry, accepted, queried in cases:
            with self.subTest(
                scope=scope, trigger=trigger, original=original, retry=retry
            ):
                env = {
                    "PATH": os.environ["PATH"],
                    "GITHUB_REPOSITORY": "example/release",
                    "GITHUB_RUN_ATTEMPT": "1" if scope == "dispatch" else "2",
                    "GITHUB_ACTOR": "original",
                    "GITHUB_TRIGGERING_ACTOR": trigger,
                    "ORIGINAL_PERMISSION": original,
                    "RETRY_PERMISSION": retry,
                }
                if scope != "partial":
                    subprocess.run(
                        ["node", "--input-type=module"],
                        input=preflight_api + self.admin_preflight,
                        env=env,
                        text=True,
                        check=True,
                        capture_output=True,
                    )
                run = subprocess.run(
                    ["bash", "-eo", "pipefail"],
                    input=api + self.actor_guard["run"],
                    env=env,
                    text=True,
                    check=False,
                    capture_output=True,
                )
                self.assertEqual(run.returncode == 0, accepted, run.stderr)
                self.assertEqual(
                    [
                        line
                        for line in run.stderr.splitlines()
                        if line.startswith("repos/")
                    ],
                    [
                        f"repos/example/release/collaborators/{actor}/permission"
                        for actor in queried
                    ],
                )

    def test_automatic_bump_retains_the_verified_target(self):
        """A verified custom target must not be substituted before the remote update."""
        resolver = next(
            step
            for step in self.bump["steps"]
            if step.get("name") == "Resolve version-bump-branch"
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-env"
            for opt_in, expected in (("true", "pull-request/17"), ("false", "main")):
                output.write_text("")
                subprocess.run(
                    [
                        "bash",
                        "-euo",
                        "pipefail",
                        "-c",
                        "gh() { echo main; }\n" + resolver["run"],
                    ],
                    check=True,
                    capture_output=True,
                    env=os.environ
                    | {
                        "INPUT_BRANCH": "pull-request/17",
                        "USE_VERIFIED_TARGET": opt_in,
                        "GITHUB_ENV": str(output),
                        "GITHUB_REPOSITORY": "example/release",
                    },
                )
                self.assertEqual(
                    output.read_text().strip(), "VERSION_BUMP_BRANCH=" + expected
                )

    def test_bump_uses_the_selected_review_and_cleanup_policy(self):
        """Preserve the legacy and review-only defaults and keep both rehearsal modes inert."""
        steps = {step.get("name"): step for step in self.bump["steps"]}
        create = steps["Create and push deployment branch"]
        merge = steps["Merge deploy-release branch into target"]
        cleanup = steps["Delete temporary branch"]
        protected = steps["Apply protected version bump"]
        self.assertEqual(
            protected["env"]["RELEASE_APP_SLUG"],
            "${{ steps.release-token.outputs.app-slug }}",
        )
        trusted = steps["Check out the protected bump implementation"]
        self.assertEqual(trusted["with"]["ref"], "${{ job.workflow_sha }}")
        self.assertEqual(
            trusted["with"]["repository"], "${{ job.workflow_repository }}"
        )
        self.assertFalse(trusted["with"]["persist-credentials"])
        self.assertEqual(trusted["if"], protected["if"])
        for environment, opt_in, automatic in (
            ("", False, True),
            ("gym-release", False, False),
            ("rl-release", True, True),
        ):
            context = {
                "inputs.release-environment": environment,
                "inputs.merge-protected-bump": opt_in,
            }
            self.assertEqual(
                expression(self.bump["env"]["AUTO_MERGE_BUMP"], context), automatic
            )
            context["env.AUTO_MERGE_BUMP"] = str(automatic).lower()
            self.assertEqual(expression(create["env"]["VERIFY_BUMP"], context), opt_in)
            self.assertEqual(
                expression(create["env"]["BUMP_BRANCH_PREFIX"], context),
                "deploy-release" if automatic else "release-bump",
            )
            self.assertEqual(
                expression(create["env"]["CI_SKIP_SUFFIX"], context),
                " [skip ci]" if automatic else "",
            )
            for inert in (True, False):
                context["env.IS_INERT"] = str(inert).lower()
                self.assertEqual(expression(create["if"], context), not inert)
                self.assertEqual(
                    expression(protected["if"], context), opt_in and not inert
                )
                self.assertEqual(
                    expression(merge["if"], context), not environment and not inert
                )
                self.assertEqual(
                    expression(cleanup["if"].removeprefix("always() && "), context),
                    not environment and not inert,
                )


class ProtectedReleaseTagTests(unittest.TestCase):
    """Exercise the release tag publication step against a disposable Git remote."""

    def setUp(self):
        """Create two release commits and read the exact GitHub Actions shell."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.checkout = Path(temp.name)
        self.remote = self.checkout / "remote.git"
        self.git("init", "--bare", str(self.remote))
        self.git("init", "--initial-branch=main")
        self.git("config", "user.name", "Release Test")
        self.git("config", "user.email", "release@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")
        self.git("commit", "--allow-empty", "-m", "first")
        self.first = self.git("rev-parse", "HEAD")
        self.git("commit", "--allow-empty", "-m", "second")
        self.second = self.git("rev-parse", "HEAD")
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "origin", "main")
        steps = yaml.safe_load((WORKFLOWS / "_release_finalize.yml").read_text())[
            "jobs"
        ]["create-gh-release"]["steps"]
        self.step = next(
            s for s in steps if s.get("name") == "Pin protected release tag"
        )
        publish = next(s for s in steps if s.get("name") == "Publish GitHub release")
        self.assertLess(steps.index(self.step), steps.index(publish))

    def git(self, *args):
        """Run a Git fixture command and return its stripped output."""
        return subprocess.run(
            ["git", *args],
            cwd=self.checkout,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def pin(self, version, sha):
        """Run the release step with local Git transport."""
        return subprocess.run(
            ["bash", "-eo", "pipefail", "-c", self.step["run"]],
            cwd=self.checkout,
            check=False,
            env=dict(os.environ, TAG_PREFIX="pkg-", VERSION=version, RELEASE_SHA=sha),
            capture_output=True,
            text=True,
        )

    def test_only_protected_publication_pins_a_tag(self):
        """Skip pinning for every rehearsal and legacy production release."""
        for environment in ("gym-release", ""):
            for validate in (True, False):
                for dry in (True, False):
                    context = {
                        "inputs.release-environment": environment,
                        "inputs.validate-only": validate,
                        "inputs.dry-run": dry,
                    }
                    self.assertEqual(
                        expression(self.step["if"], context),
                        bool(environment) and not (validate or dry),
                    )

    def test_new_and_existing_tags(self):
        """Preserve existing tag objects and accept their peeled commit only on a match."""
        for name, annotated in (("light", False), ("annotated", True)):
            version = f"1.0.0-{name}"
            tag = f"pkg-v{version}"
            ref = f"refs/tags/{tag}"
            if annotated:
                self.git("tag", "-a", tag, self.first, "-m", "Signed-off release")
                self.git("push", "origin", ref)
            else:
                created = self.pin(version, self.first)
                self.assertEqual(created.returncode, 0, created.stderr)
            tag_oid = self.git("--git-dir", str(self.remote), "rev-parse", ref)
            for sha, accepted in ((self.first, True), (self.second, False)):
                with self.subTest(tag=tag, sha=sha):
                    run = self.pin(version, sha)
                    self.assertEqual(run.returncode == 0, accepted, run.stderr)
                    self.assertEqual(
                        self.git("--git-dir", str(self.remote), "rev-parse", ref),
                        tag_oid,
                    )
            self.assertEqual(
                self.git(
                    "--git-dir", str(self.remote), "rev-parse", f"{ref}^{{commit}}"
                ),
                self.first,
            )

    def test_racing_different_cutoffs(self):
        """Only the publisher whose SHA owns the tag can proceed."""
        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = {
                sha: pool.submit(self.pin, "race", sha)
                for sha in (self.first, self.second)
            }
            accepted = [
                sha for sha, run in runs.items() if run.result().returncode == 0
            ]
        tip = self.git(
            "--git-dir", str(self.remote), "rev-parse", "refs/tags/pkg-vrace"
        )
        self.assertEqual(accepted, [tip])

    def test_malformed_ref_and_transport_failure_block_publication(self):
        """Reject invalid inputs and fail closed when Git cannot create or fetch the tag."""
        for version, sha in (("1.0.0", "main"), ("invalid..tag", self.first)):
            self.assertNotEqual(self.pin(version, sha).returncode, 0)
        self.git("remote", "set-url", "origin", str(self.checkout / "missing.git"))
        self.assertNotEqual(self.pin("1.0.0", self.first).returncode, 0)
        self.assertEqual(self.git("--git-dir", str(self.remote), "tag", "--list"), "")
