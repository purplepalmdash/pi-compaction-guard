# 改动清单（CHANGES）

对象：provider `arcb60` / model `qwen3.8-flash-next-iq3_s` 的自动压缩失败
（`Auto-compaction failed: … generation hit the token cap and the summary is incomplete`）。
根因与方案见 `../docs/solution.md`；上游背景见 `../docs/upstream-issue-11207.md`。

应用方式：`bash ../install.sh`（= `apply_changes.py` + 安装扩展）。幂等，可重复执行。

## 0. 总览

| # | 位置 | 改动 | 作用 |
|---|---|---|---|
| 1 | `~/.pi/agent/models.json` | **新增** `providers.arcb60.models[…].compat.thinkingFormat = "qwen-chat-template"` | 让 pi 能用这个网关真正认的 `chat_template_kwargs.enable_thinking` 关思考 |
| 2 | `~/.pi/agent/settings.json` | **新增** `compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"] = {reserveTokens: 24000, keepRecentTokens: 20000}` | 早一点压缩、每次要摘要的量更小，摘要请求本身不会撑破窗口 |
| 3 | `~/.pi/agent/extensions/compaction-guard.ts` | **新增**（源文件 `../extension/compaction-guard.ts`） | 摘要仍用 pi 自己的摘要器；强制关思考；撞上限分半重试；写不完整则**取消这次压缩**并留诊断记录 |

只影响这一个模型：`modelOverrides` 按 `provider/model` 精确匹配；`compat` 只加在该模型条目上；
扩展的强制项也只作用于摘要调用（`streamSimple`），普通对话不受影响。

## 1. models.json

```diff
 providers.arcb60.models[id="qwen3.8-flash-next-iq3_s"]
   contextWindow: 131072        （未改）
   maxTokens:     16384         （未改）
+  compat: { "thinkingFormat": "qwen-chat-template" }
```

依据（`verify/probe_gateway.sh` → `verify/out/gateway-probe.md`）：该网关**只**接受
`chat_template_kwargs: {enable_thinking: false}`；顶层 `enable_thinking` / `chat_template_kwargs`
会被忽略。pi 1.7.0 的内置 compat 格式 `qwen-chat-template` 正好产生这个字段，无需自写请求体。

## 2. settings.json

原文件没有 `compaction` 段（`thinkingEnabled` / `enabledModels` 也未设置，**均保持原样**）：

```diff
+  "compaction": {
+    "modelOverrides": {
+      "arcb60/qwen3.8-flash-next-iq3_s": { "reserveTokens": 24000, "keepRecentTokens": 20000 }
+    }
+  }
```

- `reserveTokens 24000`：留出足够余量给摘要输出（模型 `maxTokens` 16384 + 一点缓冲），
  避免"摘要输出无处可写"。
- `keepRecentTokens 20000`：保留最近 20k tokens 原文，被摘要的历史更少 → 摘要更短、更快、更不易撞上限。
- 换更大上下文窗口时的取值由 `verify/plan_for_window.py` 计算（输出 `verify/out/sizing-plan.md`）：
  网关实际只收 131072 输入 tokens，所以扩窗口必须同时降 `keepRecentTokens`，否则只是把失败点推后。

## 3. 扩展 `compaction-guard.ts`（当前实现）

`session_before_compact` 里：

1. **摘要仍交给 pi 的 `generateSummaryWithUsage`**（提示词、`## Goal … ## Critical Context` 格式、
   usage、`previousSummary` 增量语义都不变），只是 `thinkingLevel` 写死 `"off"`；
2. 在流上注入 `samplingParams.chat_template_kwargs.enable_thinking = false`，并删除 `reasoning` /
   `reasoningEffort` —— 即使没有改动 1，思考也是关的（两重保险）；
3. 摘要输出上限取 `min(model.maxTokens, 65536)`，输入取
   `min(PI_COMPACTION_GUARD_MAX_INPUT_TOKENS, contextWindow − 输出 − headroom)`；
4. 返回 `stopReason=length` 或输入超预算 → **按消息边界对半分**（`left` / `right` / `merge`）重试，
   深度 ≤3、总调用 ≤12（成本有上界）；
5. 仍不完整 → 返回 `{ cancel: true }`：**不写 CompactionEntry，保留原始上下文**，
   同时 `pi.appendEntry("compaction-guard-diagnostic", …)`（不进模型上下文）+ `ctx.ui.notify` 说明原因；
6. 最新一条用户请求若在摘要范围内，逐字附在清单末尾（`## Most Recent User Request (verbatim)`），防目标漂移；
7. 过程写进 `CompactionEntry.details.guard`（`thinkingLevel / outputTokens / inputBudgetTokens / calls /
   splitMerge / verbatimUserRequestChars / attempts[]`）。

### 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `PI_COMPACTION_GUARD` | `1` | `0` = 本次运行完全关闭守护（复现原始故障用） |
| `PI_COMPACTION_GUARD_MAX_OUTPUT` | `min(model.maxTokens, 65536)` | 摘要输出上限，可高于 `model.maxTokens`，仍受窗口钳制 |
| `PI_COMPACTION_GUARD_MAX_INPUT_TOKENS` | `96000` | 单次摘要输入上限，超出即分半 |
| `PI_COMPACTION_GUARD_MAX_CALLS` / `_MAX_DEPTH` | `12` / `3` | 分半重试的成本上界 |
| `PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS` | `20000` | 逐字保留的用户请求上限 |
| `PI_COMPACTION_GUARD_INPUT_HEADROOM` | `8192` | 摘要请求的窗口余量 |
| `PI_COMPACTION_GUARD_VERBOSE` | `0` | `1` = 每次调用打印过程 |

### 两处重要修正（相对上一版）

- **删掉 `terse` / `extractive` 兜底。** 它们会产出低质量清单，而 pi 会把写进去的清单当作"已压缩"
  永久保留，原始上下文随之丢失 —— 等于用一个更糟的状态替换"报错"。现在写不完整就取消这次压缩。
- **`preparation.fileOps` 的真实形状是 `{ read, written, edited }`（三个 Set）**，
  文件列表要用 pi 的 `<read-files>` / `<modified-files>` 标签，并填 `details.readFiles` / `details.modifiedFiles`。
  上一版按 `{ readFiles, modifiedFiles }` 读，导致压缩记录里的文件列表一直是空的（现已修复，实测 `read=2 modified=1`）。

### 与 `pi-safe-compact` 的关系

**互斥，只能装一个。** pi 的 extension runner 对 `session_before_compact` 取"最后一个非空结果"，
两个扩展同时启用会各做一次摘要（约 2× 时间与费用，后者的结果胜出）。
`pi-safe-compact` v0.6.5 在这台网关上同样会被"思考吃光预算"打穿（`verify/out/safe-compact-probe.md`），
它的好处是逐字保留用户请求与诊断条目 —— 这两点已经吸收进本扩展。

## 4. 备份与回滚

```
changes/backup/20261202-194929/{models.json,settings.json}   # 首次改动前的原始文件
changes/backup/LATEST                                        # 最近一次备份的时间戳
```

```bash
python3 changes/revert_changes.py            # 恢复两个配置文件（改动前会再存一份 .pre-revert-*）
python3 changes/revert_changes.py 20261202-194929
rm ~/.pi/agent/extensions/compaction-guard.ts   # 扩展不自动删除，需要时手动删
```

`apply_changes.py --dry-run` 只打印将要做的改动，不落盘。

## 5. 验证记录

| 脚本 | 结果 | 输出 |
|---|---|---|
| `verify/probe_gateway.sh` | 网关只认 `chat_template_kwargs` / `reasoning_effort:none` | `verify/out/gateway-probe.md` |
| `verify/summarize_matrix.mjs` | 修复前：thinking 继承时必撞上限（`reasoning≈1223`）；`"off"` + `qwen-chat-template` → 一次成功，`reasoning=0` | `verify/out/matrix-before.md` |
| `verify/extension_handler_test.mjs` | A 真实网关 1 次调用出 ≈2000 字符清单；B 恒 length-stop → 分半用尽后 `{cancel:true}` + 诊断（不写清单）；D 只有大请求撞上限 → `left/right/merge` 10 次调用收敛；E `401` → 只调 1 次即取消 | `verify/out/handler-test.md` |
| `verify/e2e_compaction.sh` | 隔离 agent dir、窗口 24000 / `maxTokens 200` / `--thinking max`：守护关 → 3 次 `Auto-compaction failed: …hit the token cap`、**零 compaction 条目**；守护开 → 3 次压缩成功（`fromHook=True`，单步，`reasoning=0`） | `verify/out/e2e-planB.md` |
| `verify/plan_for_window.py` | 128K/256K/512K 各档的 `reserveTokens`/`keepRecentTokens`/env 建议 | `verify/out/sizing-plan.md` |
