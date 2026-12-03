# 交付指南（小白版）：让 Pi 在 `arcb60 / qwen3.8-flash-next-iq3_s` 上不再"自动压缩失败"

> 适用症状：长会话里反复出现红色报错
> `Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete`
> （或 `Turn prefix summarization failed: …`、`Context overflow recovery failed: …`），
> 之后上下文被强行截断、模型开始"忘记"前面说过什么。
>
> 你只需要照下面做 4 步。**不会动你的 API key、默认模型、其它 provider，也不会改 pi 安装本体。**

---

## 0. 先花 1 分钟搞懂三个词（后面看得懂）

| 词 | 指什么 |
|---|---|
| **打包**（压缩 / compaction） | 会话太长时，Pi 自动把前面的对话浓缩成一份"清单"，腾出空间继续聊 |
| **清单**（summary） | 那份浓缩结果：目标 / 已完成 / 下一步 / 关键上下文 |
| **草稿**（thinking / reasoning） | 模型回答前先写的推理过程。这个模型**默认要打草稿**，而且草稿和清单**共用同一张纸**（同一份输出预算）|

故障链条：模型打草稿太长 → 清单被挤爆写不完 → Pi 认为"清单不完整就全部作废" → **一份清单都不留** → 每轮都重新撞同一面墙 → 就是你看到的那句报错。

修法三件事：**告诉网关别打草稿** + **提前打包（少摘要一点）** + **一个"督导员"扩展**（写清单时强制不打草稿、写不下就分半重试、还是写不完整就宁可不打包）。

### 「草稿」到底是什么？（很多人第一次都被这个词绕住）

指的是**模型自己写的那段思考过程**，不是你的草稿，也不是任何文件里的"草稿箱"。

- 技术名字：`thinking` / `reasoning`（接口字段叫 `reasoning_content`）。Pi 界面上显示为"思考"，`/thinking` 就是调它的档位。
- 它是模型在正式回答**之前**先写的一段推理，不是给你的最终答案，而是它用来理清思路的中间过程——所以我在图解里叫它"草稿"：**像先在纸背面打草稿，再在正面誊写正式答案**。
- 关键点：打草稿和写清单**共用同一张纸**（同一次回复的输出预算）。实测修复前，一份 1259 字的输出里 **436 字是草稿**，只剩 823 字写清单；草稿再长一点，清单就被挤爆写不完 → 就是你看到的那句报错。

### 关掉草稿，会不会让总结变笨？

不会。理由三条：

1. **只在"写清单那一刻"关**。正常提问时模型的思考/工具调用档位一点没改，你感觉不到变化。
2. **写清单本来不需要长篇推理**。它是归纳任务，不是解题。实测关掉草稿后清单照样六段齐全（目标 / 约束 / 已完成 / 关键决定 / 下一步 / 关键上下文），最长一份 2359 字，草稿 0 字。
3. **Pi 官方也是这个结论**：上游修复 #11213「摘要默认关闭思考」已合并进上游代码（只是还没随 1.7.0 发版）。也就是说这不是野路子，只是把官方已经采用的做法先打上。

唯一可能略差的情形：历史特别长、要权衡很久才知道"哪些重要"时，不打草稿的归纳可能偏保守。我们的兜底是：**清单撑破纸就把旧对话对半分**，每半块更小、更不需要长推理；如果连小块都写不完整，就**这次不打包**（原对话完整保留），不会悄悄交一份残缺清单。

想自己看一眼：用 `PI_COMPACTION_GUARD_VERBOSE=1 pi …` 启动，日志里 `reasoning=0` 表示这次写清单没打草稿，而清单字数照常。

---

## 1. 准备

需要：
- 已经装好 Pi（`pi --version` 能出版本号，本文实测 1.7.0）
- 这个模型已经能在 Pi 里用（能在 `~/.pi/agent/models.json` 里看到 `arcb60` 和 `qwen3.8-flash-next-iq3_s`）
- 能访问模型网关（同一个内网/同一个 key）
- 有 `python3`（改配置用）；`node`（≥20）只有你想跑验证脚本时才需要

把交付包解压到一个**以后不会删**的目录，下面所有命令都在这个目录里执行：

```bash
cd compaction-fix-kit        # 解压后的目录名
pwd                          # 记住这个路径，卸载时要回到这里
```

---

## 2. 四步做完就生效

### 第 1 步：先自检（只读，什么都不改）

```bash
bash verify/selfcheck.sh
```

重点看这几行：

```
  model   compat : {}                                          ← 还没修，正常
  >>> model.compat.thinkingFormat should be "qwen-chat-template": not set (install.sh will add it)
  compaction.modelOverrides[arcb60/qwen3.8-flash-next-iq3_s] = not set (install.sh will add it)
  qwen3.8-flash-next-iq3_s: server context=131072  output=131064
```

- 自检脚本的标签是英文的（内容与 `docs/guide-en.md` 一致），看数值就行。
如果打印 `provider 'arcb60' not found` 或 `model '…' is not under provider …` → 跳到 **第 6a 节（换模型名/换网关）**，先别继续。
- 最后一行的 `server context=` 就是网关的真实窗口，后面调参数要用。

### 第 2 步：安装（可重复执行，不会重复叠加）

```bash
bash install.sh
```

看到这些就代表成功（`APPLY` 三行；已经装过则显示 `nothing to do`）：

```
[1/3] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)
backup -> <你的目录>/changes/backup/20261203-091034
APPLY  models.json  : arcb60/qwen3.8-flash-next-iq3_s.compat.thinkingFormat = 'qwen-chat-template'
APPLY  settings.json: compaction.modelOverrides['arcb60/qwen3.8-flash-next-iq3_s'] = {'reserveTokens': 24000, 'keepRecentTokens': 20000}
APPLY  extensions   : install <你的目录>/extension/compaction-guard.ts -> ~/.pi/agent/extensions/compaction-guard.ts

done. Restart running pi sessions (or /reload) to pick up the extension.
```

**`backup -> …` 那一行请截图/记下来**，那是你改动前的原始配置，随时能一键还原（第 7 节）。

### 第 3 步：让正在开的会话重新加载

在**已经打开的 Pi 会话**里输入：

```
/reload
```

（新开的会话不用管，自动加载。）

### 第 4 步：确认真的装上了

```bash
bash verify/selfcheck.sh
```

这时应该看到：

```
  model   compat : {"thinkingFormat": "qwen-chat-template"}
  >>> model.compat.thinkingFormat should be "qwen-chat-template": OK
  compaction.modelOverrides[arcb60/qwen3.8-flash-next-iq3_s] = {"reserveTokens": 24000, "keepRecentTokens": 20000}
  compaction-guard.ts
  ⚠ owns session_before_compact: compaction-guard.ts
```

最后一行的 `⚠` **不是错误**，是在提醒你：**接管"压缩事件"的扩展只能有一个**。
如果你之前装过 `pi-safe-compact` 之类的同类扩展，**只保留一个**（两个都装会各做一次摘要，时间和费用翻倍，结果不可预期）。

---

## 3. 怎么看出真的好了

正常使用的表现：

| 你会看到 | 含义 |
|---|---|
| 那句 `Auto-compaction failed: … token cap …` **不再出现** | 目标达成 |
| 长会话里出现 `Auto-compacting…` 然后正常继续，前面的内容还在 | 清单真的写进会话了 |
| `compaction-guard: summarizing in 2 parts (18 + 18 messages, depth 1)` | **在工作**，不是错误：清单太大写不下，正在分成两半分别摘要再合并 |
| `compaction-guard: … Original context retained` | **这次没有打包**（模型连小块都写不完）。原对话完整保留，没有悄悄丢东西 → 按第 5 节调参数 |
| 回答的思考/工具调用行为跟以前一样 | 草稿只在"写清单那一刻"被关掉，你正常对话的思考等级完全没动 |

想省点心，就每天跑一次 `bash verify/selfcheck.sh`（只读、不花 token）。

---

## 4. （可选，约 10 分钟）自己复现一遍"修好前 vs 修好后"

这个实验**不碰你的正式配置**：它在临时目录里造一个"小号 Pi"，故意把窗口和输出缩到很小放大症状，跑同一个任务两遍。

```bash
bash verify/e2e_compaction.sh
```

对照结果（我这台机器的实测）：

```
RUN A (守护关闭，Pi 原本的行为)
  COMPACT_FAILED … generation hit the token cap and the summary is incomplete   (×2)
  COMPACT_FAILED … Context overflow recovery failed: … hit the token cap …
  --- compaction entries written: (空)            ← 一条清单都没留下

RUN B (开启督导员)
  COMPACT_OK reason=threshold fromExtension=true summaryChars=921  calls=1 reasoning=0
  COMPACT_OK reason=threshold fromExtension=true summaryChars=903  calls=1 reasoning=0
  COMPACT_OK reason=overflow  fromExtension=true summaryChars=851  calls=1 reasoning=0
```

顺带证明"只改一半没用"：

```bash
node --experimental-strip-types verify/summarize_matrix.mjs
```

```
thinkingFormat=(none)  thinkingLevel=medium            -> FAILED
thinkingFormat=(none)  thinkingLevel=off               -> FAILED
thinkingFormat=qwen-chat-template thinkingLevel=medium -> FAILED
thinkingFormat=qwen-chat-template thinkingLevel=off    -> OK   (清单 2359 字，其中草稿 0 字)
```

只有"网关参数对了 **且** 写清单时不打草稿"这一格能成功——这就是 `install.sh` 同时做两件事的原因。

---

## 5. 出问题了照这张表处理

| 现象 | 怎么办 |
|---|---|
| `install.sh` 说 `model arcb60/… not found in models.json` | 你的 provider/模型名不一样 → 见第 6 节 |
| `/reload` 后还是报原错误 | ① `bash verify/selfcheck.sh` 看三行是否都 OK；② 确认你改的是**当前这台机器**的 `~/.pi/agent`（容器/远程机器要各装一次）；③ `pi --version` 是否 1.7.x |
| selfcheck 里出现两行 `⚠ owns session_before_compact` | 删掉多余的同类扩展（保留 `compaction-guard.ts`，或保留另一个但删这个） |
| 看到 `Original context retained` | 说明模型连分半后的小块都写不完：把 `settings.json` 里该模型的 `keepRecentTokens` 调小（例：`20000 → 12000`）、`reserveTokens` 调大（例：`24000 → 32000`），或让服务端开更大窗口（第 6 节末） |
| Pi 启动时打印扩展相关错误，并且又出现原报错 | Pi 升级后扩展 API 变了：先跑 `bash verify/e2e_compaction.sh`；扩展报错时 Pi 会自动回落到默认压缩（= 原行为），不会卡死 |
| 想临时对比"有没有守护" | `PI_COMPACTION_GUARD=0 pi …`（只对这一次运行关闭）；想看全过程日志用 `PI_COMPACTION_GUARD_VERBOSE=1 pi …` |
| 想彻底撤销 | 第 7 节 |

---

## 6. 换机器 / 换模型名 / 换网关 / 换窗口

### 6a 模型名不同（最常见）

只改两条，用环境变量覆盖即可（`install.sh` 会把它们传进去）：

```bash
PROVIDER=你的provider名 MODEL=你的模型id bash install.sh
bash verify/selfcheck.sh                     # 同样带上：PROVIDER=… MODEL=… bash verify/selfcheck.sh
```

或直接写全：`python3 changes/apply_changes.py --provider 你的provider名 --model-id 你的模型id`

### 6b 不确定这个网关能不能"关草稿"（换网关 / 换模型后必查）

```bash
bash verify/probe_gateway.sh
```

它只发几条很小的请求，打印这个网关认哪一种"关草稿"参数。
- 认 `chat_template_kwargs.enable_thinking`（llama.cpp 系常见）→ 用默认 `qwen-chat-template`，什么都不用改。
- 认别的字段 → 用通用形式：`python3 changes/apply_changes.py --thinking-format chat-template`，
  然后自己在该模型的 `compat.chatTemplateKwargs` 里填它认的键名（例：`{"thinking": false}`）。
- 什么都不认 → 配置那步无效，但扩展的"分半重试 + 写不完整就不打包"仍然能挡住那句报错。

### 6c 服务端把窗口开到 256K

```bash
python3 verify/plan_for_window.py                 # 先看建议（只读）
python3 verify/plan_for_window.py --measure       # 顺便重新计时（可选）
python3 verify/plan_for_window.py --apply 262144 --out verify/out/sizing-plan.md   # 写配置（会先备份）
```

如果服务端还没扩窗口，脚本会拒绝写入并告诉你原因（这是保护，不是 bug）：

```
refusing to apply: server advertises only 131072
```

**顺序很重要**：先确认服务端真的回报新窗口（`bash verify/selfcheck.sh` 最后一行 `server context=262144`），
再让脚本写 `models.json`。服务端只有 131072 却把 `contextWindow` 写成 262144，会得到"请求溢出"而不是更长的会话。
（256K 下推荐参数：`reserveTokens 24576`、`keepRecentTokens 87568`；细节见 `verify/out/sizing-plan.md`。）

### 6d 换非 Qwen 系模型

`qwen-chat-template` 发的是 `chat_template_kwargs: {enable_thinking: …}`，
这个**键名**是 Qwen 模板的。别的模型族把 `thinkingFormat` 换成对应值
（`chat-template` 通用、`deepseek`、`zai`、`together`、`openrouter`、`string-thinking`、`baseten`）。
判断方法还是 6b 的探测。

---

## 7. 卸载 / 回滚

```bash
cd <你的交付包目录>
python3 changes/revert_changes.py      # 用备份还原 models.json + settings.json（还原前再存一份 .pre-revert-*）
rm ~/.pi/agent/extensions/compaction-guard.ts   # 扩展不会被脚本自动删除（防止误删别的东西）
```

然后 `/reload`。`changes/backup/` 里是你原始的 `models.json` / `settings.json`，任何时候都能再还原。

---

## 8. 这些改动到底动了什么

会动（只这些）：

1. `~/.pi/agent/models.json`：`providers.<你的provider>.models[<该模型>]` 里加一个 `compat.thinkingFormat`
2. `~/.pi/agent/settings.json`：加 `compaction.modelOverrides["<provider>/<模型>"] = {reserveTokens: 24000, keepRecentTokens: 20000}`
3. 新增一个文件：`~/.pi/agent/extensions/compaction-guard.ts`

不会动：API key、默认 provider/model、其它 provider 或其它模型、`maxTokens`/`contextWindow`（除非你自己跑 6c）、Pi 安装本体的任何一行代码。

---

## 9. 求助时请贴这些东西（不要贴截图里看不懂的报错碎片）

```bash
bash verify/selfcheck.sh | tee selfcheck.txt    # 整段贴出来（脚本不会打印 key；标签是英文）
pi --version
```

再加上：报错原文（完整一行）、出问题前你在做什么任务、会话大概多长。

---

## 10. 包内文件清单

| 文件 | 作用 | 必需？ |
|---|---|---|
| `开始这里.md` | 本文 | — |
| `开始这里-打印版.pdf` | 本文的 A4 打印版（7 页，贴到工位/打印给同事） | 可选 |
| `install.sh` | 一键安装（幂等） | ✅ |
| `changes/apply_changes.py` | 改配置（幂等，支持 `--provider/--model-id/--thinking-format`） | ✅ |
| `changes/revert_changes.py`、`changes/backup/` | 回滚与原始备份 | ✅ |
| `extension/compaction-guard.ts` | 督导员扩展（真正挡住报错的部分） | ✅ |
| `verify/selfcheck.sh` | 只读自检（求助时贴它） | 强烈建议 |
| `verify/probe_gateway.sh` | 探测网关支持哪种"关草稿"参数 | 换网关时用 |
| `verify/e2e_compaction.sh`、`verify/summarize_matrix.mjs`、`verify/extension_handler_test.mjs`、`verify/pi_paths.mjs`、`verify/probe/` | 复现与验证 | 可选 |
| `verify/plan_for_window.py` | 换窗口时算参数（结果存 `verify/out/sizing-plan.md`） | 扩窗口时用 |
| `docs/solution.md`、`docs/upstream-issue-11207.md`、`changes/CHANGES.md` | 原理、上游 issue、精确改动清单 | 可选 |
| `docs/illustrated-zh-CN.pdf` | 6 页图解版（给非技术同事看的） | 可选 |

想核对文件没被改过：`sha256sum -c SHA256SUMS`（在交付包根目录）。
