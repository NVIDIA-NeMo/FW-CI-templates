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
| `release-writer/push-files` | `push_files` | A job that commits generated files to its protected branch | One commit of the staged files, pushed with today's message and retries |
| `release-writer/release-please` | `release_please` | A repository's release-please workflow | Release PR, tag and GitHub release; the release PR's auto-merge when the grant names one |
| `release-writer/publish-discussions` | `publish_discussion` | A docs site's workflow that posts its articles to GitHub Discussions | One discussion per changed article, created or updated, and its `published` label |

Use the workflows rather than the first three actions. Their calling jobs grant
`id-token: write` and pass the `OIDC_EXCHANGE_URL` secret:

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

## `release-writer/push-files`

Replaces a job's own commit-and-push step. The job renders its files with `contents: read`,
stages them with the same `git add` it ran before, keeps its own "nothing changed" check, and
then calls this action instead of `git commit` and `git push`:

```yaml
# <caller>/.github/workflows/<workflow>.yml (excerpt)
permissions:
  contents: read
  id-token: write
steps:
  - name: Commit and push
    id: changes
    run: |
      git add profile rotation
      if git diff --cached --quiet; then
        echo "No changes to commit"
        exit 0
      fi
      echo "changed=true" | tee -a "$GITHUB_OUTPUT"
  - name: Push through the release writer
    if: steps.changes.outputs.changed == 'true'
    uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/release-writer/push-files@<full commit SHA>
    with:
      url: ${{ secrets.OIDC_EXCHANGE_URL }}
```

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. |
| `directory` | Git working tree whose commit and staged changes the action sends, relative to the workspace. Default `.`, the job's checkout. |
| `by-reference` | `true` sends each added or modified file as its staged blob ID instead of its bytes, for up to 1000 files. Default `false`. |
| `repository` | `owner/name` the push must land in, exactly as the grant names it. Default: this repository. |
| `branch` | Branch the push must land on. Default empty: the branch the writer plans for this run. |

| Output | Description |
| --- | --- |
| `result` | `pushed`; `up_to_date` when the branch already held the change; `unchanged` when nothing was staged. |
| `commit` | The branch head after the push. Empty when nothing was staged. |

The action reads the git working tree `directory` names, the job's checkout by default: the
checked-out commit and every change staged against it, as `git commit` would record them. It
sends each added or modified file's exact staged bytes, and `null` for a deleted file, for at
most 100 files. It refuses a type change, a symbolic link, a new executable or a changed mode,
because the writer keeps a file's mode and gives a new file `100644`. Paths may contain spaces.
With nothing staged it prints `No changes to commit` and sends no request.

With `by-reference: "true"` the action sends `{"path", "blob"}`, the blob ID git staged, for an
added or modified file instead of its bytes, and still `null` for a deleted file. It then sends
up to 1000 files. The writer reads each blob from this repository at the run's commit, under the
directory the grant names, and refuses a blob it does not find there. So the staged files must be
copies of files this repository holds at that commit.

The writer pushes to this repository's granted branch unless the grant names another target.
The action checks the answer against `repository` and `branch`, and fails on a push to another
repository or branch. Leave both at their defaults for a push to this repository's own branch.

The repository's grant names the paths, the commit message, whether to sign off, and how many
push attempts today's step made. The writer commits the files on the sent commit as
`svcnvidia-nemo-ci`, with the account's `<id>+<login>@users.noreply.github.com` address in the
place of the App's. It moves the branch only by fast-forward, like `git push`. When the branch
moved, a grant with more than one attempt rebases the commit onto the new head and tries again,
up to today's attempt count; a path both sides changed fails like a rebase conflict. A grant
with one attempt fails like a rejected push. The action prints `Pushed <commit> to <branch>.`,
adds `It rebased onto <branch> first.` after a rebase, or prints `Everything up-to-date` when
the branch already held the change. A push to another repository prints
`Pushed <commit> to <branch> in <owner>/<name>.`

A grant may instead name another repository and branch as the target. It then also says whether
the sent commit must be the target branch's tip or an ancestor of it, whether the writer creates
the branch from the target's default branch when it does not exist, and whether the commit is
authored as `github-actions[bot]`. A docs site that publishes its posts to the `discussions`
branch of `NVIDIA-NeMo/.github` clones that repository into a subdirectory, copies its docs in,
stages them, and pushes by reference:

```yaml
# <docs site>/.github/workflows/deploy-discussions.yml (excerpt)
permissions:
  contents: read
  id-token: write
steps:
  - name: Stage the discussions
    id: stage
    run: |
      git clone https://github.com/NVIDIA-NeMo/.github.git .github-repo
      cd .github-repo
      git checkout discussions || git checkout -b discussions
      cp -r ../docs/* . || true
      git add .
      if git diff --cached --quiet; then
        echo "No changes to commit"
        exit 0
      fi
      echo "changed=true" | tee -a "$GITHUB_OUTPUT"
  - name: Push through the release writer
    if: steps.stage.outputs.changed == 'true'
    uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/release-writer/push-files@<full commit SHA>
    with:
      url: ${{ secrets.OIDC_EXCHANGE_URL }}
      directory: .github-repo
      by-reference: "true"
      repository: NVIDIA-NeMo/.github
      branch: discussions
```

## `release-writer/release-please`

Replaces a `googleapis/release-please-action` step and, where the repository has one, its
auto-merge step:

```yaml
# <caller>/.github/workflows/release-please.yml (excerpt)
permissions:
  contents: read
  id-token: write
steps:
  - name: Run release-please
    id: release
    uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/release-writer/release-please@<full commit SHA>
    with:
      url: ${{ secrets.OIDC_EXCHANGE_URL }}
```

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. |

The outputs are the ones `googleapis/release-please-action` sets for the root path:
`releases_created`, `paths_released`, `release_created`, `id`, `name`, `tag_name`, `sha`, `body`,
`html_url`, `draft`, `upload_url`, `path`, `version`, `major`, `minor`, `patch`, `prNumber`,
`prs_created`, `pr` and `prs`. A composite action exposes only the outputs it declares, so the
`<path>--<name>` outputs of a component release in a monorepo do not reach the caller.

The writer runs `googleapis/release-please-action` v4.4.1 (commit
`5c625bfb5d1ff62eadeeb3772007f7f66fdcf071`, `release-please` 17.3.0) itself, on the Node.js
24.22.1 the Actions runner uses for it, with the `with:` inputs the repository's grant names and
`svcnvidia-nemo-ci`'s token. So it creates and updates the same release PR, and creates the same
tag and GitHub release, as the action did. When the grant names an auto-merge and the run
created or updated a release PR, the writer then merges that PR the way
`gh pr merge <number> --squash` did: up to the grant's attempts, refusing a PR whose merge state
is blocked, behind or dirty, and waiting between attempts. When a retry of the run attempt lost
the outputs of its first release-please run, the second run reports no release PR. The writer
then merges the PR the first run created or updated and marks the merge `recovered`. The action
accepts such a merge by its own number, keeps the second run's outputs, and still refuses a merge
of a PR that release-please did not report and the writer did not recover.

The action prints `Created release <tag>: <url>` per release, `Release pull request #<number>
(<head> => <base>)` for the release PR, and, for an auto-merge, `auto-merging release PR #<number>`
and one `merge not ready (attempt <k>); retrying in 5s...` line per failed attempt. A failed run
prints `release-please failed: <message>` and a failed auto-merge prints
`failed to auto-merge release PR #<number>`, each as `::error::`.

## `release-writer/publish-discussions`

Replaces a deploy script's GitHub Discussions calls. The job renders each changed article as
before, now without a token, and writes a manifest: a JSON array with one entry per article, in
the order the script processed them. Each entry is either `{"settings": {...}}` for one
discussion or `{"error": "<text>"}` for the exception that stopped the render:

```jsonc
[{"settings": {"source": "docs/discussions/posts/megatron-determinism/index.md",
               "repository": "NVIDIA/Megatron-LM",
               "category": "Announcements",
               "title": "<title>",
               "body": "<rendered body>"}}]
```

| Input | Description |
| --- | --- |
| `url` | Base URL of the OIDC exchange service. |
| `manifest-file` | Path of the manifest the job rendered. |

```yaml
# <docs site>/.github/workflows/deploy-discussions.yml (excerpt)
  - name: Publish the discussions
    if: steps.changed-files.outputs.files != ''
    uses: NVIDIA-NeMo/FW-CI-templates/.github/actions/release-writer/publish-discussions@<full commit SHA>
    with:
      url: ${{ secrets.OIDC_EXCHANGE_URL }}
      manifest-file: ${{ runner.temp }}/discussions.json
```

`settings` holds exactly five strings: `source`, the changed article's repository-relative path;
`repository`, the `owner/name` its metadata names; `category`; `title`; and `body`. `source` has
at most 255 characters, `category` at most 100 and `title` at most 256, each on one printable
line; `body` has at most 65536 characters. The action checks the whole manifest before it sends
anything, and refuses a malformed one with an `::error::` naming the entry.

The entries then run in order. Each `settings` entry is its own `publish_discussion` request,
with its own OIDC tokens and the retries described under Behavior. The writer finds the
repository's discussion labeled `published` with exactly that title and updates its title and
body, or creates the discussion in the category and adds the `published` label, creating the
label first when the repository has none. It acts only on the repositories and categories the
grant names, as `svcnvidia-nemo-ci`, and follows a renamed repository. The action prints the
script's lines:

- `Created discussion: <url>`, then `Found existing 'published' label with ID: <id>` or
  `Retrieved newly created 'published' label with ID: <id>`, then
  `Attempting to add 'published' label (ID: <id>) to discussion`.
- `Updated discussion: <url>` for an existing discussion.

Adding the label can fail with a GraphQL error that the script ignored. The action ignores it
too. An `error` entry prints its text as `::error::` and fails the step, and so does the first
refusal. The discussions before it stay published and the entries after it are not sent, as the
script's first exception ended its loop. An empty manifest prints `No changed files to process`
and sends nothing. The action checks that each answer's URL is
`https://github.com/<repository>/discussions/<number>` for the repository and number it reports,
and that the discussion was `created` or `updated`.

## Behavior

- Requests an OIDC token for the fixed audience `nvidia-nemo-release-writer`. Without
  `id-token: write` the step fails and names the missing permission.
- Posts `{"id_token", "operation", "inputs", "settings"}` to `<url>/github/release` with one
  explicit `Content-Length`. The URL must be https without credentials, query or fragment.
- The writer performs each operation once per run and resumes it on a retry. `push_files`,
  `release_please` and `publish_discussion` run once per run attempt instead, so re-running the
  job renders, pushes, runs release-please and publishes again, as re-running the old steps did. On 202 (still working), 502, 503,
  504 or a transport failure, the action posts again with a fresh OIDC token after 2, 4, 8 and
  16 seconds, then every 30 seconds. It gives up after about 10 minutes; re-running the job
  resumes the same operation.
- Fails at once on any other status, such as 400, 401, 403 or 409. It prints the writer's
  `message`, which repeats the template's error text, as `::error::<message>`. It prints the
  message only when the reply has an `error` code and the message is one printable line that
  does not name the writer host. Otherwise it prints the status, `error`, `reason` and
  `request_id`.
- Checks every value it prints or sets as an output, and fails on an answer for another
  release commit, branch, tag or repository.
- Never follows redirects and never prints the URL, the host or a token.

The client is `release_writer.py`, which uses only the Python standard library and runs with
`python3 -I`. Its argument names the operation: `code-freeze`, `version-bump`,
`publish-release`, `push-files`, `release-please` or `publish-discussions`. `push-files` also
runs `git` in the job's checkout or the working tree `directory` names.

## Tests

```bash
python3 -m pytest -q tests/test_release_writer.py tests/test_release_writer_bump.py \
  tests/test_release_writer_publish.py tests/test_release_writer_push_files.py \
  tests/test_release_writer_release_please.py \
  tests/test_release_writer_publish_discussions.py tests/test_code_freeze_workflow.py \
  tests/test_release_identity.py
```

The client tests run against local OIDC and release writer stubs over TLS with a throwaway
certificate, so they need the `openssl` command.
