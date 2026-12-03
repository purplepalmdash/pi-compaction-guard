# 解决方案 — Pi 自动压缩反复失败（token cap）

## 1. 报错原文

```
Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete
```

## 2. 成因（本机实测）

摘要调用与正常回合共用同一条链路，有两个限制同时生效：

1. **思考与摘要共用同一个输出预算**
   pi-ai `simple-options.js`：`maxTokens = clampMaxTokensToContext(model, context, options?.maxTokens ?? model.maxTokens)`
   → 摘要输出上限 = `min(16384, 131072 − transcript − 安全余量)`。transcript 越大，这个上限越小。
2. **摘要继承了会话的思考等级**
   pi `compaction.js`：`if (model.reasoning && thinkingLevel !== "off") options.reasoning = thinkingLevel`。
   该网关**默认开启 thinking**（不带参数就返回 `reasoning_content`），思考 token 计入 `usage.output`，
   与摘要正文共享上面的上限。

思考阶段先把预算吃掉 → `stopReason = "length"` →
`getSummarizationFailure()` 判为致命错误 → **整条摘要被丢弃、不写 CompactionEntry**；
而触发压缩的阈值仍然被超过 → 下一个回合再次自动压缩 → 再次失败 → 用户看到"反复失败"。

矩阵实验（`verify/out/matrix-before.md`，强制 maxTokens=1500）证明两半都必须改：

| compat.thinkingFormat | 摘要思考等级 | 结果 |
|---|---|---|
| 无 | medium（pi 默认继承） | 侥幸过（out 1259 / reasoning 436）→ 随机失败 |
| 无 | off | **失败**：网关默认 thinking，客户端 off 无法关闭 |
| qwen-chat-template | medium | **失败**：pi 默认路径仍请求 thinking |
| qwen-chat-template | off | **成功**（out 499，reasoning 0） |

上游 issue #11207 的结论与此完全一致：**这是推理模型输出预算与思考共享的模型限制，服务端补丁无法根治；
唯一可靠修复是摘要生成时不请求思考（proposal 1）+ 超限后降级而不是丢弃（proposal 2）。**

## 3. 三处改动

### A. `~/.pi/agent/models.json` — 让 pi 能用本网关认识的思考开关

```json
"models": [{
  "id": "qwen3.8-flash-next-iq3_s",
  "compat": { "thinkingFormat": "qwen-chat-template" }
}]
```

只作用于这一个 model 条目。理由：provider 级 `supportsReasoningEffort=false` 使 pi 正常路径
**不会**发 `reasoning_effort`，唯一能关思考的手段就是 `chat_template_kwargs.enable_thinking`，
而该字段必须由 `thinkingFormat: "qwen-chat-template"` 触发（网关能力实测见 `MEMORY.md`）。

### B. `~/.pi/agent/settings.json` — 把预算整形到思考之前发生

```json
"compaction": {
  "modelOverrides": {
    "arcb60/qwen3.8-flash-next-iq3_s": {
      "reserveTokens": 24000,
      "keepRecentTokens": 20000
    }
  }
}
```

理由：`compact()` 会把摘要输出上限再压到"窗口剩余空间"，transcript 越大越容易被思考吃光。
`reserveTokens` 默认 16384 → 24000：压缩更早发生（阈值 131072−24000 = 107072，原为 114688），
transcript 更小 → 摘要可用输出上限更大（仍远高于 ~6–8k 的摘要实际需要）。
`keepRecentTokens` 显式写成 20000：Pi 的默认本来就是 **20000**（`docs/compaction.md:45`），
原先 `settings.json` 里根本没有 `compaction` 段（见 `changes/backup/20261202-194929/settings.json`），
所以这一项**不改变行为**，只是把默认值显式化、并在换窗口时有一个明确的调整点（见下节）。

### B.1 换更大的 contextWindow（256K / 512K）怎么调

用 `verify/plan_for_window.py`（只读打印建议，`--apply <window>` 才写文件，会先备份）。
三条不变的量与两条要改的量：

| 项 | 是否随窗口变 | 规则 |
|---|---|---|
| `compat.thinkingFormat` | ❌ 不变 | 换网关才重新 `verify/probe_gateway.sh` |
| 扩展 `compaction-guard.ts` | ❌ 不变 | 它按 `model.contextWindow` 自适应，无需改代码 |
| `models.json: contextWindow` | ✅ 要改 | 必须 ≤ 服务端真实 n_ctx（脚本会读 `/models` 的 `limit.context` 并警告） |
| `reserveTokens` | ⚪ 建议不变 | 保持 ≥ 1.5×`maxTokens`，保证触发时摘要输出仍有空间 |
| `keepRecentTokens` | ✅ 这才是大窗口的收益 | 见两种策略 |

- **策略 A「用满窗口」**：`keep ≈ window/6`。压缩少、保真多，但 transcript 会远超摘要请求的
  输入上限（默认 96000 tokens），守护会**按消息边界对半切分**、分别摘要再合并 → 需要更多次调用。
- **策略 B「限额压缩」**：`keep = window − reserve − 96000`，把一次摘要的输入固定在 96k
  → prefill 恒定 ~66 s，摘要质量稳定，代价是压缩后留下的原文更多、下次压缩更晚。

512K 时策略 A 的 transcript 远超 96k：要分 3 层、最多 15 次调用才可能合上，慢且贵。
要么选策略 B（把输入固定在 96k），要么同步放大
`PI_COMPACTION_GUARD_MAX_INPUT_TOKENS` 与 `PI_COMPACTION_GUARD_MAX_DEPTH` / `_MAX_CALLS`
（`verify/plan_for_window.py` 会按窗口算出该设多少）。

### C. `~/.pi/agent/extensions/compaction-guard.ts` — proposal 1 的实现 + 失败时的正确处置

接管 `session_before_compact`，但**摘要仍由 pi 自己的 `generateSummaryWithUsage` 生成**
（提示词、格式、usage、previousSummary 增量语义都不变），扩展只改三件事：

1. **强制关思考（两重保险）**：调模型时不传 `reasoning`/`reasoningEffort`，
   并且注入 `samplingParams: { chat_template_kwargs: { enable_thinking: false } }`
   （`StreamOptions.samplingParams` 在 pi-ai 里最后合并进请求体，可覆盖 pi 生成的字段）。
   → 即使没有改动 A，思考也是关的。
2. **撞上限就分半重试，写不完整就不打包**：
   - `pi-default+thinking-off`：一次调用，复用 pi 的摘要器，思考等级写死 `"off"`；
   - 若返回 `stopReason=length`（或请求本身超预算）→ `split → left/right → merge`：
     按消息边界对半分，分别摘要，再按时间顺序合并、重新摘要。深度默认 ≤3、总调用 ≤12，
     成本有上界。**半块不会撑破纸**，这是 issue 里"分块"思路的落地；
   - 仍然不完整 → **返回 `{ cancel: true }`**：不写 CompactionEntry，保留原始上下文。
     pi 维护者自己也是这个取舍（"宁可保留原始上下文，也不留下隐藏的不完整摘要"）。
     早期版本的 `terse` / `extractive` 兜底已删除——它们产出的低质量清单会被 pi 当成"已压缩"
     永久保留，是错误设计；
   - **不再出现** `Auto-compaction failed: … hit the token cap`：失败被扩展消化成一次
     明确的"这次没压缩"，pi 不会把异常抛给用户。
3. **失败可查**：取消前用 `pi.appendEntry("compaction-guard-diagnostic", …)` 往会话里写一条
   **不进模型上下文**的记录（每次尝试的 maxTokens / stopReason / output / reasoning / error），
   并 `ctx.ui.notify` 说明原因——对齐 pi-safe-compact 的诊断做法。
4. **最新用户请求逐字保留**：若最近一条用户消息落在被摘要的范围内，把它原样附在清单末尾
   （`## Most Recent User Request (verbatim)`，默认 ≤20000 字符），避免目标漂移——
   同样取自 pi-safe-compact 的做法。
5. **留痕与格式对齐**：尝试过程写进 `CompactionEntry.details.guard`；文件列表沿用 pi 的
   `<read-files>` / `<modified-files>` 标签与 `details.readFiles` / `details.modifiedFiles`
   （注意 `preparation.fileOps` 是 `{ read, written, edited }` 三个 Set）。
6. **上下文自适应**：摘要输入按 `min(PI_COMPACTION_GUARD_MAX_INPUT_TOKENS, contextWindow − 输出 − headroom)`
   限制（默认 96000 / headroom 8192），超出即分半，避免摘要请求自身溢出。

开关：`PI_COMPACTION_GUARD=0` 单次关闭；`PI_COMPACTION_GUARD_MAX_OUTPUT` 覆盖摘要输出上限
（可高于 `model.maxTokens`，仍受窗口钳制）；`PI_COMPACTION_GUARD_MAX_INPUT_TOKENS`（96000）/
`PI_COMPACTION_GUARD_MAX_CALLS`（12）/ `PI_COMPACTION_GUARD_MAX_DEPTH`（3）/
`PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS`（20000）/ `PI_COMPACTION_GUARD_INPUT_HEADROOM`（8192）；
`PI_COMPACTION_GUARD_VERBOSE=1` 打印每次调用。

与 `pi-safe-compact` **互斥**：pi 的 runner 对 `session_before_compact` 取"最后一个非空结果"，
两个扩展同时装会各做一次摘要（约 2× 时间与费用，后者胜出）。二选一，或自己合并。

## 4. 验证（脚本与输出都在本目录）

| 脚本 | 结果 | 输出 |
|---|---|---|
| `verify/probe_gateway.sh` | 证明网关只认 `chat_template_kwargs` / `reasoning_effort:none` | `verify/out/gateway-probe.md` |
| `verify/summarize_matrix.mjs` | 上面那张 2×2 矩阵 | `verify/out/matrix-before.md` |
| `verify/extension_handler_test.mjs` | A：真实网关 1 次调用成功（≈2000 字符结构化摘要，`chat_template_kwargs.enable_thinking=false`，file lists 正确）；B：stub 恒 length-stop → 分半树用尽后 `{cancel:true}` + 诊断条目，**不写清单**；D：只有大请求 length-stop → `left/right/merge` 10 次调用收敛成清单；E：401 错误 → 只调 1 次即取消（不做无谓分半） | `verify/out/handler-test.md` |
| `verify/e2e_compaction.sh` | 真实 pi 会话（隔离 agent dir，窗口 24000 / maxTokens 200 / `--thinking max`）：守护关闭 → **零 compaction 条目**、会话以 `stopReason=length` 终止；守护开启 → 写出 compaction（`fromHook=True`，单步 `pi-default+thinking-off`） | `verify/out/e2e.md` |

## 5. 生效方式与限制

- 已运行的 pi 会话需 `/reload`（或重启 pi）才会加载扩展；`models.json` 改动对新会话生效。
- 上游真实修复（`earendil-works/pi#11213`：默认关闭摘要思考，merge commit `e92a724`）尚未进入 1.7.0；
  pi 维护者已明确**不会**实现"截断摘要也能压缩 / 失败退避"（proposal 2 被标 NOT PLANNED），
  因此扩展里的"分半重试 + 失败取消"是我们自己的补丁，pi 升级后仍然需要保留。
- 若 pi 版本升级导致扩展报错（例如扩展 API 变化），pi 会打印错误并回落到默认压缩；
  届时先看 `changes/CHANGES.md` 的"API 依赖"一节。

## 6. 换到别的机器 / 别的模型（v1.1.0）

本仓库不再有写死的 provider 或模型名。落到新机器的顺序是：

1. **先扫**：`python3 verify/targets.py` 读你自己的 `~/.pi/agent/models.json`，把每个 provider/模型列出来，判定依据是
   pi 的判断条件本身——`model.reasoning`（为真时 pi 才会让摘要"边想边写"），再叠加 `thinkingFormat` /
   `compaction.modelOverrides` 是否已就位，给出 `not affected` → `AT RISK` → `PARTIAL` → `config set`。
   离线样例与前后对照：`verify/fixtures/models.json` → `verify/out/targets-sample{,-after}.md`。
2. **再装**：`bash install.sh`（默认只改 settings 里的默认模型）、`--all-at-risk`（所有推理模型）、
   `--targets 'p/m,p2/m2'`；`PI_AGENT_DIR=…` 换 agent 目录。`compat.thinkingFormat` 按模型名给建议值
   （`qwen*`→`qwen-chat-template`，`deepseek*`→`deepseek`，`glm*`→`zai`，其它自托管→`chat-template`，已知云 API 跳过），
   建议值未经探测不算数——用 `verify/probe_gateway.sh` 确认，或 `--thinking-format <格式|none>` 手动指定。
3. **扩展与模型无关**：一个 `compaction-guard.ts` 覆盖所有模型；只想保护部分模型用
   `PI_COMPACTION_GUARD_ONLY="p/m,bareId"`。对已知云 API 不发 `chat_template_kwargs`；
   若服务器拒绝该参数（400 unrecognized argument），自动丢掉并原地重试同一步（handler 测试 case F）。
4. **版本面**：`core/compaction/compaction.js` 里
   `if (model.reasoning && thinkingLevel && thinkingLevel !== "off") options.reasoning = thinkingLevel`
   这一行在已发布的 **pi 1.3.0 – 1.7.0** 中一致，上游修复（pi#11207 proposal 1）尚未发版；扩展用到的 API
   （`session_before_compact`、`generateSummaryWithUsage`、`serializeConversation`、`convertToLlm`、
   `compaction.modelOverrides`、`compat.thinkingFormat`）在这些版本里都存在。`verify/selfcheck.sh` 会直接对
   **你这台**的 pi 安装下这个结论，而不是让人对照版本表。
