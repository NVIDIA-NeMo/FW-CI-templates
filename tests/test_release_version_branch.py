# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the protected version bump shell steps against real local Git remotes."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/_release_bump.yml"
PACKAGE_INFO = "example/package_info.py"
RELEASE_NOTE = "release-note"
VERSION = 'MAJOR = 0\nMINOR = 8\nPATCH = 0\nPRE_RELEASE = ""\n'
NEXT_VERSION = VERSION.replace("PATCH = 0", "PATCH = 1")
RELEASE_BRANCH = "r0.8.0"
MERGE = "Merge deploy-release branch into target"
CLEANUP = "Delete temporary branch"


def executable(path, script):
    """Install a local test command or Git hook."""
    path.write_text("#!/bin/bash\nset -euo pipefail\n" + script)
    path.chmod(0o755)


class ReleaseVersionBranchTests(unittest.TestCase):
    """Verify the published Git history, failure statuses and temporary ref cleanup."""

    @classmethod
    def setUpClass(cls):
        """Read the shell scripts that the release job executes."""
        bump = yaml.safe_load(WORKFLOW.read_text())["jobs"]["bump-next-version"]
        cls.scripts = {
            step["name"]: step["run"] for step in bump["steps"] if "run" in step
        }

    def setUp(self):
        """Keep Git identities, local refs, hooks and workflow files isolated."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.remote = self.root / "origin.git"
        self.writer = self.root / "writer"
        self.runner = self.root / "123"
        commands = self.root / "bin"
        commands.mkdir()
        executable(commands / "sleep", "[[ $# == 1 ]]\n")
        executable(
            commands / "gh",
            """[[ $# == 12 && $1 == pr && $2 == create ]]
[[ $3 == --repo && $4 == "$GITHUB_REPOSITORY" && $5 == --base && $6 == "$VERSION_BUMP_BRANCH" ]]
[[ $7 == --head && $8 == deploy-release/* && $9 == --title && ${10} == "$BUMP_TITLE" ]]
[[ ${11} == --body && ${12} == "$BUMP_BODY" ]]
printf '%s\\n' 'https://example.invalid/pull/17'
""",
        )
        self.env = {
            "PATH": os.pathsep.join([str(commands), os.environ["PATH"]]),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "Test Actor",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test Actor",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GITHUB_RUN_ID": self.runner.name,
            "GITHUB_ENV": str(self.root / "github-env"),
            "GITHUB_OUTPUT": str(self.root / "github-output"),
            "GITHUB_STEP_SUMMARY": str(self.root / "summary"),
            "GITHUB_REPOSITORY": "example/release",
            "RUNNER_TEMP": str(self.root),
            "AUTO_MERGE_BUMP": "true",
            "VERIFY_BUMP": "true",
            "ROOT_DIR": "./",
            "BUMP_TARGETS": "",
            "FALLBACK_PYPROJECT_NAME": "example",
            "FALLBACK_SRC_DIR": "",
            "PACKAGING": "setuptools",
            "BUMP_TITLE": "beep boop 🤖: Bumping Example to v0.8.1",
            "BUMP_BODY": "This is an automated PR to bump Example to v0.8.1.",
            "CI_SKIP_SUFFIX": " [skip ci]",
            "BUMP_BRANCH_PREFIX": "deploy-release",
        }

    def git(self, directory, *args):
        """Run real Git in the fixture and return its standard output."""
        result = subprocess.run(
            ["git", *args],
            cwd=directory,
            env=self.env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def step(self, name, *, succeeds=True):
        """Run the production shell with runner error flags and read its environment file."""
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", self.scripts[name]],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            check=False,
            text=True,
            timeout=20,
        )
        self.assertEqual(
            result.returncode == 0, succeeds, result.stdout + result.stderr
        )
        env_file = Path(self.env["GITHUB_ENV"])
        if env_file.exists():
            self.env.update(
                line.split("=", 1) for line in env_file.read_text().splitlines()
            )
        return result.stdout + result.stderr

    def prepare_checkout(self, target):
        """Seed the destination and run the version bump from its detached release SHA."""
        self.env["VERSION_BUMP_BRANCH"] = target
        self.git(
            self.root, "init", "--bare", "--initial-branch", target, str(self.remote)
        )
        self.git(self.remote, "config", "receive.denyNonFastForwards", "true")
        self.git(self.root, "clone", str(self.remote), str(self.writer))
        package = self.writer / PACKAGE_INFO
        package.parent.mkdir()
        package.write_text(VERSION)
        self.git(self.writer, "add", PACKAGE_INFO)
        self.git(self.writer, "commit", "-m", "Common version metadata")
        (self.writer / RELEASE_NOTE).write_text("Selected release content\n")
        self.git(self.writer, "add", RELEASE_NOTE)
        self.git(self.writer, "commit", "-m", "Release source")
        self.git(self.writer, "push", "origin", target)
        source = self.git(self.writer, "rev-parse", "HEAD")
        self.env["RELEASE_SHA"] = source
        self.git(self.root, "clone", str(self.remote), str(self.runner))
        self.git(self.runner, "checkout", "--detach", source)
        self.git(self.runner, "branch", "-D", target)
        self.step("Bump version(s)")
        return source

    def prepare_bump(self, target):
        """Create the version commit and verify the topic ref, PR and version outputs."""
        source = self.prepare_checkout(target)
        self.step("Create and push deployment branch")
        bump = self.env["BUMP_COMMIT"]
        self.assertEqual(self.env["PR_NUMBER"], "17")
        self.assertEqual(
            self.git(self.remote, "rev-parse", self.env["TMP_BRANCH"]), bump
        )
        self.assertEqual(self.git(self.remote, "rev-parse", f"{bump}^"), source)
        self.assertEqual(
            self.git(self.remote, "show", "-s", "--format=%s", bump),
            self.env["BUMP_TITLE"] + " [skip ci]",
        )
        self.assertEqual(
            self.git(self.remote, "diff", "--name-only", source, bump), PACKAGE_INFO
        )
        self.assertEqual(
            self.git(self.remote, "show", f"{bump}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )
        self.assertEqual(
            Path(self.env["GITHUB_OUTPUT"]).read_text().splitlines(),
            ["release-version=0.8.0", "next-version=0.8.1"],
        )
        return bump

    def publish_writer_commit(self, filename, content, ref):
        """Push an independent update, optionally retaining it on a fixture-only ref."""
        (self.writer / filename).write_text(content)
        self.git(self.writer, "add", filename)
        self.git(self.writer, "commit", "-m", "Independent update")
        self.git(self.writer, "push", "origin", f"HEAD:{ref}")
        return self.git(self.writer, "rev-parse", "HEAD")

    def publication_snapshot(self, advertised, *, first_fetch_is_stale):
        """Give receive-pack the advertised target and fetch it when the job retries."""
        snapshot = self.root / "published.git"
        target = self.env["VERSION_BUMP_BRANCH"]
        topic = self.env["TMP_BRANCH"]
        self.git(self.root, "init", "--bare", "--initial-branch", target, str(snapshot))
        self.git(snapshot, "config", "receive.denyNonFastForwards", "true")
        self.git(
            self.remote,
            "push",
            str(snapshot),
            f"{advertised}:refs/heads/{target}",
            f"refs/heads/{topic}:refs/heads/{topic}",
        )
        self.git(self.runner, "remote", "set-url", "--push", "origin", str(snapshot))
        if first_fetch_is_stale:
            self.env["PUBLICATION_SNAPSHOT"] = str(snapshot)
            executable(
                self.root / "bin/sleep",
                'git remote set-url origin "$PUBLICATION_SNAPSHOT"\n',
            )
        else:
            self.git(self.runner, "remote", "set-url", "origin", str(snapshot))
        self.remote = snapshot

    def refuse_target_updates(self):
        """Record and reject any server-side update to the protected test destination."""
        executable(
            self.remote / "hooks/update",
            """if [[ $1 == "refs/heads/$VERSION_BUMP_BRANCH" ]]; then
  touch "$RUNNER_TEMP/unexpected-update"
  exit 1
fi
""",
        )

    def assert_unmodified_target(self, oid):
        """Verify that Git rejected the candidate before the receiving hook saw it."""
        self.assertFalse((self.root / "unexpected-update").exists())
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), oid)
        self.assert_cleanup()

    def assert_cleanup(self):
        """Execute the always-run cleanup and verify it removes the exact temporary ref."""
        self.step(CLEANUP)
        temporary_ref = "refs/heads/" + self.env["TMP_BRANCH"]
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "--format=%(refname)", temporary_ref),
            "",
        )

    def assert_fast_forward(self, target):
        """Verify that the target lands on the exact PR commit when nobody else pushes."""
        bump = self.prepare_bump(target)
        self.step(MERGE)
        self.assertEqual(self.git(self.remote, "rev-parse", target), bump)
        self.assert_cleanup()
        self.assertEqual(self.git(self.remote, "rev-parse", target), bump)

    def test_default_branch_fast_forward(self):
        """Publish the original bump commit to main."""
        self.assert_fast_forward("main")

    def test_version_branch_fast_forward(self):
        """Publish the original bump commit to a release branch."""
        self.assert_fast_forward(RELEASE_BRANCH)

    def test_gym_v_branch_fast_forward(self):
        """Publish to the protected v-prefixed branch used by Gym."""
        self.assert_fast_forward("v0.2.0")

    def test_legacy_direct_merge_keeps_original_bump(self):
        """Publish the legacy temporary branch through the original direct-merge path."""
        self.env["VERIFY_BUMP"] = "false"
        source = self.prepare_checkout(RELEASE_BRANCH)
        self.step("Create and push deployment branch")
        self.assertNotIn("BUMP_COMMIT", self.env)
        self.assertEqual(self.env["PR_NUMBER"], "17")
        bump = self.git(self.remote, "rev-parse", self.env["TMP_BRANCH"])
        self.assertEqual(self.git(self.remote, "rev-parse", bump + "^"), source)
        self.step(MERGE)
        self.assert_cleanup()
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), bump)
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )

    def assert_create_refused(self):
        """Verify a failed commit check stops before creating a remote topic or PR."""
        self.step("Create and push deployment branch", succeeds=False)
        self.assertNotIn("PR_NUMBER", self.env)
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "--format=%(refname)"),
            "refs/heads/" + RELEASE_BRANCH,
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH),
            self.git(self.writer, "rev-parse", "HEAD"),
        )

    def test_unexpected_index_change_fails(self):
        """Reject staged content outside the generated bump."""
        self.prepare_checkout(RELEASE_BRANCH)
        (self.runner / "unexpected").write_text("outside the bump")
        self.git(self.runner, "add", "unexpected")
        self.assert_create_refused()

    def test_missing_version_change_fails(self):
        """Reject an unchanged index in place of the expected generated commit."""
        self.prepare_checkout(RELEASE_BRANCH)
        self.git(self.runner, "restore", PACKAGE_INFO)
        self.assert_create_refused()

    def test_checkout_mismatch_fails(self):
        """Verify the parent of the generated version commit is the selected release SHA."""
        self.prepare_checkout(RELEASE_BRANCH)
        self.env["RELEASE_SHA"] = "0" * 40
        self.assert_create_refused()

    def test_main_linear_history_rejects_divergent_merge(self):
        """A non-force push still respects the destination's linear-history guard."""
        self.prepare_bump("main")
        main = self.publish_writer_commit("notes", "independent\n", "refs/heads/main")
        executable(
            self.remote / "hooks/update",
            """if [[ $1 == refs/heads/main ]] && git rev-parse --verify --quiet "$3^2"; then
  exit 1
fi
""",
        )
        self.step(MERGE, succeeds=False)
        self.assertEqual(self.git(self.remote, "rev-parse", "main"), main)
        self.assert_cleanup()

    def test_concurrent_update_survives_retry(self):
        """Advance the target after fetch and verify both real parents of the retry merge."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        writer = self.publish_writer_commit(
            "notes", "other change\n", "refs/test/independent"
        )
        self.publication_snapshot(writer, first_fetch_is_stale=True)
        output = self.step(MERGE)
        self.assertIn("stale info", output)
        self.assertIn("failed on attempt 1", output)
        self.assertIn("succeeded on attempt 2", output)
        self.assertEqual(
            self.git(self.remote, "show", "-s", "--format=%P", RELEASE_BRANCH),
            f"{writer} {bump}",
        )
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:notes"), "other change"
        )
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )
        self.assert_cleanup()

    def test_related_target_without_release_fails_before_first_merge(self):
        """Reject a related target whose history omits the selected release file."""
        self.prepare_bump(RELEASE_BRANCH)
        self.git(self.writer, "checkout", "--detach", self.env["RELEASE_SHA"] + "^")
        writer = self.publish_writer_commit("notes", "independent\n", "refs/test/side")
        self.publication_snapshot(writer, first_fetch_is_stale=False)
        self.refuse_target_updates()
        output = self.step(MERGE, succeeds=False)
        self.assertIn("The release commit is no longer on the target branch.", output)
        self.assertNotIn("failed on attempt", output)
        self.assert_unmodified_target(writer)
        self.assertEqual(
            self.git(
                self.remote, "ls-tree", "--name-only", RELEASE_BRANCH, RELEASE_NOTE
            ),
            "",
        )

    def test_stale_lease_rechecks_ancestry_on_retry(self):
        """Refuse a stale lease even when the advertised tip is an ancestor of the bump."""
        self.prepare_bump(RELEASE_BRANCH)
        earlier = self.git(self.writer, "rev-parse", self.env["RELEASE_SHA"] + "^")
        self.publication_snapshot(earlier, first_fetch_is_stale=True)
        self.refuse_target_updates()
        output = self.step(MERGE, succeeds=False)
        self.assertIn("stale info", output)
        self.assertIn("failed on attempt 1", output)
        self.assertIn("The release commit is no longer on the target branch.", output)
        self.assertNotIn("failed on attempt 2", output)
        self.assert_unmodified_target(earlier)
        self.assertEqual(
            self.git(
                self.remote, "ls-tree", "--name-only", RELEASE_BRANCH, RELEASE_NOTE
            ),
            "",
        )

    def test_renamed_version_path_cannot_be_written(self):
        """Reject a clean Git merge that redirects the generated patch to a different path."""
        self.prepare_bump(RELEASE_BRANCH)
        moved = "renamed-version.py"
        self.git(self.writer, "mv", PACKAGE_INFO, moved)
        self.git(self.writer, "commit", "-m", "Rename version metadata")
        self.git(self.writer, "push", "origin", RELEASE_BRANCH)
        writer = self.git(self.writer, "rev-parse", "HEAD")
        self.refuse_target_updates()
        output = self.step(MERGE, succeeds=False)
        self.assertIn(
            "The target merge changes paths outside the generated version bump.", output
        )
        self.assert_unmodified_target(writer)
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{moved}"), VERSION.strip()
        )
        self.assertEqual(
            self.git(
                self.remote, "ls-tree", "--name-only", RELEASE_BRANCH, PACKAGE_INFO
            ),
            "",
        )

    def test_conflicting_target_fails(self):
        """Leave the concurrently edited version file and target commit intact on conflict."""
        self.prepare_bump(RELEASE_BRANCH)
        conflicting = VERSION.replace("PATCH = 0", "PATCH = 9")
        winner = self.publish_writer_commit(
            PACKAGE_INFO, conflicting, "refs/heads/" + RELEASE_BRANCH
        )
        output = self.step(MERGE, succeeds=False)
        self.assertIn("CONFLICT", output)
        self.assert_cleanup()
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), winner)
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            conflicting.strip(),
        )

    def test_rejected_push_fails_after_three_attempts(self):
        """Enforce a real receive hook and leave the release target at its starting SHA."""
        self.prepare_bump(RELEASE_BRANCH)
        executable(
            self.remote / "hooks/update",
            """if [[ $1 == "refs/heads/$VERSION_BUMP_BRANCH" ]]; then
  echo "$3" >> "$RUNNER_TEMP/rejected"
  exit 1
fi
""",
        )
        self.step(MERGE, succeeds=False)
        self.assertEqual(
            (self.root / "rejected").read_text().splitlines(),
            [self.env["BUMP_COMMIT"]] * 3,
        )
        self.assert_cleanup()
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )
