# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

"""Exercise the isolated version reader and editor against disposable Git objects."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "actions/reviewed-code-freeze/freeze_version.py"
)
PACKAGE = "src/nemo_rl/package_info.py"
SOURCE = (
    b"MAJOR = 3\r\nMINOR = 12\r\nPATCH = 4\r\nPRE_RELEASE = \"rc0\"\r\nDEV = 'dev0'\r\n"
)


class ReviewedFreezeVersionTest(unittest.TestCase):
    """Run the production CLI from outside its trusted source directory."""

    def setUp(self) -> None:
        """Create a disposable checkout with realistic package metadata."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repository = Path(temporary.name)
        self.metadata = self.repository / PACKAGE
        self.metadata.parent.mkdir(parents=True)
        self.metadata.write_bytes(SOURCE)
        self.git("init", "--quiet", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.commit()

    def git(self, *args: str) -> str:
        """Return Git output from the disposable checkout."""
        return subprocess.check_output(
            ["git", "-C", self.repository, *args], text=True
        ).strip()

    def commit(self) -> str:
        """Commit only disposable fixture data and return its full SHA."""
        self.git("add", "--all")
        self.git("-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "fixture")
        return self.git("rev-parse", "HEAD")

    def cli(
        self, command: str, sha: str, *args: str, package: str = PACKAGE
    ) -> subprocess.CompletedProcess[str]:
        """Run the isolated interpreter against the named Git object and package."""
        return subprocess.run(
            [
                sys.executable,
                "-I",
                SCRIPT,
                command,
                self.repository,
                sha,
                *args,
                "--package-path",
                package,
            ],
            cwd=self.repository,
            capture_output=True,
            text=True,
        )

    def test_readers_use_the_selected_blob_without_imports(self) -> None:
        """Read an earlier cutoff while hostile same-name modules and local edits stay inert."""
        marker = self.repository / "imported"
        hook = f"open({str(marker)!r}, 'w').close()\n".encode()
        (self.metadata.parent / "version_hook.py").write_bytes(hook)
        (self.repository / "subprocess.py").write_bytes(hook)
        self.metadata.write_bytes(SOURCE + b"import version_hook\n" + hook)
        sha = self.commit()
        self.metadata.write_bytes(b"invalid worktree contents")
        for command, extra, expected in (
            ("release", (), "r3.12.4"),
            ("bump", ("minor",), "3.13.0"),
        ):
            with self.subTest(command=command):
                result = self.cli(command, sha, *extra)
                self.assertEqual(
                    (result.returncode, result.stdout),
                    (0, expected + "\n"),
                    result.stderr,
                )
        self.assertFalse(marker.exists())
        self.assertEqual(self.metadata.read_bytes(), b"invalid worktree contents")

    def test_bump_writes_only_declarations_and_preserves_file_bytes(self) -> None:
        """Keep native suffix handling, multi-digit arithmetic and original line endings."""
        for release_type, version, major, minor, suffixes in (
            ("major", "4.0.0", b"4", b"0", False),
            ("minor", "3.13.0", b"3", b"13", True),
        ):
            with self.subTest(release_type=release_type):
                numeric = b"MAJOR = 3\r\nMINOR = 12\r\nPATCH = 4\r\n"
                suffix = SOURCE[len(numeric) :] if suffixes else b""
                other = b"EXTRA = 'unchanged'\r\n# no newline"
                self.metadata.write_bytes(numeric + suffix + other)
                sha = self.commit()
                result = self.cli("bump", sha, release_type, "--write")
                self.assertEqual(
                    (result.returncode, result.stdout),
                    (0, version + "\n"),
                    result.stderr,
                )
                self.assertEqual(self.git("status", "--porcelain"), f"M {PACKAGE}")
                self.assertEqual(
                    self.metadata.read_bytes(),
                    b"MAJOR = "
                    + major
                    + b"\r\nMINOR = "
                    + minor
                    + b"\r\nPATCH = 0\r\n"
                    + (b"PRE_RELEASE = ''\r\nDEV = ''\r\n" if suffixes else b"")
                    + other,
                )

    def test_reject_ambiguous_dynamic_and_unsafe_versions(self) -> None:
        """Fail before emitting a version or changing a file for unsupported metadata."""
        for contents in (
            SOURCE + b"PATCH = 9\n",
            SOURCE + b"if True:\n    PATCH = 7\n",
            SOURCE + b"PATCH += 1\n",
            SOURCE.replace(b"3\r", b"-3\r"),
            SOURCE.replace(b"3\r", b"True\r"),
            SOURCE.replace(b"3\r", b"int('3')\r"),
            SOURCE.replace(b"3\r", b"'0\\nbranch=main'\r"),
            SOURCE.replace(b"PATCH", b"OTHER"),
            b"#" * 65536 + b"\n" + SOURCE,
        ):
            with self.subTest(prefix=contents[:64]):
                self.metadata.write_bytes(contents)
                result = self.cli("bump", self.commit(), "minor", "--write")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.metadata.read_bytes(), contents)

    def test_reject_other_bindings_of_a_version_field(self) -> None:
        """Reject Python bindings that can replace a declared field without a Name store."""
        for binding in (
            "from sys import maxsize as MAJOR",
            "from os import name as DEV",
            "import sys as MINOR",
            "import PATCH.tools",
            "from metadata import *",
            "def MAJOR(): pass",
            "async def PRE_RELEASE(): pass",
            "class MINOR: pass",
            "try: pass\nexcept Exception as PATCH: pass",
            "match 1:\n    case MAJOR: pass",
            "match []:\n    case [*DEV]: pass",
            "match {}:\n    case {**PRE_RELEASE}: pass",
        ):
            source = SOURCE + binding.encode() + b"\n"
            self.metadata.write_bytes(source)
            sha = self.commit()
            for command, args in (("release", ()), ("bump", ("minor", "--write"))):
                with self.subTest(binding=binding, command=command):
                    result = self.cli(command, sha, *args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(self.metadata.read_bytes(), source)

    def test_preserve_unrelated_imports_and_derived_versions(self) -> None:
        """Keep ordinary imports, version expressions, comments and CRLF intact."""
        other = (
            b"from os import name as platform_name\r\n"
            b"import os.path\r\nVERSION = (MAJOR, MINOR, PATCH, PRE_RELEASE)\r\n"
            b"__version__ = '.'.join(map(str, VERSION[:3]))\r\n"
        )
        source = SOURCE.replace(b"MAJOR = 3", b"MAJOR = 3  # major release") + other
        self.metadata.write_bytes(source)
        sha = self.commit()
        selected = self.cli("release", sha)
        self.assertEqual((selected.returncode, selected.stdout), (0, "r3.12.4\n"))
        bumped = self.cli("bump", sha, "minor", "--write")
        self.assertEqual((bumped.returncode, bumped.stdout), (0, "3.13.0\n"))
        self.assertEqual(
            self.metadata.read_bytes(),
            b"MAJOR = 3  # major release\r\nMINOR = 13\r\nPATCH = 0\r\n"
            b"PRE_RELEASE = ''\r\nDEV = ''\r\n" + other,
        )

    def test_dirty_checkout_and_wrong_commit_refuse_writes(self) -> None:
        """Write only against the same clean Git checkout used to read the blob."""
        sha = self.git("rev-parse", "HEAD")
        self.git("config", "status.showUntrackedFiles", "no")
        (self.repository / "other").touch()
        self.assertNotEqual(self.cli("bump", sha, "minor", "--write").returncode, 0)
        self.commit()
        self.assertNotEqual(self.cli("bump", sha, "minor", "--write").returncode, 0)
        self.assertEqual(self.metadata.read_bytes(), SOURCE)

    def test_reject_symbolic_links_in_tree_or_checkout(self) -> None:
        """Reject a linked package directory or version file and leave its destination intact."""
        sha = self.git("rev-parse", "HEAD")
        target = self.repository / "original.py"
        self.metadata.rename(target)
        self.metadata.symlink_to(target)
        self.assertNotEqual(self.cli("bump", sha, "major", "--write").returncode, 0)
        self.assertNotEqual(self.cli("release", self.commit()).returncode, 0)
        self.metadata.unlink()
        target.rename(self.metadata)
        self.metadata.parent.rename(self.repository / "real")
        self.metadata.parent.symlink_to(
            self.repository / "real", target_is_directory=True
        )
        self.assertNotEqual(self.cli("bump", sha, "major", "--write").returncode, 0)
        self.assertNotEqual(self.cli("release", self.commit()).returncode, 0)
        self.assertEqual(
            (self.repository / "real/package_info.py").read_bytes(), SOURCE
        )

    def test_reject_non_commit_and_invalid_package_paths(self) -> None:
        """Restrict metadata lookup to a full commit and validated package components."""
        sha = self.git("rev-parse", "HEAD")
        for ref in (
            "main",
            sha[:8],
            self.git("rev-parse", "HEAD^{tree}"),
            self.git("rev-parse", f"HEAD:{PACKAGE}"),
        ):
            with self.subTest(ref=ref):
                self.assertNotEqual(self.cli("release", ref).returncode, 0)
        for path in (
            "/src/nemo_rl/package_info.py",
            "../nemo_rl/package_info.py",
            "src//nemo_rl/package_info.py",
            "src/nemo_rl/other.py",
            "src/*/package_info.py",
        ):
            with self.subTest(path=path):
                self.assertNotEqual(
                    self.cli("release", sha, package=path).returncode, 0
                )


if __name__ == "__main__":
    unittest.TestProgram()
