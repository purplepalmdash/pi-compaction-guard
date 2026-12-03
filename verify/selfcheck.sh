#!/usr/bin/env bash
# Read-only environment report: the facts about THIS machine, for self-checking or for
# pasting whole when asking for help. Changes nothing, never prints an API key.
#
#   bash verify/selfcheck.sh                      # checks your settings default model
#   PROVIDER=xxx MODEL=yyy bash verify/selfcheck.sh   # check one specific model instead
#   bash verify/selfcheck.sh --llm                # also one real chat round-trip (few tokens)
set -uo pipefail
cd "$(dirname "$0")/.."
AGENT="${PI_AGENT_DIR:-$HOME/.pi/agent}"

# target: explicit env wins, otherwise the model pi uses by default here
TARGET_SRC="PROVIDER/MODEL env"
if [ -z "${PROVIDER:-}" ] || [ -z "${MODEL:-}" ]; then
  TARGET_SRC="settings.json default"
  eval "$(python3 - "$AGENT" <<'PY'
import json, os, sys
agent = sys.argv[1]
try:
    s = json.load(open(os.path.join(agent, "settings.json")))
    print(f'PROVIDER="{s.get("defaultProvider") or ""}" MODEL="{s.get("defaultModel") or ""}"')
except Exception:
    print('PROVIDER="" MODEL=""')
PY
)"
fi
KEY="${PROVIDER}/${MODEL}"
echo "======== compaction self-check $(date -Iseconds) ========"
echo "host/user   : $(hostname) / $(whoami)"
echo "pi version  : $(cat "$AGENT/install/current-version" 2>/dev/null || echo '(no ~/.pi/agent/install/current-version)')  |  pi --version: $(pi --version 2>&1 | head -1)"
echo "node        : $(node --version 2>/dev/null || echo '(not installed; only needed by verify/*.mjs)')"
echo "agent dir   : $AGENT $([ -d "$AGENT" ] && echo '(exists)' || echo '(missing - is pi installed?)')"
echo "checked for : $KEY  (from $TARGET_SRC)"

echo "--- every model on this machine, and whether it needs the fix (verify/targets.py)"
TARGETS_OUT=$(python3 verify/targets.py 2>&1)
printf '%s\n' "$TARGETS_OUT" | sed 's/^/  /'
NEEDS=$(printf '%s\n' "$TARGETS_OUT" | sed -n 's/^needing config: \([0-9]*\).*/\1/p')
EXT_OK=$(printf '%s\n' "$TARGETS_OUT" | grep -c 'guard extension: installed' || true)
UNCONFIRMED=$(printf '%s\n' "$TARGETS_OUT" | grep -c 'window .* from models.json' || true)

echo "--- target model: $KEY"
python3 - "$AGENT" "${PROVIDER:-}" "${MODEL:-}" <<'PY'
import json, os, sys
agent, provider, model_id = sys.argv[1:4]
path = os.path.join(agent, "models.json")
if not os.path.exists(path):
    print(f"  not found: {path}"); raise SystemExit
try:
    cfg = json.load(open(path))
except Exception as e:
    print(f"  JSON parse error: {e}"); raise SystemExit
provs = cfg.get("providers") or {}
prov = provs.get(provider)
if not prov:
    print(f"  provider '{provider}' not found. providers here: {', '.join(sorted(provs))}"); raise SystemExit
model = next((m for m in prov.get("models", []) if m.get("id") == model_id), None)
if not model:
    print(f"  model '{model_id}' not under '{provider}'. models there: {', '.join(m.get('id','?') for m in prov.get('models', []))}"); raise SystemExit
compat = {**(prov.get("compat") or {}), **(model.get("compat") or {})}
print(f"  baseUrl        : {prov.get('baseUrl')}   api: {model.get('api') or prov.get('api')}")
print(f"  apiKey         : {'configured (value not printed)' if prov.get('apiKey') else 'not set (may come from an env var)'}")
print(f"  contextWindow  : {model.get('contextWindow')}   maxTokens: {model.get('maxTokens')}   reasoning: {model.get('reasoning', prov.get('reasoning'))}")
print(f"  compat         : {json.dumps(compat, ensure_ascii=False)}")
fmt = compat.get("thinkingFormat")
print(f"  thinkingFormat : {'OK (' + fmt + ')' if fmt else 'not set — install.sh picks a format from the model name; confirm with verify/probe_gateway.sh'}")
PY

echo "--- settings.json"
python3 - "$AGENT" "$KEY" <<'PY'
import json, os, sys
agent, key = sys.argv[1:3]
path = os.path.join(agent, "settings.json")
if not os.path.exists(path):
    print(f"  not found: {path}"); raise SystemExit
s = json.load(open(path))
comp = s.get("compaction") or {}
ov = (comp.get("modelOverrides") or {}).get(key)
print(f"  compaction.modelOverrides[{key}] = {json.dumps(ov, ensure_ascii=False) if ov else 'not set (install.sh will add it)'}")
print(f"  global compaction settings      = {json.dumps({k: v for k, v in comp.items() if k != 'modelOverrides'}, ensure_ascii=False) or '{}'}")
print(f"  defaultProvider/defaultModel    = {s.get('defaultProvider')}/{s.get('defaultModel')}")
PY

echo "--- pi internals (does THIS pi version have the bug, and the APIs the extension needs?)"
python3 - "$AGENT" <<'PY'
import glob, json, os, re, sys
agent = sys.argv[1]
cands = sorted(glob.glob(os.path.join(agent, "install/releases/*/node_modules/@earendil-works/pi-coding-agent/dist")))
cands += glob.glob(os.path.expanduser("~/.nvm/versions/node/*/lib/node_modules/@earendil-works/pi-coding-agent/dist"))
cands += glob.glob("/usr/local/lib/node_modules/@earendil-works/pi-coding-agent/dist")
cands += glob.glob("/usr/lib/node_modules/@earendil-works/pi-coding-agent/dist")
d = cands[-1] if cands else None
if not d:
    print("  could not locate the installed pi dist/ directory — skipping this check")
    raise SystemExit
def read(p):
    try:
        return open(p, encoding="utf8", errors="replace").read()
    except Exception:
        return ""
comp = read(os.path.join(d, "core/compaction/compaction.js"))
idx = read(os.path.join(d, "index.js")) + read(os.path.join(d, "index.mjs"))
schemas = read(os.path.join(d, "core/pi-ai-schemas.d.ts"))
alljs = []
for root, _dirs, files in os.walk(d):
    for f in files:
        if f.endswith(".js") and not f.endswith(".map"):
            alljs.append(os.path.join(root, f))


def in_dist(sym):
    for p in alljs:
        if sym in read(p):
            return True
    return False


bug = "model.reasoning && thinkingLevel" in comp
print(f"  dist          : {d}")
print(f"  inherits the session thinking level when summarizing: "
      f"{'YES -> compaction can hit the token cap; the guard is needed' if bug else 'no (this pi already has upstream pi#11207 proposal 1)'}")
for sym in ("generateSummaryWithUsage", "serializeConversation", "convertToLlm"):
    print(f"  extension API {sym:<24}: {'present' if sym in comp or sym in idx else 'MISSING -> extension will not load'}")
print(f"  session_before_compact event       : {'present' if in_dist('session_before_compact') else 'MISSING'}")
print(f"  compaction.modelOverrides support  : {'present' if in_dist('modelOverrides') else 'MISSING (use global compaction settings instead)'}")
fmts = re.findall(r'"([a-z-]+)"', schemas.split("thinkingFormat?")[1][:400]) if "thinkingFormat?" in schemas else []
print(f"  compat.thinkingFormat values      : {', '.join(fmts[:12]) or '(unknown)'}")
PY

echo "--- extensions (conflict check: two owners of the compaction event double cost/time)"
if [ -d "$AGENT/extensions" ]; then
  ls -1 "$AGENT/extensions" | sed 's/^/  /'
  for f in "$AGENT/extensions"/*.ts "$AGENT/extensions"/*.js; do
    [ -e "$f" ] || continue
    grep -q "session_before_compact" "$f" 2>/dev/null && echo "  ⚠ owns session_before_compact: $(basename "$f")"
  done
else
  echo "  (no extensions directory)"
fi
for f in "$AGENT/npm/node_modules"/*/package.json; do
  [ -e "$f" ] || continue
  d=$(dirname "$f")
  grep -lq "session_before_compact" "$d"/index.js "$d"/dist/index.js 2>/dev/null && echo "  ⚠ third-party compaction extension installed: $(basename "$d")"
done
if [ -n "${PI_COMPACTION_GUARD_ONLY:-}" ]; then
  echo "  PI_COMPACTION_GUARD_ONLY=$PI_COMPACTION_GUARD_ONLY (the guard only acts on those models)"
fi

echo "--- what to run next (this machine)"
if [ "${NEEDS:-0}" != "0" ] || [ "${EXT_OK:-0}" = "0" ]; then
  echo "  1) copy one line from the \"next:\" block above (each patches ONE model with numbers sized for"
  echo "     its own window), or do all of them:  bash install.sh --all-at-risk"
  echo "     preview first: add --dry-run          pick the thinking flag: --thinking-format <fmt|none>"
  echo "     all options:   bash install.sh --help"
  echo "  2) /reload in every running pi session (or restart pi) — that loads the extension"
  echo "  3) bash verify/selfcheck.sh again  ->  expecting: needing config: 0, guard extension: installed"
else
  echo "  nothing to install here. to prove the fix on your own server:"
  echo "     PROVIDER=${PROVIDER:-<p>} MODEL=${MODEL:-<m>} bash verify/e2e_compaction.sh"
fi
if [ "${UNCONFIRMED:-0}" != "0" ]; then
  echo "  windows taken from models.json above were not confirmed by the gateway; confirm them with:"
  echo "     PROVIDER=${PROVIDER:-<p>} MODEL=${MODEL:-<m>} bash verify/probe_gateway.sh"
fi

if [ "${1:-}" = "--llm" ]; then
  echo "--- smoke test (one real chat round-trip)"
  timeout 180 pi -p --provider "$PROVIDER" --model "$MODEL" "reply with exactly: OK" 2>&1 | tail -3 | sed 's/^/  /'
fi
echo "=================================================="
