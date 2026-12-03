# Compaction sizing plan
- gateway model: qwen3.8-flash-next-iq3_s  api=None  reasoning=True
- server advertises: context=131072  output=131064
- models.json declares: contextWindow=131072  maxTokens=16384
- compat in effect: {"supportsDeveloperRole": false, "supportsReasoningEffort": false, "supportsStrictTools": false, "supportsStrictMode": false, "thinkingFormat": "qwen-chat-template"}
- prefill used for estimates: 1270 tok/s  (measured earlier; --measure to re-time)

## contextWindow = 131072
### policy A 用满窗口
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 21845 }
```
  自动压缩触发点 = 106496（窗口的 81%）
  待摘要 transcript = 84651（一次即可）
  一次摘要请求 prefill ≈ 67 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 23345
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=3
export PI_COMPACTION_GUARD_MAX_CALLS=12
```

### policy B 限额压缩
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 12000 }
```
  自动压缩触发点 = 106496（窗口的 81%）
  待摘要 transcript = 94496（一次即可）
  一次摘要请求 prefill ≈ 74 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 13500
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=3
export PI_COMPACTION_GUARD_MAX_CALLS=12
```

同时需要（与窗口大小无关，换模型/换网关时要重新确认）：
  models.json: "contextWindow": 131072
  models.json: "compat": { "thinkingFormat": "qwen-chat-template" }（若新模型仍走同一 llama.cpp 网关；换网关需重新 probe）

## contextWindow = 262144  (server limit!)
   服务端目前只有 131072；要 262144 必须先在服务端扩 n_ctx（KV 显存约 x2）

### policy A 用满窗口
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 43691 }
```
  自动压缩触发点 = 237568（窗口的 91%）
  待摘要 transcript = 193877 → 超过输入上限，需分半 2 层
  一次摘要请求 prefill ≈ 76 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 45191
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=3
export PI_COMPACTION_GUARD_MAX_CALLS=12
```
  ⚠ transcript 超过输入上限：摘要会先分半重试（2 层 / 最多 12 次调用）。MAX_DEPTH/MAX_CALLS 若小于这个数，这次压缩会被取消（保留原上下文，不写清单）。

### policy B 限额压缩
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 141568 }
```
  自动压缩触发点 = 237568（窗口的 91%）
  待摘要 transcript = 96000（一次即可）
  一次摘要请求 prefill ≈ 76 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 143068
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=3
export PI_COMPACTION_GUARD_MAX_CALLS=12
```

同时需要（与窗口大小无关，换模型/换网关时要重新确认）：
  models.json: "contextWindow": 262144  ← 只有服务端扩了 n_ctx 才能写
  models.json: "compat": { "thinkingFormat": "qwen-chat-template" }（若新模型仍走同一 llama.cpp 网关；换网关需重新 probe）

## contextWindow = 524288  (server limit!)
   服务端目前只有 131072；要 524288 必须先在服务端扩 n_ctx（KV 显存约 x4）

### policy A 用满窗口
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 87381 }
```
  自动压缩触发点 = 499712（窗口的 95%）
  待摘要 transcript = 412331 → 超过输入上限，需分半 3 层
  一次摘要请求 prefill ≈ 76 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 88881
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=4
export PI_COMPACTION_GUARD_MAX_CALLS=15
```
  ⚠ transcript 超过输入上限：摘要会先分半重试（3 层 / 最多 15 次调用）。MAX_DEPTH/MAX_CALLS 若小于这个数，这次压缩会被取消（保留原上下文，不写清单）。

### policy B 限额压缩
```jsonc
// ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
{ "reserveTokens": 24576, "keepRecentTokens": 403712 }
```
  自动压缩触发点 = 499712（窗口的 95%）
  待摘要 transcript = 96000（一次即可）
  一次摘要请求 prefill ≈ 76 s
  压缩后立即可用上下文 ≈ keep + 摘要 ≈ 405212
```sh
export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS=96000
export PI_COMPACTION_GUARD_MAX_DEPTH=3
export PI_COMPACTION_GUARD_MAX_CALLS=12
```

同时需要（与窗口大小无关，换模型/换网关时要重新确认）：
  models.json: "contextWindow": 524288  ← 只有服务端扩了 n_ctx 才能写
  models.json: "compat": { "thinkingFormat": "qwen-chat-template" }（若新模型仍走同一 llama.cpp 网关；换网关需重新 probe）

