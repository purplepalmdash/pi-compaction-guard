#!/usr/bin/env bash
# Probe what the arcb60 (strata/llama.cpp) gateway honours for thinking control.
# Measured results are recorded in results-gateway.md next to this script.
set -u
# override with: PROVIDER=other MODEL=other-model bash verify/probe_gateway.sh
P="${PROVIDER:-arcb60}"
KEY=$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.pi/agent/models.json')))['providers']['$P']['apiKey'])")
BASE=$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.pi/agent/models.json')))['providers']['$P']['baseUrl'])")
M="${MODEL:-$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.pi/agent/models.json')))['providers']['$P']['models'][0]['id'])")}"
URL="$BASE/chat/completions"

probe () {
  local label="$1" extra="$2"
  echo "### $label"
  curl -sS -m 60 "$URL" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
    -d "{\"model\":\"$M\",\"messages\":[{\"role\":\"user\",\"content\":\"Say OK\"}],\"max_completion_tokens\":300$extra}" \
  | python3 -c "
import sys,json
d=json.load(sys.stdin)
ch=d.get('choices',[{}])[0].get('message',{})
u=d.get('usage',{})
print('  thinking  :', 'ON' if ch.get('reasoning_content') else 'OFF')
print('  reasoning_tokens:', u.get('completion_tokens_details',{}).get('reasoning_tokens'))
print('  prompt_tokens   :', u.get('prompt_tokens'))
" 2>/dev/null || echo "  (probe failed)"
}

probe "default (no thinking params)"            ""
probe "chat_template_kwargs enable_thinking=false" ',"chat_template_kwargs":{"enable_thinking":false,"preserve_thinking":true}'
probe "chat_template_kwargs enable_thinking=true"  ',"chat_template_kwargs":{"enable_thinking":true,"preserve_thinking":true}'
probe "top-level enable_thinking=false"          ',"enable_thinking":false'
probe "reasoning_effort=none"                    ',"reasoning_effort":"none"'
probe "unknown parameter (must be ignored)"      ',"zzz_unknown_param":1'
