# Release writer code freeze

Asks the organization's CI-Events release writer to freeze a release for the current run. The
writer holds the release credential, so no repository or environment secret does. It acts only for a
caller its policy names: the repository's freeze workflow on its protected source branch, pinning
`_code_freeze.yml` by commit SHA, dispatched by an allowed actor in the named environment.

`_code_freeze.yml` runs this action in its request job. Use the workflow rather than the action:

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

## Behavior

- Requests an OIDC token for the fixed audience `nvidia-nemo-release-writer`. Without
  `id-token: write` the step fails and names the missing permission.
- Posts `{"id_token", "operation": "code_freeze", "inputs", "settings"}` to `<url>/github/release`
  with one explicit `Content-Length`. The URL must be https without credentials, query or fragment.
- The writer freezes each run once and resumes it on a retry. On 202 (still working), 502, 503,
  504 or a transport failure, the action posts again with a fresh OIDC token after 2, 4, 8 and 16
  seconds, then every 30 seconds. It gives up after about 10 minutes; re-running the job resumes
  the same freeze.
- Fails at once on any other status, such as 400, 401, 403 or 409. It prints the writer's
  `message`, which repeats the error text of the in-repository freeze, as `::error::<message>`.
  It prints the message only when the reply has an `error` code and the message is one printable
  line that does not name the writer host. Otherwise it prints the status, `error`, `reason` and
  `request_id`.
- On 200, prints the same lines as the in-repository freeze: `version=<release branch>`,
  `The release branch already points to the verified cutoff.` when the branch existed, and
  `Created|Updated pull request #N (<owner>:<bump branch> => <base>)`. A dry run prints only the
  `version=` line.
- Never follows redirects and never prints the URL, the host or a token.

The client is `release_writer.py`, which uses only the Python standard library and runs with
`python3 -I`.

## Tests

```bash
python3 -m pytest -q tests/test_release_writer.py tests/test_code_freeze_workflow.py
```

The client tests run against local OIDC and release writer stubs over TLS with a throwaway
certificate, so they need the `openssl` command.
