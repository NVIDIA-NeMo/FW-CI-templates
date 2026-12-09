# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Ask the organization's CI-Events release writer to freeze a release for this run.

The client requests an OIDC token for the release writer audience and posts it with
the freeze inputs and repository settings to ``<url>/github/release``. The writer
freezes each run at most once and resumes it on a retry. So the client posts again,
each time with a fresh OIDC token, while the writer answers 202 (still working), 502,
503 or 504, or the connection fails. It gives up after about ten minutes. Any other
answer ends the step at once: a 200 prints the lines the in-repository freeze printed
and sets the step outputs, and a refusal prints the writer's message as an
``::error::`` line.

Actions logs are public. The log never names the writer URL, and each OIDC token
appears only in its own ``::add-mask::`` line.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping

AUDIENCE = "nvidia-nemo-release-writer"
RELEASE_PATH = "/github/release"
OPERATION = "code_freeze"
RETRY_STATUSES = frozenset({202, 502, 503, 504})
DEADLINE_SECONDS = 600
BACKOFF_SECONDS = (2, 4, 8, 16, 30)
OIDC_ATTEMPTS = 3
OIDC_BACKOFF_SECONDS = (1, 2)
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 65_536
MAX_OIDC_BYTES = 16_384
MAX_MESSAGE_CHARS = 1024
DEFAULT_SERVER_URL = "https://github.com"
USER_AGENT = "fw-ci-templates-release-writer"
OIDC_SHAPE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}")
CODE_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
SHA_SHAPE = re.compile(r"[0-9a-f]{40}")
BRANCH_SHAPE = re.compile(r"(?!-)(?!.*(?:\.\.|@\{|//))[^\x00-\x20\x7f~^:?*\[\\]{1,255}")
REPOSITORY_SHAPE = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}"
)
TRANSPORT_ERRORS = (OSError, http.client.HTTPException)
MISSING_OIDC = (
    "This job cannot request an OIDC token. Grant `id-token: write` to the job and, "
    "for a reusable workflow, to the calling job."
)
ALREADY_AT_CUTOFF = "The release branch already points to the verified cutoff."
FIELDS = (
    ("inputs", "release_type", "RELEASE_TYPE", "text"),
    ("inputs", "freeze_commit", "FREEZE_COMMIT", "text"),
    ("inputs", "dry_run", "DRY_RUN", "flag"),
    ("settings", "library_name", "LIBRARY_NAME", "text"),
    ("settings", "python_package", "PYTHON_PACKAGE", "text"),
    ("settings", "has_src_dir", "HAS_SRC_DIR", "flag"),
    ("settings", "freeze_source_branch", "FREEZE_SOURCE_BRANCH", "text"),
    ("settings", "packaging", "PACKAGING", "text"),
    ("settings", "release_branch_prefix", "RELEASE_BRANCH_PREFIX", "text"),
    ("settings", "next_pre_release", "NEXT_PRE_RELEASE", "text"),
    ("settings", "next_dev", "NEXT_DEV", "text"),
)

Reply = tuple[int, bytes]


class ActionError(Exception):
    """A failure whose message names no URL or token and is safe to print."""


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


def freeze_request(environ: Mapping[str, str]) -> dict:
    """Build the request body, without the OIDC token, from the step environment.

    Args:
        environ: The step environment, with each action input in its own variable.

    Returns:
        The operation with its ``inputs`` and ``settings`` objects.

    Raises:
        ActionError: A boolean input is neither ``true`` nor ``false``.
    """
    request: dict = {"operation": OPERATION, "inputs": {}, "settings": {}}
    for section, field, variable, kind in FIELDS:
        raw = environ.get(variable, "")
        request[section][field] = flag(variable, raw) if kind == "flag" else raw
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
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> Reply:
    """Post the request with a fresh OIDC token until the writer gives a final answer.

    Args:
        url: The release endpoint.
        request: The body without the OIDC token.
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
            {"id_token": token, **request}, separators=(",", ":")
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
                "Re-run the job to resume the same freeze."
            )
        if status == 202:
            say(
                f"The release writer is still working on this freeze ({detail}); "
                f"asking again in {delay} s."
            )
        else:
            say(
                f"::warning::Release writer attempt {attempt} failed: {detail}; "
                f"retrying in {delay} s."
            )
        sleep(delay)


def refusal(status: int, raw: bytes, hostname: str) -> ActionError:
    """Turn a final non-200 reply into the writer's message, or into its codes.

    The writer repeats the in-repository freeze's error text in ``message`` next to
    its ``error`` code. The message is printed only with a valid code, as one printable
    line that does not name the writer host; a gateway reply has no code.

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
    if (
        code(body.get("error")) != "<invalid>"
        and is_line(message, MAX_MESSAGE_CHARS)
        and hostname.lower() not in message.lower()
    ):
        say(f"The release writer refused the request: {described}.")
        return ActionError(message)
    return ActionError(f"The release writer refused the request: {described}.")


def pull_request_fields(pull: object, server: str, repository: str) -> dict[str, str]:
    """Validate the bump pull request the writer reports, or fail.

    Args:
        pull: The ``bump.pull_request`` value; ``None`` means the bump needed no PR.
        server: The GitHub server URL.
        repository: This run's ``owner/name``.

    Returns:
        The pull request number, URL and operation, or empty values without a PR.
    """
    if pull is None:
        return {"number": "", "url": "", "operation": ""}
    if not isinstance(pull, dict):
        raise ActionError("The release writer returned an invalid pull request.")
    number = pull.get("number")
    if not (isinstance(number, int) and not isinstance(number, bool) and number > 0):
        raise ActionError("The release writer returned an invalid pull request number.")
    if pull.get("url") != f"{server}/{repository}/pull/{number}":
        raise ActionError(
            "The release writer returned a pull request URL for another repository."
        )
    if pull.get("operation") not in ("created", "updated"):
        raise ActionError(
            "The release writer returned an invalid pull request operation."
        )
    return {"number": str(number), "url": pull["url"], "operation": pull["operation"]}


def plan_fields(plan: object) -> dict[str, str]:
    """Validate the planned branch, cutoff, next version and bump branch, or fail."""
    if not isinstance(plan, dict):
        raise ActionError("The release writer returned no plan.")
    checks = {
        "release_branch": is_branch,
        "cutoff": is_sha,
        "next_version": is_line,
        "bump_branch": is_branch,
    }
    for name, check in checks.items():
        if not check(plan.get(name)):
            raise ActionError(f"The release writer returned an invalid {name}.")
    return {name: plan[name] for name in checks}


def live_effects(
    body: dict, plan: dict[str, str], request: dict, repository: str, server: str
) -> tuple[list[str], dict[str, str]]:
    """Check a live freeze's branch and bump results and derive today's lines for them.

    Args:
        body: The 200 body.
        plan: The validated plan.
        request: The request body without the OIDC token.
        repository: This run's ``owner/name``.
        server: The GitHub server URL.

    Returns:
        The already-points and pull request lines, and the pull request fields.

    Raises:
        ActionError: A result is missing or invalid.
    """
    lines = []
    branch_result = body.get("release_branch_result")
    if branch_result not in ("created", "exists_at_cutoff"):
        raise ActionError(
            "The release writer returned an invalid release_branch_result."
        )
    if branch_result == "exists_at_cutoff":
        lines.append(ALREADY_AT_CUTOFF)
    bump = body.get("bump")
    if not isinstance(bump, dict):
        raise ActionError("The release writer returned no version bump.")
    pull = pull_request_fields(bump.get("pull_request"), server, repository)
    if pull["number"]:
        owner = repository.split("/", 1)[0]
        base = request["settings"]["freeze_source_branch"]
        lines.append(
            f"{pull['operation'].capitalize()} pull request #{pull['number']} "
            f"({owner}:{plan['bump_branch']} => {base})"
        )
    return lines, pull


def freeze_result(
    raw: bytes, request: dict, repository: str, server: str
) -> tuple[list[str], dict[str, str]]:
    """Check a 200 answer and derive the log lines and step outputs of today's freeze.

    Args:
        raw: The 200 body.
        request: The request body without the OIDC token.
        repository: This run's ``owner/name``.
        server: The GitHub server URL.

    Returns:
        The lines to print and the step outputs.

    Raises:
        ActionError: The answer does not match the request or holds an invalid value.
    """
    body = json_object(raw)
    request_id = code(body.get("request_id"))
    dry_run = request["inputs"]["dry_run"]
    expected = "planned" if dry_run else "succeeded"
    if body.get("state") != expected:
        raise ActionError(
            f"The release writer answered state={code(body.get('state'))}, "
            f"not {expected} (request_id={request_id})."
        )
    plan = plan_fields(body.get("plan"))
    resumed = (
        " It resumed this run's earlier request." if body.get("resumed") is True else ""
    )
    outcome = "planned" if dry_run else "completed"
    lines = [
        f"The release writer {outcome} the freeze (request_id={request_id}).{resumed}",
        f"version={plan['release_branch']}",
    ]
    pull = {"number": "", "url": "", "operation": ""}
    if not dry_run:
        effect_lines, pull = live_effects(body, plan, request, repository, server)
        lines += effect_lines
    outputs = {
        "release-branch": plan["release_branch"],
        "cutoff": plan["cutoff"],
        "version": plan["next_version"],
        "pull-request-number": pull["number"],
        "pull-request-url": pull["url"],
        "pull-request-operation": pull["operation"],
    }
    return lines, outputs


def write_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append single-line step outputs; no value holds a line break."""
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={value}\n")


def freeze(
    environ: Mapping[str, str],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Request the freeze, then print today's lines and set the step outputs.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.
        clock: Returns monotonic seconds.

    Raises:
        ActionError: The inputs are invalid, the writer refused, or it gave no valid
            answer in time.
    """
    url = release_url(environ.get("OIDC_EXCHANGE_URL", ""))
    hostname = urllib.parse.urlsplit(url).hostname or ""
    request = freeze_request(environ)
    repository = required(environ, "GITHUB_REPOSITORY")
    if not REPOSITORY_SHAPE.fullmatch(repository):
        raise ActionError("GITHUB_REPOSITORY is not an owner/name repository slug.")
    server = (environ.get("GITHUB_SERVER_URL") or DEFAULT_SERVER_URL).rstrip("/")
    output_path = required(environ, "GITHUB_OUTPUT")
    status, raw = post_until_answered(url, request, environ, sleep, clock)
    if status != 200:
        raise refusal(status, raw, hostname)
    lines, outputs = freeze_result(raw, request, repository, server)
    for line in lines:
        say(line)
    write_outputs(output_path, outputs)


def main(environ: Mapping[str, str]) -> int:
    """Run the freeze request and print failures as workflow errors without tracebacks.

    A traceback could quote a URL or header, so unexpected errors print only their type.

    Args:
        environ: The step environment.

    Returns:
        The process exit code.
    """
    try:
        freeze(environ)
    except ActionError as error:
        say(f"::error::{escape(str(error))}")
        return 1
    except Exception as error:
        say(f"::error::Unexpected {type(error).__name__} in the release writer action.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(os.environ))
