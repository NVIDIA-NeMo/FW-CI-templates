# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Translate GitHub CODEOWNERS into GitLab's native file and compare mirrored groups."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeowners_to_gitlab import HEADER, check, gitlab_patterns, main, membership_problems, translate

MAP = {"@org/sec": "@grp/sec", "@org/docs": "@grp/docs", "@Org/Maint": "@grp/maint"}
GITHUB = "\n".join(
    [
        "# header comment",
        "* @org/maint",
        ".github/ @org/sec",
        "/pyproject.toml @org/sec # inline note",
        "/benchmarks/larp* @org/sec @org/maint",
        "/docs/generated/",
        "# suggest: /docs/ @org/docs",
    ]
)
EXPECTED = (
    HEADER
    + "\n".join(
        [
            "* @grp/maint",
            ".github/ @grp/sec",
            "/pyproject.toml @grp/sec",
            "/benchmarks/larp* @grp/sec @grp/maint",
            "/benchmarks/larp*/ @grp/sec @grp/maint",
        ]
    )
    + "\n"
)


class PatternTests(unittest.TestCase):
    def test_identical_forms_pass_through(self):
        for pattern in ("*", "/docs/", "docs/", "/docs/*", "/a/**/b.py", "/pyproject.toml", "README.md"):
            with self.subTest(pattern):
                self.assertEqual(gitlab_patterns(pattern), [pattern])

    def test_directory_like_names_get_a_contents_companion(self):
        self.assertEqual(gitlab_patterns("/src"), ["/src", "/src/"])
        self.assertEqual(gitlab_patterns("/benchmarks/larp*"), ["/benchmarks/larp*", "/benchmarks/larp*/"])
        self.assertEqual(gitlab_patterns("docker"), ["docker", "docker/"])

    def test_file_like_names_stay_single(self):
        self.assertEqual(gitlab_patterns("/uv.lock"), ["/uv.lock"])
        self.assertEqual(
            gitlab_patterns("/nemo_gym/config/server_metadata.py"), ["/nemo_gym/config/server_metadata.py"]
        )

    def test_trailing_globstar_becomes_directory_form(self):
        self.assertEqual(gitlab_patterns("/docs/**"), ["/docs/"])

    def test_non_codeowners_syntax_is_rejected(self):
        for pattern in ("!secret", "/src/[ab].py"):
            with self.subTest(pattern), self.assertRaises(ValueError):
                gitlab_patterns(pattern)


class TranslateTests(unittest.TestCase):
    def test_enforced_lines_form_one_default_section(self):
        self.assertEqual(translate(GITHUB, MAP), EXPECTED)

    def test_owner_mapping_is_case_insensitive_and_strips_inline_comments(self):
        out = translate("/x @ORG/SEC # note", {"@org/sec": "@grp/sec"})
        self.assertIn("/x @grp/sec\n/x/ @grp/sec\n", out)
        self.assertNotIn("#", out.replace(HEADER, ""))

    def test_unmapped_owner_is_refused(self):
        with self.assertRaisesRegex(ValueError, "owners without a GitLab mapping: @org/unknown"):
            translate("/x @org/unknown", MAP)

    def test_suggested_lines_are_dropped_unless_requested(self):
        self.assertNotIn("@grp/docs", translate(GITHUB, MAP))
        out = translate(GITHUB, MAP, include_suggested=True)
        self.assertIn("\n^[Suggested]\n/docs/ @grp/docs\n", out)

    def test_suggested_owners_are_not_required_to_map_when_dropped(self):
        self.assertIn("/x @grp/sec", translate("/x @org/sec\n# suggest: /y @org/nobody", {"@org/sec": "@grp/sec"}))

    def test_check_reports_drift_and_accepts_current_file(self):
        self.assertEqual(check(GITHUB, MAP, EXPECTED), "")
        diff = check(GITHUB, MAP, EXPECTED.replace("@grp/sec @grp/maint", "@grp/sec"))
        self.assertIn("+/benchmarks/larp* @grp/sec @grp/maint", diff)


class MembershipTests(unittest.TestCase):
    def test_missing_members_are_reported_and_extras_only_in_strict_mode(self):
        github = {"@org/sec": {"ann", "bob"}, "@org/docs": {"dan"}}
        gitlab = {"@grp/sec": {"ann", "zed"}, "@grp/docs": {"dan"}}
        problems = membership_problems(
            MAP, lambda t: github.get(t, set()), lambda g: gitlab.get(g, set()), strict=False
        )
        self.assertEqual(problems, ["@grp/sec: missing bob (on @org/sec)"])
        strict = membership_problems(MAP, lambda t: github.get(t, set()), lambda g: gitlab.get(g, set()), strict=True)
        self.assertIn("@grp/sec: extra zed (not on @org/sec)", strict)

    def test_user_entries_in_the_map_are_not_teams(self):
        problems = membership_problems({"@alice": "@alice_gl"}, lambda t: set(), lambda g: set())
        self.assertEqual(problems, [])


class CliTests(unittest.TestCase):
    def run_cli(self, *argv) -> tuple[int, str]:
        with patch("sys.stdout") as out:
            code = main(list(argv))
        return code, "".join(call.args[0] for call in out.write.call_args_list)

    def test_generate_check_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "github").write_text(GITHUB)
            (root / "map.json").write_text(json.dumps(MAP))
            code, out = self.run_cli("generate", str(root / "github"), str(root / "map.json"))
            self.assertEqual((code, out), (0, EXPECTED))
            (root / "gitlab").write_text(EXPECTED)
            self.assertEqual(
                self.run_cli("check", str(root / "github"), str(root / "map.json"), str(root / "gitlab"))[0], 0
            )
            (root / "gitlab").write_text("stale\n")
            with patch("sys.stderr"):
                self.assertEqual(
                    self.run_cli("check", str(root / "github"), str(root / "map.json"), str(root / "gitlab"))[0], 1
                )
            (root / "github").write_text("/x @org/unknown\n")
            with patch("sys.stderr"):
                self.assertEqual(self.run_cli("generate", str(root / "github"), str(root / "map.json"))[0], 2)


if __name__ == "__main__":
    unittest.main()
