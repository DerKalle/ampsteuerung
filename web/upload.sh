#!/bin/bash
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
#
# Used by .github/workflows/upload.yml: upload.sh FOLDER
# Writes only the files of this folder and deletes nothing. The server also has files that belong
# to the feedback form; they are not in this repository and must stay.
set -euo pipefail

FOLDER=$1
KNOWN_HOSTS=$(cd "$(dirname "$0")" && pwd)/known_hosts

if [ -z "$SFTP_HOST" ] || [ -z "$SFTP_USER" ] || [ -z "$LFTP_PASSWORD" ]; then
  echo "::warning::Nothing uploaded, the secrets AMP_SFTP_... are missing"
  exit 0
fi

if ! ssh-keygen -F "$SFTP_HOST" -f "$KNOWN_HOSTS" > /dev/null 2>&1; then
  echo "::error::The key of the server is not in web/known_hosts. It says it is:"
  ssh-keyscan "$SFTP_HOST" 2> /dev/null | ssh-keygen -lf -
  echo "Compare them with a second source, then add the matching lines:"
  ssh-keyscan "$SFTP_HOST" 2> /dev/null
  exit 1
fi

sudo apt-get install -y -qq lftp > /dev/null

run_lftp() {
  lftp --env-password -u "$SFTP_USER" "sftp://$SFTP_HOST" -e "
    set sftp:auto-confirm no
    set sftp:connect-program 'ssh -a -x -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$KNOWN_HOSTS'
    set cmd:fail-exit yes
    set net:max-retries 2
    set net:timeout 30
    $1
    bye"
}

if ! run_lftp "cls -1" | grep -qx "feedback.php"; then
  echo "::error::This is not the folder of Ampsteuerung, nothing uploaded"
  exit 1
fi

if [ "$DRY_RUN" = true ]; then
  echo "Dry run, nothing is uploaded:"
  run_lftp "mirror --reverse --no-perms --transfer-all --dry-run --verbose $FOLDER ."
  exit 0
fi

# Packages first, so that the download page never names something that is not there yet
run_lftp "
  mirror --reverse --no-perms --verbose --transfer-all $FOLDER/download download
  mirror --reverse --no-perms --verbose --transfer-all --exclude ^download/ $FOLDER ."

# The server must deliver exactly these files
cd "$FOLDER"
find . -type f | while read -r file; do
  address=https://mcfadden.de/tools/ampsteuerung/${file#./}
  curl -fsS "$address?check=$GITHUB_RUN_ID" | cmp - "$file"
done
echo "Uploaded and checked."
