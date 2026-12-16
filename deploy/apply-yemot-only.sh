#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/mirkam-line
[[ $(id -u) == 0 && $# == 1 && ( $1 == --check || $1 == --apply-idle ) ]] || exit 2
exec 9>/run/lock/mirkam-release.lock
flock -n 9
before=$(python3 deploy/check-yemot-layout.py)
echo 'LAYOUT_OK: standalone application and healthy ICTFax'
if [[ $1 == --check ]]; then exit 0; fi
changes=$(git status --porcelain --untracked-files=all)
[[ -z "$changes" ]] || { echo LOCAL_CHECKOUT_CHANGES; exit 1; }
umask 077
file=/opt/mirkam-private/runtime.env
if ! grep -q '^YEMOT_BRIDGE_TOKEN=' "$file"; then
  extra=/opt/mirkam-private/yemot.env
  if [[ ! -e "$extra" ]]; then
    python3 - "$extra" <<'CREATE'
import secrets,sys
with open(sys.argv[1],'x') as f:
    f.write('YEMOT_BRIDGE_TOKEN='+secrets.token_hex(32)+'\n')
CREATE
  fi
  [[ -f $extra && ! -L $extra && $(stat -c %a "$extra") == 600 && $(stat -c %u "$extra") == 0 ]]
  python3 - "$extra" <<'VALIDATE'
import pathlib,re,sys
if not re.fullmatch(rb'YEMOT_BRIDGE_TOKEN=[a-f0-9]{64}\n',pathlib.Path(sys.argv[1]).read_bytes()):
    sys.exit("INVALID_PRIVATE_TOKEN_FILE")
VALIDATE
else
  grep -Eq '^YEMOT_BRIDGE_TOKEN=[a-f0-9]{64}$' "$file"
fi
MIRKAM_STANDALONE_LAYOUT="$before" bash deploy/apply-management-release.sh
