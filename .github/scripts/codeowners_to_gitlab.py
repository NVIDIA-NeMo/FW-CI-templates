#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Mirror GitHub CODEOWNERS onto GitLab's native CODEOWNERS and mirrored groups.

Three commands, all deterministic and side-effect free:

  generate  GITHUB_FILE TEAM_MAP        write the GitLab file to stdout
  check     GITHUB_FILE TEAM_MAP GITLAB_FILE
                                        exit 1 with a diff when the committed GitLab file is stale
  members   TEAM_MAP --gitlab-host HOST [--strict]
                                        exit 1 when a GitHub team member is missing from its GitLab group

The enforced GitHub lines become GitLab's unnamed default section, so "last match
wins" stays global exactly as on GitHub. `# suggest:` lines are advisory on GitHub
and are dropped; `--include-suggested` emits them as one optional section instead.
Anything that cannot be mirrored faithfully is an error, never a silent drop: an
owner missing from the team map or known service-account aliases, an owner-less
line (GitLab cannot un-own a path that an earlier line owns), or non-CODEOWNERS syntax.

`members` compares GitHub teams with the direct members of the mapped GitLab
groups (only direct members with Developer access or higher count as code owners
on GitLab). GitHub logins map through the organization's verified NVIDIA email:
the GitLab username is the local part of that email. A member without such an
email, or a GitLab member below Developer, is reported, not skipped. Extra GitLab
members are allowed unless `--strict` is given.
"""

from __future__ import annotations

import argparse
import difflib
import functools
import json
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from codeowners_suggestions import parse_codeowners  # noqa: E402

HEADER = "# GENERATED from .github/CODEOWNERS by codeowners_to_gitlab.py -- do not edit by hand."
EMAIL_DOMAIN = "@nvidia.com"
DEVELOPER = 30
# The NVIDIA CI service uses different account names on GitHub and GitLab.
# Consumer mappings may override this default for their GitLab installation.
SERVICE_ACCOUNT_ALIASES = {"@svcnvidia-nemo-ci": "@svcnvidia-nemo"}
Members = tuple[set[str], list[str]]  # usernames, problems
MENTION = re.compile(r"^@[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$")  # @user or @group/sub/group


def gitlab_patterns(pattern: str) -> list[str]:
    """Return the GitLab pattern(s) that own the same files as one GitHub pattern.

    GitLab matches with Ruby ``File.fnmatch(FNM_PATHNAME | FNM_DOTMATCH)`` after
    normalising: no leading ``/`` prepends ``/**/``, a trailing ``/`` appends
    ``**/*``, and ``*`` never crosses ``/``. That equals GitHub's gitignore-style
    matching except where handled here:

    - a pattern with a slash inside is anchored to the root on GitHub but not on
      GitLab, so a leading ``/`` is added unless it already starts with ``/`` or
      with a complete ``**/`` component;
    - a pattern without a trailing ``/`` may name a directory (``/src``,
      ``/conf.d``, ``/benchmarks/larp*``), whose contents GitHub owns and GitLab
      does not, so a ``pattern/`` companion line is always added. For a real file
      the companion matches nothing and is harmless;
    - a trailing ``/**`` recurses on GitHub but matches one level on GitLab, so
      it is rewritten to the directory form;
    - a terminal ``**/`` names "one or more directories below" on GitHub, while
      GitLab's expansion could consume zero, so it becomes ``*/``.
    """
    if pattern.startswith("!") or "[" in pattern or "]" in pattern:
        raise ValueError(f"pattern {pattern!r}: negation and character classes are not CODEOWNERS syntax")
    if not pattern.strip("/"):
        raise ValueError(f"pattern {pattern!r} matches nothing on GitHub but everything on GitLab")
    if "/" in pattern.rstrip("/") and not pattern.startswith(("/", "**/")):
        pattern = "/" + pattern
    if pattern == "**/":
        pattern = "*/"  # any directory: GitLab's "**/" + "**/*" could consume zero directories
    elif pattern.endswith("/**/"):
        pattern = pattern[:-4] + "/*/"  # one or more directories below, never the direct children
    if pattern == "*" or pattern.endswith(("/", "/*")):
        return [pattern]
    if pattern.endswith("/**"):
        return [pattern[:-2]]
    return [pattern, pattern + "/"]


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
        ValueError: An owner has no mapping, a line has no owners, or a pattern
            is not CODEOWNERS syntax.
    """
    validate_team_map(team_map)
    parsed = parse_codeowners(github_text)
    mapping = {**SERVICE_ACCOUNT_ALIASES, **{github.casefold(): gitlab for github, gitlab in team_map.items()}}
    kinds = ["enforced_rules"] + (["suggest_rules"] if include_suggested else [])
    rules = [(kind, rule, _owners(rule)) for kind in kinds for rule in parsed[kind]]
    unowned = [rule["pattern"] for _, rule, owners in rules if not owners]
    if unowned:
        raise ValueError(f"lines without owners cannot be mirrored (GitLab cannot un-own a path): {' '.join(unowned)}")
    unknown = sorted({owner for _, _, owners in rules for owner in owners if owner not in mapping})
    if unknown:
        raise ValueError(f"owners without a GitLab mapping: {' '.join(unknown)}")

    def lines(kind: str) -> list[str]:
        return [
            f"{pattern} {' '.join(mapping[owner] for owner in owners)}"
            for current, rule, owners in rules
            if current == kind
            for pattern in gitlab_patterns(rule["pattern"])
        ]

    body = [HEADER] + lines("enforced_rules")
    if include_suggested and parsed["suggest_rules"]:
        body += ["", "^[Suggested]"] + lines("suggest_rules")
    return "\n".join(body) + "\n"


def check(github_text: str, team_map: dict[str, str], gitlab_text: str, *, include_suggested: bool = False) -> str:
    """Return a unified diff between the committed GitLab file and what it should be ('' when current)."""
    generated = translate(github_text, team_map, include_suggested=include_suggested)
    if generated == gitlab_text:
        return ""
    return "".join(
        difflib.unified_diff(gitlab_text.splitlines(True), generated.splitlines(True), "committed", "generated")
    )


def membership_problems(
    team_map: dict[str, str],
    github_members: Callable[[str], Members],
    gitlab_members: Callable[[str], Members],
    *,
    strict: bool = False,
) -> list[str]:
    """Compare the GitHub teams mapped to each GitLab group with that group's eligible members.

    Args:
        team_map: GitHub mention -> GitLab mention; only ``@org/team`` entries are teams.
        github_members: Team mention -> (GitLab usernames of its members, problems
            for members that could not be mapped).
        gitlab_members: Group mention -> (usernames of eligible direct members,
            problems for members that cannot approve).
        strict: Also report GitLab members who are on none of the mapped teams.

    Returns:
        One line per problem, grouped by GitLab group; empty when the groups satisfy the policy.
    """
    teams_by_group: dict[str, list[str]] = defaultdict(list)  # keyed by the group's first spelling
    spelling: dict[str, str] = {}
    for team, group in sorted(team_map.items()):
        if "/" in team:
            teams_by_group[spelling.setdefault(group.casefold(), group)].append(team)
    problems = []
    for group, teams in sorted(teams_by_group.items()):
        actual, group_problems = gitlab_members(group)
        actual = {user.casefold() for user in actual}
        problems += [f"{group}: {problem}" for problem in group_problems]
        expected: dict[str, str] = {}
        for team in teams:
            usernames, unmapped = github_members(team)
            problems += [f"{group}: {problem} (on {team})" for problem in unmapped]
            expected.update({user.casefold(): team for user in usernames})
        problems += [f"{group}: missing {user} (on {expected[user]})" for user in sorted(set(expected) - actual)]
        if strict:
            problems += [
                f"{group}: extra {user} (on none of {' '.join(teams)})" for user in sorted(actual - set(expected))
            ]
    return problems


def _run(command: list[str], *, input: str | None = None) -> list:
    """Run a provider CLI and decode its JSON output, flattening paginated pages."""
    try:
        result = subprocess.run(command, input=input, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"timed out: {' '.join(command)}") from None
    if result.returncode:
        raise RuntimeError(f"failed (exit {result.returncode}): {' '.join(command)}\n{result.stderr.strip()}")
    decoder, remaining, pages = json.JSONDecoder(), result.stdout.strip(), []
    try:
        while remaining:
            value, offset = decoder.raw_decode(remaining)
            pages.append(value)
            remaining = remaining[offset:].lstrip()
    except ValueError:
        raise RuntimeError(f"invalid JSON from: {' '.join(command)}") from None
    items = [item for page in pages for item in (page if isinstance(page, list) else [page])]
    if not all(isinstance(item, dict) for item in items):
        raise RuntimeError(f"unexpected payload shape from: {' '.join(command)}")
    return items


@functools.cache
def verified_username(login: str, organization: str) -> tuple[str, str]:
    """(GitLab username, problem) for one GitHub login via the organization's verified NVIDIA emails.

    Exactly one distinct NVIDIA local part maps; none or several is a reported problem.
    """
    query = "query($l:String!,$o:String!){user(login:$l){organizationVerifiedDomainEmails(login:$o)}}"
    payload = json.dumps({"query": query, "variables": {"l": login, "o": organization}})
    (data,) = _run(["gh", "api", "graphql", "--input", "-"], input=payload)
    emails = ((data.get("data") or {}).get("user") or {}).get("organizationVerifiedDomainEmails") or []
    local_parts = sorted({e.lower().split("@", 1)[0] for e in emails if e.lower().endswith(EMAIL_DOMAIN)})
    if len(local_parts) == 1:
        return local_parts[0], ""
    if not local_parts:
        return "", f"cannot map GitHub login {login} (no verified {EMAIL_DOMAIN} email)"
    return "", f"cannot map GitHub login {login} (several verified {EMAIL_DOMAIN} emails: {' '.join(local_parts)})"


def github_team_usernames(team: str) -> Members:
    """GitLab usernames for a GitHub team, plus a problem per member without a verified NVIDIA email."""
    organization, slug = team.removeprefix("@").split("/", 1)
    members = _run(["gh", "api", "--paginate", f"orgs/{organization}/teams/{slug}/members?per_page=100"])
    usernames, problems = set(), []
    for member in members:
        login = member.get("login")
        if not isinstance(login, str):
            raise RuntimeError(f"GitHub team member without a login in {team}: {member!r}")
        username, problem = verified_username(login, organization)
        if username:
            usernames.add(username)
        else:
            problems.append(problem)
    return usernames, problems


def gitlab_group_usernames(group: str, hostname: str) -> Members:
    """Eligible direct members of a GitLab group (active, Developer or higher), plus a problem per ineligible one."""
    path = group.removeprefix("@").replace("/", "%2F")
    members = _run(["glab", "api", "--hostname", hostname, "--paginate", f"groups/{path}/members?per_page=100"])
    usernames, problems = set(), []
    for member in members:
        username = member.get("username")
        if not isinstance(username, str):
            raise RuntimeError(f"GitLab group member without a username in {group}: {member!r}")
        if member.get("state", "active") != "active":
            continue
        if member.get("access_level", 0) >= DEVELOPER:
            usernames.add(username)
        else:
            problems.append(f"{username} has access level {member.get('access_level')} (below Developer)")
    return usernames, problems


def load_team_map(path: Path) -> dict[str, str]:
    """Read the consumer's team map and reject anything but a string-to-string object of @mentions."""
    pairs: list = []
    team_map = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=lambda items: pairs.extend(items) or dict(items)
    )
    if not isinstance(team_map, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in pairs):
        raise ValueError(f"{path}: team map must be a JSON object of GitHub mention -> GitLab mention")
    if len(pairs) != len(team_map):  # JSON decoding keeps only the last of repeated keys; refuse the ambiguity
        raise ValueError(f"{path}: team map repeats a key; keep one entry per GitHub mention")
    validate_team_map(team_map)
    return team_map


def validate_team_map(team_map: dict[str, str]) -> None:
    """Every key and value must be one well-formed @mention; a malformed value would corrupt the generated file."""
    bad = [f"{k!r} -> {v!r}" for k, v in team_map.items() if not (MENTION.fullmatch(k) and MENTION.fullmatch(v))]
    if bad:
        raise ValueError(f"team map entries must be single @user or @group/path mentions: {', '.join(bad)}")
    targets: dict[str, set[str]] = defaultdict(set)
    for k, v in team_map.items():
        targets[k.casefold()].add(v.casefold())  # mentions are case-insensitive on both sides
    conflicts = sorted(k for k, v in targets.items() if len(v) > 1)
    if conflicts:
        raise ValueError(f"team map keys that differ only by case map to different groups: {' '.join(conflicts)}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Define the three subcommands."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("generate", "print the GitLab CODEOWNERS"),
        ("check", "fail when the committed GitLab file is stale"),
    ):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("github_file", type=Path, help="path to .github/CODEOWNERS")
        sub.add_argument("team_map", type=Path, help="JSON object: GitHub mention -> GitLab mention")
        if name == "check":
            sub.add_argument("gitlab_file", type=Path, help="the committed GitLab CODEOWNERS to compare")
        sub.add_argument(
            "--include-suggested", action="store_true", help="emit `# suggest:` lines as an optional section"
        )
    members = commands.add_parser("members", help="fail when a GitHub team member is missing from its GitLab group")
    members.add_argument("team_map", type=Path, help="JSON object: GitHub mention -> GitLab mention")
    members.add_argument("--gitlab-host", required=True, help="GitLab hostname for glab")
    members.add_argument("--strict", action="store_true", help="also report GitLab members on none of the mapped teams")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand; 0 ok, 1 policy violated, 2 cannot evaluate."""
    args = parse_args(argv)
    try:
        team_map = load_team_map(args.team_map)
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
        if args.command == "generate":
            sys.stdout.write(translate(github_text, team_map, include_suggested=args.include_suggested))
            return 0
        gitlab_text = args.gitlab_file.read_text(encoding="utf-8")
        diff = check(github_text, team_map, gitlab_text, include_suggested=args.include_suggested)
    except (OSError, ValueError, RuntimeError) as error:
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
