# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Serve local OIDC and release writer stubs over TLS for the release writer client tests.

One TLS server stands in for both endpoints. The client trusts its throwaway
certificate through ``SSL_CERT_FILE``, so every request runs over verified HTTPS.
"""

import http.server
import importlib.util
import json
import os
import ssl
import subprocess
import sys
import threading
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github/actions/release-writer/release_writer.py"
REPOSITORY = "NVIDIA-NeMo/Gym"
REQUEST_TOKEN = "runner-oidc-request-token"
REQUEST_ID = "4f1c2a9e0b7d4e8f9a1b2c3d4e5f6a7b"
OIDC_PATH = "/oidc/idtoken"
RELEASE_PATH = "/stage/github/release"
DROP = "drop"
PROXY_VARIABLES = (
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
)


def id_token(number):
    """Return a distinct JWT-shaped OIDC token."""
    return f"eyJhbGciOiJSUzI1NiJ9.eyJuIjo{number}fQ.c2lnbmF0dXJl{number}"


def load_client():
    """Import the action script as a module for in-process tests."""
    spec = importlib.util.spec_from_file_location("release_writer_client", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class Recorded:
    """One request as the stub received it."""

    method: str
    path: str
    query: dict
    headers: Message
    body: bytes


class StubHandler(http.server.BaseHTTPRequestHandler):
    """Answer each route from its scripted replies and record every request."""

    protocol_version = "HTTP/1.1"

    def answer(self):
        """Record the request, then send the next scripted reply or drop the connection."""
        length = self.headers.get("Content-Length")
        body = self.rfile.read(int(length)) if length else b""
        target = urlsplit(self.path)
        self.server.requests.append(
            Recorded(
                self.command, target.path, parse_qs(target.query), self.headers, body
            )
        )
        replies = self.server.routes.get(target.path) or [(404, {"error": "not_found"})]
        reply = replies.pop(0)
        if reply == DROP:
            self.close_connection = True
            return
        status, payload, *extra = reply
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        for name, value in (extra[0] if extra else {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = answer

    def log_message(self, format, *args):
        """Keep the test output quiet."""


def make_certificate(directory):
    """Create a throwaway certificate for 127.0.0.1 and return its cert and key paths."""
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,digitalSignature,keyCertSign",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


def start_server(cert, key):
    """Serve the stubs over TLS on a free loopback port in a daemon thread."""
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    httpd.routes, httpd.requests, httpd.certificate = {}, [], str(cert)
    httpd.base = f"https://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def script(stub, release, oidc_count=None):
    """Queue replies, with a distinct OIDC token for each expected release request."""
    count = len(release) if oidc_count is None else oidc_count
    stub.routes[OIDC_PATH] = [
        (200, {"count": 1, "value": id_token(n)}) for n in range(count)
    ]
    stub.routes[RELEASE_PATH] = release


def runner_environment(stub, tmp_path):
    """Return the variables a GitHub runner provides to every release writer step."""
    return {
        "PATH": os.environ.get("PATH", ""),
        "SSL_CERT_FILE": stub.certificate,
        "ACTIONS_ID_TOKEN_REQUEST_URL": f"{stub.base}{OIDC_PATH}?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": REQUEST_TOKEN,
        "OIDC_EXCHANGE_URL": f"{stub.base}/stage",
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }


def merged(env, overrides):
    """Apply overrides to a step environment; ``None`` removes a variable."""
    env = {**env, **overrides}
    return {name: value for name, value in env.items() if value is not None}


def run(env, *arguments):
    """Run the action script the way the composite step does."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *arguments],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def outputs(env):
    """Read the step outputs the script appended."""
    path = Path(env["GITHUB_OUTPUT"])
    if not path.exists():
        return {}
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def step_summary(env):
    """Read the step summary lines the script appended."""
    path = Path(env["GITHUB_STEP_SUMMARY"])
    return path.read_text().splitlines() if path.exists() else []


def calls(stub, path):
    """Return the recorded requests to one route."""
    return [request for request in stub.requests if request.path == path]


def unmasked(stdout):
    """Return the log lines other than mask registrations."""
    return [line for line in stdout.splitlines() if not line.startswith("::add-mask::")]


def assert_nothing_leaks(stdout, env):
    """Allow each OIDC token only in its own mask line, and never print the URL or host."""
    for line in stdout.splitlines():
        if "eyJ" in line:
            assert line.startswith("::add-mask::eyJ"), line
    for value in (REQUEST_TOKEN, env["OIDC_EXCHANGE_URL"], "127.0.0.1", "/stage"):
        assert value not in stdout
