# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the production freeze gate against local GitHub metadata fixtures."""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError


ACTION = (
    Path(__file__).resolve().parents[1]
    / "actions"
    / "reviewed-code-freeze"
    / "authorize.py"
)
SPEC = importlib.util.spec_from_file_location("freeze_authorization", ACTION)
auth = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(auth)
CUTOFF, MAIN, RELEASE = ("1" * 40, "2" * 40, "3" * 40)


def branch(name, tip):
    """Return native protected-branch metadata."""
    return {"name": name, "protected": True, "commit": {"sha": tip}}


def classic():
    """Return a classic rule with restricted creation, an approval and a required check."""
    return {
        "required_pull_request_reviews": {"required_approving_review_count": 1},
        "required_status_checks": {"contexts": ["CI quality check"]},
        "block_creations": {"enabled": True},
        "restrictions": {"users": [], "apps": []},
    }


class FreezeAuthorizationTest(unittest.TestCase):
    def setUp(self):
        """Install an offline GitHub API with independent base and release tips."""
        self.env = {
            "GITHUB_ACTOR": "maintainer",
            "GITHUB_TRIGGERING_ACTOR": "admin",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
        }
        self.responses = {
            "collaborators/maintainer/permission": {
                "permission": "write",
                "user": {
                    "login": "Maintainer",
                    "permissions": {"admin": False, "maintain": True},
                },
            },
            "collaborators/admin/permission": {
                "permission": "admin",
                "user": {"login": "admin", "permissions": {"admin": True}},
            },
            "branches/main": branch("main", MAIN),
            "branches/main/protection": classic(),
            "branches/r0.8.0/protection": classic(),
            f"compare/{CUTOFF}...{MAIN}?per_page=1": {"status": "diverged"},
            f"compare/{CUTOFF}...{RELEASE}?per_page=1": {
                "status": "ahead",
                "merge_base_commit": {"sha": CUTOFF},
            },
            "branches?protected=true&per_page=100&page=1": [
                branch("fake-release/test", RELEASE),
                branch("26.09-beta", RELEASE),
                branch("r0.08.0", RELEASE),
                branch("r0.8.0", RELEASE),
            ],
            "rules/branches/r0.8.0?per_page=100&page=1": [],
            "rules/branches/main?per_page=100&page=1": [],
        }
        self.mock_api = self.enterContext(
            patch.object(auth, "github", side_effect=self.api)
        )
        self.enterContext(patch.dict(os.environ, self.env))

    def api(self, path):
        """Reject every request outside the exact fixture."""
        value = self.responses[path]
        if isinstance(value, Exception):
            raise value
        return value

    def test_dispatch_and_rerun_roles(self):
        """Legacy write permission represents maintain only when effective grants include maintain."""
        auth.authorize_actors()
        os.environ["GITHUB_TRIGGERING_ACTOR"] = "maintainer"
        self.mock_api.reset_mock()
        auth.authorize_actors()
        self.assertEqual(self.mock_api.call_count, 1)
        self.responses["collaborators/writer/permission"] = {
            "role_name": "maintain",
            "user": {"login": "writer", "permissions": {"push": True}},
        }
        for key in ("GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR"):
            with (
                self.subTest(key=key),
                patch.dict(os.environ, {key: "writer"}),
                self.assertRaises(ValueError),
            ):
                auth.authorize_actors()

    def test_event_and_ref(self):
        """Reject feature, tag and non-dispatch events before querying GitHub."""
        for overrides in (
            {"GITHUB_REF": "refs/heads/feature"},
            {"GITHUB_REF": "refs/tags/main"},
            {"GITHUB_EVENT_NAME": "push"},
        ):
            with (
                self.subTest(overrides=overrides),
                patch.dict(os.environ, overrides),
                self.assertRaises(ValueError),
            ):
                auth.authorize_actors()
        self.mock_api.assert_not_called()

    def test_documented_collaborator_role_without_expanded_permissions(self):
        """The documented response omits expanded grants and maps maintain to legacy write."""
        self.responses["collaborators/maintainer/permission"] = {
            "user": {"login": "maintainer"},
            "role_name": "maintain",
            "permission": "write",
        }
        self.responses["collaborators/admin/permission"] = {
            "user": {"login": "admin"},
            "role_name": "admin",
            "permission": "admin",
        }
        auth.authorize_actors()
        for role in ("write", "custom"):
            with self.subTest(role=role), self.assertRaises(ValueError):
                self.responses["collaborators/maintainer/permission"]["role_name"] = (
                    role
                )
                auth.authorize_actors()

    def test_first_freeze_and_reviewed_maintenance_series(self):
        """A new release may originate from main or an independently reviewed older release."""
        self.assertEqual(auth.authorize_source(MAIN, "r1.0.0"), "main")
        self.assertEqual(auth.authorize_source(CUTOFF, "r0.8.1"), "r0.8.0")
        self.assertEqual(auth.authorize_source(CUTOFF, "r1.0.0"), "r0.8.0")

    def test_source_and_destination_shapes(self):
        """Reject malformed identifiers before they can become API paths or writer refs."""
        for cutoff, destination in (
            (CUTOFF[:7], "r1.0.0"),
            (CUTOFF, "main"),
            (CUTOFF, "r01.2.3"),
            (CUTOFF, "r1.0.0\nother"),
        ):
            with (
                self.subTest(cutoff=cutoff, destination=destination),
                self.assertRaises(ValueError),
            ):
                auth.authorize_source(cutoff, destination)
        self.mock_api.assert_not_called()

    def test_weak_release_and_unrelated_cutoffs_fail(self):
        """Require genuine ancestry and every release protection even for canonical names."""
        for field in (
            "block_creations",
            "restrictions",
            "required_status_checks",
            "required_pull_request_reviews",
        ):
            with self.subTest(field=field):
                rule = classic()
                del rule[field]
                self.responses["branches/r0.8.0/protection"] = rule
                with self.assertRaises(ValueError):
                    auth.authorize_source(CUTOFF, "r0.8.0")
        self.responses["branches/r0.8.0/protection"] = classic()
        for comparison in (
            {"status": "behind"},
            {"status": "ahead", "merge_base_commit": {"sha": MAIN}},
        ):
            self.responses[f"compare/{CUTOFF}...{RELEASE}?per_page=1"] = comparison
            with self.assertRaises(ValueError):
                auth.authorize_source(CUTOFF, "r0.8.0")

    def test_rulesets_and_errors(self):
        """Support active rulesets and propagate authentication/transport failures."""
        route = "branches/r0.8.0/protection"
        self.responses[route] = HTTPError("", 404, "missing classic rule", {}, None)
        self.responses["rules/branches/r0.8.0?per_page=100&page=1"] = [
            {
                "type": "pull_request",
                "parameters": {"required_approving_review_count": 1},
            },
            {
                "type": "required_status_checks",
                "parameters": {"required_status_checks": [{"context": "test"}]},
            },
            {"type": "creation"},
        ]
        self.assertEqual(auth.authorize_source(CUTOFF, "r0.8.0"), "r0.8.0")
        self.responses[route] = HTTPError("", 403, "denied", {}, None)
        with self.assertRaises(HTTPError):
            auth.authorize_source(CUTOFF, "r0.8.0")
        self.responses["branches/main/protection"] = {}
        with self.assertRaisesRegex(ValueError, "main dispatch branch"):
            auth.authorize_source(CUTOFF, "r0.8.0")

    def test_pagination(self):
        """Continue past a full page of unrelated or scratch protected branches."""
        self.responses["branches?protected=true&per_page=100&page=1"] = [
            branch("scratch", RELEASE)
        ] * 100
        self.responses["branches?protected=true&per_page=100&page=2"] = [
            branch("r0.8.0", RELEASE)
        ]
        self.assertEqual(auth.authorize_source(CUTOFF, "r0.8.0"), "r0.8.0")


if __name__ == "__main__":
    unittest.main()
