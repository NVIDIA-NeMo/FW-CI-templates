# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

"""Run the freeze writer against a bare Git remote and an isolated policy fixture."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ACTION = Path(__file__).resolve().parents[1] / "actions/reviewed-code-freeze"
RELEASE = "r3.12.4"
RELEASE_REF = f"refs/heads/{RELEASE}"
PACKAGE = "nemo_rl/package_info.py"
AUTHORIZATION_FIXTURE = """
import json
import os
from pathlib import Path
import subprocess
import sys

cutoff, branch = sys.argv[1:]
Path(os.environ["RECEIPT"]).write_text(json.dumps([cutoff, branch]))
if os.environ["DECISION"] == "deny":
    sys.exit("denied by fixture")
if os.environ["CONCURRENT_TIP"]:
    subprocess.run(["git", "-C", os.environ["REMOTE"], "update-ref",
                    "refs/heads/" + branch, os.environ["CONCURRENT_TIP"]], check=True)
"""


class ReviewedFreezePublishTest(unittest.TestCase):
    """Verify the writer's Git operations while controlling the authorization decision."""

    def setUp(self) -> None:
        """Prepare a restricted file transport and a complete remote commit history."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.remote = self.root / "remote.git"
        self.work = self.root / "work"
        self.action = self.root / "trusted-action"
        self.action.mkdir()
        shutil.copy2(ACTION / "freeze_version.py", self.action / "freeze_version.py")
        (self.action / "authorize.py").write_text(AUTHORIZATION_FIXTURE)
        self.receipt = self.root / "receipt.json"
        self.marker = self.root / "imported"
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
            "GITHUB_ACTION_PATH": str(self.action),
            "RUNNER_TEMP": str(self.root),
            "REMOTE": str(self.remote),
            "RECEIPT": str(self.receipt),
        }
        self.git(self.root, "init", "--quiet", "--bare", "-b", "main", str(self.remote))
        self.git(self.remote, "config", "uploadpack.allowFilter", "true")
        self.git(self.root, "init", "--quiet", "-b", "main", str(self.work))
        self.git(self.work, "config", "user.name", "Fixture")
        self.git(self.work, "config", "user.email", "fixture@example.invalid")
        version = self.work / PACKAGE
        version.parent.mkdir()
        version.write_text("MAJOR = 3\nMINOR = 12\nPATCH = 4\nimport version_hook\n")
        (version.parent / "version_hook.py").write_text(
            f"open({str(self.marker)!r}, 'w').close()\n"
        )
        self.git(self.work, "add", "--all")
        self.first = self.commit("initial cutoff")
        self.second = self.commit("later cutoff")
        self.third = self.commit("concurrent tip")
        self.git(self.work, "push", "--quiet", self.remote.as_uri(), "main")
        self.git(self.remote, "update-ref", "refs/heads/r3.11.0", self.first)
        self.git(self.remote, "update-ref", "refs/tags/v3.11.0", self.second)
        self.unrelated_refs = self.refs()

    def tearDown(self) -> None:
        """Verify that no checkout code ran and only the selected release ref changed."""
        refs = self.refs()
        refs.pop(RELEASE_REF, None)
        self.assertEqual(refs, self.unrelated_refs)
        self.assertFalse(self.marker.exists())

    def git(self, repo: Path, *args: str) -> str:
        """Run Git only within the disposable fixture."""
        return subprocess.check_output(
            ["git", "-C", repo, *args], env=self.env, text=True
        ).strip()

    def commit(self, message: str) -> str:
        """Create a disposable ref target with an unchanged package version."""
        self.git(self.work, "commit", "--quiet", "--allow-empty", "-m", message)
        return self.git(self.work, "rev-parse", "HEAD")

    def refs(self) -> dict[str, str]:
        """Snapshot all branches and tags on the bare remote."""
        listing = self.git(
            self.remote, "for-each-ref", "--format=%(refname) %(objectname)"
        )
        return dict(line.split(" ", 1) for line in listing.splitlines())

    def publish(
        self,
        commit: str,
        branch: str = RELEASE,
        *,
        decision: str = "allow",
        concurrent: str = "",
        allow_refreeze: str = "true",
    ) -> subprocess.CompletedProcess[str]:
        """Execute the production publisher with a predictable final authorization step."""
        self.receipt.unlink(missing_ok=True)
        return subprocess.run(
            [
                "bash",
                ACTION / "publish.sh",
                self.remote.as_uri(),
                commit,
                branch,
                PACKAGE,
                allow_refreeze,
            ],
            env={**self.env, "DECISION": decision, "CONCURRENT_TIP": concurrent},
            capture_output=True,
            text=True,
        )

    def test_create_repeat_move_and_rewind_release(self) -> None:
        """Apply a first freeze, an identical retry and deliberate cutoff changes."""
        for cutoff in (self.first, self.first, self.third, self.second):
            with self.subTest(cutoff=cutoff):
                result = self.publish(cutoff)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.refs()[RELEASE_REF], cutoff)
                self.assertEqual(
                    json.loads(self.receipt.read_text()), [cutoff, RELEASE]
                )

    def test_bad_sha_ref_or_version_rejected_before_authorization(self) -> None:
        """Reject alternate destinations, option-like input and a metadata mismatch."""
        for cutoff, branch in (
            (self.first, "main"),
            (self.first, "r3.12.5"),
            (self.first, "refs/heads/" + RELEASE),
            (self.first, RELEASE + "\nmain"),
            (self.first, RELEASE + ":refs/heads/main"),
            ("--all", RELEASE),
            (self.first + "^", RELEASE),
            ("0" * 40, RELEASE),
        ):
            with self.subTest(cutoff=cutoff, branch=branch):
                self.assertNotEqual(self.publish(cutoff, branch).returncode, 0)
                self.assertFalse(self.receipt.exists())
                self.assertNotIn(RELEASE_REF, self.refs())

    def test_dedicated_release_app_creates_or_confirms_the_exact_cutoff(self) -> None:
        """Dedicated releases accept first creation and retries, and reject moves and rewinds."""
        for cutoff in (self.first, self.first, self.second):
            with self.subTest(cutoff=cutoff):
                result = self.publish(cutoff, allow_refreeze="false")
                self.assertEqual(
                    result.returncode == 0, cutoff == self.first, result.stderr
                )
                self.assertEqual(self.refs()[RELEASE_REF], self.first)
        self.git(self.remote, "update-ref", RELEASE_REF, self.second)
        self.assertNotEqual(
            self.publish(self.first, allow_refreeze="false").returncode, 0
        )
        self.assertEqual(self.refs()[RELEASE_REF], self.second)

    def test_dedicated_release_app_handles_concurrent_creation(self) -> None:
        """Concurrent writers may confirm an identical cutoff and must preserve a different one."""
        for concurrent in (self.first, self.third):
            self.git(self.remote, "update-ref", "-d", RELEASE_REF)
            result = self.publish(
                self.first, concurrent=concurrent, allow_refreeze="false"
            )
            self.assertEqual(
                result.returncode == 0, concurrent == self.first, result.stderr
            )
            self.assertEqual(self.refs()[RELEASE_REF], concurrent)

    def test_invalid_write_policy_fails_before_authorization(self) -> None:
        """Reject an absent or malformed refreeze policy before accessing the remote."""
        for mode in ("", "yes"):
            with self.subTest(mode=mode):
                self.assertNotEqual(
                    self.publish(self.first, allow_refreeze=mode).returncode, 0
                )
                self.assertFalse(self.receipt.exists())
                self.assertNotIn(RELEASE_REF, self.refs())

    def test_failed_authorization_preserves_existing_release(self) -> None:
        """Refuse a write after metadata resolution when the final gate rejects it."""
        self.git(self.remote, "update-ref", RELEASE_REF, self.first)
        result = self.publish(self.second, decision="deny")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("denied by fixture", result.stderr)
        self.assertEqual(json.loads(self.receipt.read_text()), [self.second, RELEASE])
        self.assertEqual(self.refs()[RELEASE_REF], self.first)

    def test_concurrent_creation_and_move_preserve_the_other_writer(self) -> None:
        """Exercise the explicit Git lease against both missing and existing branches."""
        for existing in (False, True):
            with self.subTest(existing=existing):
                if existing:
                    self.git(self.remote, "update-ref", RELEASE_REF, self.first)
                result = self.publish(self.second, concurrent=self.third)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("(stale info)", result.stderr)
                self.assertEqual(
                    json.loads(self.receipt.read_text()), [self.second, RELEASE]
                )
                self.assertEqual(self.refs()[RELEASE_REF], self.third)


if __name__ == "__main__":
    unittest.TestProgram()
