# OIDC request

Sends the job's GitHub Actions OIDC token to a request route of the organization's OIDC exchange
service. The service answers a question or carries out one request with a credential it holds, so
no repository secret holds that credential. It acts only for a caller its policy names: the
repository, workflow, events and refs, and a reusable workflow from this repository pinned by full
commit SHA.

| Action | Route | Used by |
| --- | --- | --- |
| `oidc-request/sso-member` | `/github/sso-member` | `_cicd_preflight.yml` |
| `oidc-request/nvskills-ci` | `/github/nvskills-ci` | `_nvskills_request.yml` |

Use the workflows rather than the actions. Their callers pin them by full commit SHA, grant
`id-token: write` to the calling job and pass the `OIDC_EXCHANGE_URL` secret.

## `sso-member`

| Input | Description |
| --- | --- |
| `url` | Base URL of the exchange service. Pass the `OIDC_EXCHANGE_URL` secret. |

| Output | Description |
| --- | --- |
| `is_member` | `true` when the requester is in the NVIDIA SSO roster or is a trusted automation account, otherwise `false`. |

The service picks the requester from the OIDC token: the pull request author on a
`pull-request/<n>` mirror, otherwise the actor. When it cannot read the roster, it answers 503 and
the step fails.

## `nvskills-ci`

| Input | Description |
| --- | --- |
| `url` | Base URL of the exchange service. Pass the `OIDC_EXCHANGE_URL` secret. |
| `issue-number`, `comment-id` | The pull request number and comment ID of a `/nvskills-ci` comment run. Empty for a push run. |

The service answers `refused`, `skipped` or `dispatched` with the text the in-repository request
job printed. The action prints that text, writes it to the step summary and exits 1 on `refused`,
0 otherwise.

## Behavior

- Requests the OIDC token for the fixed audience `nvidia-nemo-oidc-exchange`. Without
  `id-token: write` the step fails and names the missing permission.
- Posts one JSON object with `id_token` (and, for a comment run, `issue_number` and `comment_id`
  as integers) with one explicit `Content-Length`. The URL must be https without credentials,
  query or fragment.
- `sso-member` posts again, with a fresh OIDC token, after a 502, 503 or 504 or a transport
  failure, 2 and then 4 seconds later: three attempts in all.
- `nvskills-ci` may have dispatched before a 5xx or a broken response, so it fails at once. It
  posts again, with a fresh OIDC token, only when the connection, TLS handshake or send failed
  before the request reached the service.
- Fails on any other status, such as 400, 401, 403 or 413, with one `::error::` line that shows
  only the status, `error`, `reason` and `request_id`, each only when it is a plain code.
- Prints the `nvskills-ci` text only when it is a few printable lines that hold no workflow
  command and do not name the service host. Otherwise it warns and keeps the exit code of the
  answer.
- Never follows redirects and never prints the URL, the host or a token.

The client is `oidc_request.py`, which uses only the Python standard library and runs with
`python3 -I`.

## Tests

```bash
python3 -m pytest -q tests/test_oidc_request.py
```

The tests run the client against local OIDC and service stubs over TLS with a throwaway
certificate, so they need the `openssl` command.
