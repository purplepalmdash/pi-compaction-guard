#!/usr/bin/env bash
# Install the compaction fix for arcb60/qwen3.8-flash-next-iq3_s on this host.
# Idempotent: safe to re-run. Takes a timestamped backup before touching ~/.pi/agent.
set -euo pipefail
cd "$(dirname "$0")"

echo "[1/3] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)"
python3 changes/apply_changes.py

echo "[2/3] extension -> ~/.pi/agent/extensions/compaction-guard.ts"
install -D -m 0644 extension/compaction-guard.ts "$HOME/.pi/agent/extensions/compaction-guard.ts"

echo "[3/3] done."
cat <<'EOF'
生效方式：
  - 正在运行的 pi 会话里执行 /reload（或重启 pi）以加载扩展
  - models.json / settings.json 的改动对新会话生效
单次关闭守护：  PI_COMPACTION_GUARD=0 pi ...
详细过程日志：  PI_COMPACTION_GUARD_VERBOSE=1 pi ...
回滚：          python3 changes/revert_changes.py
EOF
