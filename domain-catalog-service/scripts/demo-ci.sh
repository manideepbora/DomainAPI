#!/usr/bin/env bash
# Local simulation of the vocabulary-gate CI job for brokerage-orders-api.
#
# Copies the service into a temp folder and runs the same command as the
# vocabulary-gate job, `vocab lint . --mode strict`, against the copy. The
# vocabulary version and mode come from the service's own .gitlab-ci.yml.
# Only the gate is simulated; build and deploy are not run. No Git repository
# is modified, and the temp copy is deleted on exit.
#
# Usage (from the repository root, domain-api/):
#     domain-catalog-service/scripts/demo-ci.sh <scenario>
#
# Scenarios start from the committed contract (HEAD) and apply one scripted
# developer change. `live` instead checks your uncommitted edits to the
# service; restore them afterward with
#     git -C brokerage-orders-api restore specs/

set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"  # domain-api/
SERVICE="brokerage-orders-api"
SPEC="specs/orders.openapi.yaml"
SCENARIO="${1:-}"

usage() {
  cat >&2 <<'EOF'
usage: demo-ci.sh <scenario>
  clean       committed contract, no change            (passes)
  expired     add undefined enum value "expired"       (blocked)
  new-field   add field cancel_reason with no concept  (blocked)
  working     add legacy alias value "WORKING"         (blocked)
  rename      rename order_status to ord_status        (blocked)
  deprecated  reference deprecated orders/v1/order_state (blocked)
  live        your uncommitted edits to brokerage-orders-api
EOF
  exit 2
}

case "$SCENARIO" in
  clean)      TITLE="No contract change"
              EDIT='' ;;
  expired)    TITLE="Add expired order status"
              EDIT='s/enum: \[open, filled, canceled, pending\]/enum: [open, filled, canceled, pending, expired]/' ;;
  new-field)  TITLE="Add cancel_reason field"
              EDIT='s/^(        order_side:\n)/        cancel_reason:\n          type: string\n          enum: [user, timeout, risk]\n$1/m' ;;
  working)    TITLE="Expose WORKING status from legacy PartnerAPI"
              EDIT='s/enum: \[open, filled, canceled, pending\]/enum: [open, filled, canceled, pending, WORKING]/' ;;
  rename)     TITLE="Rename order_status to ord_status"
              EDIT='s/^        order_status:/        ord_status:/m' ;;
  deprecated) TITLE="Use order_state concept"
              EDIT='s#x-concept: orders/v1/order_status#x-concept: orders/v1/order_state#' ;;
  live)       TITLE="Uncommitted edits in $SERVICE"
              EDIT='' ;;
  *)          usage ;;
esac

VOCAB="$ROOT/domain-catalog-service/.venv/bin/vocab"
[ -x "$VOCAB" ] || VOCAB="$(command -v vocab || true)"
if [ -z "$VOCAB" ]; then
  echo "vocab CLI not found. Install the pilot first (see BUSINESS-OWNED-SOP.md)." >&2
  exit 2
fi

BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GREEN=$'\033[32m'
BLUE=$'\033[34m'; RESET=$'\033[0m'

colorize_diff() {
  while IFS= read -r line; do
    case "$line" in
      +++*|---*|diff*|index*) echo "${BOLD}$line${RESET}" ;;
      +*) echo "${GREEN}$line${RESET}" ;;
      -*) echo "${RED}$line${RESET}" ;;
      @@*) echo "${BLUE}$line${RESET}" ;;
      *) echo "$line" ;;
    esac
  done
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
COPY="$WORK/$SERVICE"
mkdir -p "$COPY"

if [ "$SCENARIO" = "live" ]; then
  rsync -a --exclude .git "$ROOT/$SERVICE/" "$COPY/"
  CHANGES="$(git -C "$ROOT/$SERVICE" diff HEAD -- .)"
  UNTRACKED="$(git -C "$ROOT/$SERVICE" ls-files --others --exclude-standard)"
else
  # Run from a subfolder, git archive includes only that folder.
  git -C "$ROOT/$SERVICE" archive HEAD | tar -x -C "$COPY"
  if [ -n "$EDIT" ]; then
    perl -0pi -e "$EDIT" "$COPY/$SPEC"
  fi
  CHANGES="$(cd "$WORK" && git diff --no-index --no-prefix \
    <(git -C "$ROOT/$SERVICE" show "HEAD:./$SPEC") "$COPY/$SPEC" \
    | sed -e "s#^--- .*#--- a/$SPEC#" -e "s#^+++ .*#+++ b/$SPEC#" -e '/^diff --git/d' -e '/^index /d')"
  UNTRACKED=""
fi

echo
echo "${BOLD}Vocabulary gate (local simulation): $TITLE${RESET}"
echo "${DIM}$SERVICE  ·  compared with committed HEAD${RESET}"
echo

echo "${BOLD}Contract changes${RESET}"
if [ -n "$CHANGES" ]; then
  printf '%s\n' "$CHANGES" | colorize_diff
else
  echo "${DIM}none${RESET}"
fi
if [ -n "$UNTRACKED" ]; then
  echo "${DIM}untracked files:${RESET}"
  printf '  %s\n' $UNTRACKED
fi
echo

echo "${BLUE}▶ job: vocabulary-gate${RESET}"
echo "${DIM}  \$ vocab lint . --mode strict${RESET}"
( cd "$COPY" && "$VOCAB" lint . --mode strict ) 2>&1 | sed 's/^/  │ /'
STATUS=${PIPESTATUS[0]}
echo

if [ "$STATUS" -eq 0 ]; then
  echo "${GREEN}${BOLD}✔ Gate passed${RESET} — the contract matches the approved vocabulary."
else
  echo "${RED}${BOLD}✖ Gate failed${RESET} — a required gate would block this merge."
fi
echo "${DIM}Only the vocabulary-gate job is simulated; build and deploy are not run.${RESET}"
if [ "$SCENARIO" = "live" ]; then
  echo "${DIM}This script modified nothing; undo your edits with: git -C $SERVICE restore specs/${RESET}"
else
  echo "${DIM}No Git repository was modified.${RESET}"
fi
exit "$STATUS"
