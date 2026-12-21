# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Run one Fern CLI command for this job through the organization's CI-Events Fern docs service.

The service holds the Fern token. It runs only the commands the repository's grant names, with
the pinned CLI version and arguments the grant renders, so the job sends a staged tree and two
optional parameters, never CLI arguments.

The client packs the regular files under ``directory`` into a gzip tar and talks to
``<url>/fern/docs`` with a fresh OIDC token for every request:

1. ``create`` declares the command, its parameters and the archive's size, sha256 and chunks.
2. ``upload`` sends the archive in base64 chunks of the size the service returns.
3. ``run`` queues the job, and ``status`` long-polls until it ``succeeded`` or ``failed``.
4. The CLI log goes to ``log-file`` and, unless ``echo-log`` is false, to the job log.
5. For ``library``, ``download`` fetches the files the command produced, which are unpacked back
   into ``directory``.

The step outputs ``url``, ``log-file`` and ``exit-code``, then exits with the CLI's exit code.
Each request is posted again with a fresh token after a 502, 503 or 504 or a transport failure,
until about 25 minutes have passed since the job was created.

Actions logs are public. The log never names the service URL or host, and each OIDC token
appears only in its own ``::add-mask::`` line.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

AUDIENCE = "nvidia-nemo-fern-docs"
DOCS_PATH = "/fern/docs"
COMMANDS = ("preview", "publish", "library")
LIBRARY = "library"
SUCCEEDED = "succeeded"
FINAL_STATES = frozenset({SUCCEEDED, "failed"})
STATES = FINAL_STATES | {"queued", "running"}
RETRY_STATUSES = frozenset({502, 503, 504})
DEADLINE_SECONDS = 1500
BACKOFF_SECONDS = (2, 4, 8, 16, 30)
POLL_PAUSE_SECONDS = 2
OIDC_ATTEMPTS = 3
OIDC_BACKOFF_SECONDS = (1, 2)
TIMEOUT_SECONDS = 60
CHUNK_BYTES = 6_291_456
MAX_RESPONSE_BYTES = 10_485_760
MAX_OIDC_BYTES = 16_384
MAX_MESSAGE_CHARS = 1024
MAX_URL_CHARS = 1024
MAX_PATH_CHARS = 4096
USER_AGENT = "fw-ci-templates-fern-docs"
OIDC_SHAPE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}")
CODE_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
SHA_SHAPE = re.compile(r"[0-9a-f]{40}")
SHA256_SHAPE = re.compile(r"[0-9a-f]{64}")
PR_NUMBER_SHAPE = re.compile(r"[1-9][0-9]{0,17}")
SKIPPED_NAMES = frozenset({".git", "node_modules"})
TRANSPORT_ERRORS = (OSError, http.client.HTTPException)
ARCHIVE_ERRORS = (tarfile.TarError, EOFError, zlib.error, OSError)
MISSING_OIDC = (
    "This job cannot request an OIDC token. Grant `id-token: write` to the job and, "
    "for a reusable workflow, to the calling job."
)
REFUSAL_HINTS = {
    401: "The service did not accept this job's OIDC token.",
    403: "The repository's grant does not let this workflow, ref and event run the "
    "command.",
    404: "The service no longer knows this job, for example after a restart. Re-run the "
    "job.",
    413: "The staged tree or one of its chunks is larger than the service accepts.",
}

Reply = tuple[int, bytes]


class ActionError(Exception):
    """A failure whose message names no URL or token and is safe to print."""


@dataclass(frozen=True)
class Inputs:
    """The validated action inputs."""

    command: str
    directory: str
    parameters: dict
    log_file: str
    echo_log: bool


@dataclass(frozen=True)
class Session:
    """What every request to the service needs: where it goes, its tokens and its deadline."""

    url: str
    hostname: str
    environ: Mapping[str, str]
    sleep: Callable[[float], None]
    clock: Callable[[], float]
    deadline: float


@dataclass(frozen=True)
class Finished:
    """The validated final status of a job, apart from its log."""

    exit_code: int
    url: str
    result: dict | None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so an OIDC token never follows a ``Location`` header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return no follow-up request; urllib then reports the redirect as an error."""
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


def code(value: object) -> str:
    """Return an error code or request ID as is, or a placeholder for anything else."""
    return (
        value if isinstance(value, str) and CODE_SHAPE.fullmatch(value) else "<invalid>"
    )


def is_line(value: object, limit: int) -> bool:
    """Report whether a value is one printable line of 1 to ``limit`` characters."""
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def is_count(value: object) -> bool:
    """Report whether a value is a positive JSON integer."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def is_inside(root: str, path: str) -> bool:
    """Report whether a resolved path is the resolved root or lies beneath it."""
    return os.path.commonpath([root, path]) == root


def is_skipped(root: str, path: str) -> bool:
    """Report whether a resolved path inside the root has a ``.git`` or ``node_modules`` part."""
    parts = PurePosixPath(os.path.relpath(path, root)).parts
    return not SKIPPED_NAMES.isdisjoint(parts)


def chunk_count(size: int, chunk_bytes: int) -> int:
    """Return how many chunks of ``chunk_bytes`` hold ``size`` bytes."""
    return -(-size // chunk_bytes)


def service_url(base_url: str) -> str:
    """Build the Fern docs endpoint from the exchange base URL without ever echoing it.

    Args:
        base_url: The https base URL of the OIDC exchange service.

    Returns:
        The base URL with ``/fern/docs`` appended to its path.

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
        parts._replace(path=parts.path.rstrip("/") + DOCS_PATH)
    )


def required(environ: Mapping[str, str], name: str) -> str:
    """Return a runner-provided variable or fail with its name."""
    value = environ.get(name, "")
    if not value:
        raise ActionError(
            f"{name} is not set; run this action inside a GitHub Actions job."
        )
    return value


def read_parameters(environ: Mapping[str, str]) -> dict:
    """Read the optional ``pr-number`` and ``sha`` inputs the grant renders into argv.

    Args:
        environ: The step environment.

    Returns:
        ``pr_number`` as an integer and ``sha``, each only when it was given.

    Raises:
        ActionError: A given value is not a positive integer or a full commit SHA.
    """
    parameters: dict = {}
    pr_number = environ.get("PR_NUMBER", "")
    if pr_number:
        if not PR_NUMBER_SHAPE.fullmatch(pr_number):
            raise ActionError("pr-number must be a positive integer.")
        parameters["pr_number"] = int(pr_number)
    sha = environ.get("SHA", "")
    if sha:
        if not SHA_SHAPE.fullmatch(sha):
            raise ActionError("sha must be a full 40-character lowercase commit SHA.")
        parameters["sha"] = sha
    return parameters


def read_inputs(environ: Mapping[str, str]) -> Inputs:
    """Validate the action inputs, each passed in its own step environment variable.

    Args:
        environ: The step environment.

    Returns:
        The validated inputs.

    Raises:
        ActionError: An input is missing or invalid.
    """
    command = environ.get("COMMAND", "")
    if command not in COMMANDS:
        raise ActionError("command must be preview, publish or library.")
    directory = environ.get("DIRECTORY", "")
    if not is_line(directory, MAX_PATH_CHARS):
        raise ActionError("directory must name the staged tree root.")
    log_file = environ.get("LOG_FILE", "")
    if not is_line(log_file, MAX_PATH_CHARS):
        raise ActionError("log-file must name one file.")
    echo_log = environ.get("ECHO_LOG", "")
    if echo_log not in ("true", "false"):
        raise ActionError("echo-log must be true or false.")
    return Inputs(
        command, directory, read_parameters(environ), log_file, echo_log == "true"
    )


def tree_files(
    real_root: str, directory: str, prefix: str, ancestors: tuple[str, ...]
) -> list[tuple[str, str]]:
    """List the regular files under one directory, following links that stay inside the root.

    Args:
        real_root: The resolved staged tree root.
        directory: The resolved directory to list.
        prefix: The archive path of ``directory``, empty or ending in ``/``.
        ancestors: The resolved directories from the root down to ``directory``.

    Returns:
        ``(archive path, resolved file)`` for every regular file, in name order.

    Raises:
        ActionError: A link resolves outside the root, into a ``.git`` or ``node_modules``
            directory, back to a directory that holds it, or to nothing.
    """
    found: list[tuple[str, str]] = []
    for name in sorted(os.listdir(directory)):
        if name in SKIPPED_NAMES:
            continue
        relative = prefix + name
        path = os.path.join(directory, name)
        real = os.path.realpath(path)
        if not is_inside(real_root, real):
            raise ActionError(f"{relative} links outside directory.")
        if is_skipped(real_root, real):
            raise ActionError(f"{relative} links into .git or node_modules.")
        if os.path.isdir(real):
            if real in ancestors:
                raise ActionError(f"{relative} links to a directory that holds it.")
            found += tree_files(real_root, real, relative + "/", (*ancestors, real))
        elif os.path.isfile(real):
            found.append((relative, real))
        elif os.path.islink(path):
            raise ActionError(f"{relative} is a link that resolves to no file.")
    return found


def staged_files(directory: str) -> list[tuple[str, str]]:
    """List the regular files of the staged tree, or fail before any request.

    Args:
        directory: The staged tree root.

    Returns:
        ``(archive path, resolved file)`` for every regular file.

    Raises:
        ActionError: The root is no directory, cannot be read, holds no file or holds an
            unsafe link.
    """
    real_root = os.path.realpath(directory)
    if not os.path.isdir(real_root):
        raise ActionError("directory must name an existing directory.")
    try:
        files = tree_files(real_root, real_root, "", (real_root,))
    except OSError as error:
        raise ActionError(
            f"Could not read the staged tree ({type(error).__name__})."
        ) from None
    if not files:
        raise ActionError("directory holds no file to send.")
    return files


def pack(files: list[tuple[str, str]]) -> bytes:
    """Write the files into a gzip tar of regular files named by their archive paths.

    Args:
        files: ``(archive path, resolved file)`` pairs.

    Returns:
        The archive.

    Raises:
        ActionError: A file cannot be read.
    """
    buffer = io.BytesIO()
    try:
        with tarfile.open(
            fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT
        ) as tar:
            for relative, real in files:
                with open(real, "rb") as handle:
                    status = os.fstat(handle.fileno())
                    info = tarfile.TarInfo(relative)
                    info.size = status.st_size
                    info.mtime = int(status.st_mtime)
                    info.mode = 0o644
                    tar.addfile(info, handle)
    except OSError as error:
        raise ActionError(
            f"Could not pack the staged tree ({type(error).__name__})."
        ) from None
    return buffer.getvalue()


def archive_descriptor(data: bytes) -> dict:
    """Describe an archive the way ``create`` declares it."""
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "chunks": chunk_count(len(data), CHUNK_BYTES),
    }


def oidc_token(environ: Mapping[str, str], sleep: Callable[[float], None]) -> str:
    """Fetch and mask a fresh OIDC token for the Fern docs audience.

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


def service_request(url: str, token: str, body: bytes) -> urllib.request.Request:
    """Build one service request with a bearer token and an explicit Content-Length."""
    return urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )


def summary(status: int, raw: bytes) -> str:
    """Describe a reply by its status and plain-code fields only."""
    body = json_object(raw)
    fields = [
        f"{name}={code(body[name])}"
        for name in ("error", "reason", "request_id")
        if name in body
    ]
    return " ".join([f"HTTP {status}", *fields])


def backoff(attempt: int) -> int:
    """Return the wait after an attempt: 2, 4, 8 and 16 seconds, then 30 seconds."""
    return BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]


def out_of_time(detail: str) -> ActionError:
    """Report that the job did not end within the deadline, naming the last answer."""
    return ActionError(
        "The Fern docs service did not finish within "
        f"{DEADLINE_SECONDS // 60} minutes (last answer: {detail}). Re-run the job."
    )


def refusal(action: str, status: int, raw: bytes, hostname: str) -> ActionError:
    """Turn a final unexpected reply into an error that names no host or credential.

    The service's ``message`` is quoted only next to a valid ``error`` code, as one
    printable line that does not name the service host. Otherwise a hint for the status
    follows its codes.

    Args:
        action: The request's action, for example ``create``.
        status: The HTTP status.
        raw: The reply body.
        hostname: The service host, which must never appear in the log.

    Returns:
        The error to print.
    """
    body = json_object(raw)
    message = body.get("message")
    safe = (
        code(body.get("error")) != "<invalid>"
        and is_line(message, MAX_MESSAGE_CHARS)
        and hostname.lower() not in message.lower()
    )
    detail = message if safe else REFUSAL_HINTS.get(status, "")
    return ActionError(
        f"The Fern docs service refused the {action} request: "
        f"{summary(status, raw)}. {detail}".rstrip()
    )


def call(session: Session, action: str, fields: dict, accepted: int) -> dict:
    """Post one action with a fresh OIDC token until the service gives a final answer.

    Args:
        session: The endpoint, step environment, waits and deadline.
        action: The contract action, for example ``upload``.
        fields: The action's fields besides ``action``.
        accepted: The status that answers the action.

    Returns:
        The answer's JSON object, or an empty one for any other body.

    Raises:
        ActionError: No OIDC token was issued, the service refused, or it gave no final
            answer before the deadline.
    """
    body = json.dumps({"action": action, **fields}, separators=(",", ":")).encode()
    attempt = 0
    while True:
        attempt += 1
        token = oidc_token(session.environ, session.sleep)
        try:
            status, raw = send(service_request(session.url, token, body))
        except TRANSPORT_ERRORS as error:
            detail = transport_name(error)
        else:
            if status == accepted:
                return json_object(raw)
            if status not in RETRY_STATUSES:
                raise refusal(action, status, raw, session.hostname)
            detail = summary(status, raw)
        delay = backoff(attempt)
        if session.clock() + delay >= session.deadline:
            raise out_of_time(detail)
        say(
            f"::warning::Fern docs {action} attempt {attempt} failed: {detail}; "
            f"retrying in {delay} s."
        )
        session.sleep(delay)


def create_job(session: Session, inputs: Inputs, descriptor: dict) -> tuple[str, int]:
    """Create the job and check the chunk size the service will accept.

    Args:
        session: The service session.
        inputs: The validated inputs.
        descriptor: The archive's ``size``, ``sha256`` and ``chunks``.

    Returns:
        The job ID and the chunk size to upload.

    Raises:
        ActionError: The service refused, or returned no job or a chunk size that does
            not split the archive into the declared chunks.
    """
    answer = call(
        session,
        "create",
        {
            "command": inputs.command,
            "parameters": inputs.parameters,
            "archive": descriptor,
        },
        200,
    )
    job = answer.get("job")
    if not isinstance(job, str) or not CODE_SHAPE.fullmatch(job):
        raise ActionError("The Fern docs service returned an invalid job.")
    chunk_bytes = answer.get("chunk_bytes")
    if (
        not is_count(chunk_bytes)
        or chunk_bytes > CHUNK_BYTES
        or chunk_count(descriptor["size"], chunk_bytes) != descriptor["chunks"]
    ):
        raise ActionError(
            "The Fern docs service returned a chunk_bytes that does not split the "
            "archive into the declared chunks."
        )
    say(f"Created Fern docs job {job}.")
    return job, chunk_bytes


def upload_archive(session: Session, job: str, data: bytes, chunk_bytes: int) -> None:
    """Upload the archive in base64 chunks of ``chunk_bytes``, indexed from zero."""
    chunks = chunk_count(len(data), chunk_bytes)
    for index in range(chunks):
        piece = data[index * chunk_bytes : (index + 1) * chunk_bytes]
        encoded = base64.b64encode(piece).decode("ascii")
        call(session, "upload", {"job": job, "index": index, "data": encoded}, 200)
        say(f"Uploaded chunk {index + 1} of {chunks}.")


def wait_for_job(session: Session, job: str) -> dict:
    """Queue the job, then long-poll its status until it succeeded or failed.

    Args:
        session: The service session.
        job: The job ID.

    Returns:
        The final status answer.

    Raises:
        ActionError: The service refused, answered an unknown state, or the job did not
            end before the deadline.
    """
    call(session, "run", {"job": job}, 202)
    reported = ""
    while True:
        answer = call(session, "status", {"job": job}, 200)
        state = answer.get("state")
        if not isinstance(state, str) or state not in STATES:
            raise ActionError("The Fern docs service returned an invalid state.")
        if state in FINAL_STATES:
            return answer
        if state != reported:
            say(f"The Fern docs job is {state}.")
            reported = state
        if session.clock() + POLL_PAUSE_SECONDS >= session.deadline:
            raise out_of_time(f"state={state}")
        session.sleep(POLL_PAUSE_SECONDS)


def exit_code_of(state: str, value: object) -> int:
    """Return the CLI's exit code; a failed job without a non-zero code exits 1.

    Args:
        state: ``succeeded`` or ``failed``.
        value: The answer's ``exit_code``.

    Returns:
        The exit code, 0 to 255.

    Raises:
        ActionError: The job succeeded with an exit code other than 0.
    """
    valid = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 255
    if state == SUCCEEDED:
        if valid and value == 0:
            return 0
        raise ActionError("The Fern docs service reported success without exit code 0.")
    return value if valid and value else 1


def reported_url(value: object) -> str:
    """Return the reported docs URL, or an empty one when none was reported.

    Args:
        value: The answer's ``url``.

    Returns:
        The https URL or an empty string.

    Raises:
        ActionError: The value is not one https URL without spaces.
    """
    if value is None or value == "":
        return ""
    if (
        not is_line(value, MAX_URL_CHARS)
        or not value.startswith("https://")
        or " " in value
    ):
        raise ActionError("The Fern docs service returned an invalid url.")
    return value


def result_descriptor(value: object) -> dict:
    """Validate the ``result`` a library job returns: its ``size``, ``sha256`` and ``chunks``."""
    if (
        not isinstance(value, dict)
        or not is_count(value.get("size"))
        or not is_count(value.get("chunks"))
        or not isinstance(value.get("sha256"), str)
        or not SHA256_SHAPE.fullmatch(value["sha256"])
    ):
        raise ActionError("The Fern docs service returned no valid library result.")
    return {name: value[name] for name in ("size", "sha256", "chunks")}


def finished(answer: dict, command: str) -> Finished:
    """Validate a final status answer apart from its log.

    Args:
        answer: The final status answer.
        command: The command the job ran.

    Returns:
        The exit code, the reported URL and, for a library job that succeeded, its result.

    Raises:
        ActionError: A field is invalid.
    """
    state = answer["state"]
    result = (
        result_descriptor(answer.get("result"))
        if command == LIBRARY and state == SUCCEEDED
        else None
    )
    return Finished(
        exit_code_of(state, answer.get("exit_code")),
        reported_url(answer.get("url")),
        result,
    )


def log_text(value: object) -> str:
    """Return the log as text that encodes to UTF-8, or an empty one for any other value."""
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "replace").decode("utf-8")


def write_log(path: str, log: str) -> None:
    """Write the CLI log to ``log-file``, replacing what it held.

    Raises:
        ActionError: The file cannot be written.
    """
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(log)
    except OSError as error:
        raise ActionError(
            f"Could not write log-file ({type(error).__name__})."
        ) from None


def echo(log: str) -> None:
    """Print the CLI log with workflow commands stopped, so it cannot set outputs or masks."""
    if not log:
        return
    resume = secrets.token_hex(16)
    say(f"::stop-commands::{resume}")
    say(log.removesuffix("\n"))
    say(f"::{resume}::")


def downloaded_chunk(value: object) -> bytes:
    """Decode one base64 ``download`` chunk, or fail."""
    try:
        if not isinstance(value, str):
            raise ValueError
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise ActionError(
            "The Fern docs service returned an invalid download chunk."
        ) from None


def download_result(session: Session, job: str, descriptor: dict) -> bytes:
    """Download a library result chunk by chunk and check its size and sha256.

    Args:
        session: The service session.
        job: The job ID.
        descriptor: The result's ``size``, ``sha256`` and ``chunks``.

    Returns:
        The result archive.

    Raises:
        ActionError: The service refused, or the chunks do not add up to the result.
    """
    pieces: list[bytes] = []
    received = 0
    for index in range(descriptor["chunks"]):
        answer = call(session, "download", {"job": job, "index": index}, 200)
        piece = downloaded_chunk(answer.get("data"))
        received += len(piece)
        if received > descriptor["size"]:
            break
        pieces.append(piece)
    data = b"".join(pieces)
    if (
        received != descriptor["size"]
        or hashlib.sha256(data).hexdigest() != descriptor["sha256"]
    ):
        raise ActionError(
            "The library result does not match the size and sha256 the service declared."
        )
    return data


def member_target(real_root: str, member: tarfile.TarInfo) -> str | None:
    """Resolve where one result member is written, or refuse an unsafe one.

    Args:
        real_root: The resolved staged tree root.
        member: The archive member.

    Returns:
        The resolved destination, or ``None`` for the root's own directory entry.

    Raises:
        ActionError: The member is no regular file or directory, its path is absolute,
            climbs with ``..``, enters ``.git`` or ``node_modules``, or resolves outside
            the root or into a ``.git`` or ``node_modules`` directory.
    """
    name = member.name
    if not member.isfile() and not member.isdir():
        raise ActionError(
            f"The library result holds {name}, which is no regular file or directory."
        )
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or SKIPPED_NAMES & set(path.parts):
        raise ActionError(f"The library result holds the unsafe path {name}.")
    if not path.parts:
        if member.isdir():
            return None
        raise ActionError(f"The library result holds the unsafe path {name}.")
    target = os.path.realpath(os.path.join(real_root, *path.parts))
    if not is_inside(real_root, target):
        raise ActionError(f"The library result path {name} resolves outside directory.")
    if is_skipped(real_root, target):
        raise ActionError(
            f"The library result path {name} resolves into .git or node_modules."
        )
    return target


def unpack(data: bytes, directory: str) -> int:
    """Unpack a library result into the staged tree, checking every member first.

    Args:
        data: The result archive.
        directory: The staged tree root.

    Returns:
        How many files were written.

    Raises:
        ActionError: The archive is unreadable or holds an unsafe member; nothing is
            written then.
    """
    real_root = os.path.realpath(directory)
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            planned = [(member, member_target(real_root, member)) for member in tar]
            for member, target in planned:
                if target is None:
                    continue
                if member.isdir():
                    os.makedirs(target, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with tar.extractfile(member) as source, open(target, "wb") as handle:
                    shutil.copyfileobj(source, handle)
    except ARCHIVE_ERRORS as error:
        raise ActionError(
            f"Could not unpack the library result ({type(error).__name__})."
        ) from None
    return sum(1 for member, _ in planned if member.isfile())


def write_outputs(path: str, values: Mapping[str, str]) -> None:
    """Append single-line step outputs; no value holds a line break."""
    with open(path, "a", encoding="utf-8") as output:
        for name, value in values.items():
            output.write(f"{name}={value}\n")


def run(
    environ: Mapping[str, str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> int:
    """Run the command through the service, report its log and outputs, return its exit code.

    Args:
        environ: The step environment.
        sleep: Waits between attempts and polls.
        clock: Returns monotonic seconds.

    Returns:
        The CLI's exit code.

    Raises:
        ActionError: An input is invalid, the tree holds an unsafe link, or the service
            refused or gave no valid answer in time.
    """
    url = service_url(environ.get("OIDC_EXCHANGE_URL", ""))
    inputs = read_inputs(environ)
    output_path = required(environ, "GITHUB_OUTPUT")
    files = staged_files(inputs.directory)
    data = pack(files)
    descriptor = archive_descriptor(data)
    say(f"Packed {len(files)} files into a {descriptor['size']}-byte archive.")
    hostname = urllib.parse.urlsplit(url).hostname or ""
    session = Session(url, hostname, environ, sleep, clock, clock() + DEADLINE_SECONDS)
    job, chunk_bytes = create_job(session, inputs, descriptor)
    upload_archive(session, job, data, chunk_bytes)
    answer = wait_for_job(session, job)
    log = log_text(answer.get("log"))
    write_log(inputs.log_file, log)
    if inputs.echo_log:
        echo(log)
    outcome = finished(answer, inputs.command)
    say(
        f"The Fern {inputs.command} {answer['state']} with exit code {outcome.exit_code}."
    )
    if outcome.result is not None:
        count = unpack(download_result(session, job, outcome.result), inputs.directory)
        say(f"Unpacked {count} library files into directory.")
    write_outputs(
        output_path,
        {
            "url": outcome.url,
            "log-file": inputs.log_file,
            "exit-code": str(outcome.exit_code),
        },
    )
    return outcome.exit_code


def main(
    environ: Mapping[str, str],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Run the action and print failures as workflow errors without tracebacks.

    A traceback could quote a URL or header, so unexpected errors print only their type.

    Args:
        environ: The step environment.
        sleep: Waits between attempts and polls.
        clock: Returns monotonic seconds.

    Returns:
        The process exit code: the CLI's, or 1 when the action failed.
    """
    try:
        return run(environ, sleep, clock)
    except ActionError as error:
        say(f"::error::{escape(str(error))}")
        return 1
    except Exception as error:
        say(f"::error::Unexpected {type(error).__name__} in the Fern docs action.")
        return 1


if __name__ == "__main__":
    sys.exit(main(os.environ))
