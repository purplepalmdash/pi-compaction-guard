#!/usr/bin/env bash
# Read-only environment report: prints the facts about THIS machine so you can self-check
# or paste the whole block when asking for help. Changes nothing, never prints your API key.
#   bash verify/selfcheck.sh            # normal check (costs no tokens)
#   bash verify/selfcheck.sh --llm      # also run one real chat round-trip (a few tokens)
#   PROVIDER=xxx MODEL=yyy bash verify/selfcheck.sh
set -uo pipefail
PROVIDER="${PROVIDER:-arcb60}"
MODEL="${MODEL:-qwen3.8-flash-next-iq3_s}"
AGENT="$HOME/.pi/agent"
KEY="$PROVIDER/$MODEL"

echo "======== compaction self-check $(date -Iseconds) ========"
echo "host/user   : $(hostname) / $(whoami)"
echo "pi version  : $(cat "$AGENT/install/current-version" 2>/dev/null || echo '(cannot read ~/.pi/agent/install/current-version)')  |  pi --version: $(pi --version 2>&1 | head -1)"
echo "node        : $(node --version 2>/dev/null || echo '(not installed; only needed by verify/*.mjs)')"
echo "agent dir   : $AGENT $([ -d "$AGENT" ] && echo '(exists)' || echo '(missing - is pi installed?)')"

echo "--- models.json"
python3 - "$AGENT" "$PROVIDER" "$MODEL" <<'PY'
import json, os, sys
agent, provider, model_id = sys.argv[1:4]
path = os.path.join(agent, "models.json")
if not os.path.exists(path):
    print(f"  not found: {path}"); raise SystemExit
try:
    cfg = json.load(open(path))
except Exception as e:
    print(f"  JSON parse error: {e}"); raise SystemExit
prov = (cfg.get("providers") or {}).get(provider)
if not prov:
    print(f"  provider '{provider}' not found. providers on this machine: {', '.join(sorted((cfg.get('providers') or {}).keys()))}")
    raise SystemExit
model = next((m for m in prov.get("models", []) if m.get("id") == model_id), None)
if not model:
    print(f"  model '{model_id}' is not under provider '{provider}'. models there: {', '.join(m.get('id','?') for m in prov.get('models', []))}")
    raise SystemExit
print(f"  baseUrl        : {prov.get('baseUrl')}")
print(f"  apiKey         : {'configured (value not printed)' if prov.get('apiKey') else 'not set (may come from an env var)'}")
print(f"  contextWindow  : {model.get('contextWindow')}   maxTokens: {model.get('maxTokens')}   reasoning: {model.get('reasoning')}")
print(f"  provider compat: {json.dumps(prov.get('compat') or {}, ensure_ascii=False)}")
print(f"  model   compat : {json.dumps(model.get('compat') or {}, ensure_ascii=False)}")
print(f"  >>> model.compat.thinkingFormat should be \"qwen-chat-template\": "
      f"{'OK' if (model.get('compat') or {}).get('thinkingFormat') == 'qwen-chat-template' else 'not set (install.sh will add it)'}")
PY

echo "--- settings.json"
python3 - "$AGENT" "$KEY" <<'PY'
import json, os, sys
agent, key = sys.argv[1:3]
path = os.path.join(agent, "settings.json")
if not os.path.exists(path):
    print(f"  not found: {path}"); raise SystemExit
s = json.load(open(path))
ov = (((s.get("compaction") or {}).get("modelOverrides") or {}).get(key))
print(f"  compaction.modelOverrides[{key}] = {json.dumps(ov, ensure_ascii=False) if ov else 'not set (install.sh will add it)'}")
print(f"  defaultProvider/defaultModel     = {s.get('defaultProvider')}/{s.get('defaultModel')}  (if this host is unreachable, pi -p fails for unrelated reasons)")
PY

echo "--- extensions (conflict check: more than one owner of the compaction event doubles cost/time)"
if [ -d "$AGENT/extensions" ]; then
  ls -1 "$AGENT/extensions" | sed 's/^/  /'
  for f in "$AGENT/extensions"/*.ts "$AGENT/extensions"/*.js; do
    [ -e "$f" ] || continue
    if grep -q "session_before_compact" "$f" 2>/dev/null; then
      echo "  ⚠ owns session_before_compact: $(basename "$f")"
    fi
  done
  for f in "$HOME/.pi/agent/npm/node_modules"/*/package.json; do
    [ -e "$f" ] || continue
    d=$(dirname "$f")
    grep -lq "session_before_compact" "$d"/index.js "$d"/dist/index.js 2>/dev/null && echo "  ⚠ third-party compaction extension installed: $(basename "$d")"
  done
else
  echo "  (no extensions directory)"
fi

echo "--- gateway (read-only /v1/models; key is never sent elsewhere)"
python3 - "$AGENT" "$PROVIDER" <<'PY'
import json, os, sys, urllib.request
agent, provider = sys.argv[1:3]
try:
    prov = json.load(open(os.path.join(agent, "models.json")))["providers"][provider]
    url = prov["baseUrl"].rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {prov.get('apiKey','')}"})
    body = json.load(urllib.request.urlopen(req, timeout=20))
    for m in body.get("data", [])[:3]:
        lim, meta = m.get("limit") or {}, m.get("meta") or {}
        print(f"  {m.get('id')}: server context={lim.get('context') or meta.get('n_ctx') or m.get('context_length')}"
              f"  output={lim.get('output') or (meta.get('llamaswap') or {}).get('max_output_tokens')}")
except Exception as e:
    print(f"  could not read /v1/models for {provider}: {e}")
PY

if [ "${1:-}" = "--llm" ]; then
  echo "--- smoke test (one real chat round-trip)"
  timeout 180 pi -p --provider "$PROVIDER" --model "$MODEL" "reply with exactly: OK" 2>&1 | tail -3 | sed 's/^/  /'
fi
echo "=================================================="
