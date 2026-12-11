# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Verify the credential contract of the CODEOWNERS membership workflow."""

import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def membership_workflow():
    """Load the reusable CODEOWNERS membership workflow."""
    path = ROOT / ".github/workflows/_validate_codeowners_membership.yml"
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def test_membership_contract_takes_the_exchange_url_instead_of_app_keys():
    """Drop the App and protected-mode inputs while keeping the fallback and roster secrets."""
    contract = membership_workflow()["on"]["workflow_call"]
    assert set(contract["inputs"]) == {"workflow_ref"}
    assert {name: spec["required"] for name, spec in contract["secrets"].items()} == {
        "OIDC_EXCHANGE_URL": "false",
        "NVIDIA_MANAGEMENT_ORG_PAT": "false",
        "ROSTER_TOKEN": "false",
        "SLACK_TEAM_CHANNEL_WEBHOOK": "false",
    }


def test_membership_team_expansion_uses_a_revoked_exchanged_token():
    """Exchange for members:read only for teams, prefer it over the fallback, always revoke."""
    workflow = membership_workflow()
    jobs = workflow["jobs"]
    assert workflow["permissions"] == {"contents": "read"}
    expand = jobs["expand-codeowners-teams"]
    assert expand["needs"] == "extract-codeowners-users"
    assert expand["permissions"] == {"id-token": "write"}
    credential, mint, lookup, revoke, _roster_source, _roster = expand["steps"]
    assert credential["if"] == "needs.extract-codeowners-users.outputs.teams != '[]'"
    assert credential["env"] == {
        "EXCHANGE_URL": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "FALLBACK_TOKEN": "${{ secrets.NVIDIA_MANAGEMENT_ORG_PAT }}",
    }
    assert mint["id"] == "membership-token"
    assert mint["if"] == "steps.credential.outputs.source == 'exchange'"
    assert mint["uses"] == "$/.github/actions/oidc-exchange"
    assert mint["with"] == {
        "url": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "permissions": '{"members":"read"}',
    }
    assert lookup["id"] == "expand"
    assert lookup["env"]["GH_TOKEN"] == (
        "${{ steps.credential.outputs.source == 'exchange' && "
        "steps.membership-token.outputs.token || secrets.NVIDIA_MANAGEMENT_ORG_PAT }}"
    )
    assert revoke["if"] == "always() && steps.membership-token.outputs.token != ''"
    assert revoke["uses"] == "$/.github/actions/oidc-exchange/revoke"
    assert revoke["with"] == {"token": "${{ steps.membership-token.outputs.token }}"}
    for name, job in jobs.items():
        assert "environment" not in job
        assert name == "expand-codeowners-teams" or "id-token" not in job.get(
            "permissions", {}
        )
        for step in job["steps"]:
            uses = step.get("uses", "")
            assert not uses.startswith("actions/create-github-app-token@")
            assert name != "expand-codeowners-teams" or "checkout@" not in uses
    roster = jobs["validate-membership"]["steps"][1]
    assert (
        roster["with"]["github_token"]
        == "${{ secrets.ROSTER_TOKEN || secrets.NVIDIA_MANAGEMENT_ORG_PAT }}"
    )


@pytest.mark.parametrize(
    ("exchange_url", "fallback", "source"),
    [
        ("configured", "", "exchange"),
        ("configured", "configured", "exchange"),
        ("", "configured", "fallback"),
        ("", "", None),
    ],
)
def test_membership_credential_prefers_the_exchange(
    tmp_path, exchange_url, fallback, source
):
    """Use the fallback secret only without an exchange URL, and fail without either."""
    step = membership_workflow()["jobs"]["expand-codeowners-teams"]["steps"][0]
    script, output = tmp_path / "select.sh", tmp_path / "output"
    script.write_text(step["run"])
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        env={
            "EXCHANGE_URL": exchange_url,
            "FALLBACK_TOKEN": fallback,
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    if source is None:
        assert result.returncode == 1
        assert result.stdout == (
            "::error::CODEOWNERS names teams. Pass the OIDC_EXCHANGE_URL secret to "
            "expand them.\n"
        )
        assert not output.exists()
    else:
        assert result.returncode == 0
        assert output.read_text() == f"source={source}\n"
