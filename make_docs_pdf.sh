#!/usr/bin/env bash
# Render the beginner guides (markdown) into printable A4 PDFs.
#   bash make_docs_pdf.sh
# Outputs: docs/guide-zh-CN.pdf (+ .html), docs/guide-en.pdf (+ .html)
# Needs: python3-markdown, weasyprint, fonts: Noto Sans (Latin) + Noto Sans CJK SC.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f docs/guide-zh-CN.md ] || { echo "找不到 docs/guide-zh-CN.md"; exit 1; }
[ -f docs/guide-en.md ] || { echo "找不到 docs/guide-en.md"; exit 1; }

render() {   # $1=md  $2=outbase  $3=lang  $4=title  $5=subtitle  $6=footer
  python3 - "$1" "$2" "$3" "$4" "$5" "$6" <<'PY'
import datetime, markdown, re, sys

src, base, lang, title, subtitle, footer = sys.argv[1:7]
lines = open(src, encoding="utf8").read().splitlines()
text = "\n".join(l for l in lines if not l.startswith("# "))
body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "attr_list"], output_format="html5")
today = datetime.date.today().isoformat()

html = f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><title>{title}</title>
<style>
@page {{
  size: A4; margin: 17mm 15mm 18mm 15mm;
  @bottom-left {{ content: "{footer}"; font-size: 8pt; color: #666;
                 font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif; }}
  @bottom-right {{ content: counter(page) " / " counter(pages); font-size: 8pt; color: #666;
                   font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif; }}
}}
html {{ font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif; }}
body {{ font-size: 10.2pt; line-height: 1.62; color: #1a1a1a; }}
.cover {{ border: 1.2pt solid #444; border-left: 6pt solid #444; padding: 9pt 12pt; margin-bottom: 12pt; }}
.cover .t {{ font-size: 17pt; font-weight: 700; line-height: 1.35; }}
.cover .s {{ font-size: 9.4pt; color: #555; margin-top: 5pt; }}
code, pre {{ font-family: "Noto Sans Mono", "Noto Sans Mono CJK SC", "DejaVu Sans Mono", monospace; }}
code {{ background: #f2f2f2; padding: 0.5pt 2pt; border-radius: 2pt; font-size: 9.2pt; }}
pre {{ background: #f6f6f6; border: 0.5pt solid #d5d5d5; padding: 6pt 8pt; font-size: 8.9pt;
       line-height: 1.45; white-space: pre-wrap; word-wrap: break-word; break-inside: avoid; }}
pre code {{ background: none; padding: 0; font-size: 8.9pt; }}
h2 {{ font-size: 13.2pt; margin: 16pt 0 6pt; padding-bottom: 3pt; border-bottom: 0.8pt solid #bbb; break-after: avoid; }}
h3 {{ font-size: 11.4pt; margin: 12pt 0 4pt; break-after: avoid; }}
p, li {{ break-inside: avoid; }}
blockquote {{ margin: 8pt 0; padding: 6pt 10pt; background: #fafafa; border-left: 3pt solid #999; font-size: 9.8pt; break-inside: avoid; }}
blockquote p {{ margin: 3pt 0; }}
table {{ width: 100%; border-collapse: collapse; margin: 7pt 0; font-size: 9.3pt; break-inside: avoid; table-layout: auto; }}
th, td {{ border: 0.5pt solid #b8b8b8; padding: 3.5pt 5pt; vertical-align: top; word-wrap: break-word; }}
th {{ background: #efefef; text-align: left; }}
hr {{ border: none; border-top: 0.5pt solid #ccc; margin: 12pt 0; }}
ul, ol {{ margin: 4pt 0 4pt 16pt; }}
li {{ margin: 2pt 0; }}
</style></head><body>
<div class="cover">
  <div class="t">{title}</div>
  <div class="s">{subtitle} &nbsp;·&nbsp; {today} &nbsp;·&nbsp; A4</div>
</div>
{body}
</body></html>"""
open(base + ".html", "w", encoding="utf8").write(html)
PY
  python3 -m weasyprint "$2.html" "$2.pdf"
  echo "pdf -> $2.pdf  ($(pdfinfo "$2.pdf" | awk '/^Pages/{print $2}') pages, $(pdfinfo "$2.pdf" | awk '/^Page size/{print $3" "$4}'))"
}

render "docs/guide-zh-CN.md" "docs/guide-zh-CN" "zh-CN" \
  "Pi 自动压缩失败：交付指南（小白版）" \
  "适用：Pi + 模型 <code>arcb60 / qwen3.8-flash-next-iq3_s</code>（其它模型见第 6 节）· 症状：<code>Auto-compaction failed: … hit the token cap …</code>" \
  "Pi 自动压缩失败 · 交付指南（小白版）"

render "docs/guide-en.md" "docs/guide-en" "en" \
  "Pi keeps failing to compact? A copy-paste fix (beginner guide)" \
  "For Pi + <code>arcb60 / qwen3.8-flash-next-iq3_s</code> on a self-hosted gateway; other models see §6" \
  "Pi auto-compaction fix · beginner guide"
