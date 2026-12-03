# 上游 issue 记录 — earendil-works/pi#11207

来源：<https://github.com/earendil-works/pi/issues/11207>（标题：Make auto-compaction resilient for reasoning models with capped summaries）

## 报告的现象（与本任务完全一致）

```
Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete
```

维护者（ditman）的实测要点：

- 模型 `openrouter/nemotron/3-ultra`，`reasoning: true`，`reasoningEffort: high`，`maxTokens: 32768`。
- 摘要请求被截断时记录：`stopReason: "length"`, `usage.output = 32768`（其中 `reasoning = 31710`），
  即**思考 token 与摘要正文共享同一个输出预算**，且思考等级是**继承会话**的。
- 上游已先合并 **#11036**（merge `e7a7f7e`，"Fix compaction summarization token caps"，PR #11062）：
  摘要不再自设 `0.8 × reserveTokens` 上限，改为走 `clampMaxTokensToContext()`。
  → 本任务的 pi 1.7.0 已包含该修复，但问题仍在，与上游判断一致。
- 维护者结论：这是共享推理/输出预算的**模型限制**，服务端补丁无法根治；
  客户端可靠修复 = **摘要生成时不请求思考**；同时"保留部分结果 + 失败退避"值得考虑。

## 建议清单与处置

| # | 上游建议 | 状态 | 本任务如何处理 |
|---|---|---|---|
| 1 | 摘要请求默认不请求思考（不继承会话思考等级） | **上游已实现**：#11213 已关闭（issue 处于 CLOSED，merge commit `e92a724` "fix: disable thinking for compaction summarization by default"），**未发布**（pi 最新 release 仍 1.7.0） | 扩展里用 `generateSummaryWithUsage(..., "off", streamFn)` 直接落地；并用 `models.json` 的 `compat.thinkingFormat = "qwen-chat-template"` 让"关思考"对本网关真正有效 |
| 2 | 超限后保留部分/截断摘要（"partial summary + budget-aware fallback"），并对重复失败退避（复用 auto-retry 冷却） | **被标 NOT PLANNED**（维护者认为 1 已足够） | **由我们自己的扩展实现**：有界的分半 map/reduce 重试（`left/right/merge`，默认最多 3 层 / 12 次调用）；仍写不完整则**取消本次压缩**（保留原上下文）并写 `compaction-guard-diagnostic` 诊断条目。**不写残缺清单**，也没有"反复失败"循环 |
| 3 | 对截断摘要做轻量修复（补 Critical Context / Next Steps） | 未实现、未计划 | 未采用（本扩展不写残缺清单，因此不需要事后修补） |
| 4 | 在会话记录里持久化失败历史（连续失败计数） | 未实现 | 改为持久化**成功路径**留痕：`details.guard.attempts`（每步 maxTokens/stopReason/output/reasoning/error） |
| 5 | 允许 `settings.compaction.modelOverrides` 指定"廉价摘要模型" | 未实现、未计划 | 未做（本任务问题不是成本而是思考预算）。扩展不依赖摘要模型替换，避免工具能力丢失（维护者也反对隐式换模型） |
| 6 | 文档说明推理模型下 `maxTokens` 是思考+摘要共享预算、压缩可能不完整 | 未实现 | 本目录文档（`MEMORY.md` / `docs/solution.md`）覆盖该说明 |

## 对我们决策的影响

- 因为 1 已在上游 main 但**没发版**：升级 pi **不会**自动修好 → 必须本地补丁。
- 因为 2 被明确拒绝：**失败兜底（分半重试 / 取消压缩）只能自己维护**，pi 升级后仍需保留扩展。
- 因为根因是模型限制（服务端不可修）：任何"调服务端参数"的尝试都不能单独解决问题，
  必须让摘要请求本身不带思考（这解释了为什么单改 `models.json` 或单加扩展都不够，矩阵实验已证）。
