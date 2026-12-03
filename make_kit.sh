#!/usr/bin/env bash
# Build a self-contained delivery kit for other users (docs/guide-zh-CN.md is its entry point).
# Excludes changes/backup/ on purpose: those backups contain your API key.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="dist/compaction-fix-kit"
rm -rf dist && mkdir -p "$OUT"/{extension,changes,verify/probe,docs,changes/backup}

copy() { mkdir -p "$(dirname "$OUT/$1")"; cp "$1" "$OUT/$1"; }

cp docs/guide-zh-CN.md "$OUT/开始这里.md"
cp docs/guide-zh-CN.pdf "$OUT/开始这里-打印版.pdf"   # 本文的 A4 打印版
cp README.md "$OUT/README-en.md"                     # English front page
cp README.zh-CN.md "$OUT/README-中文.md"
copy install.sh
copy extension/compaction-guard.ts
copy changes/apply_changes.py
copy changes/revert_changes.py
copy changes/CHANGES.md
copy verify/selfcheck.sh
copy verify/targets.py
copy verify/fixtures/models.json
copy verify/fixtures/settings.json
copy verify/out/targets-sample.md
copy verify/out/e2e-live-strata.md
copy verify/probe_gateway.sh
copy verify/e2e_compaction.sh
copy verify/summarize_matrix.mjs
copy verify/extension_handler_test.mjs
copy verify/pi_paths.mjs
copy verify/plan_for_window.py
copy verify/sizing.py
copy verify/out/sizing-plan.md
copy verify/probe/compact-events.ts
copy docs/solution.md
copy docs/upstream-issue-11207.md
copy docs/illustrated-zh-CN.pdf
copy docs/illustrated-zh-CN.html

cat > "$OUT/changes/backup/README.txt" <<'TXT'
这个目录在安装时自动生成：install.sh 会把改动前的 models.json / settings.json 原样存到
changes/backup/<时间戳>/，并把最新一份的目录名写进 changes/backup/LATEST。
回滚：python3 changes/revert_changes.py
注意：备份里含你的 API key，不要随手外发。
TXT

( cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS )
tar czf dist/compaction-fix-kit.tar.gz -C dist compaction-fix-kit
echo "kit   -> $OUT/"
echo "tar   -> dist/compaction-fix-kit.tar.gz ($(du -h dist/compaction-fix-kit.tar.gz | cut -f1))"
( cd "$OUT" && sha256sum -c SHA256SUMS >/dev/null && echo "checksums OK" )
( cd "$OUT" && sed 's/^/  /' SHA256SUMS | sed 's/  \.\//  /' )
