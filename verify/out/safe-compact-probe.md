# pi-safe-compact 0.6.5 在本机的实测（2026-12-02）

结论：**能装能跑，但不治我们的根因**；它的重点不是"别再撞 token cap"，而是"压缩时别丢原始证据 + 摘要可核查"。

## 版本 / 依赖核对

| 项 | 值 |
|---|---|
| 包 | `pi-safe-compact@0.6.5`（npm；TS 源码，pi 用 jiti 直接跑，不需编译） |
| 它的 peer 范围 | `@earendil-works/pi-coding-agent: ^0.84.4`（+ `pi-ai`, `pi-agent-core`, `typebox`） |
| 本机 pi | `@earendil-works/pi-coding-agent` **1.7.0**（同一条版本线：0.74.0 … 0.84.4 … 1.7.0 → 本机比它声明的**更新**，peer 只是警告） |
| 源码规模 | `index.ts` 1254 行 + `raw-archive.ts` 242 + `raw-capture.ts` 294 + `reviewer.ts` 214 = 2004 行，另有 6 个 Python 脚本（scan/read_messages/search/tool_output/check_summary/raw_io） |
| 额外依赖 | 目标机需要 Python 3.10+ |

## 加载测试（隔离 `--agent-dir`，窗口 24000，maxTokens 200）

```sh
npm pack pi-safe-compact@0.6.5 && tar xzf pi-safe-compact-0.6.5.tgz
pi --agent-dir /tmp/sc-agent --extension /tmp/sc/package/index.ts \
   --provider arcb60-tiny --model qwen3.8-flash-next-iq3_s --thinking off -p "Reply OK."
# → OK（加载无报错）
# 归档已生成：<session>.jsonl.safe-compact/raw.jsonl
```

## 复现我们那个故障（`--thinking high`，窗口 24000，maxTokens 200）

它的预算公式 = `min(model.maxTokens, 65536)` → 本例 **200**；且 0.6.1 明确**继承会话思考等级**（`index.ts:763`：`thinkingLevel === "off" ? {} : { reasoning: thinkingLevel }`），绝不静默降级 → 与 Pi 原版同样的冲突：

```
[13:25:50] assistant stop=toolUse  in=12849 out=200 reasoning=147
[13:26:33] assistant stop=length   in=13150 out=200 reasoning=200     ← 思考吃光输出预算，同一个坑
[13:25:33] COMPACTION ok fromHook=True summaryChars=1175
           safeCompact: thinkingLevel=high, review="degraded",
                        reason="Reviewer did not submit a validated summary (text-only/length/error output is not accepted)"
[13:26:15] DIAGNOSTIC pi-safe-compact-diagnostic ×4
           "First-stage compaction failed: Incomplete one-pass summary: length"
```

- 它的 split/merge 恢复**确实救回了一次压缩**（1175 字符检查点），但第二阶段（Python reviewer）在本例里降级。
- 耗时：这一次极小会话约 **3 分钟**（4 次失败尝试 + reviewer 的额外模型调用）。
- 它写的诊断条目 `pi-safe-compact-diagnostic` 在**模型上下文之外**（custom entry）→ UI 能看到根因，这是我方案里没有的。

## 与我的 compaction-guard 同时安装的后果

`core/extensions/runner.js:827-840`：`session_before_compact` 的**所有** handler 都会依次执行（只有 `cancel` 会短路），**最后一个**非空结果生效。两个都装 = 每次压缩把两套装摘要的流程各跑一遍（双倍请求/时间）。只能留一个：`pi list` / `pi config` 可禁用。

## 值得吸收的三点

1. 失败根因写成会话里的 custom entry（`details.safeCompact` + `pi-safe-compact-diagnostic`）。
2. `length` 输出永不成检查点；持续失败时**取消压缩、保留原上下文**（我的 extractive 兜底则会写一条质量差的摘要——两种哲学，见 `docs/solution.md`）。
3. 最新用户请求逐字保留（≤32000 字符，带显式截断标记）——我的阶梯目前没有这条护栏。
