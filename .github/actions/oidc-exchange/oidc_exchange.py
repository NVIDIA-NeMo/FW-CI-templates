# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exchange this job's GitHub Actions OIDC token for a short-lived GitHub App token.

``mint`` requests an OIDC token for the fixed audience of the organization's OIDC exchange
service and posts it with the requested permissions to ``<url>/github/token``. It checks that
the returned token names this repository and exactly those permissions, masks it and writes
the step outputs. ``revoke`` deletes the token in ``APP_TOKEN`` and only warns when GitHub does
not confirm it.

Actions logs are public. The log never names the exchange URL, and each token appears only in
its own ``::add-mask::`` line.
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
from datetime import datetime

AUDIENCE = "nvidia-nemo-oidc-exchange"
TOKEN_PATH = "/github/token"
ATTEMPTS = 3
BACKOFF_SECONDS = (1, 2)
RETRY_STATUSES = frozenset({502, 503})
TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 65_536
DEFAULT_API_URL = "https://api.github.com"
USER_AGENT = "fw-ci-templates-oidc-exchange"
LEVELS = frozenset({"read", "write"})
PERMISSION_NAME = re.compile(r"[a-z][a-z_]{0,63}")
OIDC_SHAPE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}")
TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_.-]{1,4096}")
CODE_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
TIMESTAMP_SHAPE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z")
REPOSITORY_SHAPE = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}"
)
MAX_OIDC_BYTES = 16_384
TRANSPORT_ERRORS = (OSError, http.client.HTTPException)
MISSING_OIDC = (
    "This job cannot request an OIDC token. Grant `id-token: write` to the job and, "
    "for a reusable workflow, to the calling job."
)

Reply = tuple[int, bytes]


class ActionError(Exception):
    """A failure whose message names no URL or token and is safe to print."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so a bearer or OIDC token never follows a ``Location`` header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return no follow-up request; urllib then reports the redirect as an HTTP error."""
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


def send_with_retry(
    build: Callable[[], urllib.request.Request],
    label: str,
    sleep: Callable[[float], None],
) -> Reply:
    """Send a request up to ``ATTEMPTS`` times, retrying only 502, 503 and transport failures.

    Args:
        build: Builds a fresh request for each attempt.
        label: Names the endpoint in warnings and errors.
        sleep: Waits between attempts.

    Returns:
        The first reply that is not retried, or the last 502 or 503 reply.

    Raises:
        ActionError: Every attempt failed in transport.
    """
    outcome: Reply | BaseException | None = None
    for attempt in range(1, ATTEMPTS + 1):
        if attempt > 1:
            sleep(BACKOFF_SECONDS[attempt - 2])
        try:
            outcome = send(build())
        except TRANSPORT_ERRORS as error:
            outcome = error
        if not isinstance(outcome, BaseException) and outcome[0] not in RETRY_STATUSES:
            return outcome
        detail = (
            f"HTTP {outcome[0]}"
            if not isinstance(outcome, BaseException)
            else transport_name(outcome)
        )
        print(
            f"::warning::{label} attempt {attempt}/{ATTEMPTS} failed: {detail}.",
            flush=True,
        )
    if isinstance(outcome, BaseException):
        raise ActionError(
            f"Could not reach the {label} after {ATTEMPTS} attempts ({transport_name(outcome)})."
        )
    return outcome


def json_object(raw: bytes) -> dict:
    """Decode a JSON object, or return an empty one for any other body."""
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return {}
    return document if isinstance(document, dict) else {}


def is_code(value: object) -> bool:
    """Report whether a value is an error code or request ID without dots, colons or slashes."""
    return isinstance(value, str) and CODE_SHAPE.fullmatch(value) is not None


def code(value: object) -> str:
    """Return an error code or request ID as is, or a placeholder; it could otherwise name a host."""
    return value if is_code(value) else "<invalid>"


def is_timestamp(value: object) -> bool:
    """Report whether a value is a valid ISO-8601 UTC timestamp such as 2026-01-31T12:00:00Z."""
    if not isinstance(value, str) or not TIMESTAMP_SHAPE.fullmatch(value):
        return False
    try:
        datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return False
    return True


def is_repository(value: object) -> bool:
    """Report whether a value is a GitHub ``owner/name`` repository slug."""
    return isinstance(value, str) and REPOSITORY_SHAPE.fullmatch(value) is not None


def mask(secret: str) -> None:
    """Register a secret with the runner before anything else can print or store it."""
    print(f"::add-mask::{secret}", flush=True)


def token_url(base_url: str) -> str:
    """Build the token endpoint from the exchange base URL without ever echoing it.

    Args:
        base_url: The https base URL of the exchange service.

    Returns:
        The base URL with ``/github/token`` appended to its path.

    Raises:
        ActionError: The URL is empty, not https, or carries credentials, a query or a fragment.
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
        parts._replace(path=parts.path.rstrip("/") + TOKEN_PATH)
    )


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    """Build a JSON object and refuse repeated keys."""
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("repeated key")
    return dict(pairs)


def requested_permissions(raw: str) -> dict[str, str]:
    """Parse the ``permissions`` input into the exchange's permission shape.

    Args:
        raw: A JSON object of permission names to ``read`` or ``write``.

    Returns:
        The permissions.

    Raises:
        ActionError: The input is not a non-empty object of valid names and levels.
    """
    invalid = ActionError(
        'permissions must be a non-empty JSON object of read or write levels, such as {"members":"read"}.'
    )
    try:
        value = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise invalid from None
    if not isinstance(value, dict) or not value:
        raise invalid
    if not all(
        PERMISSION_NAME.fullmatch(name) and isinstance(level, str) and level in LEVELS
        for name, level in value.items()
    ):
        raise invalid
    return value


def required(environ: Mapping[str, str], name: str) -> str:
    """Return a runner-provided variable or fail with its name."""
    value = environ.get(name, "")
    if not value:
        raise ActionError(
            f"{name} is not set; run this action inside a GitHub Actions job."
        )
    return value


def oidc_request(environ: Mapping[str, str]) -> Callable[[], urllib.request.Request]:
    """Build the runner's OIDC token request for the exchange audience.

    Args:
        environ: The step environment.

    Returns:
        A builder for the request.

    Raises:
        ActionError: The job has no ``id-token: write`` permission.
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
    return lambda: urllib.request.Request(audience_url, headers=headers)


def oidc_token(environ: Mapping[str, str], sleep: Callable[[float], None]) -> str:
    """Fetch and mask this job's OIDC token for the exchange audience.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Returns:
        The OIDC token.

    Raises:
        ActionError: The job cannot request a token or GitHub did not issue one.
    """
    status, raw = send_with_retry(
        oidc_request(environ), "GitHub OIDC token service", sleep
    )
    value = json_object(raw).get("value") if status == 200 else None
    if not (
        isinstance(value, str)
        and len(value) <= MAX_OIDC_BYTES
        and OIDC_SHAPE.fullmatch(value)
    ):
        raise ActionError(f"GitHub did not issue an OIDC token (HTTP {status}).")
    mask(value)
    return value


def exchange_request(url: str, body: bytes) -> urllib.request.Request:
    """Build the exchange request with one explicit Content-Length and no chunked framing."""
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


def refusal(status: int, raw: bytes) -> ActionError:
    """Describe a refusal by status, error, reason and request ID only."""
    body = json_object(raw)
    fields = " ".join(
        f"{name}={code(body[name])}"
        for name in ("error", "reason", "request_id")
        if name in body
    )
    return ActionError(
        f"The OIDC exchange service refused the request: HTTP {status} {fields}".rstrip()
        + "."
    )


def accepted_permissions(requested: dict[str, str], granted: object) -> bool:
    """Accept exactly the requested permissions, optionally with GitHub's ``metadata: read``."""
    return granted in (requested, {**requested, "metadata": "read"})


def printable_permissions(permissions: object) -> str:
    """Render granted permissions only when every name and level is a plain code."""
    printable = (
        isinstance(permissions, dict)
        and len(permissions) <= 64
        and all(
            isinstance(name, str) and PERMISSION_NAME.fullmatch(name) and is_code(level)
            for name, level in permissions.items()
        )
    )
    return json.dumps(permissions, sort_keys=True) if printable else "<invalid>"


def grant_problem(grant: dict, repository: str, requested: dict[str, str]) -> str:
    """Return why a minted token must not be used, or an empty string.

    Args:
        grant: The exchange service's 200 response.
        repository: This job's ``owner/repo``.
        requested: The requested permissions.

    Returns:
        A printable reason that never echoes the returned repository, or ``""`` when the
        token names this repository and permission set.
    """
    if grant.get("repository") != repository:
        return f"Repository mismatch: the token is not for {repository}."
    permissions = grant.get("permissions")
    if not accepted_permissions(requested, permissions):
        return (
            f"Permission mismatch: the token grants {printable_permissions(permissions)}, "
            f"not the requested {json.dumps(requested, sort_keys=True)}."
        )
    if not is_timestamp(grant.get("expires_at")):
        return "The exchange response has no valid expires_at."
    if not is_code(grant.get("request_id")):
        return "The exchange response has no valid request_id."
    return ""


def api_url(environ: Mapping[str, str]) -> str:
    """Return the GitHub REST base URL of this runner."""
    return (environ.get("GITHUB_API_URL") or DEFAULT_API_URL).rstrip("/")


def revoke_token(token: str, base: str) -> bool:
    """Revoke an installation token and warn when GitHub does not confirm it.

    Args:
        token: The installation token.
        base: The GitHub REST base URL.

    Returns:
        Whether GitHub answered 204.
    """
    request = urllib.request.Request(
        f"{base}/installation/token",
        method="DELETE",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        status, _ = send(request)
    except TRANSPORT_ERRORS as error:
        detail = transport_name(error)
    else:
        if status == 204:
            print("Revoked the App token.", flush=True)
            return True
        detail = f"HTTP {status}"
    print(
        f"::warning::Could not revoke the App token ({detail}); it expires within an hour.",
        flush=True,
    )
    return False


def write_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append single-line step outputs; every value was checked to hold no line break."""
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={value}\n")


def mint(
    environ: Mapping[str, str], sleep: Callable[[float], None] = time.sleep
) -> None:
    """Request, verify, mask and publish one exchanged token.

    Args:
        environ: The step environment.
        sleep: Waits between attempts.

    Raises:
        ActionError: The inputs are invalid, the exchange refused, or the token did not match.
    """
    url = token_url(environ.get("OIDC_EXCHANGE_URL", ""))
    requested = requested_permissions(environ.get("REQUESTED_PERMISSIONS", ""))
    repository = required(environ, "GITHUB_REPOSITORY")
    if not is_repository(repository):
        raise ActionError("GITHUB_REPOSITORY is not an owner/name repository slug.")
    output_path = required(environ, "GITHUB_OUTPUT")
    id_token = oidc_token(environ, sleep)
    body = json.dumps(
        {"id_token": id_token, "permissions": requested}, separators=(",", ":")
    ).encode()
    status, raw = send_with_retry(
        lambda: exchange_request(url, body), "OIDC exchange service", sleep
    )
    if status != 200:
        raise refusal(status, raw)
    grant = json_object(raw)
    token = grant.get("token")
    if not isinstance(token, str) or not TOKEN_SHAPE.fullmatch(token):
        raise ActionError(
            f"The OIDC exchange service returned no usable token (request_id={code(grant.get('request_id'))})."
        )
    mask(token)
    problem = grant_problem(grant, repository, requested)
    if problem:
        revoked = revoke_token(token, api_url(environ))
        state = "was revoked" if revoked else "could not be revoked"
        raise ActionError(
            f"{problem} The token {state} (request_id={code(grant.get('request_id'))})."
        )
    write_outputs(
        output_path,
        {
            "token": token,
            "expires-at": grant["expires_at"],
            "request-id": grant["request_id"],
        },
    )
    print(
        f"Issued an App token for {repository} with permissions "
        f"{json.dumps(grant['permissions'], sort_keys=True)}, expiring {grant['expires_at']} "
        f"(request_id={grant['request_id']}).",
        flush=True,
    )


def revoke(environ: Mapping[str, str]) -> None:
    """Revoke the token in ``APP_TOKEN``; an empty token needs nothing."""
    token = environ.get("APP_TOKEN", "")
    if not token:
        print("No App token to revoke.", flush=True)
        return
    if not TOKEN_SHAPE.fullmatch(token):
        print(
            "::warning::The token input is malformed; nothing was revoked.",
            flush=True,
        )
        return
    revoke_token(token, api_url(environ))


COMMANDS: dict[str, Callable[[Mapping[str, str]], None]] = {
    "mint": mint,
    "revoke": revoke,
}


def main(argv: list[str], environ: Mapping[str, str]) -> int:
    """Run one command and print failures as workflow errors without tracebacks.

    A traceback could quote a URL or header, so unexpected errors print only their type.

    Args:
        argv: The command, ``mint`` or ``revoke``.
        environ: The step environment.

    Returns:
        The process exit code.
    """
    command = COMMANDS.get(argv[0] if argv else "")
    try:
        if command is None:
            raise ActionError("Usage: oidc_exchange.py mint|revoke")
        command(environ)
    except ActionError as error:
        print(f"::error::{error}", flush=True)
        return 1
    except Exception as error:
        print(
            f"::error::Unexpected {type(error).__name__} in the OIDC exchange action.",
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
