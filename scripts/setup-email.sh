#!/usr/bin/env bash
# Turn on Band Tools email (Show Analyzer and gig logistics) through a Gmail account:
# sends a test message, then saves the GitHub secrets. The password is never printed
# or written to disk. Works with the bash 3.2 that ships with macOS.
#
#   bash scripts/setup-email.sh
set -uo pipefail

REPO="brian-schaffner/bandtools"
SMTP_HOST="smtp.gmail.com"
SMTP_PORT="587"
SMTP_URL="${SMTP_URL:-smtp://$SMTP_HOST:$SMTP_PORT}"

say()  { printf '%s\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die()  { printf '\nSTOPPED: %s\nNothing was saved to GitHub.\n' "$*" >&2; exit 1; }
browse() { say "  $1"; command -v open >/dev/null && open "$1" >/dev/null 2>&1; return 0; }
pause() { local _; read -r -p "$1 Press Return when done. " _ || die "Input closed."; }
is_email() { [[ "$1" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; }

step "1. Gmail account to send from"
read -r -p "  Gmail address: " FROM || die "Input closed."
FROM="$(printf %s "$FROM" | tr -d '[:space:]')"
is_email "$FROM" || die "That doesn't look like an email address."
read -r -p "  Send show reports to [$FROM]: " TO || die "Input closed."
TO="$(printf %s "$TO" | tr -d '[:space:]')"; TO="${TO:-$FROM}"
is_email "$TO" || die "That doesn't look like an email address."

while :; do
  step "2. App password"
  say "  Google needs 2-Step Verification turned on for this. Name it Band Tools and copy the 16 letters."
  browse "https://myaccount.google.com/apppasswords"
  read -r -s -p "  App password (hidden): " PASS || die "Input closed."; echo
  PASS="$(printf %s "$PASS" | tr -d '[:space:]')"
  [[ "$PASS" =~ ^[a-z]{16}$ ]] || { say "  An app password is 16 lowercase letters. Your normal Gmail password won't work."; continue; }

  step "3. Sending a test to $TO"
  if printf 'From: Band Tools <%s>\r\nTo: %s\r\nSubject: Band Tools email works\r\n\r\nShow reports will arrive from this address.\r\n' "$FROM" "$TO" \
    | curl -sS -m 60 --ssl-reqd "$SMTP_URL" -K <(printf 'user = "%s:%s"\n' "$FROM" "$PASS") \
        --mail-from "$FROM" --mail-rcpt "$TO" -T - ; then
    say "  OK  sent"; break
  fi
  say "  Gmail didn't accept that. Check the address and app password, then try again (Control-C to quit)."
done

step "4. Save to GitHub ($REPO)"
PAIRS=("SMTP_HOST:$SMTP_HOST" "SMTP_PORT:$SMTP_PORT" "SMTP_USER:$FROM" "SMTP_PASSWORD:$PASS" "EMAIL_FROM:$FROM" "SHOW_ANALYZER_NOTIFY_EMAIL:$TO")
if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
  for pair in "${PAIRS[@]}"; do
    printf %s "${pair#*:}" | gh secret set "${pair%%:*}" -R "$REPO" >/dev/null \
      || { say "Couldn't save ${pair%%:*}. Secrets listed as saved above are already updated; run this again to finish."; exit 1; }
    say "  OK  ${pair%%:*} saved"
  done
elif command -v pbcopy >/dev/null; then
  browse "https://github.com/$REPO/settings/secrets/actions"
  say "  For each one: New repository secret, type the name, paste the value, save."
  for pair in "${PAIRS[@]}"; do
    printf %s "${pair#*:}" | pbcopy
    pause "  ${pair%%:*} is on your clipboard."
  done
  printf '' | pbcopy
else
  die "This needs a Mac, or the GitHub CLI (gh) signed in."
fi

step "Done. Tell Claude email is ready."
