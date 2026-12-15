#!/bin/bash
# Install separately as a root-owned forced command. Never accept shell input.
set -euo pipefail
export PATH=/usr/bin:/bin
[[ $EUID == 0 ]]
[[ ${SSH_ORIGINAL_COMMAND:-} =~ ^release\ ([0-9a-f]{40})\ ([0-9a-f]{40})$ ]]
before=${BASH_REMATCH[1]}
target=${BASH_REMATCH[2]}
exec 9>/run/lock/mirkam-release.lock
flock -n 9
cd /opt/mirkam-line
[[ $(git symbolic-ref --short HEAD) == main ]]
[[ $(git rev-parse HEAD) == "$before" ]]
changes=$(git status --porcelain --untracked-files=all)
[[ -z "$changes" ]]
envfile=/opt/mirkam-private/runtime.env
grep -Eq '^YEMOT_BRIDGE_TOKEN=[a-f0-9]{64}$' "$envfile"
[[ $(grep -c '^YEMOT_BRIDGE_TOKEN=' "$envfile") == 1 ]]
grep -Eq '^VOICE_ELEMENTS_BRIDGE_TOKEN=.{32,}$' "$envfile"
[[ $(docker inspect -f '{{.State.Running}}' mirkam-line) == true ]]
[[ $(docker inspect -f '{{.State.Running}}' mirkam-voice-elements) == true ]]
git fetch --no-tags https://github.com/MARK-avigail/mirkam-line.git refs/heads/main
[[ $(git rev-parse FETCH_HEAD) == "$target" ]]
git merge-base --is-ancestor "$before" "$target"
git merge --ff-only "$target"
[[ $(git rev-parse HEAD) == "$target" ]]
MIRKAM_VERIFY_YEMOT=1 bash deploy/apply-voice-experience.sh
