# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer GitHub release against local OIDC and release writer stubs."""

import json

import pytest

from release_writer_stub import (
    RELEASE_PATH,
    REPOSITORY,
    REQUEST_ID,
    assert_nothing_leaks,
    calls,
    id_token,
    load_client,
    merged,
    outputs,
    run,
    runner_environment,
    script,
    unmasked,
)

CLIENT = load_client()
PUBLISH = CLIENT.OPERATIONS["publish-release"]
RELEASE_SHA = "a" * 40
TAG = "gym/v1.2.3rc1"
HTML_URL = f"https://github.com/{REPOSITORY}/releases/tag/{TAG}"
NOTES = '## Changes\n\n- Example change with "quotes" and $(no-expansion)\n'


def answer(**fields):
    """Build the writer's 200 reply for a published release."""
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "run_id": 123,
        "run_attempt": 1,
        "resumed": False,
        "plan": {
            "release_sha": RELEASE_SHA,
            "tag": TAG,
            "name": "NVIDIA NeMo-Gym 1.2.3rc1",
            "prerelease": True,
        },
        "release": {"tag_result": "created", "result": "created", "url": HTML_URL},
    }
    body.update(fields)
    return (200, body)


def write_payload(tmp_path, body=NOTES, name="payload.txt"):
    """Render the payload file the finalize workflow writes and return its path."""
    payload = {
        "tag_name": TAG,
        "target_commitish": RELEASE_SHA,
        "name": "NVIDIA NeMo-Gym 1.2.3rc1",
        "body": body,
        "draft": False,
        "prerelease": True,
    }
    path = tmp_path / name
    path.write_text(json.dumps(payload) + "\n")
    return str(path)


def environment(stub, tmp_path, **overrides):
    """Build the GitHub release step environment; ``None`` removes a variable."""
    env = {
        **runner_environment(stub, tmp_path),
        "RELEASE_REF": RELEASE_SHA,
        "RELEASE_VERSION": "1.2.3rc1",
        "LIBRARY_NAME": "NeMo-Gym",
        "TAG_PREFIX": "gym/",
        "PAYLOAD_FILE": write_payload(tmp_path),
    }
    return merged(env, overrides)


def publish(env):
    """Run the action script as the GitHub release composite step does."""
    return run(env, "publish-release")


def test_release_sends_the_rendered_notes_and_prints_the_release_url(stub, tmp_path):
    """Send the payload body as notes, then print the release URL as the template did."""
    script(stub, [answer()])
    env = environment(stub, tmp_path)
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert unmasked(result.stdout) == [
        f"The release writer completed the release (request_id={REQUEST_ID}).",
        HTML_URL,
    ]
    assert outputs(env) == {"tag": TAG, "html-url": HTML_URL}
    (release,) = calls(stub, RELEASE_PATH)
    assert json.loads(release.body) == {
        "id_token": id_token(0),
        "operation": "publish_release",
        "inputs": {
            "release_ref": RELEASE_SHA,
            "release_version": "1.2.3rc1",
            "dry_run": False,
        },
        "settings": {"library_name": "NeMo-Gym", "tag_prefix": "gym/", "notes": NOTES},
    }
    assert_nothing_leaks(result.stdout, env)


def test_large_notes_reach_the_writer_intact(stub, tmp_path):
    """Send notes near GitHub's size limit in one body with an exact Content-Length."""
    notes = "- Example change\n" * 7000 + "Quotes: \" ' $()\n"
    script(stub, [answer()])
    env = environment(
        stub, tmp_path, PAYLOAD_FILE=write_payload(tmp_path, notes, "large.txt")
    )
    assert publish(env).returncode == 0
    (release,) = calls(stub, RELEASE_PATH)
    assert release.headers.get_all("Content-Length") == [str(len(release.body))]
    assert json.loads(release.body)["settings"]["notes"] == notes


def test_non_ascii_notes_are_sent_as_utf8_within_the_writer_body_limit(stub, tmp_path):
    """Send GitHub's longest notes unescaped, so they fit the writer's 512 KiB body limit."""
    notes = "🤖" * 125_000
    script(stub, [answer()])
    env = environment(
        stub, tmp_path, PAYLOAD_FILE=write_payload(tmp_path, notes, "wide.txt")
    )
    assert publish(env).returncode == 0
    (release,) = calls(stub, RELEASE_PATH)
    assert len(release.body) <= 512 * 1024
    assert b"\\u" not in release.body
    assert json.loads(release.body.decode("utf-8"))["settings"]["notes"] == notes


def test_resumed_release_says_so(stub, tmp_path):
    """A re-run returns the stored release and says it resumed."""
    script(stub, [answer(resumed=True)])
    env = environment(stub, tmp_path)
    result = publish(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[0].endswith("It resumed this run's earlier request.")


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (None, "payload-file is not a readable JSON release payload."),
        ("not json", "payload-file is not a readable JSON release payload."),
        ("[]", "payload-file has no release notes body."),
        ('{"body": null}', "payload-file has no release notes body."),
        ("", "payload-file is empty. Pass the rendered release payload."),
    ],
)
def test_unreadable_payload_stops_before_any_request(stub, tmp_path, contents, message):
    """Refuse a missing or malformed payload file before requesting a token."""
    path = tmp_path / "rendered.txt"
    if contents:
        path.write_text(contents)
    env = environment(stub, tmp_path, PAYLOAD_FILE="" if contents == "" else str(path))
    result = publish(env)
    assert result.returncode == 1
    assert result.stdout == f"::error::{message}\n"
    assert stub.requests == []


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"plan": {"tag": "gym/v1.2.3"}}, "another release tag"),
        ({"plan": {"tag": TAG + "\n::warning::x"}}, "tag"),
        ({"plan": None}, "no plan"),
        ({"release": None}, "no GitHub release"),
        ({"release": {"url": HTML_URL + "\n::warning::x"}}, "invalid url"),
        ({"release": {"html_url": HTML_URL, "result": "created"}}, "invalid url"),
        (
            {
                "release": {
                    "url": f"https://github.com/NVIDIA-NeMo/RL/releases/tag/{TAG}"
                }
            },
            "another repository",
        ),
        ({"state": "planned"}, "not succeeded"),
    ],
)
def test_invalid_answer_fails_without_outputs(stub, tmp_path, fields, problem):
    """Fail on an answer for another tag or repository, or one that could inject a line."""
    script(stub, [answer(**fields)])
    env = environment(stub, tmp_path)
    result = publish(env)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert outputs(env) == {}


def test_tag_conflict_prints_the_templates_message(stub, tmp_path):
    """Print the writer's tag conflict text once, without retrying."""
    message = f"refs/tags/{TAG} already points to {'e' * 40}. Expected {RELEASE_SHA}."
    refusal = {
        "error": "refused",
        "reason": "tag_conflict",
        "existing": "e" * 40,
        "request_id": REQUEST_ID,
        "message": message,
    }
    script(stub, [(409, refusal), answer()])
    env = environment(stub, tmp_path)
    result = publish(env)
    assert result.returncode == 1
    assert len(calls(stub, RELEASE_PATH)) == 1
    assert unmasked(result.stdout) == [
        "The release writer refused the request: HTTP 409 error=refused "
        f"reason=tag_conflict request_id={REQUEST_ID} existing={'e' * 40}.",
        f"::error::{message}",
    ]
    assert outputs(env) == {}


def test_retries_name_the_release(in_process, tmp_path, capsys):
    """Re-post after a gateway error with a fresh token and resume the same release."""
    script(in_process, [(502, {"error": "upstream_error"}), answer()])
    env = environment(in_process, tmp_path)
    delays = []
    assert (
        CLIENT.run_operation(
            PUBLISH, env, sleep=delays.append, clock=lambda: sum(delays)
        )
        == ()
    )
    assert unmasked(capsys.readouterr().out) == [
        "::warning::Release writer attempt 1 failed: HTTP 502 error=upstream_error; "
        "retrying in 2 s.",
        f"The release writer completed the release (request_id={REQUEST_ID}).",
        HTML_URL,
    ]
    assert len(calls(in_process, RELEASE_PATH)) == 2


def test_gives_up_pointing_at_a_rerun_of_the_release(in_process, tmp_path):
    """Stop before ten minutes and point at a re-run, which resumes the same release."""
    script(in_process, [(503, {"error": "unavailable"})] * 40)
    env = environment(in_process, tmp_path)
    delays = []
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.run_operation(
            PUBLISH, env, sleep=delays.append, clock=lambda: sum(delays)
        )
    assert str(failure.value).endswith("Re-run the job to resume the same release.")
