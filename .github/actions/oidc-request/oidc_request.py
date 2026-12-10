# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Send this job's GitHub Actions OIDC token to a request route of the OIDC exchange service.

``sso-member`` asks whether the run's requester is in the NVIDIA SSO roster and writes the
``is_member`` step output as ``true`` or ``false``. ``sso-logins`` asks the same route about a list
of logins and writes the ``members`` step output, a JSON object that maps each login to ``true``
or ``false``. ``nvskills-ci`` asks the service to request NVSkills CI for the run's pull request.
It prints the service's summary, writes it to the step summary and fails only when the service
refused the request.

A membership lookup changes nothing, so the client posts it again, each time with a fresh OIDC
token, after a 502, 503 or 504 or a transport failure, three attempts in all. An NVSkills CI
request is posted once, like today's dispatch: after any failure it may already have been
dispatched, so the step fails instead.

Actions logs are public. The log never names the service URL or host, and each OIDC token appears
only in its own ``::add-mask::`` line. ``sso-logins`` never prints a login or an answer.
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
from typing import NamedTuple

AUDIENCE = "nvidia-nemo-oidc-exchange"
SERVICE = "OIDC exchange service"
BACKOFF_SECONDS = (2, 4)
OIDC_ATTEMPTS = 3
OIDC_BACKOFF_SECONDS = (1, 2)
OIDC_RETRY_STATUSES = frozenset({502, 503})
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 65_536
MAX_OIDC_BYTES = 16_384
MAX_SUMMARY_CHARS = 1024
MAX_SUMMARY_LINES = 8
USER_AGENT = "fw-ci-templates-oidc-request"
OIDC_SHAPE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}")
CODE_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
ID_SHAPE = re.compile(r"[1-9][0-9]{0,17}")
WORKFLOW_COMMAND_PREFIXES = ("::", "##[")
NVSKILLS_STATES = frozenset({"refused", "skipped", "dispatched"})
TRANSPORT_ERRORS = (OSError, http.client.HTTPException)
MISSING_OIDC = (
    "This job cannot request an OIDC token. Grant `id-token: write` to the job and, "
    "for a reusable workflow, to the calling job."
)

Reply = tuple[int, bytes]


class Route(NamedTuple):
    """One request route and how often it is safe to post it.

    Attributes:
        path: The path appended to the service base URL.
        attempts: How many times the request may be posted; 1 never posts it again.
        retry_statuses: Replies after which the request is posted again, like a transport
            failure, while attempts remain.
    """

    path: str
    attempts: int
    retry_statuses: frozenset[int]


SSO_MEMBER = Route("/github/sso-member", 3, frozenset({502, 503, 504}))
NVSKILLS_CI = Route("/github/nvskills-ci", 1, frozenset())


class ActionError(Exception):
    """A failure whose message names no URL or token and is safe to print."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so an OIDC token never follows a ``Location`` header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return no follow-up request; urllib then reports the redirect as an HTTP error."""
        return None


def say(line: str) -> None:
    """Print one log line and flush it so it interleaves correctly with the runner."""
    print(line, flush=True)


def escape(message: str) -> str:
    """Escape a workflow command message the way the Actions toolkit does."""
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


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


def unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    """Build a JSON object, refusing a repeated key, whose earlier values JSON would drop.

    Raises:
        ValueError: A key appears more than once.
    """
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("repeated JSON key")
    return dict(pairs)


def unique_json_object(raw: bytes) -> dict:
    """Decode a JSON object without repeated keys, or return an empty one for any other body."""
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return {}
    return document if isinstance(document, dict) else {}


def code(value: object) -> str:
    """Return an error code or request ID as is, or a placeholder; it could otherwise name a host."""
    return (
        value if isinstance(value, str) and CODE_SHAPE.fullmatch(value) else "<invalid>"
    )


def reply_codes(status: int, raw: bytes) -> str:
    """Describe a reply by its status and its plain-code fields only."""
    body = json_object(raw)
    fields = [
        f"{name}={code(body[name])}"
        for name in ("error", "reason", "request_id")
        if name in body
    ]
    return " ".join([f"HTTP {status}", *fields])


def service_url(base_url: str, path: str) -> str:
    """Build a route URL from the service base URL without ever echoing it.

    Args:
        base_url: The https base URL of the OIDC exchange service.
        path: The route path.

    Returns:
        The base URL with the route path appended to its path.

    Raises:
        ActionError: The URL is empty, not https, or has credentials, a query or a fragment.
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
    return urllib.parse.urlunsplit(parts._replace(path=parts.path.rstrip("/") + path))


def required(environ: Mapping[str, str], name: str) -> str:
    """Return a runner-provided variable or fail with its name."""
    value = environ.get(name, "")
    if not value:
        raise ActionError(
            f"{name} is not set; run this action inside a GitHub Actions job."
        )
    return value


def oidc_token(environ: Mapping[str, str], sleep: Callable[[float], None]) -> str:
    """Fetch and mask a fresh OIDC token for the exchange audience.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The OIDC token.

    Raises:
        ActionError: The job cannot request a token, or GitHub issued none in three attempts.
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
        if status not in OIDC_RETRY_STATUSES:
            break
    raise ActionError(f"GitHub did not issue an OIDC token ({detail}).")


def service_request(url: str, body: bytes) -> urllib.request.Request:
    """Build a route request with one explicit Content-Length and no chunked framing."""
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


def post(
    route: Route,
    url: str,
    fields: Mapping[str, object],
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
) -> Reply:
    """Post the request with a fresh OIDC token, again only after a failure the route retries.

    Args:
        route: The route and its retry rules.
        url: The route URL.
        fields: The request fields besides the OIDC token.
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The first reply that is not retried, or the last retried reply.

    Raises:
        ActionError: No OIDC token was issued, or the request failed in transport on its only
            or last attempt.
    """
    last: Reply | BaseException | None = None
    for attempt in range(1, route.attempts + 1):
        if attempt > 1:
            sleep(BACKOFF_SECONDS[attempt - 2])
        token = oidc_token(environ, sleep)
        body = json.dumps({"id_token": token, **fields}, separators=(",", ":")).encode()
        try:
            last = send(service_request(url, body))
        except TRANSPORT_ERRORS as error:
            if route.attempts == 1:
                raise ActionError(
                    f"The {SERVICE} did not answer ({transport_name(error)}). The request "
                    "may have been carried out, so it is not sent again."
                ) from None
            last = error
            detail = transport_name(error)
        else:
            if last[0] not in route.retry_statuses:
                return last
            detail = reply_codes(*last)
        say(
            f"::warning::{SERVICE} attempt {attempt}/{route.attempts} failed: {detail}."
        )
    if isinstance(last, BaseException):
        raise ActionError(
            f"Could not reach the {SERVICE} after {route.attempts} attempts "
            f"({transport_name(last)})."
        )
    return last


def refusal(route: Route, status: int, raw: bytes) -> ActionError:
    """Describe a final non-200 reply by its status and plain-code fields only.

    Args:
        route: The route that answered.
        status: The HTTP status.
        raw: The reply body.

    Returns:
        The error to print; for a request that is posted once, it says why after a 5xx.
    """
    message = f"The {SERVICE} refused the request: {reply_codes(status, raw)}."
    if route.attempts == 1 and status >= 500:
        message += " The request may have been carried out, so it is not sent again."
    return ActionError(message)


def write_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append single-line step outputs; no value holds a line break."""
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={value}\n")


def sso_member(
    environ: Mapping[str, str], sleep: Callable[[float], None] = time.sleep
) -> int:
    """Look up the requester's NVIDIA SSO membership and write ``is_member``.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The exit code, 0.

    Raises:
        ActionError: The input is invalid, the service refused, or it answered no boolean.
    """
    url = service_url(environ.get("OIDC_EXCHANGE_URL", ""), SSO_MEMBER.path)
    output_path = required(environ, "GITHUB_OUTPUT")
    status, raw = post(SSO_MEMBER, url, {}, environ, sleep)
    if status != 200:
        raise refusal(SSO_MEMBER, status, raw)
    body = json_object(raw)
    request_id = code(body.get("request_id"))
    is_member = body.get("is_member")
    if not isinstance(is_member, bool):
        raise ActionError(
            f"The {SERVICE} answered no is_member boolean (request_id={request_id})."
        )
    value = "true" if is_member else "false"
    write_outputs(output_path, {"is_member": value})
    say(f"NVIDIA SSO membership: is_member={value} (request_id={request_id}).")
    return 0


def requested_logins(raw: str) -> list[str]:
    """Parse the ``LOGINS`` input, keeping the first occurrence of each login.

    Args:
        raw: A JSON array of GitHub logins.

    Returns:
        The distinct logins in input order.

    Raises:
        ActionError: The input is not a non-empty JSON array of non-empty, printable strings.
    """
    try:
        logins = json.loads(raw)
    except (ValueError, RecursionError):
        logins = None
    if (
        not isinstance(logins, list)
        or not logins
        or not all(isinstance(login, str) and login.isprintable() for login in logins)
        or not all(logins)
    ):
        raise ActionError("logins must be a non-empty JSON array of GitHub logins.")
    return list(dict.fromkeys(logins))


def answered_members(members: object, logins: list[str]) -> dict[str, bool] | None:
    """Return one answer per requested login, in request order, or ``None`` for any other shape.

    Args:
        members: The reply's ``members`` value.
        logins: The requested logins.

    Returns:
        Each login mapped to its JSON boolean, when ``members`` is an object with exactly the
        requested logins as keys and a boolean for each.
    """
    if (
        not isinstance(members, dict)
        or set(members) != set(logins)
        or not all(isinstance(value, bool) for value in members.values())
    ):
        return None
    return {login: members[login] for login in logins}


def sso_logins(
    environ: Mapping[str, str], sleep: Callable[[float], None] = time.sleep
) -> int:
    """Look up the NVIDIA SSO membership of each given login and write ``members``.

    The lookup retries like ``sso-member``. The log names neither a login nor an answer.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The exit code, 0.

    Raises:
        ActionError: The input is invalid, the service refused, or it answered no boolean for
            some login.
    """
    url = service_url(environ.get("OIDC_EXCHANGE_URL", ""), SSO_MEMBER.path)
    output_path = required(environ, "GITHUB_OUTPUT")
    logins = requested_logins(environ.get("LOGINS", ""))
    status, raw = post(SSO_MEMBER, url, {"logins": logins}, environ, sleep)
    if status != 200:
        raise refusal(SSO_MEMBER, status, raw)
    body = unique_json_object(raw)
    request_id = code(body.get("request_id"))
    members = answered_members(body.get("members"), logins)
    if members is None:
        raise ActionError(
            f"The {SERVICE} answered no membership boolean for each login "
            f"(request_id={request_id})."
        )
    write_outputs(output_path, {"members": json.dumps(members, separators=(",", ":"))})
    say(
        f"NVIDIA SSO membership: answered for {len(members)} logins "
        f"(request_id={request_id})."
    )
    return 0


def nvskills_fields(environ: Mapping[str, str]) -> dict[str, int]:
    """Collect the pull request number and comment ID of a comment run as JSON integers.

    A push run has neither, and an invalid value is left out; the service then answers with
    today's refusal for a comment run without a pull request number.
    """
    fields = {}
    for name, variable in (
        ("issue_number", "ISSUE_NUMBER"),
        ("comment_id", "COMMENT_ID"),
    ):
        raw = environ.get(variable, "")
        if ID_SHAPE.fullmatch(raw):
            fields[name] = int(raw)
    return fields


def printable_summary(summary: str, hostname: str) -> bool:
    """Report whether the service's summary is safe to print and to write to the step summary.

    Args:
        summary: The summary.
        hostname: The service host, which must never appear in the log.

    Returns:
        Whether the summary is a few printable lines that hold no workflow command and do not
        name the service host.
    """
    lines = summary.split("\n")
    return (
        len(summary) <= MAX_SUMMARY_CHARS
        and len(lines) <= MAX_SUMMARY_LINES
        and all(line.isprintable() for line in lines)
        and not any(
            line.lstrip().startswith(WORKFLOW_COMMAND_PREFIXES) for line in lines
        )
        and hostname.lower() not in summary.lower()
    )


def nvskills_ci(
    environ: Mapping[str, str], sleep: Callable[[float], None] = time.sleep
) -> int:
    """Request NVSkills CI and replay today's log, step summary and exit code.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The exit code: 1 when the service refused the request, else 0.

    Raises:
        ActionError: The input is invalid, the service refused, or it answered no valid state.
    """
    url = service_url(environ.get("OIDC_EXCHANGE_URL", ""), NVSKILLS_CI.path)
    hostname = urllib.parse.urlsplit(url).hostname or ""
    summary_path = required(environ, "GITHUB_STEP_SUMMARY")
    status, raw = post(NVSKILLS_CI, url, nvskills_fields(environ), environ, sleep)
    if status != 200:
        raise refusal(NVSKILLS_CI, status, raw)
    body = json_object(raw)
    request_id = code(body.get("request_id"))
    state, summary = body.get("state"), body.get("summary")
    if state not in NVSKILLS_STATES or not isinstance(summary, str):
        raise ActionError(
            f"The {SERVICE} answered no valid NVSkills CI state (request_id={request_id})."
        )
    if summary and printable_summary(summary, hostname):
        say(summary)
        with open(summary_path, "a", encoding="utf-8") as step_summary:
            step_summary.write(summary + "\n")
    elif summary:
        say(
            f"::warning::The {SERVICE} answered a summary that is not safe to print "
            f"(request_id={request_id})."
        )
    say(f"NVSkills CI request {state} (request_id={request_id}).")
    return 1 if state == "refused" else 0


COMMANDS: dict[str, Callable[[Mapping[str, str]], int]] = {
    "sso-member": sso_member,
    "sso-logins": sso_logins,
    "nvskills-ci": nvskills_ci,
}


def main(argv: list[str], environ: Mapping[str, str]) -> int:
    """Run one command and print failures as workflow errors without tracebacks.

    A traceback could quote a URL or header, so unexpected errors print only their type.

    Args:
        argv: The command, ``sso-member``, ``sso-logins`` or ``nvskills-ci``.
        environ: The step environment.

    Returns:
        The process exit code.
    """
    command = COMMANDS.get(argv[0] if argv else "")
    try:
        if command is None:
            raise ActionError(
                "Usage: oidc_request.py sso-member|sso-logins|nvskills-ci"
            )
        return command(environ)
    except ActionError as error:
        say(f"::error::{escape(str(error))}")
        return 1
    except Exception as error:
        say(f"::error::Unexpected {type(error).__name__} in the OIDC request action.")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
