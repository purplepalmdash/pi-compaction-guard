# pi-compaction-guard（中文）

**解决 Pi 反复出现的 `Auto-compaction failed: … hit the token cap and the summary is incomplete`。**

Pi 的自动压缩会请模型把会话前半段浓缩成"清单"。自托管网关（llama.cpp / vLLM / SGLang）上的推理模型，
这个摘要请求会**继承会话的思考等级**，而**思考与摘要共用同一份输出预算**：模型把预算花在思考上，摘要写到一半
就 `stopReason: "length"`，Pi 判定"摘要不完整 = 作废"，于是**一份清单都不写**；之后每一轮重撞同一面墙，
直到上下文被强截断——模型开始忘记目标，工具调用密集的会话退化得最快。

实测环境：**Pi 1.7.0** + provider `arcb60` + 模型 `qwen3.8-flash-next-iq3_s`（llama.cpp 网关，128K 窗口）。
代码和脚本都不假设这个名字：它们只读**你自己** `~/.pi/agent/models.json` 里有的 provider（见下面「哪些模型会被改」）。

> **第一次接触？** 从这份开始：**[docs/guide-zh-CN.md](docs/guide-zh-CN.md)**（打印版 **[docs/guide-zh-CN.pdf](docs/guide-zh-CN.pdf)**）
> 图解版：**[docs/illustrated-zh-CN.pdf](docs/illustrated-zh-CN.pdf)** · 英文：**[docs/guide-en.md](docs/guide-en.md)** / **[.pdf](docs/guide-en.pdf)**

## 快速开始

```bash
git clone <本仓库> pi-compaction-guard && cd pi-compaction-guard
bash verify/selfcheck.sh          # 1. 只读：列出你这台机器上所有模型，标出哪些有风险（不花 token）
bash install.sh                   # 2. 给 settings 里的默认模型装好（改之前自动备份）
bash install.sh --all-at-risk     #    …或者给 models.json 里所有推理模型都装
# 3. 在已经打开的每个 Pi 会话里输入：
#      /reload
bash verify/selfcheck.sh          # 4. 确认：thinkingFormat 已写、modelOverrides 已写、扩展已就位
```

provider 叫什么由你定——`ollama`、`vllm-lan`、`gpu2` 都行。想指名目标：

```bash
bash install.sh --targets "ollama/qwen3:14b,vllm-lan/DeepSeek-R1-Q4"
bash install.sh --provider ollama --model-id "qwen3:14b"
PI_AGENT_DIR=/opt/pi/.pi/agent bash install.sh      # agent 目录不在 ~/.pi/agent
```

不知道该选哪个？`bash install.sh --list` 会把这台机器上每个模型、当前判定、以及**一条可直接粘贴的命令**都列出来（命令会写什么数值也标在旁边）；`bash install.sh --help` 列出所有参数。`bash verify/selfcheck.sh` 结尾就是同一份计划：

```
next: copy one of these (each line patches ONE model, numbers derived from that model's own window):
  bash install.sh --targets 'lan-ollama/qwen3:14b'   # window 40960 (models.json) -> reserve 12000 keep 12000, thinkingFormat 'qwen-chat-template'
  all of them at once:  bash install.sh --targets 'lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4'
  then: /reload in every running pi session, and re-run: bash verify/selfcheck.sh
```

全部撤销：

```bash
python3 changes/revert_changes.py
rm ~/.pi/agent/extensions/compaction-guard.ts
```

## 改了什么

| # | 改动 | 文件 |
|---|---|---|
| A | `compat.thinkingFormat`（格式为 `chat-template` 时还写 `compat.chatTemplateKwargs`，默认 `{"enable_thinking": {"$var": "thinking.enabled"}}`）：让这个网关真正接受"这次请求别思考"（`chat_template_kwargs.enable_thinking`；顶层 `enable_thinking` 会被 llama.cpp 忽略）。普通对话照旧思考，只有摘要那次请求关掉；想要"这个模型永远不思考"就用 `--chat-thinking off` | `~/.pi/agent/models.json`（只动这一个模型） |
| B | `compaction.modelOverrides["<provider>/<模型>"] = {reserveTokens, keepRecentTokens}`：提早压缩、每次摘要更短，保证摘要能写完整。数值按**该模型自己的窗口**算（网关可达就用网关回报的，否则用 `models.json`）：40960 → 12000/12000，131072 → 23592/20316，262144 → 47186/40632，524288 → 65536/81265；`--reserve`/`--keep`/`--sizing fixed` 可覆盖，超出窗口会被自动夹住（算法见 `verify/sizing.py`） | `~/.pi/agent/settings.json` |
| C | **督导员扩展**：摘要调用强制 `thinkingLevel: "off"`（即使没配 compat 也生效的第二道锁）；仍撑破纸就**有界分半再合并**；还是写不完整就**取消这次压缩**而不是写残缺清单 | `~/.pi/agent/extensions/compaction-guard.ts` |

不动：API key、默认 provider/model、其它 provider 与模型、`maxTokens` / `contextWindow`，以及 **Pi 本体任何一行代码**。
摘要 prompt、清单格式、切点、`previousSummary` 合并全部沿用 Pi 自带实现——扩展只改**预算**与**思考档位**。

只改配置不够（1.7.0 上），只装扩展也会让网关继续请求思考。`verify/summarize_matrix.mjs` 的 2×2 对照显示：只有"两者都做"这一格成功。

## 哪些模型会被改

Pi 只要 **`model.reasoning` 为真**且会话思考档位不是 `off`，就会让模型边想边写摘要。所以需要改动 A/B 的模型集合，就是"你的推理模型"——本仓库从你自己机器上算出来，不写死名单：

```bash
python3 verify/targets.py                    # 表格：你有的每个 provider/模型 + 判定
python3 verify/targets.py --at-risk --ids    # 只出列表，可以管道
python3 changes/apply_changes.py --all-at-risk   # 只给这些装
```

```
TARGET                          reaso      window    maxTok  thinkingFormat   判定
lan-ollama/qwen3:14b            True      40960/-      8192   -                AT RISK  *
lan-vllm/DeepSeek-R1-Q4         True     163840/-     32768   -                AT RISK
cloud-gateway/reasoner-pro      True     200000/-     16384   openrouter       AT RISK
lan-ollama/nomic-embed-text     False      2048/-       512   -                不受影响
…
needing config: 3   config set: 0   guard extension: NOT installed
```

判定会随着安装变化：`AT RISK` → `PARTIAL` → `config set`。安装前/后的完整样例（离线样例 `verify/fixtures/models.json` 生成，不含真实主机和 key）：`verify/out/targets-sample.md`、`verify/out/targets-sample-after.md`。

推荐的 `compat.thinkingFormat` 是按模型名猜的（`qwen*` → `qwen-chat-template`，`deepseek*` → `deepseek`，其它自托管 → `chat-template`），已知云 API 直接跳过。猜的要验证：`verify/probe_gateway.sh` 会打印**你的**服务器认哪个参数；`--thinking-format <格式|none>` 手动指定。**扩展**不需要名单（任何模型都适用），只想保护部分模型时用 `PI_COMPACTION_GUARD_ONLY="ollama/qwen3:14b"`。

## 为什么是"取消压缩"而不是"写个大概"

残缺清单比没有清单更糟：它会悄悄误导之后每一轮。所以扩展的做法是：

1. 先切成更小块重试（`left` / `right` 分别摘要、按时间合并、再摘要一次；默认最多 3 层、12 次调用）；
2. 仍不完整就**取消这次压缩**（`{ cancel: true }`），原上下文完整保留，并写入 `compaction-guard-diagnostic`
   诊断条目（在模型上下文之外），事后能查到根因；
3. 每份清单都**原样保留最近一条用户请求**，防止目标漂移。

上游 pi#11207 建议 2（保留部分摘要 + 预算感知兜底）被标为 **not planned**，所以这层只能留在客户端。
详见 [docs/upstream-issue-11207.md](docs/upstream-issue-11207.md)。

## 实测结果

| 实验 | 守护关闭 | 守护开启 |
|---|---|---|
| 真实 Pi 会话（缩小窗口放大症状，`verify/e2e_compaction.sh`） | `Auto-compaction failed … token cap` ×3，**写出 0 份清单** | 3/3 压缩成功，`calls=1`、`reasoning=0` |
| Pi 自带摘要器 2×2 对照（`verify/summarize_matrix.mjs`） | 四格里三格失败 | 仅"compat + 关思考"成功（清单 2359 字、思考 0 字） |
| 扩展 handler（真实网关 + stub，`verify/extension_handler_test.mjs`） | — | 真实网关一次成功；超长输入分半收敛；provider 报错只调 1 次即取消 |
| 服务器不认 `chat_template_kwargs`（case F） | — | 从 400 报错识别，丢掉该参数，同一步重试一次 → 清单写出 |
| 换别的推理模型跑 e2e（`PROVIDER=… MODEL=… bash verify/e2e_compaction.sh`） | 同样失败 | 同样成功 |

修复前一次摘要响应里 **1259 token 中有 436 是思考**；修复后 `reasoning=0`。

## 调参

| 环境变量 | 默认 | 含义 |
|---|---|---|
| `PI_COMPACTION_GUARD` | `1` | `0` 单次关闭守护（做 A/B 对照） |
| `PI_COMPACTION_GUARD_VERBOSE` | `0` | `1` 打印每次尝试的 `maxTokens` / `stopReason` / 输出 / `reasoning` |
| `PI_COMPACTION_GUARD_MAX_OUTPUT` | `min(model.maxTokens, 65536)` | 单次摘要的输出预算 |
| `PI_COMPACTION_GUARD_MAX_INPUT_TOKENS` | `96000` | 单次请求最多送多少 transcript，超过就分半 |
| `PI_COMPACTION_GUARD_MAX_DEPTH` / `_MAX_CALLS` | `3` / `12` | 分半上限；超过就取消这次压缩 |
| `PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS` | `20000` | 清单中原样保留的用户请求长度上限 |
| `PI_COMPACTION_GUARD_ONLY` | *（全部模型）* | `"provider/模型,裸模型名"`：只保护这些，其它仍走 Pi 自带压缩 |
| `PI_COMPACTION_GUARD_THINKING_OFF` | auto | `none` 从不发这个参数；`chat_template_kwargs` 总发；auto = 自托管 OpenAI 兼容服务发、已知云 API 不发，服务器报错则本次运行内自动停用 |

服务端窗口更大（128K / 256K / 512K）就让脚本算参数；服务端没回报的窗口它不会写：

```bash
python3 verify/plan_for_window.py                    # 只读建议
python3 verify/plan_for_window.py --apply 262144 --out verify/out/sizing-plan.md
```

## 兼容性与限制

- **哪些 Pi 版本受影响**：成因在 `core/compaction/compaction.js` 里这行
  `if (model.reasoning && thinkingLevel && thinkingLevel !== "off") options.reasoning = thinkingLevel`。比对已发布的包，
  **1.3.0 → 1.7.0** 这一行完全一致，修复合进 main 但**未发版**。扩展用到的 API（`session_before_compact`、
  `generateSummaryWithUsage`、`serializeConversation`、`convertToLlm`、`compaction.modelOverrides`、`compat.thinkingFormat`）
  在这些版本里都在。别信我这张表，让 `verify/selfcheck.sh` 对你自己的安装下结论：

  ```
  --- pi internals (does THIS pi version have the bug, and the APIs the extension needs?)
    inherits the session thinking level when summarizing: YES -> compaction can hit the token cap; the guard is needed
    extension API generateSummaryWithUsage: present
    compat.thinkingFormat values      : ant-ling, baseten, chat-template, deepseek, openai, openrouter, qwen, …
  ```
- **云 API**（OpenAI、Anthropic、Google、Groq、xAI、Mistral、OpenRouter）：扩展照样去掉摘要请求的 `reasoning`，但**不会**发 `chat_template_kwargs`；万一服务器拒绝这个参数，本次运行内自动停用（case F）。
- **Pi 1.7.0**（用到的扩展 API：`session_before_compact`、`ctx.modelRegistry.streamSimple`、`generateSummaryWithUsage`）。
  Pi 在扩展抛错时会回落到自带压缩，所以升级后若 API 变了，是"退回旧行为"而不是卡死；升级后请跑 `verify/e2e_compaction.sh`。
- **上游状态**：pi#11207。建议 1（摘要不请求思考）已合并进上游 main（PR #11213），但截至 1.7.0 **尚未发版**——升级 Pi 暂时修不好；建议 2 被标 not planned。
- **不要和 `pi-safe-compact` 同时装**：Pi 会执行所有 `session_before_compact` handler 并取最后一个结果，两个都装等于每次压缩摘要两遍（双倍费用、结果不可预期）。`verify/selfcheck.sh` 会提示冲突。
- 改动 A 需要网关接受 `chat_template_kwargs`；`verify/probe_gateway.sh` 会告诉你你的网关认哪个参数。若一个都不认，只靠 C 也能挡住报错。

## 目录

| 路径 | 内容 |
|---|---|
| `docs/guide-zh-CN.md` / `.pdf` | 小白指南（4 步 + 对照表 + "到底改了我机器上的什么"） |
| `docs/guide-en.md` / `.pdf`、`docs/illustrated-zh-CN.pdf` | 英文指南、6 页图解版 |
| `docs/solution.md` | 技术方案全文（成因、三处改动、验证） |
| `docs/upstream-issue-11207.md` | 上游 issue 与 6 条建议的处置 |
| `install.sh`、`changes/` | 安装、回滚、备份（备份含 API key，不入库） |
| `extension/compaction-guard.ts` | 督导员扩展（315 行，注释详尽） |
| `verify/` | 自检、模型扫描（`targets.py`）+ 离线样例、网关探测、e2e 对照、handler 测试、窗口参数计算与原始输出 |
| `make_docs_pdf.sh`、`make_kit.sh` | 重新生成打印版指南 / 打离线交付包 |

## 许可

MIT，见 [LICENSE](LICENSE)。与 Pi 项目无隶属关系，仅使用 Pi 公开的扩展 API。Pi 版权归其作者。
