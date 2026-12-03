#!/usr/bin/env bash
# Install the compaction fix for the models on THIS host.
# Idempotent: safe to re-run. Takes a timestamped backup before touching the agent dir.
#
#   bash install.sh                        # target = your settings.json default model
#   bash install.sh --all-at-risk          # every reasoning model in models.json
#   bash install.sh --targets "p/m,p2/m2"  # explicit list
#   bash install.sh --provider p --model-id m
#   PI_AGENT_DIR=/other/.pi/agent bash install.sh
#
# Any other flag accepted by changes/apply_changes.py is passed through:
#   --dry-run            (also skips copying the extension)
#   --thinking-format <fmt|none>
#   --reserve N / --keep N      fix one number instead of deriving it from the window
#   --sizing fixed              use the measured 128K pair (24000/20000) instead of auto sizing
set -uo pipefail
cd "$(dirname "$0")"
AGENT="${PI_AGENT_DIR:-$HOME/.pi/agent}"
DRY=0
for a in "$@"; do [ "$a" = "--dry-run" ] && DRY=1; done

usage() {
  cat <<'TXT'
usage: bash install.sh <target> [flags]        (idempotent; backs up first; changes nothing else)

target — which models to patch:
  --all-at-risk                  every reasoning model in models.json
  --targets 'provider/model'     one model (comma-separate for several)
  --provider <p> --model-id <m>  same thing, spelled differently
  (nothing)                      your settings.json default model only

discovery:
  --list                         this machine's models, verdicts, and one copy-paste command each
  --help                         this text
Same information, read-only, plus pi-version and extension-conflict checks: bash verify/selfcheck.sh

flags:
  --dry-run                    show what would change, write nothing
  --thinking-format <fmt|none> override the compat.thinkingFormat chosen from the model name
  --sizing auto|fixed          numbers from each model's window (auto), or the measured 128K pair
  --reserve N / --keep N       fix one of the two numbers instead of deriving it
  --no-probe                   do not ask the gateway /v1/models (size from models.json only)
  --chat-thinking follow|off   chat-template's enable_thinking per request (default) or always false
  --prune-stale                drop compaction.modelOverrides for models no longer in models.json
                               (a host that now serves a different model); never done by default

after installing:  /reload in every running pi session, then  bash verify/selfcheck.sh
roll back:        python3 changes/revert_changes.py && rm "<agent dir>/extensions/compaction-guard.ts"
TXT
}

for a in "$@"; do
  case "$a" in
    --help|-h) usage; exit 0 ;;
    --list) python3 verify/targets.py; exit 0 ;;
  esac
done

echo "[1/4] models on this host (read-only)"
python3 verify/targets.py || true

echo
echo "[2/4] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)"
python3 changes/apply_changes.py "$@"

EXT="$AGENT/extensions/compaction-guard.ts"
if [ "$DRY" = 1 ]; then
  echo "[3/4] extension: would install extension/compaction-guard.ts -> $EXT (--dry-run: nothing written)"
else
  echo "[3/4] extension -> $EXT"
  install -D -m 0644 extension/compaction-guard.ts "$EXT"
fi

echo "[4/4] done."
cat <<EOF
To take effect:
  - in every running pi session:  /reload   (or restart pi) — that loads the extension
  - models.json / settings.json changes apply to new sessions
Optional knobs:
  PI_COMPACTION_GUARD_ONLY="p/m,p2/m2"  guard only these models
  PI_COMPACTION_GUARD=0                 one run without the guard (A/B)
  PI_COMPACTION_GUARD_VERBOSE=1         log every summarization attempt
Roll back:
  python3 changes/revert_changes.py && rm "$AGENT/extensions/compaction-guard.ts"
Check:
  bash verify/selfcheck.sh
EOF
