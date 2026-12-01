# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

"""Read release versions from Git objects and edit a clean version-bump checkout."""

import argparse
import ast
from contextlib import ExitStack
import os
from pathlib import Path
import re
import stat
import subprocess
from typing import cast
import uuid


NUMERIC_FIELDS = ("MAJOR", "MINOR", "PATCH")
SUFFIX_FIELDS = ("PRE_RELEASE", "DEV")
MAX_SOURCE_BYTES = 65536


def git(repository: Path, *args: str) -> bytes:
    """Run Git in the caller's repository and return its unmodified output."""
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", repository, *args]
    )


def package_blob(repository: Path, commit: str, package_path: str) -> bytes:
    """Read a bounded regular blob under package directories at an exact commit."""
    if (
        not re.fullmatch(r"[0-9a-f]{40}", commit)
        or git(repository, "cat-file", "-t", commit) != b"commit\n"
    ):
        raise ValueError("The source must be a full commit SHA")
    if not re.fullmatch(r"(?:[a-zA-Z_][a-zA-Z_0-9]*/)+package_info\.py", package_path):
        raise ValueError("Expected a package_info.py path under package directories")
    tree = commit
    for part in package_path.split("/"):
        entry = git(repository, "ls-tree", "-z", tree, "--", part)
        metadata, _, name = entry.partition(b"\t")
        if name != part.encode() + b"\0":
            raise ValueError("Package metadata is missing from the selected commit")
        mode, kind, oid = metadata.split()
        if part == "package_info.py":
            if kind != b"blob" or mode not in (b"100644", b"100755"):
                raise ValueError("The version file must be a regular Git blob")
        elif (mode, kind) != (b"040000", b"tree"):
            raise ValueError("The version file must be under real directories")
        tree = oid.decode("ascii")
    if int(git(repository, "cat-file", "-s", tree)) > MAX_SOURCE_BYTES:
        raise ValueError("Package metadata exceeds the size limit")
    return git(repository, "cat-file", "blob", tree)


def bound_name(node: ast.AST) -> str | None:
    """Return a syntactically bound name or reject an indeterminate wildcard import."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return node.id
    if isinstance(node, ast.alias):
        if node.name == "*":
            raise ValueError("Wildcard imports can replace version declarations")
        return node.asname or node.name.partition(".")[0]
    if isinstance(
        node,
        (
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.ExceptHandler,
            ast.MatchAs,
            ast.MatchStar,
        ),
    ):
        return node.name
    if isinstance(node, ast.MatchMapping):
        return node.rest
    return None


def declarations(source: bytes) -> dict[str, tuple[int, ast.Constant]]:
    """Find single-line literal version declarations and reject ambiguous assignments."""
    module = ast.parse(source.decode("utf-8"))
    fields = set(NUMERIC_FIELDS + SUFFIX_FIELDS)
    bindings = sum(bound_name(node) in fields for node in ast.walk(module))
    result = {}
    for node in module.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in fields:
            continue
        value = node.value
        if (
            target.id in result
            or not isinstance(value, ast.Constant)
            or node.col_offset != 0
            or node.lineno != node.end_lineno
        ):
            raise ValueError(
                f"Expected one top-level literal assignment to {target.id}"
            )
        if target.id in NUMERIC_FIELDS:
            if type(value.value) is not int or value.value < 0:
                raise ValueError(f"Expected a nonnegative integer for {target.id}")
        elif not isinstance(value.value, str):
            raise ValueError(f"Expected a string for {target.id}")
        result[target.id] = (node.lineno - 1, value)
    if bindings != len(result) or not set(NUMERIC_FIELDS).issubset(result):
        raise ValueError("Expected one declaration each for MAJOR, MINOR and PATCH")
    return result


def bump_checkout(
    repository: Path, commit: str, package_path: str, original: bytes, updated: bytes
) -> None:
    """Atomically replace the validated version file in the matching clean checkout."""
    if git(repository, "rev-parse", "HEAD").strip().decode("ascii") != commit:
        raise ValueError("The bump checkout must be at the selected commit")
    if git(repository, "rev-parse", "--show-prefix").strip() or git(
        repository, "status", "--porcelain=v1", "-z", "--untracked-files=all"
    ):
        raise ValueError("The bump checkout must be a clean repository root")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        directory = os.open(repository, directory_flags)
        stack.callback(os.close, directory)
        *parents, filename = package_path.split("/")
        for part in parents:
            directory = os.open(part, directory_flags, dir_fd=directory)
            stack.callback(os.close, directory)
        descriptor = os.open(
            filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
        with os.fdopen(descriptor, "rb") as current:
            mode = os.fstat(descriptor).st_mode
            if not stat.S_ISREG(mode) or current.read(MAX_SOURCE_BYTES + 1) != original:
                raise ValueError("The version file must match the selected Git blob")
        temporary = f".freeze-{uuid.uuid4().hex}"
        descriptor = os.open(
            temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory
        )
        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(updated)
                os.fchmod(descriptor, stat.S_IMODE(mode))
            os.replace(temporary, filename, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError:
                pass


def main() -> None:
    """Print the frozen release branch or the next version for a main-branch bump."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("release", "bump"):
        options = commands.add_parser(command)
        options.add_argument("repository", type=Path)
        options.add_argument("commit")
        options.add_argument("--package-path", required=True)
        if command == "bump":
            options.add_argument("release_type", choices=("major", "minor"))
            options.add_argument("--write", action="store_true")
    args = parser.parse_args()
    source = package_blob(args.repository, args.commit, args.package_path)
    fields = declarations(source)
    major, minor, patch = (cast(int, fields[name][1].value) for name in NUMERIC_FIELDS)
    if args.command == "release":
        print(f"r{major}.{minor}.{patch}")
        return
    major, minor = (
        (major + 1, 0) if args.release_type == "major" else (major, minor + 1)
    )
    if args.write:
        replacements = {
            "MAJOR": str(major),
            "MINOR": str(minor),
            "PATCH": "0",
            "PRE_RELEASE": "''",
            "DEV": "''",
        }
        lines = source.splitlines(keepends=True)
        for name, (index, value) in fields.items():
            line = lines[index]
            lines[index] = (
                line[: value.col_offset]
                + replacements[name].encode("ascii")
                + line[value.end_col_offset :]
            )
        bump_checkout(
            args.repository, args.commit, args.package_path, source, b"".join(lines)
        )
    print(f"{major}.{minor}.0")


if __name__ == "__main__":
    main()
