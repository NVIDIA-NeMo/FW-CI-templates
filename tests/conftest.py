# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Provide the TLS release writer stub to the release writer client tests."""

import pytest

from release_writer_stub import PROXY_VARIABLES, make_certificate, start_server


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """Create a throwaway certificate for 127.0.0.1."""
    return make_certificate(tmp_path_factory.mktemp("tls"))


@pytest.fixture(scope="module")
def server(certificate):
    """Serve the OIDC and release writer stubs over TLS on a free loopback port."""
    httpd = start_server(*certificate)
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def stub(server):
    """Reset the scripted replies and the request log for one test."""
    server.routes.clear()
    server.requests.clear()
    return server


@pytest.fixture
def in_process(stub, monkeypatch):
    """Trust the stub certificate and bypass proxies for in-process client calls."""
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SSL_CERT_FILE", stub.certificate)
    return stub
