#!/usr/bin/env bash
# End-to-end A/B test in an ISOLATED agent dir (never touches ~/.pi/agent):
#   run A: guard disabled  -> expect "Auto-compaction failed: ... hit the token cap ..."
#   run B: guard enabled   -> expect compaction to succeed (CompactionEntry written)
#
# A tiny context window + --thinking high reproduces production conditions cheaply: the
# thinking phase consumes the shared output budget, so the summary stops with stopReason
# "length" and pi discards it (earendil-works/pi#11207). Any reasoning model works.
#
# Run:  bash verify/e2e_compaction.sh                       # your settings default model
#       PROVIDER=p MODEL=m bash verify/e2e_compaction.sh     # a specific model
#       THINKING_FORMAT=chat-template bash verify/e2e_compaction.sh
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/verify"
SRC_AGENT="${PI_AGENT_DIR:-$HOME/.pi/agent}"
AGENT=/tmp/pi-e2e-agent
PROJ=/tmp/e2e-project
SESS=/tmp/e2e-sessions
rm -rf "$AGENT" "$PROJ" "$SESS"; mkdir -p "$AGENT/extensions" "$PROJ" "$SESS"

# --- resolve which model to reproduce against ---------------------------------------------
if [ -z "${PROVIDER:-}" ] || [ -z "${MODEL:-}" ]; then
  eval "$(python3 - "$SRC_AGENT" <<'PY'
import json, os, sys
try:
    s = json.load(open(os.path.join(sys.argv[1], "settings.json")))
    print(f'PROVIDER="{s.get("defaultProvider") or ""}" MODEL="{s.get("defaultModel") or ""}"')
except Exception:
    print('PROVIDER="" MODEL=""')
PY
)"
fi
echo "reproducing against: ${PROVIDER:-?}/${MODEL:-?}  (copy of $SRC_AGENT/models.json, window shrunk)"

# --- isolated config: same gateway, tiny window, small output cap -------------------------
python3 - "$AGENT" "$SRC_AGENT" "${PROVIDER:-}" "${MODEL:-}" <<'PY' || exit 1
import json, os, sys
agent, src_agent, provider, model_id = sys.argv[1:5]
cfg = json.load(open(os.path.join(src_agent, "models.json")))
if provider not in (cfg.get("providers") or {}):
    sys.exit(f"provider {provider!r} not in models.json — known: {', '.join(sorted(cfg.get('providers') or {}))}")
src = cfg["providers"][provider]
model = next((m for m in src.get("models", []) if m.get("id") == model_id), None)
if model is None:
    sys.exit(f"model {model_id!r} not under {provider!r} — known: {', '.join(m.get('id','?') for m in src.get('models', []))}")
if not model.get("reasoning", src.get("reasoning", False)):
    sys.exit(f"{provider}/{model_id} is not a reasoning model: pi never asks it to think while summarizing, "
             f"so this failure cannot be reproduced with it. Pick a reasoning model (see verify/targets.py).")
tiny = json.loads(json.dumps(src))
m = next(x for x in tiny["models"] if x.get("id") == model_id)
m["contextWindow"] = 24000
m["maxTokens"] = 200            # thinking + summary share this budget, as in production
fmt = os.environ.get("THINKING_FORMAT", "qwen-chat-template")
tiny["compat"] = {**src.get("compat", {}), "thinkingFormat": fmt}
cfg["providers"] = {f"{provider}-tiny": tiny}
json.dump(cfg, open(os.path.join(agent, "models.json"), "w"), indent=1)
settings = {"compaction": {"reserveTokens": 20000, "keepRecentTokens": 3000}, "defaultThinkingLevel": "high"}
json.dump(settings, open(os.path.join(agent, "settings.json"), "w"), indent=1)
print(f"tiny provider: {provider}-tiny  model: {model_id}  contextWindow=24000 maxTokens=200 thinkingFormat={fmt}")
PY
[ -f "$AGENT/models.json" ] || exit 1
cp "$ROOT/extension/compaction-guard.ts" "$AGENT/extensions/"
TINY="${PROVIDER}-tiny"

# --- a file big enough to cross the compaction threshold ---------------------------------
python3 -c "
open('/tmp/e2e-project/big.txt','w').write(''.join(f'line {i}: the compaction summarizer must not inherit the session thinking level because reasoning shares the output budget.\n' for i in range(600)))
"

run () {  # $1 = label, $2 = guard env, $3 = session dir, $4 = guard output cap
  local SESSRUN="$3"; mkdir -p "$SESSRUN"
  echo; echo "########## $1 (PI_COMPACTION_GUARD=$2)"
  ( cd "$PROJ" && PI_COMPACTION_GUARD="$2" PI_COMPACTION_GUARD_MAX_OUTPUT="${4:-0}" PI_COMPACTION_GUARD_VERBOSE=1 timeout 600 pi --agent-dir "$AGENT" \
      -e "$DIR/probe/compact-events.ts" \
      --provider "$TINY" --model "$MODEL" --thinking high --approve \
      --session-dir "$SESSRUN" -p "Read /tmp/e2e-project/big.txt, then read it a second time, then reply DONE." ) 2>&1 \
  | grep -aEi "compact|token cap|incomplete|error" | head -20
  echo "--- compaction entries written:"
  python3 - "$SESSRUN" <<'PY'
import json, os, sys, glob
for f in glob.glob(os.path.join(sys.argv[1], "**", "*.jsonl"), recursive=True):
    for line in open(f):
        try: e = json.loads(line)
        except Exception: continue
        if "hit the token cap" in line:
            print("   COMPACTION FAILED (message contains: generation hit the token cap and the summary is incomplete)")
        if e.get("type") == "compaction":
            d = (e.get("details") or {})
            print("   COMPACTION ok: tokensBefore=%s fromHook=%s summaryChars=%s guardSteps=%s" % (
                e.get("tokensBefore"), e.get("fromHook"), len(e.get("summary") or ""),
                [a.get("step") for a in (d.get("guard") or {}).get("attempts", [])] if d.get("guard") else "-"))
PY
}

run "RUN A: pi default compaction" 0 /tmp/e2e-sessions/a 0
run "RUN B: compaction-guard active" 1 /tmp/e2e-sessions/b 1500
echo
echo "expected: A shows 'COMPACTION FAILED' and no 'COMPACTION ok'; B shows 'COMPACTION ok' with a guard step."
