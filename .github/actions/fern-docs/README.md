# Fern docs

Runs one Fern CLI command for the current run through the organization's CI-Events Fern docs
service. The service holds the Fern token, so no repository or organization secret reaches the
job. It acts only for a caller its policy names: the repository's workflow on its protected
default branch, for the events and commands the repository's grant lists. The grant also pins
the Fern CLI version and the command line, so the job sends only a staged tree and the optional
`pr-number` and `sha`.

The job keeps its own steps: it checks out and stages the docs tree as before, calls this action
where it ran `fern` with `FERN_TOKEN`, and parses the same log file afterwards. The job needs
`id-token: write`:

```yaml
# <caller>/.github/workflows/fern-docs-preview.yml (excerpt)
jobs:
  preview:
    permissions:
      contents: read
      id-token: write
      pull-requests: write
    steps:
      # ...stage the docs tree in ${{ runner.temp }}/fern-preview...
      - name: Generate preview
        uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/fern-docs@<full commit SHA>
        with:
          url: ${{ secrets.OIDC_EXCHANGE_URL }}
          command: preview
          directory: ${{ runner.temp }}/fern-preview
          pr-number: ${{ inputs.pr_number }}
          sha: ${{ inputs.sha }}
          log-file: ${{ runner.temp }}/fern-preview.log
      - name: Read preview URL without credentials
        run: sed -n 's/^.*Published docs to \(https:\/\/[^ ]*\) (.*/\1/p' "$RUNNER_TEMP/fern-preview.log"
```

`with:` values are not expanded by a shell, so name paths with `${{ runner.temp }}`, not
`$RUNNER_TEMP`.

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. Pass the `OIDC_EXCHANGE_URL` secret. |
| `command` | `preview`, `publish` or `library`, as the repository's grant names it. |
| `directory` | Root of the staged docs tree, in the repository's layout. |
| `pr-number`, `sha` | A positive pull request number and a full lowercase commit SHA, which the grant renders into the command line, for example a preview ID. Empty sends none. |
| `log-file` | File the Fern CLI log is written to. Default `${{ runner.temp }}/fern-output.log`. |
| `echo-log` | `false` keeps the log out of the job log, as a redirect to the file did. Default `true`. |

| Output | Description |
| --- | --- |
| `url` | URL the service reported for the published docs; empty when it reported none. |
| `log-file` | File that holds the Fern CLI log. |
| `exit-code` | Exit code of the Fern CLI run. |

## Behavior

- Packs the regular files under `directory` into a gzip tar and skips every `.git` and
  `node_modules`. A link that resolves inside `directory` is sent as the file or directory it
  names. A link that leaves `directory`, resolves into a `.git` or `node_modules` directory,
  resolves to nothing or loops back to a directory that holds it fails the step before any
  request.
- Requests an OIDC token for the fixed audience `nvidia-nemo-fern-docs` for every request, and
  sends it as a bearer token. Without `id-token: write` the step fails and names the missing
  permission.
- Posts JSON to `<url>/fern/docs`: `create` declares the command, its parameters and the
  archive's size, sha256 and chunk count; `upload` sends base64 chunks of the size the service
  returns, at most 6 MiB each; `run` queues the job; `status` long-polls until the job
  `succeeded` or `failed`.
- On 502, 503, 504 or a transport failure, posts the same request again with a fresh token after
  2, 4, 8 and 16 seconds, then every 30 seconds. Uploads are idempotent per chunk. The step gives
  up about 25 minutes after the job was created; the service ends a job after 20 minutes.
- Fails at once on any other status, such as 401, 403, 404 or 413, with the status, the
  service's `error` and `reason` codes and a hint. It quotes the service's `message` only next to
  an `error` code, as one printable line that does not name the service host.
- Writes the log to `log-file` and, unless `echo-log` is `false`, prints it between
  `::stop-commands::` markers, so log lines cannot set outputs or masks.
- For `library`, downloads the result chunks, checks their size and sha256, and writes the files
  back into `directory`. It refuses links, devices, absolute or `..` paths, `.git` and
  `node_modules` paths and paths that resolve outside `directory` or into a `.git` or
  `node_modules` directory, and checks every file before it writes any.
- Sets the outputs, then exits with the CLI's exit code. A failed job without a non-zero exit
  code exits 1.
- Never follows redirects and never prints the URL, the host or a token.

The client is `fern_docs.py`, which uses only the Python standard library and runs with
`python3 -I`.

## Tests

```bash
python3 -m pytest -q tests/test_fern_docs.py
```

The client tests run against local OIDC and Fern docs service stubs over TLS with a throwaway
certificate, so they need the `openssl` command.
