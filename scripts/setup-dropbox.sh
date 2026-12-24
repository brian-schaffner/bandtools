#!/usr/bin/env bash
# Connect Show Analyzer to Dropbox: walks through the Dropbox app, gets a refresh token,
# checks it can read the shows folder, then saves the three GitHub secrets.
# Nothing secret is printed or written to disk. Works with the bash 3.2 that ships with macOS.
#
#   bash scripts/setup-dropbox.sh [/folder]      (default /llb)
set -uo pipefail

FOLDER="${1:-/llb}"
REPO="brian-schaffner/bandtools"
API="https://api.dropboxapi.com"
CONSOLE="https://www.dropbox.com/developers/apps"

say()  { printf '%s\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die()  { printf '\nSTOPPED: %s\nNothing was saved to GitHub.\n' "$*" >&2; exit 1; }
browse() { say "  $1"; command -v open >/dev/null && open "$1" >/dev/null 2>&1; return 0; }
pause() { local _; read -r -p "$1 Press Return when done. " _ || die "Input closed."; }
json() { sed -n 's/.*"'"$1"'": *"\([^"]*\)".*/\1/p' | head -1; }

ask() { # ask VAR "prompt" [hidden]
  local value=""
  while [[ -z "$value" ]]; do
    if [[ "${3:-}" == hidden ]]; then read -r -s -p "$2 (hidden): " value || die "Input closed."; echo
    else read -r -p "$2: " value || die "Input closed."; fi
    value="$(printf %s "$value" | tr -d '[:space:]')"
  done
  printf -v "$1" %s "$value"
}

# Credentials go to curl on stdin so they never show up in the process list.
token_call() { # token_call "code=..." grant_type
  printf 'user = "%s:%s"\ndata = "%s"\ndata = "grant_type=%s"\n' "$KEY" "$SECRET" "$1" "$2" \
    | curl -sS -K - "$API/oauth2/token"
}
list_folder() {
  printf 'header = "Authorization: Bearer %s"\n' "$ACCESS" \
    | curl -sS -K - -H "Content-Type: application/json" -d "{\"path\":\"$1\"}" "$API/2/files/list_folder"
}

step "1. Create the Dropbox app"
browse "$CONSOLE/create"
say "  - API: Scoped access"
say "  - Type of access: Full Dropbox   (not App folder; it can't be changed later)"
say "  - Name: anything unique, then Create app"
say "  Already made a Full Dropbox app? Use that one and skip this."
pause "  "

step "2. App key and secret (on the app's Settings tab)"
ask KEY "  App key"
[[ "$KEY" =~ ^[A-Za-z0-9]+$ ]] || die "That doesn't look like an app key."
ask SECRET "  App secret" hidden
[[ "$SECRET" =~ ^[A-Za-z0-9]+$ ]] || die "That doesn't look like an app secret."

step "3. Permissions tab"
browse "$CONSOLE/info/$KEY#permissions"
say "  Check files.metadata.read and files.content.read, then click Submit."
pause "  "

while :; do
  step "4. Allow access"
  say "  Click through to Allow, then copy the code it shows."
  browse "https://www.dropbox.com/oauth2/authorize?client_id=$KEY&response_type=code&token_access_type=offline"
  ask CODE "  Code" hidden
  [[ "$CODE" =~ ^[A-Za-z0-9_-]+$ ]] || { say "  That doesn't look like a code. Let's try again."; continue; }
  REPLY_JSON="$(token_call "code=$CODE" authorization_code)" || die "Couldn't reach Dropbox."
  REFRESH="$(printf %s "$REPLY_JSON" | json refresh_token)"
  if [[ -z "$REFRESH" ]]; then
    case "$REPLY_JSON" in
      *invalid_client*) die "Dropbox rejected the app key or secret. Run this again and re-copy both." ;;
    esac
    say "  Dropbox said: $(printf %s "$REPLY_JSON" | json error_description)"
    say "  Codes only work once, so let's get a new one."
    continue
  fi
  SCOPES=" $(printf %s "$REPLY_JSON" | json scope) "
  if [[ "$SCOPES" != *" files.metadata.read "* || "$SCOPES" != *" files.content.read "* ]]; then
    say "  The two read permissions aren't on yet. Turn them on and click Submit, then we'll redo this step."
    browse "$CONSOLE/info/$KEY#permissions"
    pause "  "
    continue
  fi
  break
done

step "5. Checking"
ACCESS="$(token_call "refresh_token=$REFRESH" refresh_token | json access_token)"
[[ -n "$ACCESS" ]] || die "The new token didn't work."
say "  OK  token works"
LISTING="$(list_folder "$FOLDER")"
case "$LISTING" in
  *'"entries"'*) say "  OK  $FOLDER found ($(printf %s "$LISTING" | grep -o '"\.tag": *"folder"' | wc -l | tr -d ' ') show folders)" ;;
  *not_found*)
    ROOT="$(list_folder "")"
    say "  This app can't see $FOLDER. At the top level it sees:"
    printf %s "$ROOT" | grep -o '"path_display": *"[^"]*"' | cut -d'"' -f4 | sed 's/^/    /'
    die "If that list is empty, the app has App folder access. Run this again and make one with Full Dropbox." ;;
  *) die "Dropbox couldn't list $FOLDER: $(printf %s "$LISTING" | json error_summary)" ;;
esac

step "6. Save to GitHub ($REPO)"
if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
  for pair in "DROPBOX_KEY:$KEY" "DROPBOX_SECRET:$SECRET" "DROPBOX_REFRESH_TOKEN:$REFRESH"; do
    printf %s "${pair#*:}" | gh secret set "${pair%%:*}" -R "$REPO" >/dev/null \
      || { say "Couldn't save ${pair%%:*}. Secrets listed as saved above are already updated; run this again to finish."; exit 1; }
    say "  OK  ${pair%%:*} saved"
  done
elif command -v pbcopy >/dev/null; then
  say "  I'll copy each value for you to paste. Click the pencil next to the name, or New repository secret if it's missing."
  browse "https://github.com/$REPO/settings/secrets/actions"
  for pair in "DROPBOX_KEY:$KEY" "DROPBOX_SECRET:$SECRET" "DROPBOX_REFRESH_TOKEN:$REFRESH"; do
    printf %s "${pair#*:}" | pbcopy
    pause "  ${pair%%:*} is on your clipboard. Paste it and save."
  done
  printf '' | pbcopy
else
  die "This needs a Mac, or the GitHub CLI (gh) signed in."
fi

step "Done. Tell Claude it's ready to redeploy."
