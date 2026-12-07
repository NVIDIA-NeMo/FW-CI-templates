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
    verified_username,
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
    + "\n"
    + "\n".join(
        [
            "* @grp/maint",
            ".github/ @grp/sec",
            "/pyproject.toml @grp/sec",
            "/pyproject.toml/ @grp/sec",
            "/benchmarks/larp* @grp/sec @grp/maint",
            "/benchmarks/larp*/ @grp/sec @grp/maint",
        ]
    )
    + "\n"
)


class PatternTests(unittest.TestCase):
    def setUp(self):
        verified_username.cache_clear()

    def test_glob_terminated_forms_pass_through(self):
        for pattern in ("*", "/docs/", "docs/", "/docs/*", "**/docs/"):
            with self.subTest(pattern):
                self.assertEqual(gitlab_patterns(pattern), [pattern])

    def test_every_other_pattern_gets_a_contents_companion(self):
        for pattern in ("/src", "/benchmarks/larp*", "docker", "/.github", "/conf.d", "/uv.lock", "README.md", "*.py"):
            with self.subTest(pattern):
                self.assertEqual(gitlab_patterns(pattern), [pattern, pattern + "/"])

    def test_inner_slash_anchors_to_the_root_like_github(self):
        self.assertEqual(gitlab_patterns("docs/api/"), ["/docs/api/"])
        self.assertEqual(gitlab_patterns("nemo_gym/cli.py"), ["/nemo_gym/cli.py", "/nemo_gym/cli.py/"])
        self.assertEqual(gitlab_patterns("**/docs/"), ["**/docs/"], "a complete **/ component stays unanchored")
        self.assertEqual(gitlab_patterns("**foo/bar/"), ["/**foo/bar/"], "a bare ** glob is an ordinary component")
        self.assertEqual(gitlab_patterns("***foo/bar"), ["/***foo/bar", "/***foo/bar/"])

    def test_trailing_globstar_becomes_directory_form(self):
        self.assertEqual(gitlab_patterns("/docs/**"), ["/docs/"])

    def test_terminal_directory_globstar_requires_a_directory(self):
        self.assertEqual(gitlab_patterns("**/"), ["*/"])
        self.assertEqual(gitlab_patterns("docs/**/"), ["/docs/*/"])
        self.assertEqual(gitlab_patterns("/docs/**/"), ["/docs/*/"])
        self.assertEqual(gitlab_patterns("docs/**/leaf/"), ["/docs/**/leaf/"], "interior globstars are untouched")

    def test_non_codeowners_syntax_is_rejected(self):
        for pattern in ("!secret", "/src/[ab].py", "/", "//"):
            with self.subTest(pattern), self.assertRaises(ValueError):
                gitlab_patterns(pattern)


class TranslateTests(unittest.TestCase):
    def test_enforced_lines_form_one_default_section(self):
        self.assertEqual(translate(GITHUB, MAP), EXPECTED)

    def test_owner_mapping_is_case_insensitive_and_strips_inline_comments(self):
        out = translate("/x @ORG/SEC # note", {"@org/sec": "@grp/sec"})
        self.assertIn("/x @grp/sec\n/x/ @grp/sec\n", out)
        self.assertNotIn("#", out.replace(HEADER, ""))

    def test_malformed_map_values_are_refused_before_anything_is_rendered(self):
        for value in ("", "# comment", "@grp/sec\n* @grp/maint", "grp/sec", "@grp sec", "@grp/", "@grp/maint\n"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "single @user or @group/path mentions"):
                translate("/secret/ @org/sec", {"@org/sec": value})
        self.assertIn("/secret/ @grp/sub.group-1", translate("/secret/ @org/sec", {"@org/sec": "@grp/sub.group-1"}))
        with self.assertRaises(ValueError):
            translate("/secret/ @org/sec", {"@org/sec\n": "@grp/sec"})

    def test_case_aliases_in_the_map_must_agree(self):
        for team_map in (
            {"@Org/Team": "@grp/one", "@org/team": "@grp/two"},
            {"@org/team": "@grp/two", "@Org/Team": "@grp/one"},
        ):
            with self.subTest(team_map=team_map), self.assertRaisesRegex(ValueError, "differ only by case"):
                translate("/secret/ @ORG/TEAM", team_map)
        same = translate("/secret/ @ORG/TEAM", {"@Org/Team": "@grp/one", "@org/team": "@GRP/one"})
        self.assertIn("/secret/ @grp/one", same.lower(), "aliases naming the same group are allowed")

    def test_known_service_account_maps_without_a_consumer_entry(self):
        for owner in ("@svcnvidia-nemo-ci", "@SVCNVIDIA-NEMO-CI"):
            with self.subTest(owner=owner):
                out = translate(f"/agents/ @org/sec {owner}", MAP)
                self.assertEqual(out, HEADER + "\n/agents/ @grp/sec @svcnvidia-nemo\n")

    def test_consumer_mapping_overrides_the_service_account_default(self):
        for owner in ("@svcnvidia-nemo-ci", "@SVCNVIDIA-NEMO-CI"):
            with self.subTest(owner=owner):
                out = translate("/agents/ @svcnvidia-nemo-ci", {owner: "@local-ci"})
                self.assertEqual(out, HEADER + "\n/agents/ @local-ci\n")

    def test_service_account_alias_preserves_suggested_rule_policy(self):
        text = "/agents/ @org/sec\n# suggest: /docs/ @svcnvidia-nemo-ci"
        self.assertEqual(translate(text, MAP), HEADER + "\n/agents/ @grp/sec\n")
        self.assertIn("^[Suggested]\n/docs/ @svcnvidia-nemo\n", translate(text, MAP, include_suggested=True))

    def test_other_service_accounts_and_teams_still_require_mapping(self):
        for owner in ("@unknown-ci", "@svcnvidia-nemo-ci-other", "@svcnvidia-nemo-ci/team", "@org/unknown"):
            with self.subTest(owner=owner), self.assertRaisesRegex(ValueError, "owners without a GitLab mapping"):
                translate(f"/agents/ @svcnvidia-nemo-ci {owner}", MAP)

    def test_service_account_alias_does_not_hide_malformed_maps(self):
        with self.assertRaisesRegex(ValueError, "single @user or @group/path mentions"):
            translate("/agents/ @svcnvidia-nemo-ci", {"@svcnvidia-nemo-ci": ""})
        with self.assertRaisesRegex(ValueError, "differ only by case"):
            translate(
                "/agents/ @svcnvidia-nemo-ci",
                {"@svcnvidia-nemo-ci": "@one", "@SVCNVIDIA-NEMO-CI": "@two"},
            )

    def test_check_detects_the_missing_service_account_owner(self):
        text = "/agents/ @org/sec @svcnvidia-nemo-ci"
        expected = HEADER + "\n/agents/ @grp/sec @svcnvidia-nemo\n"
        self.assertEqual(check(text, MAP, expected), "")
        self.assertIn("+/agents/ @grp/sec @svcnvidia-nemo", check(text, MAP, expected.replace(" @svcnvidia-nemo", "")))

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

    def test_included_suggested_owners_must_map_and_empty_section_is_omitted(self):
        with self.assertRaisesRegex(ValueError, "owners without a GitLab mapping: @org/nobody"):
            translate("/x @org/sec\n# suggest: /y @org/nobody", {"@org/sec": "@grp/sec"}, include_suggested=True)
        out = translate("/x @org/sec\n", {"@org/sec": "@grp/sec"}, include_suggested=True)
        self.assertEqual(out, HEADER + "\n/x @grp/sec\n/x/ @grp/sec\n")

    def test_check_reports_drift_and_accepts_current_file(self):
        self.assertEqual(check(GITHUB, MAP, EXPECTED), "")
        diff = check(GITHUB, MAP, EXPECTED.replace("@grp/sec @grp/maint", "@grp/sec"))
        self.assertIn("+/benchmarks/larp* @grp/sec @grp/maint", diff)


class MembershipTests(unittest.TestCase):
    def test_missing_unmapped_and_ineligible_members_are_reported(self):
        github = {"@org/sec": ({"Ann", "bob"}, ["cannot map GitHub login ghost (no verified @nvidia.com email)"])}
        gitlab = {"@grp/sec": ({"ANN", "zed"}, ["rep has access level 20 (below Developer)"])}
        problems = membership_problems(MAP, lambda t: github.get(t, (set(), [])), lambda g: gitlab.get(g, (set(), [])))
        self.assertEqual(
            problems,
            [
                "@grp/sec: rep has access level 20 (below Developer)",
                "@grp/sec: cannot map GitHub login ghost (no verified @nvidia.com email) (on @org/sec)",
                "@grp/sec: missing bob (on @org/sec)",
            ],
        )

    def test_strict_mode_unions_every_team_mapped_to_one_group(self):
        team_map = {"@org/a": "@grp/shared", "@org/b": "@GRP/shared"}
        github = {"@org/a": ({"ann"}, []), "@org/b": ({"bob"}, [])}
        gitlab = {"@grp/shared": ({"ann", "bob", "zed"}, [])}
        strict = membership_problems(team_map, github.__getitem__, gitlab.__getitem__, strict=True)
        self.assertEqual(strict, ["@grp/shared: extra zed (on none of @org/a @org/b)"])
        self.assertEqual(membership_problems(team_map, github.__getitem__, gitlab.__getitem__), [])
        gitlab = {"@grp/shared": ({"ann"}, [])}
        self.assertEqual(
            membership_problems(team_map, github.__getitem__, gitlab.__getitem__),
            ["@grp/shared: missing bob (on @org/b)"],
        )

    def test_user_entries_in_the_map_are_not_teams(self):
        calls = []

        def lookup(team):
            calls.append(team)
            return set(), []

        self.assertEqual(
            membership_problems({"@alice": "@alice_gl", "@org/t": "@g/t"}, lookup, lambda g: (set(), [])), []
        )
        self.assertEqual(calls, ["@org/t"])


class FetcherTests(unittest.TestCase):
    def setUp(self):
        verified_username.cache_clear()

    def test_run_flattens_paginated_pages_forwards_input_and_reports_failures(self):
        ok = subprocess.CompletedProcess([], 0, stdout='[{"login": "ann"}]\n[{"login": "bob"}]', stderr="")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=ok) as run:
            self.assertEqual([m["login"] for m in _run(["gh", "api", "x"], input="{}")], ["ann", "bob"])
        self.assertEqual(run.call_args.kwargs["input"], "{}")
        bad = subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 404: Not Found")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "exit 1.*gh api x\nHTTP 404"):
                _run(["gh", "api", "x"])
        with patch("codeowners_to_gitlab.subprocess.run", side_effect=subprocess.TimeoutExpired("gh", 120)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                _run(["gh", "api", "x"])
        one = subprocess.CompletedProcess([], 0, stdout='{"data": {"user": null}}\n', stderr="")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=one):
            self.assertEqual(_run(["gh", "api", "graphql"]), [{"data": {"user": None}}])
        empty = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with patch("codeowners_to_gitlab.subprocess.run", return_value=empty):
            self.assertEqual(_run(["gh", "api", "x"]), [])
        for stdout, message in (('[{"login": ', "invalid JSON"), ("[1, 2]", "unexpected payload shape")):
            broken = subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")
            with patch("codeowners_to_gitlab.subprocess.run", return_value=broken):
                with self.assertRaisesRegex(RuntimeError, message):
                    _run(["gh", "api", "x"])

    def test_github_team_usernames_maps_verified_emails_once_and_reports_the_rest(self):
        emails = {
            "ann": {"data": {"user": {"organizationVerifiedDomainEmails": ["Ann@NVIDIA.com", "ann@example.com"]}}},
            "bob": {"data": {"user": None}},
            "cat": {"data": {"user": {"organizationVerifiedDomainEmails": []}}},
            "dan": {"data": {"user": {"organizationVerifiedDomainEmails": ["alias@nvidia.com", "dan@nvidia.com"]}}},
            "eve": {"data": {"user": {"organizationVerifiedDomainEmails": ["Eve@nvidia.com", "eve@NVIDIA.com"]}}},
        }

        def fake_run(command, *, input=None):
            if command[2] == "graphql":
                return [emails[json.loads(input)["variables"]["l"]]]
            return [{"login": "ann"}, {"login": "bob"}, {"login": "cat"}, {"login": "dan"}, {"login": "eve"}]

        with patch("codeowners_to_gitlab._run", side_effect=fake_run) as run:
            usernames, problems = github_team_usernames("@org/sec")
            github_team_usernames("@org/other")
        self.assertEqual(usernames, {"ann", "eve"}, "case-only duplicates are one identity")
        self.assertEqual(
            problems,
            [
                "cannot map GitHub login bob (no verified @nvidia.com email)",
                "cannot map GitHub login cat (no verified @nvidia.com email)",
                "cannot map GitHub login dan (several verified @nvidia.com emails: alias dan)",
            ],
        )
        graphql_calls = [c for c in run.call_args_list if c.args[0][2] == "graphql"]
        self.assertEqual(len(graphql_calls), 5, "each login is resolved once across teams")

    def test_gitlab_group_usernames_keeps_active_developers_and_reports_the_rest(self):
        members = [
            {"username": "ann", "state": "active", "access_level": 30},
            {"username": "old", "state": "blocked", "access_level": 40},
            {"username": "rep", "state": "active", "access_level": 20},
        ]
        with patch("codeowners_to_gitlab._run", return_value=members) as run:
            usernames, problems = gitlab_group_usernames("@dl/nemo/gym-core", "gitlab.example")
        self.assertEqual((usernames, problems), ({"ann"}, ["rep has access level 20 (below Developer)"]))
        self.assertEqual(run.call_args.args[0][2:4], ["--hostname", "gitlab.example"])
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
            code, out = self.run_cli("generate", str(root / "github"), str(root / "map.json"), "--include-suggested")
            self.assertIn("^[Suggested]", out)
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
            (root / "map.json").write_text("[1, 2]")
            self.assertEqual(self.run_cli("generate", str(root / "github"), str(root / "map.json"))[0], 2)
            (root / "github").write_text(GITHUB)
            (root / "map.json").write_text(json.dumps({**MAP, "@org/sec": ""}))
            code, out = self.run_cli("generate", str(root / "github"), str(root / "map.json"))
            self.assertEqual((code, out), (2, ""), "no partial output for a malformed map")
            for dup in (
                '{"@org/sec": "@grp/sec", "@org/sec": "@grp/other"}',
                '{"@org/sec": "@grp/other", "@org/sec": "@grp/sec"}',
            ):
                (root / "map.json").write_text(dup)
                code, out = self.run_cli("generate", str(root / "github"), str(root / "map.json"))
                self.assertEqual((code, out), (2, ""), "a repeated JSON key is ambiguous")
                (root / "gitlab").write_text(EXPECTED)
                self.assertEqual(
                    self.run_cli("check", str(root / "github"), str(root / "map.json"), str(root / "gitlab"))[0], 2
                )
                with patch("codeowners_to_gitlab.github_team_usernames") as teams:
                    self.assertEqual(self.run_cli("members", str(root / "map.json"), "--gitlab-host", "h")[0], 2)
                teams.assert_not_called()

    def test_generate_and_check_use_the_service_account_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            github, team_map, gitlab = (root / name for name in ("github", "map.json", "gitlab"))
            github.write_text("/agents/ @org/sec @svcnvidia-nemo-ci\n")
            team_map.write_text(json.dumps(MAP))
            expected = HEADER + "\n/agents/ @grp/sec @svcnvidia-nemo\n"
            self.assertEqual(self.run_cli("generate", str(github), str(team_map)), (0, expected))
            gitlab.write_text(expected)
            self.assertEqual(self.run_cli("check", str(github), str(team_map), str(gitlab))[0], 0)
            gitlab.write_text(expected.replace(" @svcnvidia-nemo", ""))
            self.assertEqual(self.run_cli("check", str(github), str(team_map), str(gitlab))[0], 1)

    def test_members_cli_reports_problems_and_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            team_map = Path(directory) / "map.json"
            team_map.write_text(json.dumps({"@org/sec": "@grp/sec"}))
            with (
                patch("codeowners_to_gitlab.github_team_usernames", return_value=({"ann", "bob"}, [])),
                patch("codeowners_to_gitlab.gitlab_group_usernames", return_value=({"ann", "zed"}, [])) as groups,
            ):
                code, out = self.run_cli("members", str(team_map), "--gitlab-host", "gitlab.example")
                self.assertEqual((code, out.strip()), (1, "@grp/sec: missing bob (on @org/sec)"))
                self.assertEqual(groups.call_args.args, ("@grp/sec", "gitlab.example"))
                code, out = self.run_cli("members", str(team_map), "--gitlab-host", "gitlab.example", "--strict")
                self.assertIn("extra zed", out)
            with (
                patch("codeowners_to_gitlab.github_team_usernames", return_value=({"ann"}, [])),
                patch("codeowners_to_gitlab.gitlab_group_usernames", return_value=({"ann"}, [])),
            ):
                self.assertEqual(self.run_cli("members", str(team_map), "--gitlab-host", "h")[0], 0)
            with patch("codeowners_to_gitlab.github_team_usernames", side_effect=RuntimeError("gh failed")):
                self.assertEqual(self.run_cli("members", str(team_map), "--gitlab-host", "h")[0], 2)


if __name__ == "__main__":
    unittest.main()
