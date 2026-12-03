# 交付指南（小白版）：让 Pi 不再"自动压缩失败"（任意 provider / 任意模型）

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
- 已经装好 Pi（`pi --version` 能出版本号；1.3.0 – 1.7.0 都测过，修法在 1.3.0 – 1.7.0 都适用）
- 这个模型已经能在 Pi 里用（能在 `~/.pi/agent/models.json` 里看到，provider 叫什么随便：`ollama`、`vllm-lan`、`gpu2`、`arcb60`…）
- 这个模型是**推理模型**（只有推理模型才会让 Pi 在写清单时打草稿）。`verify/selfcheck.sh` 会把你哪些模型是推理模型列出来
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

重点看这几行（下面是例子，你看到的是你自己那套名字）：

```
--- every model on this machine, and whether it needs the fix (verify/targets.py)
  lan-ollama/qwen3:14b            True      40960/-      8192   -                AT RISK  *
    → no compat.thinkingFormat (try 'qwen-chat-template'; …)；no compaction.modelOverrides —
      install.sh 会按窗口配成 reserveTokens 12000 keepRecentTokens 12000（window 40960 from models.json）
  lan-ollama/nomic-embed-text     False      2048/-       512   -                not affected
  * = your settings default. at risk: 1

--- target model: lan-ollama/qwen3:14b
  thinkingFormat : not set — install.sh picks a format from the model name; …
  compaction.modelOverrides[lan-ollama/qwen3:14b] = not set (install.sh will add it)

--- pi internals (does THIS pi version have the bug, and the APIs the extension needs?)
  inherits the session thinking level when summarizing: YES -> compaction can hit the token cap; the guard is needed
```

- 那行说明里已经把 `install.sh` 打算写的数字预告给你了：`reserveTokens`/`keepRecentTokens` 是按这个模型自己的窗口算的（网关 `/v1/models` 有回应就用网关的，否则用 `models.json` 声明的；算法见 `verify/sizing.py`）。
- `AT RISK` 的意思是"这是推理模型、还没打补丁"，正是你期望看到的；`*` 标的是 Pi 默认在用的模型，也就是不带参数时 `install.sh` 要改的那个。
- `not affected` 表示那个模型不是推理模型，本来就不会出这个故障。
- 自检脚本标签是英文的（内容与 `docs/guide-en.md` 一致），看数值就行。
- `pi internals` 那段是对**你这台机器**的 Pi 下结论：如果它说 `no (this pi already has …)`，说明你这个版本已经有上游修复，但扩展仍然值得装（它管的是"清单太长写不完"那一段）。

### 第 2 步：安装（可重复执行，不会重复叠加）

```bash
bash install.sh                  # 改你 settings 里的默认模型
bash install.sh --all-at-risk    # …或者把上面列出的所有推理模型都改
bash install.sh --targets "lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4"
bash install.sh --list             # 列出本机每个模型 + 每个一条可直接粘贴的命令（旁边标注会写的数值）
bash install.sh --help             # 所有参数（含 --dry-run / --thinking-format / --sizing）
```

第 1 步的输出结尾就有一段 `next:`，每个有风险的模型一条命令——照抄一行即可；`install.sh --list` 和 `verify/targets.py --commands` 输出同样的内容。

看到这些就代表成功（已经装过则显示 `nothing to do`）：

```
[1/4] models on this host (read-only)
…
[2/4] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)
auto target (settings default): lan-ollama/qwen3:14b
backup -> <你的目录>/changes/backup/20261203-091034
APPLY  models.json  : lan-ollama/qwen3:14b.compat.thinkingFormat = 'qwen-chat-template'
sizing (auto):
  lan-ollama/qwen3:14b    window 40960 from models.json -> reserveTokens 12000 keepRecentTokens 12000
APPLY  settings.json: compaction.modelOverrides['lan-ollama/qwen3:14b'] = {'reserveTokens': 12000, 'keepRecentTokens': 12000}
APPLY  extensions   : install <你的目录>/extension/compaction-guard.ts -> ~/.pi/agent/extensions/compaction-guard.ts
[3/4] extension -> ~/.pi/agent/extensions/compaction-guard.ts
[4/4] done.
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
  lan-ollama/qwen3:14b            True      40960/-      8192   qwen-chat-template  {"reserveTokens":12000,…}  config set
  thinkingFormat : OK (qwen-chat-template)
  compaction.modelOverrides[lan-ollama/qwen3:14b] = {"reserveTokens": 12000, "keepRecentTokens": 12000}
  needing config: 0   config set: 1   guard extension: installed
  compaction-guard.ts
  ⚠ owns session_before_compact: compaction-guard.ts
```

判定列就是配置那半的进度条：`AT RISK` → `PARTIAL` → `config set`。扩展是另一行（`guard extension: installed`）——
它负责"就算没人打草稿，清单太长写不完"那一段兜底。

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
bash verify/e2e_compaction.sh                       # 用 settings 里的默认模型
PROVIDER=ollama MODEL="qwen3:14b" bash verify/e2e_compaction.sh   # 换任何一个推理模型都行
```

（它把你的 `models.json` 拷到 `/tmp/pi-e2e-agent`，provider 改名为 `<原名>-tiny`，并缩小窗口。如果你选的不是推理模型，脚本会直接告诉你跑不了——那个模型上不会出这个故障。）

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
| 表格里出现 `this model id is NOT in the server's /v1/models list` | `models.json` 里那个 `id` 和网关实际提供的不一致（所以窗口也永远无法核实）。先列真名：`curl -s <baseUrl>/v1/models`，改好 `models.json` 再 `bash verify/selfcheck.sh` |
| `install.sh` / `apply_changes.py` 说 `not found in …: <名字>/<模型>` | 它会把你机器上真实的 provider/模型名列出来，挑一个：`bash install.sh --targets "<名字>/<模型>"`（或 `--all-at-risk`）→ 第 6a 节 |
| selfcheck 某行写 `not affected` | 正常：那不是推理模型，本来就不会打草稿。用 `python3 verify/targets.py` 找到你真正在用的推理模型 |
| Pi 提示 `server rejected chat_template_kwargs; continuing without the body flag` | 你的服务器不认这个参数。不影响使用：守护会自动丢掉它继续；想找到你服务器认的参数就跑 `verify/probe_gateway.sh`（第 6b 节） |
| `/reload` 后还是报原错误 | ① `bash verify/selfcheck.sh` 看三行是否都 OK；② 确认你改的是**当前这台机器**的 `~/.pi/agent`（容器/远程机器要各装一次）；③ `pi --version` 是否 1.7.x |
| selfcheck 里出现两行 `⚠ owns session_before_compact` | 删掉多余的同类扩展（保留 `compaction-guard.ts`，或保留另一个但删这个） |
| 看到 `Original context retained` | 说明模型连分半后的小块都写不完：`bash install.sh --targets '<provider>/<模型>' --reserve <更大> --keep <更小>` 重跑一次（这两个值就在 `settings.json` 的 `compaction.modelOverrides` 里），或让服务端开更大窗口（6c） |
| Pi 启动时打印扩展相关错误，并且又出现原报错 | Pi 升级后扩展 API 变了：先跑 `bash verify/e2e_compaction.sh`；扩展报错时 Pi 会自动回落到默认压缩（= 原行为），不会卡死 |
| 想临时对比"有没有守护" | `PI_COMPACTION_GUARD=0 pi …`（只对这一次运行关闭）；想看全过程日志用 `PI_COMPACTION_GUARD_VERBOSE=1 pi …` |
| 想彻底撤销 | 第 7 节 |

---

## 6. 换机器 / 换模型名 / 换网关 / 换窗口

### 6a 模型名不同（最常见）

不需要改名字：`selfcheck.sh` 和 `install.sh` 读的是**你自己**的 `~/.pi/agent/models.json`，不带参数时取 `settings.json` 里的 `defaultProvider` / `defaultModel`。

```bash
bash install.sh --all-at-risk                     # 你所有的推理模型
bash install.sh --targets "ollama/qwen3:14b,gpu2/deepseek-r1"
bash install.sh --provider ollama --model-id "qwen3:14b"
bash install.sh --list                              # 这台机器该跑哪些命令，一个模型一行
python3 verify/targets.py                         # 这台机器上有什么 + 判定
PI_AGENT_DIR=/srv/pi/.pi/agent bash install.sh    # Pi 配置目录不在 ~/.pi/agent（容器、共用安装）
```

同一个 `PI_AGENT_DIR` / `PROVIDER` / `MODEL` 环境变量对 `verify/selfcheck.sh`、`verify/targets.py`、`verify/plan_for_window.py`、`verify/e2e_compaction.sh` 都有效。

### 6b 不确定这个网关能不能"关草稿"（换网关 / 换模型后必查）

```bash
bash verify/probe_gateway.sh
```

它只发几条很小的请求，打印这个网关认哪一种"关草稿"参数（provider 名用 `PROVIDER=…` 指定）。
- 认 `chat_template_kwargs.enable_thinking`（llama.cpp 系常见）→ `install.sh` 选的那个格式就能用，不用改。
- `chat-template` 这个参数的作用范围：`install.sh` 写的是 `{"enable_thinking": {"$var": "thinking.enabled"}}`——普通对话 Pi 照旧带思考（发 `true`），只有它本来就不思考的请求（也就是扩展发起的那次摘要）发 `false`。要让这个模型永远不思考，用 `--chat-thinking off`（写死 `false`）。
- 认别的字段 → 用通用形式：`python3 changes/apply_changes.py --thinking-format chat-template`，
  然后自己在该模型的 `compat.chatTemplateKwargs` 里填它认的键名（例：`{"thinking": false}`）。
- 什么都不认 → 配置那步无效，但扩展的"分半重试 + 写不完整就不打包"仍然能挡住那句报错。

### 6c 服务端把窗口开到 256K / 512K

`install.sh` 会自己发现这件事：目标窗口比这些默认值实测的 128K 大很多时会打印一行提醒。默认值是安全的（只是提前打包、会话变短）；要按窗口配就：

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
（`install.sh` 已经按窗口算好了——256K 会给 `reserveTokens 47186 / keepRecentTokens 40632`。`plan_for_window.py` 还会给另一种策略的数（限额压缩：`24576 / 87568`），细节见 `verify/out/sizing-plan.md`。）

### 6d 换非 Qwen 系模型

`install.sh` 会按模型名猜格式（`qwen*` → `qwen-chat-template`，`deepseek*` → `deepseek`，`glm*` → `zai`，
其它自托管 → `chat-template`），已知云 API 则跳过这步。猜的只是起点，没量过就不算数——用 6b 探测确认；
要手动指定就加 `--thinking-format <格式|none>`（`none` = 不动 `models.json`，只靠扩展）。

---

### 6d 那台 GPU 换了模型

provider 条目描述的是**模型**，不是机器：对方一换模型，`id`、窗口、`compaction.modelOverrides` 的键会同时变陈旧。
扩展本身与模型无关（运行时才读模型），所以只需要处理配置：

```bash
bash verify/selfcheck.sh                    # 会指出 "this model id is NOT in the server's /v1/models list"
                                            # 以及 "server advertises <更大> > declared …"
curl -s http://<host>:<port>/v1/models | grep '"id"'    # 看网关真正提供哪些 id
# 把 models.json 里的 id / contextWindow 改对，然后：
bash install.sh --all-at-risk               # 按网关现在 advertised 的窗口重新算数值
python3 changes/apply_changes.py --prune-stale          # 清掉已经不存在的那个模型的 override
```

`--prune-stale` 会先备份 `settings.json`、把要删的条目逐条打印，而且绝不会自动执行。

## 7. 卸载 / 回滚

```bash
cd <你的交付包目录>
python3 changes/revert_changes.py      # 用备份还原 models.json + settings.json（还原前再存一份 .pre-revert-*）
rm ~/.pi/agent/extensions/compaction-guard.ts   # 扩展不会被脚本自动删除（防止误删别的东西）
```

（Pi 配置目录不在默认位置时：`PI_AGENT_DIR=/srv/pi/.pi/agent python3 changes/revert_changes.py`。）
然后 `/reload`。`changes/backup/` 里是你原始的 `models.json` / `settings.json`，任何时候都能再还原。

然后 `/reload`。`changes/backup/` 里是你原始的 `models.json` / `settings.json`，任何时候都能再还原。

---

## 8. 这些改动到底动了什么

会动（只这些）：

1. `~/.pi/agent/models.json`：在**你指定的那些模型**（不带参数时就是 settings 默认模型；`--all-at-risk` 时是所有推理模型）里加一个 `compat.thinkingFormat`
2. `~/.pi/agent/settings.json`：给同一批模型加 `compaction.modelOverrides["<provider>/<模型>"] = {reserveTokens, keepRecentTokens}`，数值按各模型窗口算（算法 `verify/sizing.py`；`--reserve`/`--keep` 可覆盖）
3. 新增一个文件：`~/.pi/agent/extensions/compaction-guard.ts`（一个文件对所有模型生效；只想保护部分模型就用 `PI_COMPACTION_GUARD_ONLY`）

不会动：API key、默认 provider/model、你没指定的模型、`maxTokens`/`contextWindow`（除非你自己跑 6c）、Pi 安装本体的任何一行代码。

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
| `开始这里-打印版.pdf` | 本文的 A4 打印版（9 页，贴到工位/打印给同事） | 可选 |
| `install.sh` | 一键安装（幂等；`--all-at-risk` / `--targets` / `--provider`） | ✅ |
| `changes/apply_changes.py` | 改配置（幂等，支持 `--auto/--all-at-risk/--targets/--thinking-format/--reserve/--keep`） | ✅ |
| `changes/revert_changes.py`、`changes/backup/` | 回滚与原始备份 | ✅ |
| `extension/compaction-guard.ts` | 督导员扩展（真正挡住报错的部分） | ✅ |
| `verify/selfcheck.sh` | 只读自检（求助时贴它） | 强烈建议 |
| `verify/targets.py`（+ `verify/fixtures/`） | 列出你这台机器上所有模型并判定哪些需要修（样例输出：`verify/out/targets-sample.md`） | 强烈建议 |
| `verify/probe_gateway.sh` | 探测网关支持哪种"关草稿"参数 | 换网关时用 |
| `verify/e2e_compaction.sh`、`verify/summarize_matrix.mjs`、`verify/extension_handler_test.mjs`、`verify/pi_paths.mjs`、`verify/probe/` | 复现与验证 | 可选 |
| `verify/plan_for_window.py` | 换窗口时算参数（结果存 `verify/out/sizing-plan.md`） | 扩窗口时用 |
| `docs/solution.md`、`docs/upstream-issue-11207.md`、`changes/CHANGES.md` | 原理、上游 issue、精确改动清单 | 可选 |
| `docs/illustrated-zh-CN.pdf` | 6 页图解版（给非技术同事看的） | 可选 |

想核对文件没被改过：`sha256sum -c SHA256SUMS`（在交付包根目录）。
