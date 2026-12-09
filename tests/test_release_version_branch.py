# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the protected version bump shell steps against real local Git remotes."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/_release_bump.yml"
APPLY = WORKFLOW.parents[1] / "scripts/apply_protected_bump.py"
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


def pull_request_api():
    """Model native PR records independently from commit construction using real Git refs."""
    env = os.environ
    state_path = Path(env["PULL_STATE"])
    records = json.loads(state_path.read_text())
    remote = env["PUSH_REMOTE"]
    target = env["VERSION_BUMP_BRANCH"]
    repository = {"id": int(env["GITHUB_REPOSITORY_ID"])}
    args = sys.argv[1:]
    if args[:2] == ["pr", "create"]:
        parser = argparse.ArgumentParser()
        for field in ("repo", "base", "head", "title", "body"):
            parser.add_argument("--" + field, required=True)
        create = parser.parse_args(args[2:])
        assert (create.repo, create.base, create.title, create.body) == (
            env["GITHUB_REPOSITORY"],
            target,
            env["BUMP_TITLE"],
            env["BUMP_BODY"],
        )
        assert create.head.startswith("deploy-release/")
        if env.get("REJECT_PR_CREATE") == "true":
            sys.exit(1)
        oid = subprocess.check_output(
            ["git", "-C", remote, "rev-parse", "refs/heads/" + create.head], text=True
        ).strip()
        number = len(records) + 17
        pr = {
            "number": number,
            "user": {
                "type": env.get("PR_OPENER_TYPE", "Bot"),
                "login": env.get("PR_OPENER_LOGIN", "release-fixture[bot]"),
            },
            "state": "open",
            "merged": False,
            "merge_commit_sha": None,
            "base": {"ref": target, "repo": repository},
            "head": {"ref": create.head, "sha": oid, "repo": repository},
        }
        records.append(pr)
        if env.get("LOSE_PR_RESPONSE") == "true":
            state_path.write_text(json.dumps(records))
            sys.exit(1)
        print(f"https://example.invalid/pull/{number}")
    elif args[:2] == ["pr", "list"]:
        owner, state, base, head, fields = (
            args[args.index(key) + 1]
            for key in ("--repo", "--state", "--base", "--head", "--json")
        )
        assert (owner, state, base, fields) == (
            env["GITHUB_REPOSITORY"],
            "open",
            target,
            "number,url",
        )
        print(
            json.dumps(
                [
                    {
                        "number": pr["number"],
                        "url": f"https://example.invalid/pull/{pr['number']}",
                    }
                    for pr in records
                    if pr["head"]["ref"] == head
                    and pr["base"]["ref"] == base
                    and pr["state"] == state
                ]
            )
        )
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("api", choices=["api"])
        parser.add_argument("endpoint")
        parser.add_argument("--method", "-X", default="GET")
        parser.add_argument("-f", action="append", default=[])
        parser.add_argument("-F", action="append", default=[])
        parser.add_argument("--silent", action="store_true")
        call = parser.parse_args(args)
        if call.endpoint == f"repos/{env['GITHUB_REPOSITORY']}/pulls":
            query = dict(field.split("=", 1) for field in call.f + call.F)
            owner, branch = query["head"].split(":", 1)
            assert (
                call.method == "GET" and owner == env["GITHUB_REPOSITORY"].split("/")[0]
            )
            assert (query["state"], query["per_page"]) == ("all", "2")
            matches = [
                {"number": pr["number"], "head": {"sha": pr["head"]["sha"]}}
                for pr in records
                if pr["head"]["ref"] == branch
                and ("base" not in query or pr["base"]["ref"] == query["base"])
            ]
            print(json.dumps(matches[:2]))
            return
        number = int(call.endpoint.split("/")[-1])
        assert call.endpoint == f"repos/{env['GITHUB_REPOSITORY']}/pulls/{number}"
        pr = records[number - 17]
        if call.method == "PATCH":
            assert (
                call.f == ["state=closed"]
                and pr["state"] == "open"
                and not pr["merged"]
            )
            pr["state"] = "closed"
        else:
            assert call.method == "GET"
            if env.get("LOSE_OPEN_CONFIRMATION") == "true" and pr["state"] == "open":
                sys.exit("HTTP 503 reading the new open bump PR")
            candidate = pr["head"]["sha"]
            ancestor = subprocess.run(
                [
                    "git",
                    "-C",
                    remote,
                    "merge-base",
                    "--is-ancestor",
                    candidate,
                    "refs/heads/" + target,
                ],
                check=False,
            )
            if (
                ancestor.returncode == 0
                and pr["state"] == "open"
                and env.get("WITHHOLD_MERGED") != "true"
            ):
                pr.update(
                    state="closed",
                    merged=True,
                    merge_commit_sha=candidate,
                    merged_by={"type": "User", "login": "fixture-admin"},
                )
                if env.get("LOSE_MERGE_CONFIRMATION") == "true":
                    state_path.write_text(json.dumps(records))
                    sys.exit("HTTP 503 reading the just-merged bump PR")
            if env.get("MISMATCH_RECEIPT") == "true" and pr["merged"]:
                pr["merge_commit_sha"] = "0" * 40
            if pr["merged"] and env.get("RECEIPT_SNAPSHOT"):
                subprocess.run(
                    ["git", "remote", "set-url", "origin", env["RECEIPT_SNAPSHOT"]],
                    check=True,
                )
            response = dict(pr)
            if env.get("FOREIGN_PR_HEAD") == "true":
                response["head"] = pr["head"] | {"repo": {"id": repository["id"] + 1}}
            print(json.dumps(response))
    state_path.write_text(json.dumps(records))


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
            "exec "
            + shlex.join([sys.executable, str(Path(__file__).resolve())])
            + ' "$@"\n',
        )
        self.records = self.root / "pull-requests.json"
        self.records.write_text("[]")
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
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_ENV": str(self.root / "github-env"),
            "GITHUB_OUTPUT": str(self.root / "github-output"),
            "GITHUB_STEP_SUMMARY": str(self.root / "summary"),
            "GITHUB_REPOSITORY": "example/release",
            "GITHUB_REPOSITORY_ID": "1234",
            "RELEASE_APP_SLUG": "release-fixture",
            "PULL_STATE": str(self.records),
            "PUSH_REMOTE": str(self.remote),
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
        """Create the verified local source commit before any PR or publication."""
        source = self.prepare_checkout(target)
        self.step("Create and push deployment branch")
        bump = self.env["BUMP_COMMIT"]
        self.assertNotIn("PR_NUMBER", self.env)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "--format=%(refname)"),
            "refs/heads/" + target,
        )
        self.assertEqual(self.git(self.runner, "rev-parse", f"{bump}^"), source)
        self.assertEqual(
            self.git(self.runner, "show", "-s", "--format=%s", bump),
            self.env["BUMP_TITLE"] + " [skip ci]",
        )
        self.assertEqual(
            self.git(self.runner, "diff", "--name-only", source, bump), PACKAGE_INFO
        )
        self.assertEqual(
            self.git(self.runner, "show", f"{bump}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )
        self.assertEqual(
            Path(self.env["GITHUB_OUTPUT"]).read_text().splitlines(),
            ["release-version=0.8.0", "next-version=0.8.1"],
        )
        return bump

    def apply(self, *, succeeds=True):
        """Run the trusted production helper from the package checkout in a clean environment."""
        result = subprocess.run(
            [sys.executable, "-I", str(APPLY)],
            cwd=self.runner,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(
            result.returncode == 0, succeeds, result.stdout + result.stderr
        )
        return result.stdout + result.stderr

    def assert_receipt(self, target, parent, count=1):
        """Verify the final single-parent commit, native pull record, summary and scratch cleanup."""
        records = json.loads(self.records.read_text())
        self.assertEqual(len(records), count)
        landed = self.git(self.remote, "rev-parse", "refs/heads/" + target)
        self.assertEqual(
            self.git(self.remote, "show", "-s", "--format=%P", landed), parent
        )
        self.assertEqual(
            self.git(self.remote, "show", f"{landed}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )
        self.assertEqual(records[-1]["head"]["sha"], landed)
        self.assertTrue(records[-1]["merged"])
        self.assertEqual(records[-1]["merge_commit_sha"], landed)
        self.assertEqual(records[-1]["state"], "closed")
        self.assertEqual(
            self.git(
                self.remote,
                "for-each-ref",
                "--format=%(refname)",
                "refs/heads/deploy-release",
            ),
            "",
        )
        self.assertIn(
            f"Version bump pull request: https://example.invalid/pull/{records[-1]['number']}",
            (self.root / "summary").read_text(),
        )
        return records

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
        self.git(self.root, "init", "--bare", "--initial-branch", target, str(snapshot))
        self.git(snapshot, "config", "receive.denyNonFastForwards", "true")
        self.git(
            self.remote,
            "push",
            str(snapshot),
            f"{advertised}:refs/heads/{target}",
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
        self.env["PUSH_REMOTE"] = str(snapshot)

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
        self.assertEqual(
            self.git(
                self.remote,
                "for-each-ref",
                "--format=%(refname)",
                "refs/heads/deploy-release",
            ),
            "",
        )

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
        self.apply()
        self.assertEqual(self.git(self.remote, "rev-parse", target), bump)
        self.assert_receipt(target, self.env["RELEASE_SHA"])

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

    def test_main_linear_history_accepts_bump_on_advanced_target(self):
        """Apply only version files on a single parent even when main advanced first."""
        self.prepare_bump("main")
        main = self.publish_writer_commit("notes", "independent\n", "refs/heads/main")
        executable(
            self.remote / "hooks/update",
            """if [[ $1 == refs/heads/main ]] && git rev-parse --verify --quiet "$3^2"; then
  exit 1
fi
""",
        )
        self.apply()
        self.assert_receipt("main", main)
        self.assertEqual(self.git(self.remote, "show", "main:notes"), "independent")
        finalize = yaml.safe_load(
            WORKFLOW.with_name("_release_finalize.yml").read_text()
        )["jobs"]["create-gh-release"]
        pin_tag = next(
            step["run"]
            for step in finalize["steps"]
            if step.get("name") == "Pin protected release tag"
        )
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", pin_tag],
            cwd=self.runner,
            env=self.env | {"TAG_PREFIX": "", "VERSION": "0.8.0"},
            check=True,
            capture_output=True,
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", "refs/tags/v0.8.0"),
            self.env["RELEASE_SHA"],
        )
        self.assertNotEqual(
            self.git(self.remote, "rev-parse", "main"), self.env["RELEASE_SHA"]
        )

    def test_missing_create_response_recovers_one_native_pr(self):
        """A lost creation response must not duplicate the immutable bump PR."""
        self.prepare_bump(RELEASE_BRANCH)
        self.env["LOSE_PR_RESPONSE"] = "true"
        self.apply()
        self.assert_receipt(RELEASE_BRANCH, self.env["RELEASE_SHA"])
        (record,) = json.loads(self.records.read_text())
        self.assertEqual(
            record["merged_by"], {"type": "User", "login": "fixture-admin"}
        )

    def land_without_confirmation(self, *, advance=False, race=False):
        """Lose the first PR read after a real target push and complete scratch cleanup."""
        self.prepare_bump(RELEASE_BRANCH)
        if advance:
            self.publish_writer_commit("before", "before bump\n", RELEASE_BRANCH)
        if race:
            advanced = self.publish_writer_commit(
                "notes", "concurrent\n", "refs/test/concurrent"
            )
            self.publication_snapshot(advanced, first_fetch_is_stale=True)
        self.env["LOSE_MERGE_CONFIRMATION"] = "true"
        self.assertIn("HTTP 503", self.apply(succeeds=False))
        del self.env["LOSE_MERGE_CONFIRMATION"]
        (record,) = [pr for pr in json.loads(self.records.read_text()) if pr["merged"]]
        landed = self.git(self.remote, "rev-parse", RELEASE_BRANCH)
        self.assertEqual(record["merge_commit_sha"], landed)
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "refs/heads/deploy-release"), ""
        )
        return landed

    def start_fresh_runner(self):
        """Regenerate the bump from the release SHA in a fresh checkout and runner environment."""
        first_bump = self.env.pop("BUMP_COMMIT")
        attempt = int(self.env["GITHUB_RUN_ATTEMPT"]) + 1
        self.root = self.root / "fresh-job"
        self.root.mkdir()
        self.runner = self.root / self.env["GITHUB_RUN_ID"]
        self.env.update(
            RUNNER_TEMP=str(self.root),
            GITHUB_RUN_ATTEMPT=str(attempt),
            GITHUB_ENV=str(self.root / "env"),
            GITHUB_OUTPUT=str(self.root / "output"),
            GITHUB_STEP_SUMMARY=str(self.root / "summary"),
            GIT_COMMITTER_DATE=f"@{1_000_000_000 + attempt} +0000",
        )
        self.git(self.root, "clone", "--no-local", str(self.remote), str(self.runner))
        self.git(self.runner, "checkout", "--detach", self.env["RELEASE_SHA"])
        self.step("Bump version(s)")
        self.step("Create and push deployment branch")
        self.assertNotEqual(self.env["BUMP_COMMIT"], first_bump)

    def replay_from_fresh_runner(self, *, succeeds):
        """Check that a fresh job reconciles the existing PR state without a target or branch update."""
        records = json.loads(self.records.read_text())
        refs = self.git(self.remote, "for-each-ref")
        self.start_fresh_runner()
        self.refuse_target_updates()
        self.apply(succeeds=succeeds)
        self.assertFalse((self.root / "unexpected-update").exists())
        self.assertEqual(self.git(self.remote, "for-each-ref"), refs)
        self.assertEqual(json.loads(self.records.read_text()), records)

    def test_fresh_job_recovers_confirmation_after_target_push(self):
        """A retry confirms the original merged PR even after its branch was deleted."""
        self.land_without_confirmation()
        self.replay_from_fresh_runner(succeeds=True)

    def test_fresh_job_reconfirms_successful_bump(self):
        """A full repeat of a successful bump confirms the existing merge with no further updates."""
        self.prepare_bump(RELEASE_BRANCH)
        self.apply()
        self.replay_from_fresh_runner(succeeds=True)

    def test_fresh_job_recovers_landed_replacement_pr(self):
        """A race may leave an earlier closed PR before the actual merged replacement."""
        self.land_without_confirmation(race=True)
        superseded, landed = json.loads(self.records.read_text())
        self.assertEqual((superseded["state"], superseded["merged"]), ("closed", False))
        self.assertEqual((landed["state"], landed["merged"]), ("closed", True))
        self.replay_from_fresh_runner(succeeds=True)

    def test_fresh_jobs_survive_an_orphaned_scratch_ref(self):
        """After a refused PR create, retain the original scratch ref and publish exactly once on retry."""
        first = self.prepare_bump(RELEASE_BRANCH)
        self.env["REJECT_PR_CREATE"] = "true"
        self.assertIn("Could not verify a unique bump PR", self.apply(succeeds=False))
        del self.env["REJECT_PR_CREATE"]
        self.assertEqual(json.loads(self.records.read_text()), [])
        orphan = self.git(
            self.remote,
            "for-each-ref",
            "--format=%(refname)",
            "refs/heads/deploy-release",
        )
        self.start_fresh_runner()
        self.apply()
        (record,) = json.loads(self.records.read_text())
        self.assertTrue(record["merged"])
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH),
            record["merge_commit_sha"],
        )
        self.assertEqual(self.git(self.remote, "rev-parse", orphan), first)
        self.replay_from_fresh_runner(succeeds=True)

    def test_fresh_job_resumes_authenticated_open_pr(self):
        """A new runner can finish the original App-opened PR after losing its initial confirmation."""
        first = self.prepare_bump(RELEASE_BRANCH)
        self.env["LOSE_OPEN_CONFIRMATION"] = "true"
        self.assertIn(
            "HTTP 503 reading the new open bump PR", self.apply(succeeds=False)
        )
        del self.env["LOSE_OPEN_CONFIRMATION"]
        (opened,) = json.loads(self.records.read_text())
        self.assertEqual((opened["state"], opened["merged"]), ("open", False))
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", opened["head"]["ref"]), first
        )
        self.start_fresh_runner()
        self.apply()
        (landed,) = json.loads(self.records.read_text())
        self.assertEqual(landed["number"], opened["number"])
        self.assertTrue(landed["merged"])
        self.assertEqual(landed["merge_commit_sha"], first)
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), first)
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "refs/heads/deploy-release"), ""
        )

    def test_fresh_job_refuses_ambiguous_native_pr_records(self):
        """Two native PRs for one immutable run topic cannot establish a unique receipt."""
        self.land_without_confirmation()
        (record,) = json.loads(self.records.read_text())
        self.records.write_text(
            json.dumps([record, record | {"number": record["number"] + 1}])
        )
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_recovers_with_advances_before_and_after_the_bump(self):
        """Preserve independent changes on each side of the original linear bump."""
        self.land_without_confirmation(advance=True)
        self.git(self.writer, "pull", "--ff-only")
        self.publish_writer_commit("after", "after bump\n", RELEASE_BRANCH)
        self.replay_from_fresh_runner(succeeds=True)

    def test_fresh_job_refuses_reverted_bump(self):
        """A merged PR cannot authorize reapplying an intentionally reverted bump."""
        landed = self.land_without_confirmation()
        self.git(self.writer, "pull", "--ff-only")
        self.git(self.writer, "revert", "--no-edit", landed)
        self.git(self.writer, "push", "origin", RELEASE_BRANCH)
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_rewound_target(self):
        """Leave a rewritten target at the release source when the merged commit is gone."""
        landed = self.land_without_confirmation()
        self.git(
            self.remote,
            "update-ref",
            f"refs/heads/{RELEASE_BRANCH}",
            self.env["RELEASE_SHA"],
            landed,
        )
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_unrelated_commit_with_identical_version(self):
        """Equal version bytes cannot certify a merged PR whose recorded commit is unreachable."""
        landed = self.land_without_confirmation()
        other = self.publish_writer_commit(
            PACKAGE_INFO, NEXT_VERSION, "refs/test/lookalike"
        )
        self.git(
            self.remote, "update-ref", f"refs/heads/{RELEASE_BRANCH}", other, landed
        )
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_changed_version_mode(self):
        """An executable-mode change after publication invalidates the original bump."""
        self.land_without_confirmation()
        self.git(self.writer, "pull", "--ff-only")
        (self.writer / PACKAGE_INFO).chmod(0o755)
        self.git(self.writer, "commit", "-am", "Change version file mode")
        self.git(self.writer, "push", "origin", RELEASE_BRANCH)
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_a_different_release_with_the_same_version(self):
        """A run's receipt must match the selected release source, even when version values coincide."""
        self.land_without_confirmation()
        self.env["RELEASE_SHA"] = self.git(
            self.writer, "rev-parse", self.env["RELEASE_SHA"] + "^"
        )
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_another_runs_receipt(self):
        """A different workflow run on exactly the same selected commit owns no prior receipt."""
        self.land_without_confirmation()
        self.env["GITHUB_RUN_ID"] = "456"
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_foreign_app_receipt(self):
        """A PR on the expected head and base still needs the authenticated release App opener."""
        self.land_without_confirmation()
        (record,) = json.loads(self.records.read_text())
        record["user"]["login"] = "foreign[bot]"
        self.records.write_text(json.dumps([record]))
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_foreign_head_repository(self):
        """An App-opened PR with the matching branch and SHA in a fork cannot certify publication."""
        self.land_without_confirmation()
        self.env["FOREIGN_PR_HEAD"] = "true"
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_a_changed_pr_destination(self):
        """A rerun discovers a PR by its run-owned head and validates its original target."""
        landed = self.land_without_confirmation()
        self.git(
            self.remote,
            "update-ref",
            f"refs/heads/{RELEASE_BRANCH}",
            self.env["RELEASE_SHA"],
            landed,
        )
        (record,) = json.loads(self.records.read_text())
        record["base"]["ref"] = "another-target"
        self.records.write_text(json.dumps([record]))
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_another_native_merge_commit(self):
        """A native merged flag for the expected PR cannot vouch for a different merge SHA."""
        self.land_without_confirmation()
        (record,) = json.loads(self.records.read_text())
        record["merge_commit_sha"] = self.env["RELEASE_SHA"]
        self.records.write_text(json.dumps([record]))
        self.replay_from_fresh_runner(succeeds=False)

    def test_fresh_job_refuses_extra_files_in_an_app_opened_bump(self):
        """The prior PR's exact change must match the generated bump even after target advancement."""
        landed = self.land_without_confirmation()
        (self.writer / PACKAGE_INFO).write_text(NEXT_VERSION)
        self.git(self.writer, "add", PACKAGE_INFO)
        other = self.publish_writer_commit(
            "unexpected", "unrelated edit\n", "refs/test/extra"
        )
        self.git(
            self.remote, "update-ref", f"refs/heads/{RELEASE_BRANCH}", other, landed
        )
        (record,) = json.loads(self.records.read_text())
        record["head"]["sha"] = record["merge_commit_sha"] = other
        self.records.write_text(json.dumps([record]))
        self.replay_from_fresh_runner(succeeds=False)

    def test_missing_token_issuer_stops_before_scratch_creation(self):
        """An absent App identity must stop the run before its first remote write."""
        self.prepare_bump(RELEASE_BRANCH)
        self.env["RELEASE_APP_SLUG"] = ""
        output = self.apply(succeeds=False)
        self.assertIn("Missing App slug", output)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(
            self.git(self.remote, "for-each-ref", "--format=%(refname) %(objectname)"),
            f"refs/heads/{RELEASE_BRANCH} {self.env['RELEASE_SHA']}",
        )

    def test_unconfirmed_creation_reports_the_retained_topic(self):
        """Preserve the target and identify the scratch ref if GitHub created no PR."""
        self.prepare_bump(RELEASE_BRANCH)
        self.env["REJECT_PR_CREATE"] = "true"
        output = self.apply(succeeds=False)
        self.assertIn("Could not verify a unique bump PR", output)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )

    def test_target_version_mode_change_fails_before_opening_pr(self):
        """Git mode-only changes on generated paths must be preserved."""
        self.prepare_bump(RELEASE_BRANCH)
        version = self.writer / PACKAGE_INFO
        version.chmod(0o755)
        self.git(self.writer, "add", PACKAGE_INFO)
        self.git(self.writer, "commit", "-m", "Change version file mode")
        self.git(self.writer, "push", "origin", RELEASE_BRANCH)
        output = self.apply(succeeds=False)
        self.assertIn("The target changed a version path", output)
        self.assertEqual(json.loads(self.records.read_text()), [])

    def test_concurrent_update_survives_retry(self):
        """Rebuild on an independent advance and close only the prior immutable candidate PR."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        writer = self.publish_writer_commit(
            "notes", "other change\n", "refs/test/independent"
        )
        self.publication_snapshot(writer, first_fetch_is_stale=True)
        self.apply()
        first, last = self.assert_receipt(RELEASE_BRANCH, writer, count=2)
        self.assertEqual(first["state"], "closed")
        self.assertFalse(first["merged"])
        self.assertEqual(first["head"]["sha"], bump)
        self.assertNotEqual(first["head"]["ref"], last["head"]["ref"])
        self.assertNotEqual(first["head"]["sha"], last["head"]["sha"])
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:notes"), "other change"
        )
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            NEXT_VERSION.strip(),
        )

    def test_related_target_without_release_fails_before_first_merge(self):
        """Reject a related target whose history omits the selected release file."""
        self.prepare_bump(RELEASE_BRANCH)
        self.git(self.writer, "checkout", "--detach", self.env["RELEASE_SHA"] + "^")
        writer = self.publish_writer_commit("notes", "independent\n", "refs/test/side")
        self.publication_snapshot(writer, first_fetch_is_stale=False)
        self.refuse_target_updates()
        self.apply(succeeds=False)
        self.assertEqual(json.loads(self.records.read_text()), [])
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
        self.apply(succeeds=False)
        records = json.loads(self.records.read_text())
        self.assertEqual(len(records), 1)
        self.assertFalse(records[0]["merged"])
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
        self.apply(succeeds=False)
        self.assertEqual(json.loads(self.records.read_text()), [])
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
        self.apply(succeeds=False)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), winner)
        self.assertEqual(
            self.git(self.remote, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            conflicting.strip(),
        )

    def test_policy_denial_creates_no_additional_pr(self):
        """A stable target rejection must never manufacture a fresh pull request."""
        self.prepare_bump(RELEASE_BRANCH)
        executable(
            self.remote / "hooks/update",
            """if [[ $1 == "refs/heads/$VERSION_BUMP_BRANCH" ]]; then
  echo "$3" >> "$RUNNER_TEMP/rejected"
  exit 1
fi
""",
        )
        self.apply(succeeds=False)
        records = json.loads(self.records.read_text())
        self.assertEqual(len(records), 1)
        self.assertFalse(records[0]["merged"])
        self.assertEqual(
            (self.root / "rejected").read_text().splitlines(),
            [self.env["BUMP_COMMIT"]] * 3,
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )

    def test_reverted_older_bump_cannot_certify_a_retry(self):
        """Leave a deliberate revert of the original verified bump in place."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        self.git(self.runner, "push", "origin", f"{bump}:refs/heads/{RELEASE_BRANCH}")
        self.git(self.writer, "pull", "--ff-only")
        self.git(self.writer, "revert", "--no-edit", bump)
        self.git(self.writer, "push", "origin", RELEASE_BRANCH)
        tip = self.git(self.writer, "rev-parse", "HEAD")
        self.apply(succeeds=False)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), tip)
        self.assertEqual(
            self.git(self.remote, "show", f"{tip}:{PACKAGE_INFO}"), VERSION.strip()
        )

    def test_independent_edit_inside_version_file_is_preserved(self):
        """A mergeable edit outside the numeric version still changes the expected file blob."""
        self.prepare_bump(RELEASE_BRANCH)
        hybrid = VERSION + "BUILD_LABEL = 'concurrent'\n"
        tip = self.publish_writer_commit(
            PACKAGE_INFO, hybrid, "refs/heads/" + RELEASE_BRANCH
        )
        self.apply(succeeds=False)
        self.assertEqual(json.loads(self.records.read_text()), [])
        self.assertEqual(self.git(self.remote, "rev-parse", RELEASE_BRANCH), tip)
        self.assertEqual(
            self.git(self.remote, "show", f"{tip}:{PACKAGE_INFO}"), hybrid.strip()
        )

    def receipt_snapshot(self, *, reverted):
        """Prepare the real target history a later read could observe after a completed push."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        snapshot = self.root / "receipt.git"
        self.git(self.root, "clone", "--bare", str(self.remote), str(snapshot))
        if reverted:
            self.git(
                self.runner,
                "push",
                str(snapshot),
                f"{bump}:refs/heads/{RELEASE_BRANCH}",
            )
            self.git(
                self.writer, "fetch", str(snapshot), "refs/heads/" + RELEASE_BRANCH
            )
            self.git(self.writer, "merge", "--ff-only", "FETCH_HEAD")
            self.git(self.writer, "revert", "--no-edit", bump)
            self.git(
                self.writer, "push", str(snapshot), "HEAD:refs/heads/" + RELEASE_BRANCH
            )
        self.git(self.runner, "remote", "set-url", "--push", "origin", str(self.remote))
        self.env["RECEIPT_SNAPSHOT"] = str(snapshot)
        self.apply(succeeds=False)
        records = json.loads(self.records.read_text())
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["merged"])
        self.assertEqual(records[0]["merge_commit_sha"], bump)
        self.assertEqual(
            self.git(snapshot, "show", f"{RELEASE_BRANCH}:{PACKAGE_INFO}"),
            VERSION.strip(),
        )

    def test_reverted_after_push_fails_receipt(self):
        """A merged PR for a reachable commit cannot certify reverted version bytes."""
        self.receipt_snapshot(reverted=True)

    def test_rewound_after_push_fails_receipt(self):
        """A positive PR receipt fails when the target no longer contains its commit."""
        self.receipt_snapshot(reverted=False)

    def test_unmerged_pr_cannot_certify_receipt(self):
        """A successful Git push alone cannot establish a native merged pull request."""
        self.prepare_bump(RELEASE_BRANCH)
        self.env["WITHHOLD_MERGED"] = "true"
        self.apply(succeeds=False)
        self.assertFalse(json.loads(self.records.read_text())[0]["merged"])

    def test_wrong_native_merge_sha_cannot_certify_receipt(self):
        """Reject a positive merged flag attached to the wrong commit."""
        self.prepare_bump(RELEASE_BRANCH)
        self.env["MISMATCH_RECEIPT"] = "true"
        self.apply(succeeds=False)
        self.assertEqual(
            json.loads(self.records.read_text())[0]["merge_commit_sha"], "0" * 40
        )

    def test_foreign_pull_identity_refuses_both_publish_and_cleanup(self):
        """Disputed head repository identity must preserve the target and the scratch ref."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        self.env["FOREIGN_PR_HEAD"] = "true"
        self.apply(succeeds=False)
        (record,) = json.loads(self.records.read_text())
        self.assertFalse(record["merged"])
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", record["head"]["ref"]), bump
        )

    def assert_recovered_foreign_opener_refused(self, login, user_type):
        """Keep the target and disputed topic intact after ambiguous PR creation."""
        bump = self.prepare_bump(RELEASE_BRANCH)
        self.env.update(
            LOSE_PR_RESPONSE="true", PR_OPENER_LOGIN=login, PR_OPENER_TYPE=user_type
        )
        self.refuse_target_updates()
        output = self.apply(succeeds=False)
        self.assertIn("was not opened by the release App", output)
        (record,) = json.loads(self.records.read_text())
        self.assertEqual(record["state"], "open")
        self.assertEqual(record["head"]["sha"], bump)
        self.assertEqual(
            self.git(self.remote, "rev-parse", record["head"]["ref"]), bump
        )
        self.assertEqual(
            self.git(self.remote, "rev-parse", RELEASE_BRANCH), self.env["RELEASE_SHA"]
        )
        self.assertFalse((self.root / "unexpected-update").exists())
        self.assertFalse((self.root / "summary").exists())

    def test_recovery_rejects_another_app_on_the_exact_scratch_head(self):
        """A different App must not claim this run's PR by naming the right refs."""
        self.assert_recovered_foreign_opener_refused("another-app[bot]", "Bot")

    def test_recovery_requires_a_bot_opener(self):
        """The matching login must come from a GitHub bot account."""
        self.assert_recovered_foreign_opener_refused("release-fixture[bot]", "User")


if __name__ == "__main__":
    pull_request_api()
