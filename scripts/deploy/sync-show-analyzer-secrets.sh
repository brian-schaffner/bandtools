#!/usr/bin/env bash
# Stage Show Analyzer secrets (Dropbox access, watched folder, singers, email) on a Fly app.
#
#   ./scripts/deploy/sync-show-analyzer-secrets.sh bandtools
set -euo pipefail

app="${1:?usage: $0 <fly-app>}"
exec "$(dirname "$0")/stage-ci-secrets.sh" "$app" \
  DROPBOX_APP_KEY \
  DROPBOX_APP_SECRET \
  DROPBOX_REFRESH_TOKEN \
  SHOW_ANALYZER_DROPBOX_FOLDER \
  SHOW_ANALYZER_SINGERS \
  SHOW_ANALYZER_NOTIFY_EMAIL \
  SHOW_ANALYZER_MODEL
