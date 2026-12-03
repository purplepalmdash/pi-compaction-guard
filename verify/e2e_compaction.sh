#!/usr/bin/env bash
# End-to-end test in an ISOLATED agent dir (does not touch ~/.pi/agent):
#   run A: guard disabled  -> expect  "Auto-compaction failed: ... hit the token cap ..."
#   run B: guard enabled   -> expect compaction to succeed (CompactionEntry written)
#
# A tiny context window + --thinking high reproduces production conditions cheaply:
# the thinking phase consumes the shared output budget, so the summary stops with
# stopReason "length" and pi discards it (earendil-works/pi#11207).
#
# Run: bash verify/e2e_compaction.sh
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/verify"
AGENT=/tmp/pi-e2e-agent
PROJ=/tmp/e2e-project
SESS=/tmp/e2e-sessions
rm -rf "$AGENT" "$PROJ" "$SESS"; mkdir -p "$AGENT/extensions" "$PROJ" "$SESS"

# --- isolated config: same gateway, tiny window, small output cap -------------------------
python3 - "$AGENT" <<'PY'
import json, os, sys
agent = sys.argv[1]
cfg = json.load(open(os.path.expanduser("~/.pi/agent/models.json")))
src = cfg["providers"]["arcb60"]
tiny = json.loads(json.dumps(src))
m = tiny["models"][0]
m["contextWindow"] = 24000
m["maxTokens"] = 200            # shared thinking+summary budget, as in production
tiny["compat"] = {**src.get("compat", {}), "thinkingFormat": "qwen-chat-template"}
cfg["providers"] = {"arcb60-tiny": tiny}
json.dump(cfg, open(os.path.join(agent, "models.json"), "w"), indent=1)
settings = {"compaction": {"reserveTokens": 20000, "keepRecentTokens": 3000}, "defaultThinkingLevel": "high"}
json.dump(settings, open(os.path.join(agent, "settings.json"), "w"), indent=1)
PY
cp "$ROOT/extension/compaction-guard.ts" "$AGENT/extensions/"

# --- a file big enough to cross the compaction threshold ---------------------------------
python3 -c "
open('/tmp/e2e-project/big.txt','w').write(''.join(f'line {i}: the compaction summarizer must not inherit the session thinking level because reasoning shares the output budget.\n' for i in range(600)))
"

run () {  # $1 = label, $2 = guard env, $3 = session dir, $4 = guard output cap
  local SESSRUN="$3"; mkdir -p "$SESSRUN"
  echo; echo "########## $1 (PI_COMPACTION_GUARD=$2)"
  ( cd "$PROJ" && PI_COMPACTION_GUARD="$2" PI_COMPACTION_GUARD_MAX_OUTPUT="${4:-0}" PI_COMPACTION_GUARD_VERBOSE=1 timeout 600 pi --agent-dir "$AGENT" \
      -e "$DIR/probe/compact-events.ts" \
      --provider arcb60-tiny --model qwen3.8-flash-next-iq3_s --thinking high --approve \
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
