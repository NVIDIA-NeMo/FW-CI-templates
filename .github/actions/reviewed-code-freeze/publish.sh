#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

remote=$1
cutoff=$2
branch=$3
package_path=$4
allow_refreeze=$5
[[ "$cutoff" =~ ^[a-f0-9]{40}$ && "$branch" =~ ^r[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$allow_refreeze" == true || "$allow_refreeze" == false ]]

export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
repo=$(mktemp -d "$RUNNER_TEMP/freeze.XXXXXXXX")
git init --quiet --bare --template='' "$repo"
git -C "$repo" config core.hooksPath /dev/null
git -C "$repo" config credential.helper '!gh auth git-credential'
git -C "$repo" remote add origin "$remote"
git -C "$repo" fetch --quiet --depth=1 --no-tags --filter=blob:none origin "$cutoff"
version=$(python3 -I "$GITHUB_ACTION_PATH/freeze_version.py" release "$repo" "$cutoff" --package-path "$package_path")
if [[ "$version" != "$branch" ]]; then
  echo "::error::The release branch does not match the version at the cutoff."
  exit 1
fi

ref="refs/heads/$version"
expected=""
if [[ "$allow_refreeze" == true ]]; then
  previous=$(git -C "$repo" ls-remote --refs origin "$ref")
  if [[ -n "$previous" ]]; then
    expected=${previous%%$'\t'*}
    [[ "$expected" =~ ^[a-f0-9]{40}$ && "$previous" == "$expected"$'\t'"$ref" ]]
  fi
fi
python3 -I "$GITHUB_ACTION_PATH/authorize.py" "$cutoff" "$version"
if git -C "$repo" push --force-with-lease="$ref:$expected" origin "$cutoff:$ref"; then
  exit 0
fi
if [[ "$allow_refreeze" == false ]]; then
  current=$(git -C "$repo" ls-remote --refs origin "$ref")
  if [[ "$current" == "$cutoff"$'\t'"$ref" ]]; then
    echo "The release branch already points to the verified cutoff."
    exit 0
  fi
fi
exit 1
