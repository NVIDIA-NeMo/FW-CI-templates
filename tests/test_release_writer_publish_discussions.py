# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer publish of discussions against local stubs, and its action."""

import json
from pathlib import Path

import pytest
import yaml

from release_writer_stub import (
    OIDC_PATH,
    RELEASE_PATH,
    REQUEST_ID,
    assert_nothing_leaks,
    calls,
    id_token,
    load_client,
    merged,
    run,
    runner_environment,
    script,
    unmasked,
)

CLIENT = load_client()
ACTION = Path(__file__).resolve().parents[1] / (
    ".github/actions/release-writer/publish-discussions/action.yml"
)
LABEL_ID = "LA_kwDOCoxJ_s8AAAAB9Ux9Ew"
MEGATRON = {
    "source": "docs/discussions/posts/megatron-determinism/index.md",
    "repository": "NVIDIA/Megatron-LM",
    "category": "Announcements",
    "title": "Determinism in Megatron Core",
    "body": "*by @alice*\n\nBit-for-bit reruns — ✓\n\n![plot](https://example.com/a.png)\n",
}
RL = {
    "source": "docs/discussions/posts/rl-release/index.md",
    "repository": "NVIDIA-NeMo/RL",
    "category": "Announcements",
    "title": "NeMo RL 0.5",
    "body": "",
}
SPEECH = {
    "source": "docs/discussions/posts/speech launch/index.md",
    "repository": "NVIDIA-NeMo/NeMo",
    "category": "Announcements",
    "title": "Speech models",
    "body": "Body\n",
}
UNTOUCHED = {"name": "published", "id": None, "created": False, "added": False}
ADDED = {"name": "published", "id": LABEL_ID, "created": False, "added": True}


def answer(repository, number, operation="created", label=ADDED, **fields):
    """Build the writer's 200 reply for one discussion."""
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "discussion": {
            "repository": repository,
            "number": number,
            "url": f"https://github.com/{repository}/discussions/{number}",
            "operation": operation,
        },
        "label": dict(label) if isinstance(label, dict) else label,
    }
    body.update(fields)
    return (200, body)


def updated(repository, number):
    """Build the writer's 200 reply for an updated discussion."""
    return answer(repository, number, "updated", dict(UNTOUCHED))


def header():
    """Return the first line of every answered entry, which never says it resumed."""
    return f"The release writer completed the discussion (request_id={REQUEST_ID})."


def created_lines(repository, number, found="Found existing"):
    """Return the deploy script's lines for a created discussion."""
    return [
        header(),
        f"Created discussion: https://github.com/{repository}/discussions/{number}",
        f"{found} 'published' label with ID: {LABEL_ID}",
        f"Attempting to add 'published' label (ID: {LABEL_ID}) to discussion",
    ]


def updated_lines(repository, number):
    """Return the deploy script's lines for an updated discussion."""
    return [
        header(),
        f"Updated discussion: https://github.com/{repository}/discussions/{number}",
    ]


def environment(stub, tmp_path, manifest, **overrides):
    """Write the manifest and build the publish step environment."""
    path = tmp_path / "manifest.json"
    path.write_text(manifest if isinstance(manifest, str) else json.dumps(manifest))
    env = {**runner_environment(stub, tmp_path), "MANIFEST_FILE": str(path)}
    return merged(env, overrides)


def entries(*settings):
    """Wrap settings in manifest entries."""
    return [{"settings": value} for value in settings]


def publish(env):
    """Run the action script as the composite step does."""
    return run(env, "publish-discussions")


def sent(stub):
    """Return the bodies of the release requests, in order."""
    return [json.loads(request.body) for request in calls(stub, RELEASE_PATH)]


def test_created_discussion_prints_todays_lines(stub, tmp_path):
    """Send one request with the entry's settings and print the deploy script's lines."""
    script(stub, [answer("NVIDIA/Megatron-LM", 7497)])
    env = environment(stub, tmp_path, entries(MEGATRON))
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert unmasked(result.stdout) == created_lines("NVIDIA/Megatron-LM", 7497)
    assert sent(stub) == [
        {
            "id_token": id_token(0),
            "operation": "publish_discussion",
            "inputs": {"dry_run": False},
            "settings": MEGATRON,
        }
    ]
    (request,) = calls(stub, RELEASE_PATH)
    assert list(json.loads(request.body)["settings"]) == [
        "source",
        "repository",
        "category",
        "title",
        "body",
    ]
    assert request.headers.get_all("Content-Length") == [str(len(request.body))]
    assert not Path(env["GITHUB_OUTPUT"]).exists()
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("label", "found"),
    [
        (
            {"name": "published", "id": LABEL_ID, "created": True, "added": True},
            "Retrieved newly created",
        ),
        (
            {"name": "published", "id": LABEL_ID, "created": False, "added": False},
            "Found existing",
        ),
        (
            {"name": "published", "id": LABEL_ID, "created": True, "added": False},
            "Retrieved newly created",
        ),
    ],
)
def test_label_lines_follow_the_label_the_writer_found_or_created(
    stub, tmp_path, label, found
):
    """Name a newly created label, and succeed when adding it hit a GraphQL error."""
    script(stub, [answer("NVIDIA-NeMo/RL", 12, label=label)])
    env = environment(stub, tmp_path, entries(RL))
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == created_lines("NVIDIA-NeMo/RL", 12, found)


def test_updated_discussion_prints_the_update_line(stub, tmp_path):
    """Print only the update line for a discussion whose title already existed."""
    script(stub, [updated("NVIDIA-NeMo/RL", 12)])
    env = environment(stub, tmp_path, entries(RL))
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == updated_lines("NVIDIA-NeMo/RL", 12)


def test_each_entry_is_its_own_request_with_its_own_token(stub, tmp_path):
    """Publish in manifest order, one request and token each, through a rename."""
    replies = [
        answer("NVIDIA/Megatron-LM", 7497),
        updated("NVIDIA-NeMo/RL", 12),
        answer("NVIDIA-NeMo/Speech", 31),
    ]
    script(stub, replies)
    env = environment(stub, tmp_path, entries(MEGATRON, RL, SPEECH))
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        *created_lines("NVIDIA/Megatron-LM", 7497),
        *updated_lines("NVIDIA-NeMo/RL", 12),
        *created_lines("NVIDIA-NeMo/Speech", 31),
    ]
    assert len(calls(stub, OIDC_PATH)) == 3
    assert [body["id_token"] for body in sent(stub)] == [id_token(n) for n in range(3)]
    assert [body["settings"] for body in sent(stub)] == [MEGATRON, RL, SPEECH]
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("error", "printed"),
    [
        (
            "Invalid repo URL format: https://gitlab.com/x/y",
            "Invalid repo URL format: https://gitlab.com/x/y",
        ),
        ("first line\n::warning::second", "first line%0A::warning::second"),
    ],
)
def test_error_entry_fails_after_the_entries_before_it(stub, tmp_path, error, printed):
    """Keep earlier discussions, print the render error and send nothing after it."""
    manifest = [{"settings": MEGATRON}, {"error": error}, {"settings": RL}]
    script(stub, [answer("NVIDIA/Megatron-LM", 7497), updated("NVIDIA-NeMo/RL", 12)])
    env = environment(stub, tmp_path, manifest)
    result = publish(env)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        *created_lines("NVIDIA/Megatron-LM", 7497),
        f"::error::{printed}",
    ]
    assert [body["settings"] for body in sent(stub)] == [MEGATRON]


@pytest.mark.parametrize(
    ("status", "refusal", "printed"),
    [
        (
            409,
            {
                "error": "refused",
                "reason": "category_not_found",
                "message": "Could not find discussion category id: Announcements",
            },
            [
                "The release writer refused the request: HTTP 409 error=refused "
                f"reason=category_not_found request_id={REQUEST_ID}.",
                "::error::Could not find discussion category id: Announcements",
            ],
        ),
        (
            403,
            {"error": "access_denied", "reason": "target_not_allowed"},
            [
                "::error::The release writer refused the request: HTTP 403 "
                f"error=access_denied reason=target_not_allowed request_id={REQUEST_ID}."
            ],
        ),
    ],
)
def test_refusal_stops_the_loop(stub, tmp_path, status, refusal, printed):
    """Fail at the first refusal, keep the discussions before it and send no more."""
    replies = [
        answer("NVIDIA/Megatron-LM", 7497),
        (status, {**refusal, "request_id": REQUEST_ID}),
        updated("NVIDIA-NeMo/RL", 12),
    ]
    script(stub, replies)
    env = environment(stub, tmp_path, entries(MEGATRON, SPEECH, RL))
    result = publish(env)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        *created_lines("NVIDIA/Megatron-LM", 7497),
        *printed,
    ]
    assert [body["settings"] for body in sent(stub)] == [MEGATRON, SPEECH]
    assert_nothing_leaks(result.stdout, env)


def test_retries_with_a_fresh_token_until_answered(in_process, tmp_path, capsys):
    """Re-post on 202 and 502 with a new token each time, then print the answer."""
    replies = [
        (202, {"state": "in_progress", "request_id": "r1"}),
        (502, {"error": "upstream_error", "reason": "unknown", "request_id": "r2"}),
        answer("NVIDIA/Megatron-LM", 7497),
    ]
    script(in_process, replies)
    env = environment(in_process, tmp_path, entries(MEGATRON))
    delays = []
    errors = CLIENT.run_discussions(env, sleep=delays.append, clock=lambda: sum(delays))
    assert errors == ()
    assert delays == [2, 4]
    assert [body["id_token"] for body in sent(in_process)] == [
        id_token(n) for n in range(3)
    ]
    stdout = capsys.readouterr().out
    assert unmasked(stdout) == [
        "The release writer is still working on this discussion "
        "(HTTP 202 request_id=r1); asking again in 2 s.",
        "::warning::Release writer attempt 2 failed: HTTP 502 error=upstream_error "
        "reason=unknown request_id=r2; retrying in 4 s.",
        *created_lines("NVIDIA/Megatron-LM", 7497),
    ]
    assert_nothing_leaks(stdout, env)


def reply_with(path, value):
    """Return a created answer with one nested field replaced or, for None, removed."""
    status, body = answer("NVIDIA/Megatron-LM", 7497)
    section, field = path
    if value is None:
        del body[section][field]
    else:
        body[section][field] = value
    return status, body


@pytest.mark.parametrize(
    ("reply", "problem"),
    [
        (
            reply_with(
                ("discussion", "url"),
                "https://github.com/NVIDIA-NeMo/RL/discussions/7497",
            ),
            "invalid discussion URL",
        ),
        (
            reply_with(
                ("discussion", "url"),
                "https://github.com/NVIDIA/Megatron-LM/discussions/7498",
            ),
            "invalid discussion URL",
        ),
        (
            reply_with(
                ("discussion", "url"),
                "http://github.com/NVIDIA/Megatron-LM/discussions/7497",
            ),
            "invalid discussion URL",
        ),
        (
            reply_with(
                ("discussion", "url"),
                "https://github.com/NVIDIA/Megatron-LM/discussions/7497\n::warning::x",
            ),
            "invalid url",
        ),
        (reply_with(("discussion", "operation"), "deleted"), "invalid operation"),
        (reply_with(("discussion", "operation"), None), "invalid operation"),
        (reply_with(("discussion", "number"), 0), "invalid number"),
        (reply_with(("discussion", "number"), True), "invalid number"),
        (reply_with(("discussion", "number"), "7497"), "invalid number"),
        (reply_with(("discussion", "repository"), "NVIDIA"), "invalid repository"),
        (reply_with(("label", "name"), "triaged"), "invalid name"),
        (reply_with(("label", "id"), "LA_x\n::warning::x"), "invalid id"),
        (reply_with(("label", "id"), None), "invalid id"),
        (reply_with(("label", "created"), "yes"), "invalid created"),
        (reply_with(("label", "added"), None), "invalid added"),
        (answer("NVIDIA/Megatron-LM", 7497, discussion=None), "returned no discussion"),
        (answer("NVIDIA/Megatron-LM", 7497, label=[]), "returned no label"),
        (
            answer(
                "NVIDIA/Megatron-LM", 7497, "updated", {**UNTOUCHED, "id": LABEL_ID}
            ),
            "invalid id",
        ),
        (
            answer("NVIDIA/Megatron-LM", 7497, "updated", {**UNTOUCHED, "added": 0}),
            "invalid added",
        ),
        (answer("NVIDIA/Megatron-LM", 7497, state="planned"), "state=planned"),
    ],
)
def test_invalid_answer_fails(stub, tmp_path, reply, problem):
    """Fail on a discussion or label that is malformed or names another discussion."""
    script(stub, [reply, answer("NVIDIA-NeMo/RL", 12)])
    env = environment(stub, tmp_path, entries(MEGATRON, RL))
    result = publish(env)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert len(calls(stub, RELEASE_PATH)) == 1


def test_empty_manifest_prints_the_scripts_line_and_sends_nothing(stub, tmp_path):
    """Succeed without any request when no discussion changed."""
    env = environment(stub, tmp_path, [])
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert result.stdout == "No changed files to process\n"
    assert stub.requests == []


def test_settings_at_their_limits_are_sent(stub, tmp_path):
    """Send the longest source, category, title and body the writer accepts."""
    settings = {
        "source": "docs/" + "a" * 250,
        "repository": "NVIDIA-NeMo/Automodel",
        "category": "C" * 100,
        "title": "T" * 256,
        "body": "b" * 65_536,
    }
    script(stub, [answer("NVIDIA-NeMo/Automodel", 3)])
    result = publish(environment(stub, tmp_path, entries(settings)))
    assert result.returncode == 0, result.stdout
    assert [body["settings"] for body in sent(stub)] == [settings]


def malformed(**fields):
    """Return MEGATRON with fields replaced."""
    return {**MEGATRON, **fields}


SETTINGS_SHAPE = (
    "manifest-file entry {number} settings must hold exactly the source, repository, "
    "category, title and body strings."
)
ENTRY_SHAPE = (
    "manifest-file entry {number} must hold either settings or error, and nothing else."
)


@pytest.mark.parametrize(
    ("manifest", "error"),
    [
        ("not json", "manifest-file is not a readable JSON manifest."),
        ('{"settings": {}}', "manifest-file must hold a JSON array of entries."),
        ([42], ENTRY_SHAPE.format(number=1)),
        ([{}], ENTRY_SHAPE.format(number=1)),
        ([{"settings": MEGATRON, "error": "x"}], ENTRY_SHAPE.format(number=1)),
        ([{"error": ""}], ENTRY_SHAPE.format(number=1)),
        ([{"error": 3}], ENTRY_SHAPE.format(number=1)),
        (
            [{"settings": MEGATRON}, {"settings": {**MEGATRON, "labels": "x"}}],
            SETTINGS_SHAPE.format(number=2),
        ),
        (
            [{"settings": {k: v for k, v in MEGATRON.items() if k != "body"}}],
            SETTINGS_SHAPE.format(number=1),
        ),
        ([{"settings": malformed(title=7)}], SETTINGS_SHAPE.format(number=1)),
        ([{"settings": [MEGATRON]}], SETTINGS_SHAPE.format(number=1)),
        (
            [{"settings": MEGATRON}, {"settings": malformed(source="../x.md")}],
            "manifest-file entry 2 source must be a repository-relative path of 1 to "
            "255 characters.",
        ),
        (
            entries(malformed(source="/docs/x.md")),
            "manifest-file entry 1 source must be a repository-relative path of 1 to "
            "255 characters.",
        ),
        (
            entries(malformed(source="docs/" + "a" * 251)),
            "manifest-file entry 1 source must be a repository-relative path of 1 to "
            "255 characters.",
        ),
        (
            entries(malformed(repository="https://github.com/NVIDIA/Megatron-LM")),
            "manifest-file entry 1 repository must be an owner/name repository slug.",
        ),
        (
            entries(malformed(category="")),
            "manifest-file entry 1 category must be one printable line of 1 to 100 "
            "characters.",
        ),
        (
            entries(malformed(category="C" * 101)),
            "manifest-file entry 1 category must be one printable line of 1 to 100 "
            "characters.",
        ),
        (
            entries(malformed(title="a\n::warning::x")),
            "manifest-file entry 1 title must be one printable line of 1 to 256 "
            "characters.",
        ),
        (
            entries(malformed(title="T" * 257)),
            "manifest-file entry 1 title must be one printable line of 1 to 256 "
            "characters.",
        ),
        (
            entries(malformed(body="b" * 65_537)),
            "manifest-file entry 1 body must be at most 65536 characters.",
        ),
    ],
)
def test_malformed_manifest_stops_before_any_request(stub, tmp_path, manifest, error):
    """Refuse a manifest the writer would refuse before sending any entry of it."""
    env = environment(stub, tmp_path, manifest)
    result = publish(env)
    assert result.returncode == 1
    assert result.stdout == f"::error::{error}\n"
    assert stub.requests == []


@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("", "manifest-file is empty. Pass the manifest the job rendered."),
        (None, "manifest-file is empty. Pass the manifest the job rendered."),
        ("missing.json", "manifest-file is not a readable JSON manifest."),
    ],
)
def test_manifest_file_must_be_named_and_readable(stub, tmp_path, value, error):
    """Name the input when the manifest is missing or unreadable."""
    env = environment(stub, tmp_path, [], MANIFEST_FILE=value)
    if value:
        env["MANIFEST_FILE"] = str(tmp_path / value)
    result = publish(env)
    assert result.returncode == 1
    assert result.stdout == f"::error::{error}\n"
    assert stub.requests == []


def test_missing_url_stops_before_any_request(stub, tmp_path):
    """Refuse an empty secret before reading the manifest or requesting a token."""
    env = environment(stub, tmp_path, entries(MEGATRON), OIDC_EXCHANGE_URL="")
    result = publish(env)
    assert result.returncode == 1
    assert (
        result.stdout == "::error::url is empty. Pass the OIDC_EXCHANGE_URL secret.\n"
    )
    assert stub.requests == []


def test_composite_action_passes_the_url_and_manifest_as_data():
    """Hand both inputs to the client through their own variables."""
    spec = yaml.load(ACTION.read_text(), Loader=yaml.BaseLoader)
    assert set(spec["inputs"]) == {"url", "manifest-file"}
    assert all(value["required"] == "true" for value in spec["inputs"].values())
    assert "outputs" not in spec
    assert spec["runs"]["using"] == "composite"
    (step,) = spec["runs"]["steps"]
    assert step["shell"] == "bash"
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "MANIFEST_FILE": "${{ inputs.manifest-file }}",
    }
    assert step["run"] == (
        'python3 -I "$GITHUB_ACTION_PATH/../release_writer.py" publish-discussions'
    )
