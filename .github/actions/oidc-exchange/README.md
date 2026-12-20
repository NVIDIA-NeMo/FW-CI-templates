# OIDC exchange token

Exchanges the job's GitHub Actions OIDC token for one short-lived GitHub App installation token
from the organization's OIDC exchange service. The service holds the App key, so no repository or
environment secret does. A job gets a token only for its own repository, and only when a reviewed
grant names its workflow, ref, event, environment and permissions. The token expires within an
hour.

## Usage

```yaml
jobs:
  lookup:
    runs-on: ubuntu-latest
    permissions:
      id-token: write
    steps:
      - name: Request a token
        id: token
        uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/oidc-exchange@<full commit SHA>
        with:
          url: ${{ secrets.OIDC_EXCHANGE_URL }}
          permissions: '{"members":"read"}'

      - name: Use the token
        env:
          GH_TOKEN: ${{ steps.token.outputs.token }}
        run: gh api orgs/NVIDIA-NeMo/teams/example/members --paginate --jq '.[].login'

      - name: Revoke the token
        if: always() && steps.token.outputs.token != ''
        uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/oidc-exchange/revoke@<full commit SHA>
        with:
          token: ${{ steps.token.outputs.token }}
```

Reusable workflows in this repository reference the action at their own revision with
`uses: $/.github/actions/oidc-exchange`. A caller of such a workflow must pin it by full commit
SHA and grant `id-token: write` to the calling job. The exchange service refuses a reusable
workflow from another repository that is referenced by branch or tag.

| Input | Description |
| --- | --- |
| `url` | Base URL of the exchange service. Pass the `OIDC_EXCHANGE_URL` secret. |
| `permissions` | JSON object of permission names to `read` or `write`, such as `{"members":"read"}`. |

| Output | Description |
| --- | --- |
| `token` | Masked installation token for `$GITHUB_REPOSITORY`. |
| `expires-at` | Token expiry reported by GitHub. |
| `request-id` | Exchange request ID, which names the audit record. |

## Behavior

- Requests the OIDC token for the fixed audience `nvidia-nemo-oidc-exchange`. Without
  `id-token: write` the step fails and names the missing permission.
- Posts `{"id_token", "permissions"}` to `<url>/github/token` with one explicit
  `Content-Length`. The URL must be https without credentials, query or fragment.
- Makes up to three attempts, 1 and 2 seconds apart, only after a 502, a 503 or a transport
  failure. Any other refusal (400, 401, 403, 413) fails at once.
- Never follows redirects, so neither token is sent to another location.
- Accepts the token only when its repository equals `$GITHUB_REPOSITORY` and its permissions equal
  the request, optionally with the `metadata: read` that GitHub adds. Any other token is revoked
  and the step fails.
- Masks the token before writing the outputs. The log shows the repository, permissions, expiry
  and request ID. A refusal shows only its status, `error`, `reason` and `request_id`, and each of
  those only when it is a plain code without dots, colons or slashes. The log never shows the
  URL, the host or a token.
- `revoke` sends `DELETE $GITHUB_API_URL/installation/token`. A failed revoke only warns, because
  the token expires on its own.

The client is `oidc_exchange.py`, which uses only the Python standard library and runs with
`python3 -I`.

## Tests

```bash
python3 -m pytest -q tests/test_oidc_exchange.py
```

The tests run the client against local OIDC, exchange and GitHub stubs over TLS with a throwaway
certificate, so they need the `openssl` command. The repository's `Test Pre-flight` workflow runs
them with the rest of `tests/`.
