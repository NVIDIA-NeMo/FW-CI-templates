# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Pin the GitHub-to-GitLab translation, the drift check, and the membership comparison."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeowners_to_gitlab import (
    HEADER,
    _run,
    check,
    github_team_usernames,
    gitlab_group_usernames,
    gitlab_patterns,
    main,
    membership_problems,
    translate,
)

MAP = {"@org/sec": "@grp/sec", "@org/docs": "@grp/docs", "@Org/Maint": "@grp/maint"}
GITHUB = "\n".join(
    [
        "# header comment",
        "* @org/maint",
        ".github/ @org/sec",
        "/pyproject.toml @org/sec # inline note",
        "/benchmarks/larp* @org/sec @org/maint",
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
        for pattern in ("*", "/docs/", "docs/", "/docs/*", "/a/**/b.py", "/pyproject.toml", "README.md", "*.py"):
            with self.subTest(pattern):
                self.assertEqual(gitlab_patterns(pattern), [pattern])

    def test_directory_like_names_get_a_contents_companion(self):
        self.assertEqual(gitlab_patterns("/src"), ["/src", "/src/"])
        self.assertEqual(gitlab_patterns("/benchmarks/larp*"), ["/benchmarks/larp*", "/benchmarks/larp*/"])
        self.assertEqual(gitlab_patterns("docker"), ["docker", "docker/"])
        self.assertEqual(gitlab_patterns("/.github"), ["/.github", "/.github/"], "dot-directories are directories")

    def test_file_like_names_stay_single(self):
        self.assertEqual(gitlab_patterns("/uv.lock"), ["/uv.lock"])
        self.assertEqual(
            gitlab_patterns("/nemo_gym/config/server_metadata.py"), ["/nemo_gym/config/server_metadata.py"]
        )

    def test_inner_slash_anchors_to_the_root_like_github(self):
        self.assertEqual(gitlab_patterns("docs/api/"), ["/docs/api/"])
        self.assertEqual(gitlab_patterns("nemo_gym/cli.py"), ["/nemo_gym/cli.py"])
        self.assertEqual(gitlab_patterns("**/docs/"), ["**/docs/"])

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

    def test_owner_less_line_is_refused_because_gitlab_cannot_un_own(self):
        with self.assertRaisesRegex(ValueError, "lines without owners cannot be mirrored.*docs/generated"):
            translate("* @org/maint\n/docs/generated/\n", MAP)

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
    def test_missing_and_unmapped_members_are_reported_and_extras_only_in_strict_mode(self):
        github = {"@org/sec": ({"Ann", "bob"}, ["cannot map GitHub login ghost (no verified @nvidia.com email)"])}
        gitlab = {"@grp/sec": {"ann", "zed"}}

        def lookup(team):
            return github.get(team, (set(), []))

        problems = membership_problems(MAP, lookup, lambda g: gitlab.get(g, set()))
        self.assertEqual(
            problems,
            [
                "@grp/sec: cannot map GitHub login ghost (no verified @nvidia.com email)",
                "@grp/sec: missing bob (on @org/sec)",
            ],
        )
        strict = membership_problems(MAP, lookup, lambda g: gitlab.get(g, set()), strict=True)
        self.assertIn("@grp/sec: extra zed (not on @org/sec)", strict)

    def test_user_entries_in_the_map_are_not_teams(self):
        calls = []

        def lookup(team):
            calls.append(team)
            return set(), []

        self.assertEqual(membership_problems({"@alice": "@alice_gl", "@org/t": "@g/t"}, lookup, lambda g: set()), [])
        self.assertEqual(calls, ["@org/t"])


class FetcherTests(unittest.TestCase):
    def test_run_flattens_paginated_pages_and_reports_failures(self):
        ok = subprocess.CompletedProcess([], 0, stdout='[{"login": "ann"}]\n[{"login": "bob"}]', stderr="")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=ok):
            self.assertEqual([m["login"] for m in _run(["gh", "api", "x"])], ["ann", "bob"])
        bad = subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 404: Not Found")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "exit 1.*gh api x\nHTTP 404"):
                _run(["gh", "api", "x"])
        with patch("codeowners_to_gitlab.subprocess.run", side_effect=subprocess.TimeoutExpired("gh", 120)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                _run(["gh", "api", "x"])

    def test_github_team_usernames_maps_verified_emails_and_reports_the_rest(self):
        emails = {
            "ann": {"data": {"user": {"organizationVerifiedDomainEmails": ["Ann@NVIDIA.com", "ann@example.com"]}}},
            "bob": {"data": {"user": None}},
            "cat": {"data": {"user": {"organizationVerifiedDomainEmails": []}}},
        }

        def graphql(payload):
            return [emails[json.loads(payload)["variables"]["l"]]]

        with (
            patch("codeowners_to_gitlab._run", return_value=[{"login": "ann"}, {"login": "bob"}, {"login": "cat"}]),
            patch("codeowners_to_gitlab._graphql", side_effect=graphql),
        ):
            usernames, problems = github_team_usernames("@org/sec")
        self.assertEqual(usernames, {"ann"})
        self.assertEqual(
            problems,
            [
                "cannot map GitHub login bob (no verified @nvidia.com email)",
                "cannot map GitHub login cat (no verified @nvidia.com email)",
            ],
        )

    def test_gitlab_group_usernames_uses_direct_members_only(self):
        members = [{"username": "ann", "state": "active"}, {"username": "old", "state": "blocked"}]
        with patch("codeowners_to_gitlab._run", return_value=members) as run:
            self.assertEqual(gitlab_group_usernames("@dl/nemo/gym-core", "gitlab.example"), {"ann"})
        self.assertIn("groups/dl%2Fnemo%2Fgym-core/members?per_page=100", run.call_args.args[0])


class CliTests(unittest.TestCase):
    def run_cli(self, *argv) -> tuple[int, str]:
        with patch("sys.stdout") as out, patch("sys.stderr"):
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
            self.assertEqual(
                self.run_cli("check", str(root / "github"), str(root / "map.json"), str(root / "gitlab"))[0], 1
            )
            (root / "github").write_text("/x @org/unknown\n")
            self.assertEqual(self.run_cli("generate", str(root / "github"), str(root / "map.json"))[0], 2)
            self.assertEqual(self.run_cli("generate", str(root / "absent"), str(root / "map.json"))[0], 2)

    def test_members_cli_reports_problems_and_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            team_map = Path(directory) / "map.json"
            team_map.write_text(json.dumps({"@org/sec": "@grp/sec"}))
            with (
                patch("codeowners_to_gitlab.github_team_usernames", return_value=({"ann", "bob"}, [])),
                patch("codeowners_to_gitlab.gitlab_group_usernames", return_value={"ann", "zed"}) as groups,
            ):
                code, out = self.run_cli("members", str(team_map), "--gitlab-host", "gitlab.example")
                self.assertEqual((code, out.strip()), (1, "@grp/sec: missing bob (on @org/sec)"))
                self.assertEqual(groups.call_args.args, ("@grp/sec", "gitlab.example"))
                code, out = self.run_cli("members", str(team_map), "--gitlab-host", "gitlab.example", "--strict")
                self.assertIn("extra zed", out)
            with (
                patch("codeowners_to_gitlab.github_team_usernames", return_value=({"ann"}, [])),
                patch("codeowners_to_gitlab.gitlab_group_usernames", return_value={"ann"}),
            ):
                self.assertEqual(self.run_cli("members", str(team_map), "--gitlab-host", "h")[0], 0)
            with patch("codeowners_to_gitlab.github_team_usernames", side_effect=RuntimeError("gh failed")):
                self.assertEqual(self.run_cli("members", str(team_map), "--gitlab-host", "h")[0], 2)


if __name__ == "__main__":
    unittest.main()
