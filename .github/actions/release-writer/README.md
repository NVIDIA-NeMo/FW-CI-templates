# Release writer

Asks the organization's CI-Events release writer to perform one release write for the current
run. The writer holds the release credential, so no repository or environment secret does. It
acts only for a caller its policy names: the repository's release workflow on its protected
branch, pinning the reusable workflow by commit SHA, dispatched by an allowed actor in the named
environment.

| Action | Operation | Used by | Writes |
| --- | --- | --- | --- |
| `release-writer` | `code_freeze` | `_code_freeze.yml` | Release branch, version bump PR, grant-selected follow-ups |
| `release-writer/version-bump` | `version_bump` | `_release_bump.yml` | Bump commit and PR; lands it on the branch or leaves it for review, as the grant says |
| `release-writer/publish-release` | `publish_release` | `_release_finalize.yml` | Release tag and GitHub release |

Use the workflows rather than the actions. Their calling jobs grant `id-token: write` and pass
the `OIDC_EXCHANGE_URL` secret:

```yaml
jobs:
  code-freeze:
    permissions:
      contents: read
      id-token: write
    uses: NVIDIA-NeMo/FW-CI-templates/.github/workflows/_code_freeze.yml@<full commit SHA>
    with:
      release-environment: gym-release
      library-name: NeMo-Gym
      python-package: nemo_gym
      release-type: ${{ inputs.release-type }}
      freeze-source-branch: main
      freeze-commit: ${{ inputs.freeze-commit }}
      dry-run: ${{ inputs.dry-run }}
    secrets:
      OIDC_EXCHANGE_URL: ${{ secrets.OIDC_EXCHANGE_URL }}
      SLACK_WEBHOOK: ${{ secrets.SLACK_RELEASE_ENDPOINT }}
      SLACK_WEBHOOK_ADMIN: ${{ secrets.SLACK_WEBHOOK_ADMIN }}
```

## `release-writer` (code freeze)

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. Pass the `OIDC_EXCHANGE_URL` secret. |
| `release-type`, `freeze-commit`, `dry-run` | The freeze dispatch inputs. |
| `library-name`, `python-package`, `has-src-dir`, `freeze-source-branch`, `packaging`, `release-branch-prefix`, `next-pre-release`, `next-dev` | The repository settings, as `_code_freeze.yml` documents them. |

| Output | Description |
| --- | --- |
| `release-branch` | Release branch name, for example `r0.8.0`. |
| `cutoff` | Commit SHA the release branch points to. |
| `version` | Next version bumped on the source branch, for example `0.9.0rc0.dev0`. |
| `pull-request-number`, `pull-request-url`, `pull-request-operation` | The version bump PR and whether it was `created` or `updated`. Empty for a dry run. |

On 200 it prints the same lines as the in-repository freeze: `version=<release branch>`,
`The release branch already points to the verified cutoff.` when the branch existed, and
`Created|Updated pull request #N (<owner>:<bump branch> => <base>)`. A legacy refreeze that moved
an existing release branch prints `The existing release branch was moved to the verified cutoff.`
A dry run prints only the `version=` line.

The writer then runs the follow-up steps the repository's grant selects, and reports each one in
`after_freeze` with its `step` and `state`. The action prints one line per planned or completed
step, plus its PR when it opened one. When a step failed, the action still sets the outputs above,
prints the step's template `message`, or its `reason` and `outcome`, as `::error::` and fails.
`_code_freeze.yml` announces the freeze whenever the release branch is set.

## `release-writer/version-bump`

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. |
| `release-ref` | Full commit SHA being released. The bump commit builds on it. |
| `version-bump-branch` | Branch the bump PR targets. A PR-derived ref falls back to the default branch. |
| `dry-run` | `true` asks only for the plan. |
| `library-name`, `packaging`, `bump-targets`, `python-package`, `has-src-dir`, `root-dir`, `release-branch-pattern` | The repository settings, as `_release_bump.yml` documents them. |

| Output | Description |
| --- | --- |
| `release-version` | Version being released: the first target's version before the bump. |
| `next-version` | The first target's version after the bump. |
| `bump-branch` | Branch the bump targets. |
| `commit`, `pull-request-number`, `pull-request-url` | The bump commit and its PR. Empty for a dry run. |
| `landed`, `landed-commit` | `fast_forward`, `merge`, or `up_to_date` when the branch already held the bump commit, and the branch tip, when the writer landed the bump. Empty when the PR waits for review. |

It prints `release-version=` and `next-version=` and, for a live bump,
`Version bump pull request: <url>`, which also goes to the step summary.

## `release-writer/publish-release`

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. |
| `release-ref` | Full commit SHA the tag points to. |
| `release-version`, `library-name`, `tag-prefix` | Name the tag `<tag-prefix>v<release-version>` and the release `NVIDIA <library-name> <release-version>`. |
| `payload-file` | The release payload `_release_finalize.yml` renders. Its `body` becomes the release notes. |

| Output | Description |
| --- | --- |
| `tag` | Release tag. |
| `html-url` | URL of the GitHub release, the writer's `release.url`, which the action also prints. |

Only a live release calls it. Rehearsals render the payload and send no request.

## Behavior

- Requests an OIDC token for the fixed audience `nvidia-nemo-release-writer`. Without
  `id-token: write` the step fails and names the missing permission.
- Posts `{"id_token", "operation", "inputs", "settings"}` to `<url>/github/release` with one
  explicit `Content-Length`. The URL must be https without credentials, query or fragment.
- The writer performs each operation once per run and resumes it on a retry. On 202 (still
  working), 502, 503, 504 or a transport failure, the action posts again with a fresh OIDC
  token after 2, 4, 8 and 16 seconds, then every 30 seconds. It gives up after about 10 minutes;
  re-running the job resumes the same operation.
- Fails at once on any other status, such as 400, 401, 403 or 409. It prints the writer's
  `message`, which repeats the template's error text, as `::error::<message>`. It prints the
  message only when the reply has an `error` code and the message is one printable line that
  does not name the writer host. Otherwise it prints the status, `error`, `reason` and
  `request_id`.
- Checks every value it prints or sets as an output, and fails on an answer for another
  release commit, branch, tag or repository.
- Never follows redirects and never prints the URL, the host or a token.

The client is `release_writer.py`, which uses only the Python standard library and runs with
`python3 -I`. Its argument names the operation: `code-freeze`, `version-bump` or
`publish-release`.

## Tests

```bash
python3 -m pytest -q tests/test_release_writer.py tests/test_release_writer_bump.py \
  tests/test_release_writer_publish.py tests/test_code_freeze_workflow.py \
  tests/test_release_identity.py
```

The client tests run against local OIDC and release writer stubs over TLS with a throwaway
certificate, so they need the `openssl` command.
