# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Ask the organization's CI-Events release writer to perform one release write for this run.

The first argument names the operation, and each one reproduces the writes of a template:

- ``code-freeze``: the release branch and the version bump PR of ``_code_freeze.yml``.
- ``version-bump``: the version bump commit, PR and landing of ``_release_bump.yml``.
- ``publish-release``: the tag and GitHub release of ``_release_finalize.yml``.
- ``push-files``: the commit and ``git push`` of the files a job staged, as the job's own
  commit-and-push step made them.
- ``release-please``: the release PR, tag and GitHub release of
  ``googleapis/release-please-action``, and the repository's auto-merge of the release PR.
- ``publish-discussions``: the GitHub Discussions a docs site's deploy script created or
  updated, one ``publish_discussion`` request per entry of the manifest the job rendered.

The client requests an OIDC token for the release writer audience and posts it with the
operation's inputs and repository settings to ``<url>/github/release``. The writer
performs each operation at most once per run and resumes it on a retry. So the client
posts again, each time with a fresh OIDC token, while the writer answers 202 (still
working), 502, 503 or 504, or the connection fails. It gives up after about ten minutes.
Any other answer ends the step at once: a 200 prints the lines the template printed and
sets the step outputs, and a refusal prints the writer's message as an ``::error::`` line.

Actions logs are public. The log never names the writer URL, and each OIDC token
appears only in its own ``::add-mask::`` line.
"""

from __future__ import annotations

import base64
import functools
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field

AUDIENCE = "nvidia-nemo-release-writer"
RELEASE_PATH = "/github/release"
RETRY_STATUSES = frozenset({202, 502, 503, 504})
DEADLINE_SECONDS = 600
BACKOFF_SECONDS = (2, 4, 8, 16, 30)
OIDC_ATTEMPTS = 3
OIDC_BACKOFF_SECONDS = (1, 2)
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 1_048_576
MAX_OIDC_BYTES = 16_384
MAX_MESSAGE_CHARS = 1024
MAX_URL_CHARS = 1024
DEFAULT_SERVER_URL = "https://github.com"
USER_AGENT = "fw-ci-templates-release-writer"
OIDC_SHAPE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}")
CODE_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
SHA_SHAPE = re.compile(r"[0-9a-f]{40}")
BRANCH_SHAPE = re.compile(r"(?!-)(?!.*(?:\.\.|@\{|//))[^\x00-\x20\x7f~^:?*\[\\]{1,255}")
PULL_REQUEST_DERIVED = re.compile(r"[0-9]+/(?:merge|head)|pull-request/[0-9]+")
REPOSITORY_SHAPE = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}"
)
TRANSPORT_ERRORS = (OSError, http.client.HTTPException)
MISSING_OIDC = (
    "This job cannot request an OIDC token. Grant `id-token: write` to the job and, "
    "for a reusable workflow, to the calling job."
)
ALREADY_AT_CUTOFF = "The release branch already points to the verified cutoff."
MOVED_TO_CUTOFF = "The existing release branch was moved to the verified cutoff."
BRANCH_RESULTS = {
    "created": (),
    "exists_at_cutoff": (ALREADY_AT_CUTOFF,),
    "moved": (MOVED_TO_CUTOFF,),
}
INVALID_TARGETS = (
    "bump-targets must be a JSON array of objects with python-package and src-dir "
    "strings."
)
LANDINGS = {
    "fast_forward": "fast-forward",
    "merge": "merge commit",
    "up_to_date": "already up to date",
}
AFTER_FREEZE_STATES = {True: ("planned", "failed"), False: ("succeeded", "failed")}
NO_PULL_REQUEST = {"number": "", "url": "", "operation": ""}
GIT_TIMEOUT_SECONDS = 60
MAX_STAGED_FILES = 100
MAX_REFERENCED_FILES = 1000
STAGED_ENTRY = re.compile(
    r":(?P<src_mode>[0-7]{6}) (?P<dst_mode>[0-7]{6}) [0-9a-f]{40} (?P<blob>[0-9a-f]{40}) "
    r"(?P<status>[A-Z])"
)
REGULAR_MODES = ("100644", "100755")
NEW_FILE_MODE = "100644"
NO_STAGED_CHANGES = "No changes to commit"
PUSH_LINES = {"up_to_date": "Everything up-to-date", "unchanged": NO_STAGED_CHANGES}
OUTPUT_NAME = re.compile(r"[A-Za-z0-9_.@/-]{1,200}")
MAX_OUTPUTS = 200
OUTPUT_DELIMITER = "ghadelimiter_"
MERGE_RESULTS = ("merged", "already_merged", "auto_merge_enabled")
MERGE_RETRY_LINE = "merge not ready (attempt {attempt}); retrying in 5s..."
NODE_ID_SHAPE = re.compile(r"[A-Za-z0-9_=+/-]{1,128}")
DISCUSSION_LABEL = "published"
DISCUSSION_OPERATIONS = ("created", "updated")
DISCUSSION_SETTINGS = ("source", "repository", "category", "title", "body")
NO_DISCUSSIONS = "No changed files to process"
MAX_SOURCE_CHARS = 255
MAX_CATEGORY_CHARS = 100
MAX_TITLE_CHARS = 256
MAX_BODY_CHARS = 65_536
INVALID_MANIFEST_ENTRY = (
    "manifest-file entry {number} must hold either settings or error, and nothing else."
)
INVALID_DISCUSSION_SETTINGS = (
    "manifest-file entry {number} settings must hold exactly the source, repository, "
    "category, title and body strings."
)

Reply = tuple[int, bytes]
Field = tuple[str, str, tuple[str, ...], str]


class ActionError(Exception):
    """A failure whose message names no URL or token and is safe to print."""


@dataclass(frozen=True)
class Context:
    """What a 200 answer is checked against: the request and this run's repository.

    ``expected`` holds what the answer must name beyond the request, for example the
    repository and branch a push targets; most operations expect nothing more.
    """

    request: dict
    repository: str
    server: str
    hostname: str
    expected: Mapping[str, str] = dataclass_field(default_factory=dict)


@dataclass(frozen=True)
class Outcome:
    """The log lines, step outputs, step summary lines and late errors of one answer.

    ``outputs`` hold single-line values. ``heredoc_outputs`` may span lines and are
    written in the runner's ``name<<delimiter`` form.
    """

    lines: tuple[str, ...]
    outputs: dict[str, str]
    summary: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    heredoc_outputs: Mapping[str, str] = dataclass_field(default_factory=dict)


def never_idle(request: dict) -> Outcome | None:
    """Report that every request is sent: there is never a reason to skip it."""
    return None


def expects_nothing(environ: Mapping[str, str], repository: str) -> dict[str, str]:
    """Expect nothing of an answer beyond the request and this run's repository."""
    return {}


@dataclass(frozen=True)
class Operation:
    """One writer operation: its request fields and how its answer becomes the step result.

    Each field is ``(section, name, variables, kind)``. ``variables`` names the step
    environment variables the field is read from, and ``kind`` selects the reader.
    ``fixed`` holds ``(section, name, value)`` entries every request carries as is.
    ``idle`` returns the step result of a request that has nothing to do, which is then
    not sent, or ``None``. ``resumed_note`` adds the "resumed" sentence to the first
    line; an operation the writer performs once per run attempt leaves it out.
    ``expects`` reads, from the step environment and this run's repository, what the
    answer must name beyond the request; it becomes ``Context.expected``.
    """

    name: str
    noun: str
    fields: tuple[Field, ...]
    result: Callable[[dict, Context], Outcome]
    fixed: tuple[tuple[str, str, object], ...] = ()
    idle: Callable[[dict], Outcome | None] = never_idle
    resumed_note: bool = True
    expects: Callable[[Mapping[str, str], str], dict[str, str]] = expects_nothing

    @property
    def variables(self) -> tuple[str, ...]:
        """Return every step environment variable the request is built from."""
        return tuple(name for _, _, names, _ in self.fields for name in names)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so an OIDC token never follows a ``Location`` header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return no follow-up request; urllib then reports the redirect as an error."""
        return None


def send(request: urllib.request.Request) -> Reply:
    """Send one request without following redirects.

    Args:
        request: The request.

    Returns:
        The HTTP status and at most ``MAX_RESPONSE_BYTES`` of the body, for errors too.

    Raises:
        OSError: The connection, TLS handshake or socket timed out or failed.
        http.client.HTTPException: The server closed or garbled the response.
    """
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, response.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.read(MAX_RESPONSE_BYTES)


def transport_name(error: BaseException) -> str:
    """Name a transport failure by its type only; exception text can name the host."""
    reason = getattr(error, "reason", None)
    if isinstance(error, urllib.error.URLError) and isinstance(reason, BaseException):
        return type(reason).__name__
    return type(error).__name__


def json_object(raw: bytes) -> dict:
    """Decode a JSON object, or return an empty one for any other body."""
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return {}
    return document if isinstance(document, dict) else {}


def code(value: object) -> str:
    """Return an error code or request ID as is, or a placeholder for anything else."""
    return (
        value if isinstance(value, str) and CODE_SHAPE.fullmatch(value) else "<invalid>"
    )


def is_line(value: object, limit: int = 255) -> bool:
    """Report whether a value is one printable line of 1 to ``limit`` characters."""
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def is_url_line(value: object) -> bool:
    """Report whether a value is one printable line short enough for a URL."""
    return is_line(value, MAX_URL_CHARS)


def is_sha(value: object) -> bool:
    """Report whether a value is a full lowercase commit SHA."""
    return isinstance(value, str) and SHA_SHAPE.fullmatch(value) is not None


def is_branch(value: object) -> bool:
    """Report whether a value is an ASCII branch name that is safe on one line."""
    return (
        isinstance(value, str)
        and value.isascii()
        and BRANCH_SHAPE.fullmatch(value) is not None
        and not value.endswith((".", "/", ".lock"))
    )


def escape(message: str) -> str:
    """Escape a workflow command message the way the Actions toolkit does."""
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def say(line: str) -> None:
    """Print one log line and flush it so it interleaves correctly with the runner."""
    print(line, flush=True)


def release_url(base_url: str) -> str:
    """Build the release endpoint from the exchange base URL without ever echoing it.

    Args:
        base_url: The https base URL of the OIDC exchange service.

    Returns:
        The base URL with ``/github/release`` appended to its path.

    Raises:
        ActionError: The URL is empty, not https, or has credentials, a query or a
            fragment.
    """
    base = base_url.strip()
    if not base:
        raise ActionError("url is empty. Pass the OIDC_EXCHANGE_URL secret.")
    invalid = ActionError(
        "url must be an https base URL without credentials, query or fragment."
    )
    try:
        parts = urllib.parse.urlsplit(base)
        port_valid = parts.port != 0
    except ValueError:
        raise invalid from None
    if (
        parts.scheme != "https"
        or not port_valid
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
    ):
        raise invalid
    return urllib.parse.urlunsplit(
        parts._replace(path=parts.path.rstrip("/") + RELEASE_PATH)
    )


def flag(variable: str, value: str) -> bool:
    """Parse an action boolean input, which the runner passes as true or false."""
    if value not in ("true", "false"):
        name = variable.lower().replace("_", "-")
        raise ActionError(f"{name} must be true or false.")
    return value == "true"


def bump_targets(targets: str, python_package: str, has_src_dir: str) -> list[dict]:
    """Resolve the bump targets the way ``_release_bump.yml`` resolves them.

    Args:
        targets: The ``bump-targets`` input: empty, or a JSON array of
            ``{"python-package", "src-dir"}`` objects.
        python_package: The single-target ``python-package`` input.
        has_src_dir: The single-target ``has-src-dir`` input, ``true`` or ``false``.

    Returns:
        The writer's ``[{"python_package", "src_dir"}]`` list; without ``bump-targets``
        one target from ``python-package``, under ``src/`` when ``has-src-dir`` is true.

    Raises:
        ActionError: A boolean is invalid, or ``bump-targets`` is not a non-empty array
            of objects whose two fields are strings.
    """
    under_src = flag("HAS_SRC_DIR", has_src_dir)
    if not targets:
        return [
            {"python_package": python_package, "src_dir": "src/" if under_src else ""}
        ]
    try:
        parsed = json.loads(targets)
    except (ValueError, RecursionError):
        raise ActionError(INVALID_TARGETS) from None
    if not isinstance(parsed, list) or not parsed:
        raise ActionError(INVALID_TARGETS)
    resolved = []
    for target in parsed:
        fields = target if isinstance(target, dict) else {}
        package, src_dir = fields.get("python-package"), fields.get("src-dir")
        if not isinstance(package, str) or not isinstance(src_dir, str):
            raise ActionError(INVALID_TARGETS)
        resolved.append({"python_package": package, "src_dir": src_dir})
    return resolved


def release_notes(payload_file: str) -> str:
    """Read the release body from the payload file ``_release_finalize.yml`` renders.

    Args:
        payload_file: Path of the rendered ``payload.txt``.

    Returns:
        The payload's ``body``.

    Raises:
        ActionError: The file cannot be read or holds no string ``body``.
    """
    if not payload_file:
        raise ActionError("payload-file is empty. Pass the rendered release payload.")
    try:
        with open(payload_file, encoding="utf-8") as payload:
            document = json.load(payload)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        raise ActionError(
            "payload-file is not a readable JSON release payload."
        ) from None
    body = document.get("body") if isinstance(document, dict) else None
    if not isinstance(body, str):
        raise ActionError("payload-file has no release notes body.")
    return body


def checkout_directory(directory: str) -> str:
    """Resolve the ``directory`` input: the job's checkout by default.

    Args:
        directory: The input; empty means the step's working directory.

    Returns:
        The directory git runs in.

    Raises:
        ActionError: The input names no directory.
    """
    resolved = directory or "."
    if not os.path.isdir(resolved):
        raise ActionError("directory must name a git working tree in the workspace.")
    return resolved


def git(directory: str, *arguments: str) -> bytes:
    """Run one git command in a git working tree and return its standard output.

    Args:
        directory: The git working tree the command runs in, the job's checkout by
            default.
        arguments: The git arguments.

    Returns:
        The command's standard output.

    Raises:
        ActionError: git is missing, timed out or failed.
    """
    try:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=directory,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ActionError("git could not read the job's checkout.") from None
    if completed.returncode != 0:
        raise ActionError(
            f"git {arguments[0]} failed; run this action in the job's checkout."
        )
    return completed.stdout


def head_commit(directory: str) -> str:
    """Return the full SHA of the checked-out commit the staged changes build on."""
    sha = (
        git(directory, "rev-parse", "--verify", "HEAD^{commit}")
        .decode("ascii", "replace")
        .strip()
    )
    if not SHA_SHAPE.fullmatch(sha):
        raise ActionError("git rev-parse did not name the checked-out commit.")
    return sha


def staged_entries(raw: bytes) -> list[tuple[re.Match, str]]:
    """Split ``git diff --cached --raw -z`` output into its entries and paths.

    Args:
        raw: The NUL-separated output: a header, then its path, per entry.

    Returns:
        Each entry's parsed header and its path.

    Raises:
        ActionError: The output is not a list of raw entries with UTF-8 paths.
    """
    fields = raw.split(b"\0")
    if fields[-1] == b"":
        fields.pop()
    if len(fields) % 2:
        raise ActionError("git diff returned output the action cannot read.")
    entries = []
    for header, path in zip(fields[0::2], fields[1::2]):
        match = STAGED_ENTRY.fullmatch(header.decode("ascii", "replace"))
        if match is None:
            raise ActionError("git diff returned an entry the action cannot read.")
        try:
            entries.append((match, path.decode("utf-8")))
        except UnicodeDecodeError:
            raise ActionError("A staged path is not valid UTF-8.") from None
    return entries


def staged_file(entry: re.Match, path: str, directory: str, by_reference: bool) -> dict:
    """Describe one staged change the way the writer pushes it.

    A deletion has ``null`` content. An added file must be a regular ``100644`` file,
    and a modified one must keep its regular mode, because the writer keeps the mode
    it finds and gives a new file ``100644``.

    Args:
        entry: The parsed raw diff header.
        path: The staged path.
        directory: The git working tree that staged it.
        by_reference: Whether to name the staged blob instead of sending its bytes.

    Returns:
        The ``path`` and the base64 of its exact staged bytes, or ``null``; by reference,
        the ``path`` and its staged ``blob`` ID instead of the bytes.

    Raises:
        ActionError: The change is not an addition, modification or deletion of a
            regular file whose mode the writer reproduces.
    """
    status = entry["status"]
    if status == "D":
        return {"path": path, "content": None}
    if status not in ("A", "M"):
        raise ActionError(
            f"{path} is staged as {status}; the release writer pushes only added, "
            "modified and deleted files."
        )
    mode = NEW_FILE_MODE if status == "A" else entry["src_mode"]
    if entry["dst_mode"] != mode or mode not in REGULAR_MODES:
        raise ActionError(
            f"{path} is not a regular file with the mode the release writer keeps."
        )
    if by_reference:
        return {"path": path, "blob": entry["blob"]}
    content = git(directory, "cat-file", "blob", entry["blob"])
    return {"path": path, "content": base64.b64encode(content).decode("ascii")}


def staged_files(directory: str, by_reference: bool) -> list[dict]:
    """Read every change staged against ``HEAD``, as ``git commit`` would record it.

    Args:
        directory: The git working tree that staged the changes.
        by_reference: Whether to name each staged blob instead of sending its bytes,
            which raises the file limit from ``MAX_STAGED_FILES`` to
            ``MAX_REFERENCED_FILES``.

    Returns:
        One entry per staged path: its base64 content or blob ID, or ``null`` for a
        deletion.

    Raises:
        ActionError: git failed, more paths are staged than the limit, or a change is
            one the writer cannot reproduce.
    """
    raw = git(
        directory,
        "diff",
        "--cached",
        "--raw",
        "-z",
        "--no-renames",
        "--no-abbrev",
        "HEAD",
        "--",
    )
    entries = staged_entries(raw)
    limit = MAX_REFERENCED_FILES if by_reference else MAX_STAGED_FILES
    if len(entries) > limit:
        raise ActionError(
            f"More than {limit} files are staged; the release writer "
            "pushes at most that many."
        )
    return [
        staged_file(entry, path, directory, by_reference) for entry, path in entries
    ]


def field_value(kind: str, variables: tuple[str, ...], environ: Mapping[str, str]):
    """Read one request field from its step environment variables or the job's checkout.

    Args:
        kind: ``text``, ``flag``, ``targets`` or ``notes``; or ``head`` and ``staged``,
            which read the commit and staged changes of the git working tree the
            ``directory`` input names, the job's checkout by default. ``staged`` also
            reads ``by-reference``, false by default.
        variables: The variables the field is read from, in the reader's order.
        environ: The step environment.

    Returns:
        The field value for the request body.
    """
    values = [environ.get(name, "") for name in variables]
    if kind == "head":
        return head_commit(checkout_directory(values[0]))
    if kind == "staged":
        by_reference = flag(variables[1], values[1] or "false")
        return staged_files(checkout_directory(values[0]), by_reference)
    if kind == "flag":
        return flag(variables[0], values[0])
    if kind == "targets":
        return bump_targets(*values)
    if kind == "notes":
        return release_notes(values[0])
    return values[0]


def build_request(operation: Operation, environ: Mapping[str, str]) -> dict:
    """Build the request body, without the OIDC token, from the step environment.

    Args:
        operation: The writer operation.
        environ: The step environment, with each action input in its own variable.

    Returns:
        The operation with its ``inputs`` and ``settings`` objects.

    Raises:
        ActionError: An input is invalid.
    """
    request: dict = {"operation": operation.name, "inputs": {}, "settings": {}}
    for section, name, variables, kind in operation.fields:
        request[section][name] = field_value(kind, variables, environ)
    for section, name, value in operation.fixed:
        request[section][name] = value
    return request


def required(environ: Mapping[str, str], name: str) -> str:
    """Return a runner-provided variable or fail with its name."""
    value = environ.get(name, "")
    if not value:
        raise ActionError(
            f"{name} is not set; run this action inside a GitHub Actions job."
        )
    return value


def oidc_token(environ: Mapping[str, str], sleep: Callable[[float], None]) -> str:
    """Fetch and mask a fresh OIDC token for the release writer audience.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The OIDC token.

    Raises:
        ActionError: The job cannot request a token, or GitHub issued none in three
            attempts.
    """
    url = environ.get("ACTIONS_ID_TOKEN_REQUEST_URL", "")
    bearer = environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "")
    if not url or not bearer:
        raise ActionError(MISSING_OIDC)
    separator = "&" if urllib.parse.urlsplit(url).query else "?"
    audience_url = url + separator + urllib.parse.urlencode({"audience": AUDIENCE})
    headers = {
        "Authorization": f"Bearer {bearer}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    detail = ""
    for attempt in range(1, OIDC_ATTEMPTS + 1):
        if attempt > 1:
            sleep(OIDC_BACKOFF_SECONDS[attempt - 2])
        try:
            status, raw = send(urllib.request.Request(audience_url, headers=headers))
        except TRANSPORT_ERRORS as error:
            detail = transport_name(error)
            continue
        detail = f"HTTP {status}"
        value = json_object(raw).get("value") if status == 200 else None
        if (
            isinstance(value, str)
            and len(value) <= MAX_OIDC_BYTES
            and OIDC_SHAPE.fullmatch(value)
        ):
            say(f"::add-mask::{value}")
            return value
        if status not in (502, 503):
            break
    raise ActionError(f"GitHub did not issue an OIDC token ({detail}).")


def release_request(url: str, body: bytes) -> urllib.request.Request:
    """Build the release request with one explicit Content-Length, never chunked."""
    return urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )


def summary(status: int, raw: bytes) -> str:
    """Describe a reply by status and its plain-code or commit-SHA fields only."""
    body = json_object(raw)
    fields = [
        f"{name}={code(body[name])}"
        for name in ("error", "reason", "request_id")
        if name in body
    ]
    fields += [
        f"{name}={body[name]}" for name in ("existing", "tip") if is_sha(body.get(name))
    ]
    return " ".join([f"HTTP {status}", *fields])


def backoff(attempt: int) -> int:
    """Return the wait after an attempt: 2, 4, 8 and 16 seconds, then 30 seconds."""
    return BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]


def post_until_answered(
    url: str,
    request: dict,
    noun: str,
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> Reply:
    """Post the request with a fresh OIDC token until the writer gives a final answer.

    Args:
        url: The release endpoint.
        request: The body without the OIDC token.
        noun: What the operation produces, for example ``freeze``.
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Returns:
        The first reply whose status is not retried.

    Raises:
        ActionError: No OIDC token was issued, or the writer gave no final answer in
            time.
    """
    deadline = clock() + DEADLINE_SECONDS
    attempt = 0
    while True:
        attempt += 1
        token = oidc_token(environ, sleep)
        body = json.dumps(
            {"id_token": token, **request}, separators=(",", ":"), ensure_ascii=False
        ).encode()
        status = 0
        try:
            status, raw = send(release_request(url, body))
        except TRANSPORT_ERRORS as error:
            detail = transport_name(error)
        else:
            if status not in RETRY_STATUSES:
                return status, raw
            detail = summary(status, raw)
        delay = backoff(attempt)
        if clock() + delay >= deadline:
            raise ActionError(
                "The release writer did not finish within "
                f"{DEADLINE_SECONDS // 60} minutes (last attempt: {detail}). "
                f"Re-run the job to resume the same {noun}."
            )
        if status == 202:
            say(
                f"The release writer is still working on this {noun} ({detail}); "
                f"asking again in {delay} s."
            )
        else:
            say(
                f"::warning::Release writer attempt {attempt} failed: {detail}; "
                f"retrying in {delay} s."
            )
        sleep(delay)


def safe_message(value: object, hostname: str) -> bool:
    """Report whether a writer message is one printable line that never names its host."""
    return is_line(value, MAX_MESSAGE_CHARS) and hostname.lower() not in value.lower()


def refusal(status: int, raw: bytes, hostname: str) -> ActionError:
    """Turn a final non-200 reply into the writer's message, or into its codes.

    The writer repeats the template's error text in ``message`` next to its ``error``
    code. The message is printed only with a valid code, as one printable line that
    does not name the writer host; a gateway reply has no code.

    Args:
        status: The HTTP status.
        raw: The reply body.
        hostname: The writer host, which must never appear in the log.

    Returns:
        The error to print.
    """
    described = summary(status, raw)
    body = json_object(raw)
    message = body.get("message")
    if code(body.get("error")) != "<invalid>" and safe_message(message, hostname):
        say(f"The release writer refused the request: {described}.")
        return ActionError(message)
    return ActionError(f"The release writer refused the request: {described}.")


def checked(
    value: object, checks: Mapping[str, Callable[[object], bool]], name: str
) -> dict:
    """Validate the named fields of one answer object, or fail naming the bad field.

    Args:
        value: The answer object, for example ``plan``.
        checks: A validator per required field.
        name: How the error names a missing object.

    Returns:
        The validated fields.

    Raises:
        ActionError: The object is missing or a field is invalid.
    """
    if not isinstance(value, dict):
        raise ActionError(f"The release writer returned no {name}.")
    for field, check in checks.items():
        if field not in value or not check(value[field]):
            raise ActionError(f"The release writer returned an invalid {field}.")
    return {field: value[field] for field in checks}


def pull_request_link(pull: object, server: str, repository: str) -> tuple[str, str]:
    """Validate a reported pull request's number and URL, or fail.

    Args:
        pull: The ``pull_request`` object.
        server: The GitHub server URL.
        repository: This run's ``owner/name``.

    Returns:
        The pull request number and URL.
    """
    if not isinstance(pull, dict):
        raise ActionError("The release writer returned an invalid pull request.")
    number = pull.get("number")
    if not (isinstance(number, int) and not isinstance(number, bool) and number > 0):
        raise ActionError("The release writer returned an invalid pull request number.")
    if pull.get("url") != f"{server}/{repository}/pull/{number}":
        raise ActionError(
            "The release writer returned a pull request URL for another repository."
        )
    return str(number), pull["url"]


def pull_request_fields(pull: object, server: str, repository: str) -> dict[str, str]:
    """Validate a freeze pull request, or fail.

    Args:
        pull: The ``pull_request`` value; ``None`` means the step needed no PR.
        server: The GitHub server URL.
        repository: This run's ``owner/name``.

    Returns:
        The pull request number, URL and operation, or empty values without a PR.
    """
    if pull is None:
        return dict(NO_PULL_REQUEST)
    number, url = pull_request_link(pull, server, repository)
    if pull.get("operation") not in ("created", "updated"):
        raise ActionError(
            "The release writer returned an invalid pull request operation."
        )
    return {"number": number, "url": url, "operation": pull["operation"]}


def answered_line(
    body: dict, request: dict, noun: str, resumed_note: bool = True
) -> str:
    """Check the answer's state against the request and describe what the writer did.

    Args:
        body: The 200 body.
        request: The request body without the OIDC token.
        noun: What the operation produces, for example ``freeze``.
        resumed_note: Whether to say that the writer resumed an earlier request.

    Returns:
        The first log line.

    Raises:
        ActionError: A dry run was not planned, or a live request did not succeed.
    """
    request_id = code(body.get("request_id"))
    dry_run = request["inputs"]["dry_run"]
    expected = "planned" if dry_run else "succeeded"
    if body.get("state") != expected:
        raise ActionError(
            f"The release writer answered state={code(body.get('state'))}, "
            f"not {expected} (request_id={request_id})."
        )
    resumed = (
        " It resumed this run's earlier request."
        if resumed_note and body.get("resumed") is True
        else ""
    )
    outcome = "planned" if dry_run else "completed"
    return (
        f"The release writer {outcome} the {noun} (request_id={request_id}).{resumed}"
    )


def live_effects(
    body: dict, plan: dict[str, str], context: Context
) -> tuple[list[str], dict[str, str]]:
    """Check a live freeze's branch and bump results and derive today's lines for them.

    Args:
        body: The 200 body.
        plan: The validated plan.
        context: The request and this run's repository.

    Returns:
        The release branch and pull request lines, and the pull request fields.

    Raises:
        ActionError: A result is missing or invalid.
    """
    branch_result = body.get("release_branch_result")
    if branch_result not in BRANCH_RESULTS:
        raise ActionError(
            "The release writer returned an invalid release_branch_result."
        )
    lines = list(BRANCH_RESULTS[branch_result])
    bump = body.get("bump")
    if not isinstance(bump, dict):
        raise ActionError("The release writer returned no version bump.")
    pull = pull_request_fields(
        bump.get("pull_request"), context.server, context.repository
    )
    if pull["number"]:
        owner = context.repository.split("/", 1)[0]
        base = context.request["settings"]["freeze_source_branch"]
        lines.append(
            f"{pull['operation'].capitalize()} pull request #{pull['number']} "
            f"({owner}:{plan['bump_branch']} => {base})"
        )
    return lines, pull


def failed_step(entry: dict, name: str, hostname: str) -> str:
    """Return the writer's message for a failed follow-up, or its codes without one."""
    message = entry.get("message")
    if safe_message(message, hostname):
        return message
    codes = " ".join(
        f"{field}={code(entry[field])}"
        for field in ("reason", "outcome")
        if field in entry
    )
    return (
        f"After the freeze, the release writer could not complete {name} "
        f"({codes or 'no reason given'})."
    )


def after_freeze_results(
    entries: object, dry_run: bool, context: Context
) -> tuple[list[str], list[str]]:
    """Check the follow-up steps the writer ran after the freeze and describe them.

    Args:
        entries: The ``after_freeze`` list; each entry names its ``step`` and
            ``state``, and may report a ``pull_request``. A failed entry holds a
            ``reason`` and either the template's ``message`` or the upstream ``outcome``.
        dry_run: Whether the freeze was a dry run.
        context: The request and this run's repository.

    Returns:
        The lines to print and the error message of each failed step.

    Raises:
        ActionError: The list or an entry is invalid.
    """
    if not isinstance(entries, list):
        raise ActionError("The release writer returned an invalid after_freeze list.")
    lines, errors = [], []
    for entry in entries:
        name = code(entry.get("step")) if isinstance(entry, dict) else "<invalid>"
        if name == "<invalid>":
            raise ActionError(
                "The release writer returned an invalid after_freeze step."
            )
        state = entry.get("state")
        if state not in AFTER_FREEZE_STATES[dry_run]:
            raise ActionError(
                f"The release writer returned an invalid after_freeze state for {name}."
            )
        if state == "failed":
            errors.append(failed_step(entry, name, context.hostname))
            continue
        pull = pull_request_fields(
            entry.get("pull_request"), context.server, context.repository
        )
        verb = "planned" if dry_run else "completed"
        lines.append(f"After the freeze, the release writer {verb} {name}.")
        if pull["number"]:
            lines.append(
                f"{pull['operation'].capitalize()} pull request #{pull['number']} "
                f"({pull['url']})"
            )
    return lines, errors


def freeze_result(body: dict, context: Context) -> Outcome:
    """Derive the freeze's lines and step outputs; a failed follow-up fails late.

    The core outputs are written even when a follow-up step failed, so the
    announcement still names the frozen branch while the step fails.

    Args:
        body: The 200 body.
        context: The request and this run's repository.

    Returns:
        The lines, outputs and follow-up errors.

    Raises:
        ActionError: The answer does not match the request or holds an invalid value.
    """
    plan = checked(
        body.get("plan"),
        {
            "release_branch": is_branch,
            "cutoff": is_sha,
            "next_version": is_line,
            "bump_branch": is_branch,
        },
        "plan",
    )
    dry_run = context.request["inputs"]["dry_run"]
    lines = [f"version={plan['release_branch']}"]
    pull = dict(NO_PULL_REQUEST)
    if not dry_run:
        effect_lines, pull = live_effects(body, plan, context)
        lines += effect_lines
    after_lines, errors = after_freeze_results(
        body.get("after_freeze", []), dry_run, context
    )
    outputs = {
        "release-branch": plan["release_branch"],
        "cutoff": plan["cutoff"],
        "version": plan["next_version"],
        "pull-request-number": pull["number"],
        "pull-request-url": pull["url"],
        "pull-request-operation": pull["operation"],
    }
    return Outcome(tuple(lines + after_lines), outputs, errors=tuple(errors))


def bump_branch_lines(planned: str, requested: str) -> list[str]:
    """Explain the writer's fallback from a PR-derived ref, or fail on another branch.

    Args:
        planned: The branch the writer bumps.
        requested: The ``version-bump-branch`` input.

    Returns:
        The template's fallback warning when the writer fell back, otherwise nothing.

    Raises:
        ActionError: The writer planned a branch the input does not select.
    """
    if planned == requested:
        return []
    if PULL_REQUEST_DERIVED.fullmatch(requested):
        return [
            f"::warning::version-bump-branch resolved to PR-derived ref '{requested}'; "
            f"falling back to default branch '{planned}'."
        ]
    raise ActionError("The release writer planned the version bump for another branch.")


def bump_effects(bump: object, plan: dict, context: Context) -> tuple[list[str], dict]:
    """Check a live version bump's commit, PR and landing and derive their lines.

    Args:
        bump: The ``bump`` object.
        plan: The validated plan.
        context: The request and this run's repository.

    Returns:
        The PR and landing lines, and the commit, PR and landing outputs.

    Raises:
        ActionError: A result is missing or invalid.
    """
    if not isinstance(bump, dict):
        raise ActionError("The release writer returned no version bump.")
    if not is_sha(bump.get("commit")):
        raise ActionError("The release writer returned an invalid commit.")
    number, url = pull_request_link(
        bump.get("pull_request"), context.server, context.repository
    )
    landed, landed_commit = bump.get("landed"), bump.get("landed_commit")
    if landed is not None and landed not in LANDINGS:
        raise ActionError("The release writer returned an invalid landed.")
    if (landed is None and landed_commit is not None) or (
        landed and not is_sha(landed_commit)
    ):
        raise ActionError("The release writer returned an invalid landed_commit.")
    lines = [f"Version bump pull request: {url}"]
    if landed:
        lines.append(
            f"The version bump landed on {plan['bump_branch']} at {landed_commit} "
            f"({LANDINGS[landed]})."
        )
    outputs = {
        "commit": bump["commit"],
        "pull-request-number": number,
        "pull-request-url": url,
        "landed": landed or "",
        "landed-commit": landed_commit or "",
    }
    return lines, outputs


def bump_result(body: dict, context: Context) -> Outcome:
    """Derive the version bump's lines, step outputs and step summary.

    Args:
        body: The 200 body.
        context: The request and this run's repository.

    Returns:
        The ``release-version=`` and ``next-version=`` lines, and for a live bump the
        ``Version bump pull request:`` line, which also goes to the step summary.

    Raises:
        ActionError: The answer does not match the request or holds an invalid value.
    """
    inputs = context.request["inputs"]
    plan = checked(
        body.get("plan"),
        {
            "release_sha": is_sha,
            "bump_branch": is_branch,
            "release_version": is_line,
            "next_version": is_line,
            "temp_branch": is_branch,
        },
        "plan",
    )
    if plan["release_sha"] != inputs["release_ref"]:
        raise ActionError(
            "The release writer planned the version bump for another release_ref."
        )
    lines = bump_branch_lines(plan["bump_branch"], inputs["version_bump_branch"])
    lines += [
        f"release-version={plan['release_version']}",
        f"next-version={plan['next_version']}",
    ]
    effects = {
        "commit": "",
        "pull-request-number": "",
        "pull-request-url": "",
        "landed": "",
        "landed-commit": "",
    }
    step_summary: list[str] = []
    if not inputs["dry_run"]:
        effect_lines, effects = bump_effects(body.get("bump"), plan, context)
        lines += effect_lines
        step_summary = effect_lines[:1]
    outputs = {
        "release-version": plan["release_version"],
        "next-version": plan["next_version"],
        "bump-branch": plan["bump_branch"],
        **effects,
    }
    return Outcome(tuple(lines), outputs, tuple(step_summary))


def publish_result(body: dict, context: Context) -> Outcome:
    """Derive the GitHub release's printed URL and step outputs.

    Args:
        body: The 200 body.
        context: The request and this run's repository.

    Returns:
        The release's URL line, as the template printed its ``html_url``, and the
        outputs.

    Raises:
        ActionError: The answer names another tag or repository, or is invalid.
    """
    inputs, settings = context.request["inputs"], context.request["settings"]
    plan = checked(body.get("plan"), {"tag": is_line}, "plan")
    if plan["tag"] != f"{settings['tag_prefix']}v{inputs['release_version']}":
        raise ActionError("The release writer planned another release tag.")
    release = checked(body.get("release"), {"url": is_url_line}, "GitHub release")
    if not release["url"].startswith(
        f"{context.server}/{context.repository}/releases/"
    ):
        raise ActionError(
            "The release writer returned a release URL for another repository."
        )
    outputs = {"tag": plan["tag"], "html-url": release["url"]}
    return Outcome((release["url"],), outputs)


def nothing_staged(request: dict) -> Outcome | None:
    """Skip the push when the job staged nothing, as ``git diff --cached --quiet`` did.

    Args:
        request: The push request without the OIDC token.

    Returns:
        The no-op result, or ``None`` when there is something to push.
    """
    if request["settings"]["files"]:
        return None
    return Outcome((NO_STAGED_CHANGES,), {"result": "unchanged", "commit": ""})


def is_count(value: object) -> bool:
    """Report whether a value is a small non-negative integer count."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 100


def is_number(value: object) -> bool:
    """Report whether a value is a positive issue or pull request number."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def pushed_files(value: object, request: dict) -> bool:
    """Report whether a value lists distinct paths the request sent."""
    sent = {entry["path"] for entry in request["settings"]["files"]}
    return (
        isinstance(value, list)
        and all(isinstance(path, str) and path in sent for path in value)
        and len(set(value)) == len(value)
    )


def push_commit(push: dict, result: str) -> str:
    """Return the branch head a push reports: a SHA, or empty when nothing changed.

    Args:
        push: The ``push`` object.
        result: Its validated ``result``.

    Returns:
        The commit, empty for ``unchanged``.

    Raises:
        ActionError: The commit does not fit the result.
    """
    commit = push.get("commit")
    if result == "unchanged" and commit is None:
        return ""
    if result != "unchanged" and is_sha(commit):
        return commit
    raise ActionError("The release writer returned an invalid commit.")


def push_expectations(environ: Mapping[str, str], repository: str) -> dict[str, str]:
    """Read the repository and branch the push answer must name from the action inputs.

    Args:
        environ: The step environment.
        repository: This run's ``owner/name``, the default target repository.

    Returns:
        The expected ``repository``, and the expected ``branch`` or empty for the branch
        the writer plans for this run.

    Raises:
        ActionError: An input is not a repository slug or branch name.
    """
    target = environ.get("REPOSITORY") or repository
    if not REPOSITORY_SHAPE.fullmatch(target):
        raise ActionError("repository must be an owner/name repository slug.")
    branch = environ.get("BRANCH", "")
    if branch and not is_branch(branch):
        raise ActionError("branch must be a branch name.")
    return {"repository": target, "branch": branch}


def push_target(push: dict, planned: str, context: Context) -> tuple[str, str]:
    """Check the repository and branch the writer pushed to against the inputs.

    An answer may leave them out only while the inputs name this run's repository and
    the branch the writer plans, as every push did before they existed.

    Args:
        push: The ``push`` object.
        planned: The plan's validated branch.
        context: The request, this run's repository and the expected target.

    Returns:
        The repository and branch the push landed on.

    Raises:
        ActionError: The answer names or omits a target the inputs do not expect.
    """
    repository = context.expected["repository"]
    branch = context.expected["branch"] or planned
    named = repository != context.repository or bool(context.expected["branch"])
    for field, expected in (("repository", repository), ("branch", branch)):
        if (named or field in push) and push.get(field) != expected:
            raise ActionError(f"The release writer returned a push to another {field}.")
    return repository, branch


def push_result(body: dict, context: Context) -> Outcome:
    """Check the writer's push of the staged files and derive its lines and outputs.

    Args:
        body: The 200 body.
        context: The request, this run's repository and the expected push target.

    Returns:
        One line naming the pushed commit, and the target repository when it is not
        this run's, or git's no-op line, and the ``result`` and ``commit`` outputs.

    Raises:
        ActionError: The answer names another base commit, files, repository or
            branch, or is invalid.
    """
    request = context.request
    plan = checked(body.get("plan"), {"branch": is_branch}, "plan")
    push = checked(
        body.get("push"),
        {
            "result": lambda value: value in ("pushed", *PUSH_LINES),
            "base_sha": lambda value: value == request["settings"]["base_sha"],
            "rebased": lambda value: isinstance(value, bool),
            "files": lambda value: pushed_files(value, request),
        },
        "push",
    )
    result = push["result"]
    commit = push_commit(body["push"], result)
    if push["rebased"] and result != "pushed":
        raise ActionError("The release writer returned an invalid rebased.")
    repository, branch = push_target(body["push"], plan["branch"], context)
    elsewhere = "" if repository == context.repository else f" in {repository}"
    line = PUSH_LINES.get(result, f"Pushed {commit} to {branch}{elsewhere}.")
    if push["rebased"]:
        line += f" It rebased onto {branch} first."
    return Outcome((line,), {"result": result, "commit": commit})


def output_values(value: object) -> dict[str, str]:
    """Validate release-please's step outputs before they are set again.

    Args:
        value: The ``outputs`` object, each name mapped to the text the action set.

    Returns:
        The outputs.

    Raises:
        ActionError: The object is too large, or a name or value is invalid.
    """
    if not isinstance(value, dict) or len(value) > MAX_OUTPUTS:
        raise ActionError("The release writer returned invalid release-please outputs.")
    for name, text in value.items():
        if not OUTPUT_NAME.fullmatch(name) or not isinstance(text, str):
            raise ActionError(
                "The release writer returned an invalid release-please output."
            )
    return dict(value)


def json_output(outputs: dict[str, str], name: str) -> object:
    """Decode one release-please output that holds JSON, or fail naming it."""
    try:
        return json.loads(outputs.get(name, ""))
    except (ValueError, RecursionError):
        raise ActionError(f"The release writer returned an invalid {name}.") from None


def release_line(outputs: dict[str, str], prefix: str, context: Context) -> str:
    """Describe one GitHub release from its ``<path>--`` prefixed outputs.

    Args:
        outputs: The release-please outputs.
        prefix: Empty for the root path, otherwise ``<path>--``.
        context: The request and this run's repository.

    Returns:
        ``Created release <tag>: <url>``.

    Raises:
        ActionError: The tag or URL is invalid or names another repository.
    """
    tag, url = outputs.get(f"{prefix}tag_name"), outputs.get(f"{prefix}html_url")
    releases = f"{context.server}/{context.repository}/releases/"
    if not is_line(tag) or not is_url_line(url) or not url.startswith(releases):
        raise ActionError("The release writer returned an invalid GitHub release.")
    return f"Created release {tag}: {url}"


def released_lines(outputs: dict[str, str], context: Context) -> list[str]:
    """Describe each GitHub release release-please created, path by path.

    Args:
        outputs: The release-please outputs.
        context: The request and this run's repository.

    Returns:
        One line per released path; none when ``releases_created`` is not ``true``.
    """
    if outputs.get("releases_created") != "true":
        return []
    paths = json_output(outputs, "paths_released")
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise ActionError("The release writer returned an invalid paths_released.")
    return [
        release_line(outputs, "" if path == "." else f"{path}--", context)
        for path in paths
    ]


def release_pull_request(outputs: dict[str, str]) -> dict | None:
    """Return the release PR release-please created or updated, as its ``pr`` names it.

    Args:
        outputs: The release-please outputs.

    Returns:
        The PR's number and branches, or ``None`` when ``prs_created`` is not ``true``.
    """
    if outputs.get("prs_created") != "true":
        return None
    checks = {
        "number": is_number,
        "headBranchName": is_branch,
        "baseBranchName": is_branch,
    }
    return checked(json_output(outputs, "pr"), checks, "release pull request")


def merged_pull_number(merge: dict, pull: dict | None) -> int:
    """Return the number of the release PR the writer merged.

    A merge names the release PR release-please reported. When a retry of the run attempt
    lost the outputs of the attempt's first release-please run, the second run reports no
    release PR, and the writer marks its merge ``recovered``: it merged the PR the first run
    created or updated, which only the merge's own ``number`` names.

    Args:
        merge: The ``merge`` object.
        pull: The release PR, or ``None`` when release-please reported none.

    Returns:
        The reported PR's number, or a recovered merge's own number.

    Raises:
        ActionError: The merge is neither reported nor recovered, or its ``recovered`` or
            recovered ``number`` is invalid.
    """
    recovered = merge.get("recovered", False)
    if not isinstance(recovered, bool):
        raise ActionError("The release writer returned an invalid recovered.")
    if pull is not None:
        return pull["number"]
    if not recovered:
        raise ActionError("The release writer merged a release PR it did not report.")
    if not is_number(merge.get("number")):
        raise ActionError("The release writer returned an invalid number.")
    return merge["number"]


def merge_lines(merge: object, pull: dict | None, context: Context) -> list[str]:
    """Check the writer's auto-merge of the release PR and print today's merge step lines.

    Args:
        merge: The ``merge`` object, or ``None`` when the repository does not auto-merge.
        pull: The release PR, or ``None`` when release-please reported none.
        context: The request and this run's repository.

    Returns:
        ``auto-merging release PR #N``, one retry line per failed attempt, and gh's
        warning when the PR was already merged.

    Raises:
        ActionError: The merge names another PR, merged an unreported PR it did not
            recover, or is invalid.
    """
    if merge is None:
        return []
    if not isinstance(merge, dict):
        raise ActionError("The release writer returned no merge.")
    number = merged_pull_number(merge, pull)
    merged = checked(
        merge,
        {
            "number": lambda value: value == number,
            "result": lambda value: value in MERGE_RESULTS,
            "failed_attempts": is_count,
        },
        "merge",
    )
    lines = [f"auto-merging release PR #{number}"]
    lines += [
        MERGE_RETRY_LINE.format(attempt=attempt)
        for attempt in range(1, merged["failed_attempts"] + 1)
    ]
    if merged["result"] == "already_merged":
        lines.append(f"! Pull request {context.repository}#{number} was already merged")
    return lines


def release_please_result(body: dict, context: Context) -> Outcome:
    """Derive the release-please run's lines and set every output the action set.

    Args:
        body: The 200 body.
        context: The request and this run's repository.

    Returns:
        A line per GitHub release and for the release PR, the auto-merge lines, and the
        action's outputs, set again in the multi-line form.

    Raises:
        ActionError: The answer holds an invalid output, release, PR or merge.
    """
    checked(body.get("plan"), {"branch": is_branch}, "plan")
    run = checked(
        body.get("release_please"),
        {"outputs": lambda value: isinstance(value, dict)},
        "release-please run",
    )
    outputs = output_values(run["outputs"])
    pull = release_pull_request(outputs)
    lines = released_lines(outputs, context)
    if pull is not None:
        lines.append(
            f"Release pull request #{pull['number']} "
            f"({pull['headBranchName']} => {pull['baseBranchName']})"
        )
    lines += merge_lines(body.get("merge"), pull, context)
    return Outcome(tuple(lines), {}, heredoc_outputs=outputs)


def is_repository(value: object) -> bool:
    """Report whether a value is an ``owner/name`` repository slug."""
    return isinstance(value, str) and REPOSITORY_SHAPE.fullmatch(value) is not None


def is_node_id(value: object) -> bool:
    """Report whether a value is a GitHub GraphQL node ID that is safe on one line."""
    return isinstance(value, str) and NODE_ID_SHAPE.fullmatch(value) is not None


def is_flag(value: object) -> bool:
    """Report whether a value is a JSON boolean."""
    return isinstance(value, bool)


def discussion_link(discussion: object, server: str) -> dict:
    """Validate the discussion the writer created or updated, or fail.

    The repository may differ from the requested one, because GitHub follows renames.

    Args:
        discussion: The ``discussion`` object.
        server: The GitHub server URL.

    Returns:
        The discussion's repository, number, URL and operation.

    Raises:
        ActionError: A field is invalid, or the URL does not name the repository and
            number the answer reports.
    """
    fields = checked(
        discussion,
        {
            "repository": is_repository,
            "number": is_number,
            "url": is_url_line,
            "operation": lambda value: value in DISCUSSION_OPERATIONS,
        },
        "discussion",
    )
    expected = f"{server}/{fields['repository']}/discussions/{fields['number']}"
    if fields["url"] != expected:
        raise ActionError("The release writer returned an invalid discussion URL.")
    return fields


def added_label_lines(label: object) -> tuple[str, ...]:
    """Check the label of a created discussion and print today's label lines.

    Args:
        label: The ``label`` object.

    Returns:
        The found or newly created label line and the attempt to add it; ``added``
        false, a GraphQL error the deploy script ignored, prints nothing more.

    Raises:
        ActionError: A field is invalid.
    """
    fields = checked(
        label,
        {
            "name": lambda value: value == DISCUSSION_LABEL,
            "id": is_node_id,
            "created": is_flag,
            "added": is_flag,
        },
        "label",
    )
    found = "Retrieved newly created" if fields["created"] else "Found existing"
    return (
        f"{found} '{DISCUSSION_LABEL}' label with ID: {fields['id']}",
        f"Attempting to add '{DISCUSSION_LABEL}' label (ID: {fields['id']}) "
        "to discussion",
    )


def discussion_result(body: dict, context: Context) -> Outcome:
    """Derive the deploy script's lines for one created or updated discussion.

    Args:
        body: The 200 body.
        context: The request and the GitHub server.

    Returns:
        ``Created discussion: <url>`` and the label lines, or
        ``Updated discussion: <url>`` for a discussion whose label stayed as it was.

    Raises:
        ActionError: The discussion or label is invalid.
    """
    discussion = discussion_link(body.get("discussion"), context.server)
    if discussion["operation"] == "updated":
        checked(
            body.get("label"),
            {
                "name": lambda value: value == DISCUSSION_LABEL,
                "id": lambda value: value is None,
                "created": lambda value: value is False,
                "added": lambda value: value is False,
            },
            "label",
        )
        return Outcome((f"Updated discussion: {discussion['url']}",), {})
    lines = added_label_lines(body.get("label"))
    return Outcome((f"Created discussion: {discussion['url']}", *lines), {})


OPERATIONS = {
    "code-freeze": Operation(
        name="code_freeze",
        noun="freeze",
        fields=(
            ("inputs", "release_type", ("RELEASE_TYPE",), "text"),
            ("inputs", "freeze_commit", ("FREEZE_COMMIT",), "text"),
            ("inputs", "dry_run", ("DRY_RUN",), "flag"),
            ("settings", "library_name", ("LIBRARY_NAME",), "text"),
            ("settings", "python_package", ("PYTHON_PACKAGE",), "text"),
            ("settings", "has_src_dir", ("HAS_SRC_DIR",), "flag"),
            ("settings", "freeze_source_branch", ("FREEZE_SOURCE_BRANCH",), "text"),
            ("settings", "packaging", ("PACKAGING",), "text"),
            ("settings", "release_branch_prefix", ("RELEASE_BRANCH_PREFIX",), "text"),
            ("settings", "next_pre_release", ("NEXT_PRE_RELEASE",), "text"),
            ("settings", "next_dev", ("NEXT_DEV",), "text"),
        ),
        result=freeze_result,
    ),
    "version-bump": Operation(
        name="version_bump",
        noun="version bump",
        fields=(
            ("inputs", "release_ref", ("RELEASE_REF",), "text"),
            ("inputs", "version_bump_branch", ("VERSION_BUMP_BRANCH",), "text"),
            ("inputs", "dry_run", ("DRY_RUN",), "flag"),
            ("settings", "library_name", ("LIBRARY_NAME",), "text"),
            ("settings", "packaging", ("PACKAGING",), "text"),
            (
                "settings",
                "bump_targets",
                ("BUMP_TARGETS", "PYTHON_PACKAGE", "HAS_SRC_DIR"),
                "targets",
            ),
            ("settings", "root_dir", ("ROOT_DIR",), "text"),
            ("settings", "release_branch_pattern", ("RELEASE_BRANCH_PATTERN",), "text"),
        ),
        result=bump_result,
    ),
    "publish-release": Operation(
        name="publish_release",
        noun="release",
        fields=(
            ("inputs", "release_ref", ("RELEASE_REF",), "text"),
            ("inputs", "release_version", ("RELEASE_VERSION",), "text"),
            ("settings", "library_name", ("LIBRARY_NAME",), "text"),
            ("settings", "tag_prefix", ("TAG_PREFIX",), "text"),
            ("settings", "notes", ("PAYLOAD_FILE",), "notes"),
        ),
        result=publish_result,
        fixed=(("inputs", "dry_run", False),),
    ),
    "push-files": Operation(
        name="push_files",
        noun="push",
        fields=(
            ("settings", "base_sha", ("DIRECTORY",), "head"),
            ("settings", "files", ("DIRECTORY", "BY_REFERENCE"), "staged"),
        ),
        result=push_result,
        fixed=(("inputs", "dry_run", False),),
        idle=nothing_staged,
        resumed_note=False,
        expects=push_expectations,
    ),
    "release-please": Operation(
        name="release_please",
        noun="release-please run",
        fields=(),
        result=release_please_result,
        fixed=(("inputs", "dry_run", False),),
        resumed_note=False,
    ),
}
DISCUSSION = Operation(
    name="publish_discussion",
    noun="discussion",
    fields=(),
    result=discussion_result,
    fixed=(("inputs", "dry_run", False),),
    resumed_note=False,
)


def server_url(environ: Mapping[str, str]) -> str:
    """Return the GitHub server URL without a trailing slash, github.com by default."""
    return (environ.get("GITHUB_SERVER_URL") or DEFAULT_SERVER_URL).rstrip("/")


def write_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append single-line step outputs; no value holds a line break."""
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={value}\n")


def write_heredoc_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append step outputs in the runner's ``name<<delimiter`` form, one random delimiter each.

    Args:
        path: The ``GITHUB_OUTPUT`` file.
        values: The outputs; values may span lines.

    Raises:
        ActionError: A value holds its delimiter, which a random one never should.
    """
    if not values:
        return
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            delimiter = f"{OUTPUT_DELIMITER}{uuid.uuid4()}"
            if delimiter in value:
                raise ActionError(f"The output {name} holds its own delimiter.")
            output.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


def write_summary(path: str, lines: tuple[str, ...]) -> None:
    """Append lines to the step summary."""
    with open(path, "a", encoding="utf-8") as step_summary:
        for line in lines:
            step_summary.write(f"{line}\n")


def requested_outcome(
    operation: Operation,
    request: dict,
    context: Context,
    url: str,
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> Outcome:
    """Post the request until the writer answers, and turn its 200 into the step result.

    Args:
        operation: The writer operation.
        request: The request body without the OIDC token.
        context: The request and this run's repository.
        url: The release endpoint.
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Returns:
        The operation's result, its lines led by the line naming what the writer did.

    Raises:
        ActionError: The writer refused or gave no valid answer in time.
    """
    status, raw = post_until_answered(
        url, request, operation.noun, environ, sleep, clock
    )
    if status != 200:
        raise refusal(status, raw, context.hostname)
    body = json_object(raw)
    header = answered_line(body, request, operation.noun, operation.resumed_note)
    outcome = operation.result(body, context)
    return replace(outcome, lines=(header, *outcome.lines))


def run_operation(
    operation: Operation,
    environ: Mapping[str, str],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[str, ...]:
    """Request the operation, then print today's lines and set the step outputs.

    An operation whose request has nothing to do sets its result without a request.

    Args:
        operation: The writer operation.
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Returns:
        The errors that fail the step after its outputs are set; empty on success.

    Raises:
        ActionError: The inputs are invalid, the writer refused, or it gave no valid
            answer in time.
    """
    url = release_url(environ.get("OIDC_EXCHANGE_URL", ""))
    hostname = urllib.parse.urlsplit(url).hostname or ""
    request = build_request(operation, environ)
    repository = required(environ, "GITHUB_REPOSITORY")
    if not REPOSITORY_SHAPE.fullmatch(repository):
        raise ActionError("GITHUB_REPOSITORY is not an owner/name repository slug.")
    output_path = required(environ, "GITHUB_OUTPUT")
    expected = operation.expects(environ, repository)
    context = Context(request, repository, server_url(environ), hostname, expected)
    outcome = operation.idle(request) or requested_outcome(
        operation, request, context, url, environ, sleep, clock
    )
    for line in outcome.lines:
        say(line)
    write_outputs(output_path, outcome.outputs)
    write_heredoc_outputs(output_path, outcome.heredoc_outputs)
    if outcome.summary:
        write_summary(required(environ, "GITHUB_STEP_SUMMARY"), outcome.summary)
    return outcome.errors


def is_source(value: str) -> bool:
    """Report whether a value is a repository-relative path on one line."""
    return is_line(value, MAX_SOURCE_CHARS) and all(
        part not in ("", ".", "..") for part in value.split("/")
    )


DISCUSSION_RULES: dict[str, tuple[Callable[[str], bool], str]] = {
    "source": (is_source, "a repository-relative path of 1 to 255 characters"),
    "repository": (is_repository, "an owner/name repository slug"),
    "category": (
        lambda value: is_line(value, MAX_CATEGORY_CHARS),
        "one printable line of 1 to 100 characters",
    ),
    "title": (
        lambda value: is_line(value, MAX_TITLE_CHARS),
        "one printable line of 1 to 256 characters",
    ),
    "body": (lambda value: len(value) <= MAX_BODY_CHARS, "at most 65536 characters"),
}


def discussion_settings(settings: object, number: int) -> dict[str, str]:
    """Validate the settings of one manifest entry as the writer will.

    Args:
        settings: The entry's ``settings`` value.
        number: The entry's 1-based position, for the error.

    Returns:
        The settings, in the request's key order.

    Raises:
        ActionError: The settings do not hold exactly the five strings, or a value
            breaks its rule.
    """
    if (
        not isinstance(settings, dict)
        or set(settings) != set(DISCUSSION_SETTINGS)
        or not all(isinstance(value, str) for value in settings.values())
    ):
        raise ActionError(INVALID_DISCUSSION_SETTINGS.format(number=number))
    for name, (rule, wording) in DISCUSSION_RULES.items():
        if not rule(settings[name]):
            raise ActionError(f"manifest-file entry {number} {name} must be {wording}.")
    return {name: settings[name] for name in DISCUSSION_SETTINGS}


def manifest_entry(entry: object, number: int) -> dict:
    """Validate one manifest entry: the settings of one discussion, or a render error.

    Args:
        entry: The entry.
        number: Its 1-based position, for the error.

    Returns:
        ``{"settings": {...}}`` or ``{"error": "<text>"}``.

    Raises:
        ActionError: The entry holds anything else.
    """
    keys = set(entry) if isinstance(entry, dict) else set()
    if keys == {"settings"}:
        return {"settings": discussion_settings(entry["settings"], number)}
    if keys == {"error"} and isinstance(entry["error"], str) and entry["error"]:
        return {"error": entry["error"]}
    raise ActionError(INVALID_MANIFEST_ENTRY.format(number=number))


def manifest_entries(manifest_file: str) -> list[dict]:
    """Read and validate every entry of the manifest the render step wrote.

    Args:
        manifest_file: Path of the JSON array of entries.

    Returns:
        The validated entries, in order.

    Raises:
        ActionError: The file is missing, unreadable or not a JSON array, or an entry
            is malformed. Nothing is sent then.
    """
    if not manifest_file:
        raise ActionError("manifest-file is empty. Pass the manifest the job rendered.")
    try:
        with open(manifest_file, encoding="utf-8") as manifest:
            document = json.load(manifest)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        raise ActionError("manifest-file is not a readable JSON manifest.") from None
    if not isinstance(document, list):
        raise ActionError("manifest-file must hold a JSON array of entries.")
    return [manifest_entry(entry, number) for number, entry in enumerate(document, 1)]


def publish_discussion(
    settings: dict[str, str],
    url: str,
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> tuple[str, ...]:
    """Ask the writer to create or update one discussion and return its lines.

    Args:
        settings: The entry's validated settings.
        url: The release endpoint.
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Returns:
        The line naming what the writer did, then the deploy script's lines.

    Raises:
        ActionError: The writer refused or gave no valid answer in time.
    """
    request = {**build_request(DISCUSSION, environ), "settings": settings}
    hostname = urllib.parse.urlsplit(url).hostname or ""
    repository = environ.get("GITHUB_REPOSITORY", "")
    context = Context(request, repository, server_url(environ), hostname)
    outcome = requested_outcome(
        DISCUSSION, request, context, url, environ, sleep, clock
    )
    return outcome.lines


def run_discussions(
    environ: Mapping[str, str],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[str, ...]:
    """Publish the manifest's discussions in order, stopping at the first failure.

    Each ``settings`` entry is its own request, with its own OIDC tokens and retries,
    and prints its lines once answered, so the discussions before a failure stay
    published. An ``error`` entry fails the step with its text, as the deploy script's
    exception did.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Returns:
        No late errors; every failure raises.

    Raises:
        ActionError: The inputs or manifest are invalid, an entry holds a render
            error, or the writer refused or gave no valid answer in time.
    """
    url = release_url(environ.get("OIDC_EXCHANGE_URL", ""))
    entries = manifest_entries(environ.get("MANIFEST_FILE", ""))
    if not entries:
        say(NO_DISCUSSIONS)
    for entry in entries:
        if "error" in entry:
            raise ActionError(entry["error"])
        for line in publish_discussion(entry["settings"], url, environ, sleep, clock):
            say(line)
    return ()


COMMANDS: dict[str, Callable[[Mapping[str, str]], tuple[str, ...]]] = {
    **{
        command: functools.partial(run_operation, operation)
        for command, operation in OPERATIONS.items()
    },
    "publish-discussions": run_discussions,
}


def main(argv: list[str], environ: Mapping[str, str]) -> int:
    """Run the named operation and print failures as workflow errors without tracebacks.

    A traceback could quote a URL or header, so unexpected errors print only their type.

    Args:
        argv: The command line; ``argv[1]`` names the operation.
        environ: The step environment.

    Returns:
        The process exit code.
    """
    try:
        command = COMMANDS.get(argv[1] if len(argv) == 2 else "")
        if command is None:
            raise ActionError(
                "Name one release writer operation: " + ", ".join(COMMANDS) + "."
            )
        errors = command(environ)
    except ActionError as error:
        say(f"::error::{escape(str(error))}")
        return 1
    except Exception as error:
        say(f"::error::Unexpected {type(error).__name__} in the release writer action.")
        return 1
    for message in errors:
        say(f"::error::{escape(message)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ))
