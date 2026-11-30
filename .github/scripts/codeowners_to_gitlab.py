#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Mirror GitHub CODEOWNERS onto GitLab's native CODEOWNERS and mirrored groups.

Three commands, all deterministic and side-effect free:

  generate  GITHUB_FILE TEAM_MAP        write the GitLab file to stdout
  check     GITHUB_FILE TEAM_MAP GITLAB_FILE
                                        exit 1 with a diff when the committed GitLab file is stale
  members   TEAM_MAP [--strict]         exit 1 when a GitHub team member is missing from its GitLab group

The enforced GitHub lines become GitLab's unnamed default section, so "last match
wins" stays global exactly as on GitHub. `# suggest:` lines are advisory on GitHub
and are dropped; `--include-suggested` emits them as one optional section instead.
An owner missing from the team map is a hard error: a silently dropped owner would
silently un-enforce a rule.

`members` compares GitHub teams with the direct members of the mapped GitLab
groups (only direct members count as code owners on GitLab). GitHub logins are
mapped through the organization's verified NVIDIA email: the GitLab username is
the local part of that email. By default extra GitLab members are allowed;
`--strict` also reports them.

The GitHub organization is taken from the team mentions in the map
(`@nvidia-nemo/team` -> organization `nvidia-nemo`).
"""

from __future__ import annotations

import argparse
import difflib
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from codeowners_suggestions import parse_codeowners  # noqa: E402

HEADER = "# GENERATED from .github/CODEOWNERS by codeowners_to_gitlab.py -- do not edit by hand.\n"


def gitlab_patterns(pattern: str) -> list[str]:
    """Return the GitLab pattern(s) that own the same files as one GitHub pattern.

    GitLab matches with Ruby ``File.fnmatch(FNM_PATHNAME | FNM_DOTMATCH)`` after
    normalising: no leading ``/`` prepends ``/**/``, a trailing ``/`` appends
    ``**/*``, and ``*`` never crosses ``/``. That equals GitHub's gitignore-style
    matching except in two places handled here:

    - a pattern that may name a directory without a trailing ``/`` (``/src``,
      ``/benchmarks/larp*``) owns the directory's contents on GitHub but not on
      GitLab, so a ``pattern/`` companion line is added;
    - a trailing ``/**`` recurses on GitHub but matches one level on GitLab, so
      it is rewritten to the directory form.
    """
    if pattern.startswith("!") or "[" in pattern or "]" in pattern:
        raise ValueError(f"pattern {pattern!r}: negation and character classes are not CODEOWNERS syntax")
    if pattern == "*" or pattern.endswith(("/", "/*")):
        return [pattern]
    if pattern.endswith("/**"):
        return [pattern[:-2]]
    last = pattern.rsplit("/", 1)[-1]
    if "*" in last or "." not in last:
        return [pattern, pattern + "/"]
    return [pattern]


def _owners(rule: dict) -> list[str]:
    """Owners of one parsed rule, lower-cased, without an inline `# comment`."""
    owners = []
    for owner in rule["owners"]:
        if owner.startswith("#"):
            break
        owners.append(owner.casefold())
    return owners


def translate(github_text: str, team_map: dict[str, str], *, include_suggested: bool = False) -> str:
    """Render the GitLab CODEOWNERS for a GitHub CODEOWNERS text.

    Args:
        github_text: Contents of ``.github/CODEOWNERS``.
        team_map: GitHub mention -> GitLab mention, e.g. ``{"@org/team": "@grp/sub"}``.
        include_suggested: Emit ``# suggest:`` lines as an optional GitLab section.

    Raises:
        ValueError: An owner has no mapping or a pattern is not CODEOWNERS syntax.
    """
    parsed = parse_codeowners(github_text)
    mapping = {github.casefold(): gitlab for github, gitlab in team_map.items()}
    kinds = ["enforced_rules"] + (["suggest_rules"] if include_suggested else [])
    rules = [(kind, rule) for kind in kinds for rule in parsed[kind]]
    unknown = sorted({owner for _, rule in rules for owner in _owners(rule) if owner not in mapping})
    if unknown:
        raise ValueError(f"owners without a GitLab mapping: {' '.join(unknown)}")

    def lines(kind: str) -> list[str]:
        out = []
        for current, rule in rules:
            if current != kind or not _owners(rule):
                continue  # an owner-less line un-owns its files on GitHub; GitLab needs no line for that
            owners = " ".join(mapping[owner] for owner in _owners(rule))
            out += [f"{pattern} {owners}" for pattern in gitlab_patterns(rule["pattern"])]
        return out

    body = [HEADER.rstrip("\n")] + lines("enforced_rules")
    if include_suggested and parsed["suggest_rules"]:
        body += ["", "^[Suggested]"] + lines("suggest_rules")
    return "\n".join(body) + "\n"


def check(github_text: str, team_map: dict[str, str], gitlab_text: str, **options) -> str:
    """Return a unified diff between the committed GitLab file and what it should be ('' when current)."""
    generated = translate(github_text, team_map, **options)
    if generated == gitlab_text:
        return ""
    return "".join(
        difflib.unified_diff(gitlab_text.splitlines(True), generated.splitlines(True), "committed", "generated")
    )


def membership_problems(
    team_map: dict[str, str],
    github_members: Callable[[str], set[str]],
    gitlab_members: Callable[[str], set[str]],
    *,
    strict: bool = False,
) -> list[str]:
    """Compare each GitHub team with its mapped GitLab group.

    Args:
        team_map: GitHub mention -> GitLab mention; only ``@org/team`` entries are teams.
        github_members: Team mention -> GitLab usernames of its members (already identity-mapped).
        gitlab_members: Group mention -> usernames of the group's direct members.
        strict: Also report GitLab members who are not on the GitHub team.

    Returns:
        One line per problem, sorted; empty when the groups satisfy the policy.
    """
    problems = []
    for team, group in sorted(team_map.items()):
        if "/" not in team:
            continue
        expected, actual = github_members(team), gitlab_members(group)
        problems += [f"{group}: missing {user} (on {team})" for user in sorted(expected - actual)]
        if strict:
            problems += [f"{group}: extra {user} (not on {team})" for user in sorted(actual - expected)]
    return problems


def _run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"{command[0]} {command[2] if len(command) > 2 else ''} failed (exit {result.returncode})")
    return result.stdout


def github_team_usernames(team: str) -> set[str]:
    """GitLab usernames for a GitHub team: each member's verified NVIDIA email, local part."""
    organization, slug = team.removeprefix("@").split("/", 1)
    members = json.loads(_run(["gh", "api", "--paginate", f"orgs/{organization}/teams/{slug}/members?per_page=100"]))
    usernames = set()
    for member in members:
        query = '{ user(login: "%s") { organizationVerifiedDomainEmails(login: "%s") } }' % (
            member["login"],
            organization,
        )
        data = json.loads(_run(["gh", "api", "graphql", "-f", f"query={query}"]))
        emails = [e.lower() for e in (data["data"]["user"] or {}).get("organizationVerifiedDomainEmails", [])]
        for email in emails:
            if email.endswith("@nvidia.com"):
                usernames.add(email.split("@", 1)[0])
                break
    return usernames


def gitlab_group_usernames(group: str, hostname: str) -> set[str]:
    """Direct members of a GitLab group, by full path mention."""
    path = group.removeprefix("@").replace("/", "%2F")
    members = json.loads(
        _run(["glab", "api", "--hostname", hostname, "--paginate", f"groups/{path}/members?per_page=100"])
    )
    return {member["username"] for member in members if member.get("state", "active") == "active"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "check"):
        sub = commands.add_parser(name)
        sub.add_argument("github_file", type=Path)
        sub.add_argument("team_map", type=Path)
        if name == "check":
            sub.add_argument("gitlab_file", type=Path)
        sub.add_argument("--include-suggested", action="store_true")
    members = commands.add_parser("members")
    members.add_argument("team_map", type=Path)
    members.add_argument("--gitlab-host", required=True)
    members.add_argument("--strict", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    team_map = json.loads(args.team_map.read_text(encoding="utf-8"))
    if args.command == "members":
        problems = membership_problems(
            team_map,
            github_team_usernames,
            lambda group: gitlab_group_usernames(group, args.gitlab_host),
            strict=args.strict,
        )
        print("\n".join(problems) if problems else "GitLab groups contain every GitHub team member")
        return 1 if problems else 0
    github_text = args.github_file.read_text(encoding="utf-8")
    options = {"include_suggested": args.include_suggested}
    try:
        if args.command == "generate":
            sys.stdout.write(translate(github_text, team_map, **options))
            return 0
        diff = check(github_text, team_map, args.gitlab_file.read_text(encoding="utf-8"), **options)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if diff:
        sys.stdout.write(diff)
        print(f"\n{args.gitlab_file} is stale; regenerate it with the `generate` command", file=sys.stderr)
        return 1
    print(f"{args.gitlab_file} matches {args.github_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
