# pi-compaction-guard

**Stop `Auto-compaction failed: … hit the token cap and the summary is incomplete` from wrecking long Pi sessions.**

Pi's auto-compaction asks the model to summarise the older part of a conversation. For reasoning models served by a
self-hosted gateway (llama.cpp / vLLM / SGLang), that summary request **inherits the session's thinking level**, and
thinking **shares one output budget** with the summary itself. The model spends the budget on thinking, the summary
stops mid-sentence (`stopReason: "length"`), Pi treats an incomplete summary as unusable, and **no checkpoint is
written at all**. The same failure then repeats on every later turn until the context is force-truncated — the model
starts forgetting your goal, and tool-heavy sessions degrade fast.

Measured on **Pi 1.7.0** with provider `arcb60`, model `qwen3.8-flash-next-iq3_s` (llama.cpp gateway, 128K window).
The code and the scripts never assume that name: they read whatever providers are in *your* `~/.pi/agent/models.json`
(see [Which models get changed](#which-models-get-changed)).

> **New here?** Start with the beginner guide: **[docs/guide-en.md](docs/guide-en.md)** · printable
> **[docs/guide-en.pdf](docs/guide-en.pdf)** · 中文：**[docs/guide-zh-CN.md](docs/guide-zh-CN.md)** /
> **[docs/guide-zh-CN.pdf](docs/guide-zh-CN.pdf)** · 图解：**[docs/illustrated-zh-CN.pdf](docs/illustrated-zh-CN.pdf)**

---

## Quick start

```bash
git clone <this-repo> pi-compaction-guard && cd pi-compaction-guard
bash verify/selfcheck.sh     # 1. read-only: every model you have, and which ones are at risk
bash install.sh              # 2. config + extension for your settings default model (backs up first)
bash install.sh --all-at-risk #    …or for every reasoning model in models.json
# 3. in every already-running Pi session:
#      /reload
bash verify/selfcheck.sh     # 4. confirm: thinkingFormat set, modelOverrides set, extension present
```

Provider names are yours — `ollama`, `vllm-lan`, `gpu2`, anything. To name the target explicitly:

```bash
bash install.sh --targets "ollama/qwen3:14b,vllm-lan/DeepSeek-R1-Q4"
bash install.sh --provider ollama --model-id "qwen3:14b"
PI_AGENT_DIR=/opt/pi/.pi/agent bash install.sh      # a non-default agent directory
```

Don't know which one to pick? `bash install.sh --list` prints every model on the machine, its verdict, and one
ready-to-run command per model with the numbers that command would write; `bash install.sh --help` lists every flag.
`bash verify/selfcheck.sh` ends with the same plan:

```
next: copy one of these (each line patches ONE model, numbers derived from that model's own window):
  bash install.sh --targets 'lan-ollama/qwen3:14b'   # window 40960 (models.json) -> reserve 12000 keep 12000, thinkingFormat 'qwen-chat-template'
  all of them at once:  bash install.sh --targets 'lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4'
  then: /reload in every running pi session, and re-run: bash verify/selfcheck.sh
```

Roll everything back:

```bash
python3 changes/revert_changes.py
rm ~/.pi/agent/extensions/compaction-guard.ts
```

---

## What it actually changes

| # | Change | File |
|---|---|---|
| A | `compat.thinkingFormat` (+ `compat.chatTemplateKwargs` when the format is `chat-template`, defaulting to `{"enable_thinking": {"$var": "thinking.enabled"}}`) — makes "don't think for this request" effective on that gateway (`chat_template_kwargs.enable_thinking`; a top-level `enable_thinking` is ignored by llama.cpp). Thinking stays ON for ordinary turns and goes OFF for the summary call; `--chat-thinking off` is the blunt version (that model never thinks) | `~/.pi/agent/models.json` (that one model only) |
| B | `compaction.modelOverrides["<provider>/<model>"] = {reserveTokens, keepRecentTokens}` — compact earlier and summarise a smaller span, so a summary fits the budget it is given. Sized from **that model's own window** (server answer if reachable, else `models.json`): 40960 → 12000/12000, 131072 → 23592/20316, 262144 → 47186/40632, 524288 → 65536/81265; `--reserve`/`--keep`/`--sizing fixed` override, values are clamped to the window (`verify/sizing.py`) | `~/.pi/agent/settings.json` |
| C | The **guard extension**: forces `thinkingLevel: "off"` for the summarisation call (a second lock, in case `compat` is absent), retries with a **bounded split-and-merge** if the summary still hits the cap, and otherwise **cancels the compaction** instead of writing a broken checkpoint | `~/.pi/agent/extensions/compaction-guard.ts` |

Untouched: API keys, your default provider/model, other providers/models, `maxTokens` / `contextWindow`, and **every
line of Pi's own code**. Pi's summariser prompt, checkpoint format, cut point and `previousSummary` merging are used
as-is — the extension only changes the *budget* and the *thinking level*.

Config alone is **not** enough on 1.7.0, and the extension alone leaves the gateway asking for thinking it should not
request. The 2×2 matrix in `verify/summarize_matrix.mjs` shows only the "both" cell succeeds.

---

## Which models get changed

Pi asks a model to reason during summarization **whenever `model.reasoning` is true** and the session thinking level is
not `off`. So the set of models that need change **A/B** is exactly "your reasoning models" — and the repo figures that
out from your machine instead of a hardcoded list:

```bash
python3 verify/targets.py            # table of every provider/model you have + a verdict
python3 verify/targets.py --at-risk --ids          # pipeable list
python3 changes/apply_changes.py --all-at-risk     # patch exactly those
```

```
TARGET                          reaso      window    maxTok  thinkingFormat   verdict
lan-ollama/qwen3:14b            True      40960/-      8192   -                AT RISK  *
lan-vllm/DeepSeek-R1-Q4         True     163840/-     32768   -                AT RISK
cloud-gateway/reasoner-pro      True     200000/-     16384   openrouter       AT RISK
lan-ollama/nomic-embed-text     False      2048/-       512   -                not affected
…
needing config: 3   config set: 0   guard extension: NOT installed
```

Verdicts move as you install: `AT RISK` → `PARTIAL` → `config set`. Full before/after samples generated from the
offline fixture `verify/fixtures/models.json` (no real hosts, no keys): `verify/out/targets-sample.md` and
`verify/out/targets-sample-after.md`.

The recommended `compat.thinkingFormat` is guessed from the model name (`qwen*` → `qwen-chat-template`,
`deepseek*` → `deepseek`, other self-hosted → `chat-template`) and skipped for known cloud APIs. It is a guess until
measured — `verify/probe_gateway.sh` prints which parameter **your** server actually honours, and
`--thinking-format <fmt|none>` overrides it. The **extension** needs no target list at all (it works on any model);
restrict it with `PI_COMPACTION_GUARD_ONLY="ollama/qwen3:14b"` if you want.

---

## Why "cancel" instead of "write something"

A truncated checkpoint is worse than no checkpoint: it silently steers every later turn. So the guard:

1. retries with smaller pieces (`left` / `right` halves summarised separately, merged chronologically, re-summarised;
   default max depth 3, max 12 summarisation calls);
2. if the result would still be incomplete — **cancels this compaction** (`{ cancel: true }`), keeping the original
   context intact, and appends a durable `compaction-guard-diagnostic` entry (outside the model context) so the root
   cause is readable after the fact;
3. keeps the **latest user request verbatim** in every checkpoint, so the goal cannot drift.

Upstream proposed keeping partial summaries with a budget-aware fallback (pi#11207 proposal 2) and marked it
**not planned**, so this stays on the client side. Details: [docs/upstream-issue-11207.md](docs/upstream-issue-11207.md).

---

## Measured results

| Experiment | Guard off | Guard on |
|---|---|---|
| Real Pi session, window shrunk to amplify the failure (`verify/e2e_compaction.sh`) | `Auto-compaction failed … token cap` ×3, **0 checkpoints written** | 3/3 compactions succeed, `calls=1`, `reasoning=0` |
| Pi's own summariser, 2×2 matrix (`verify/summarize_matrix.mjs`) | fails in 3 of 4 cells | succeeds only with `compat` **and** thinking off (checkpoint 2359 chars, 0 reasoning tokens) |
| Extension handler, live gateway + stubs (`verify/extension_handler_test.mjs`) | — | clean single call on the live gateway; split/merge converges for oversized transcripts; exactly 1 call then cancel on provider errors |
| Server that rejects `chat_template_kwargs` (case F) | — | detected from the 400, flag dropped, same step retried once → checkpoint written |
| e2e against any other reasoning model (`PROVIDER=… MODEL=… bash verify/e2e_compaction.sh`) | fails the same way | succeeds the same way |

Before the fix, one summarisation response used **436 thinking tokens of a 1259-token budget**; after, `reasoning=0`.

---

## Tuning

| Env var | Default | Meaning |
|---|---|---|
| `PI_COMPACTION_GUARD` | `1` | `0` disables the guard for that run (A/B testing) |
| `PI_COMPACTION_GUARD_VERBOSE` | `0` | `1` logs every attempt: `maxTokens`, `stopReason`, output, `reasoning` |
| `PI_COMPACTION_GUARD_MAX_OUTPUT` | `min(model.maxTokens, 65536)` | output allowance for one summary call |
| `PI_COMPACTION_GUARD_MAX_INPUT_TOKENS` | `96000` | largest transcript sent in one call; above this it splits |
| `PI_COMPACTION_GUARD_MAX_DEPTH` / `_MAX_CALLS` | `3` / `12` | split-and-merge limits; beyond them the compaction is cancelled |
| `PI_COMPACTION_GUARD_MAX_VERBATIM_CHARS` | `20000` | cap on the verbatim user request kept in the checkpoint |
| `PI_COMPACTION_GUARD_ONLY` | *(all models)* | `"provider/model,bareId"` — guard only these models, let others use Pi's own compaction |
| `PI_COMPACTION_GUARD_THINKING_OFF` | auto | `none` never sends the body flag; `chat_template_kwargs` always sends it; auto = send to self-hosted OpenAI-compatible servers, skip known cloud APIs, and drop it automatically if the server rejects the parameter |

Bigger server window (128K / 256K / 512K)? Let the planner compute the numbers, and it refuses to write anything the
server does not actually advertise:

```bash
python3 verify/plan_for_window.py                    # read-only suggestions
python3 verify/plan_for_window.py --apply 262144 --out verify/out/sizing-plan.md
```

---

## Compatibility & limitations

- **Which Pi versions are affected** — the inheritance happens in `core/compaction/compaction.js`:
  `if (model.reasoning && thinkingLevel && thinkingLevel !== "off") options.reasoning = thinkingLevel`. That line is
  byte-identical in **1.3.0 → 1.7.0** (checked against the published packages), and the fix is unreleased. The APIs this
  extension needs (`session_before_compact`, `generateSummaryWithUsage`, `serializeConversation`, `convertToLlm`,
  `compaction.modelOverrides`, `compat.thinkingFormat`) are present in all of those versions. `verify/selfcheck.sh`
  prints this verdict for *your* installation instead of trusting this table:

  ```
  --- pi internals (does THIS pi version have the bug, and the APIs the extension needs?)
    inherits the session thinking level when summarizing: YES -> compaction can hit the token cap; the guard is needed
    extension API generateSummaryWithUsage: present
    compat.thinkingFormat values      : ant-ling, baseten, chat-template, deepseek, openai, openrouter, qwen, …
  ```
- **Cloud providers** (OpenAI, Anthropic, Google, Groq, xAI, Mistral, OpenRouter): the guard still removes `reasoning`
  from the summarization request, but does **not** send `chat_template_kwargs` there; if a server rejects the parameter
  anyway, it is dropped for the rest of the run (case F).
- **Pi 1.7.0** (extension API `session_before_compact`, `ctx.modelRegistry.streamSimple`,
  `generateSummaryWithUsage`). Pi falls back to stock compaction if an extension throws, so a Pi upgrade that changes
  the API degrades to the old behaviour rather than breaking your session — run `verify/e2e_compaction.sh` after upgrading.
- **Upstream**: pi#11207. Proposal 1 (do not request thinking for summaries) is merged on upstream main
  (PR #11213) but **not released** as of 1.7.0 — so upgrading Pi does not fix this yet. Proposal 2 was not planned.
- **Do not install both this and `pi-safe-compact`**: Pi runs every `session_before_compact` handler and keeps the last
  result, so two of them summarise twice per compaction (double cost, unpredictable output). `verify/selfcheck.sh`
  flags any second owner.
- Gateway must accept `chat_template_kwargs` for change **A** to bite; `verify/probe_gateway.sh` tells you which
  parameter your gateway honours. If it honours none, **C** alone still stops the error.

---

## Repository map

| Path | Purpose |
|---|---|
| `docs/guide-en.md` / `.pdf` | beginner guide (4 steps, troubleshooting table, "what changes on my machine") |
| `docs/guide-zh-CN.md` / `.pdf`, `docs/illustrated-zh-CN.pdf` | Chinese guide + 6-page illustrated explainer |
| `docs/solution.md` | full technical write-up: root cause, the three changes, verification (Chinese) |
| `docs/upstream-issue-11207.md` | upstream issue and how each of its six proposals was handled |
| `install.sh`, `changes/` | installer, rollback, backups (backups hold your API key — not committed) |
| `extension/compaction-guard.ts` | the guard extension (315 lines, heavily commented) |
| `verify/` | selfcheck, model scanner (`targets.py`) + offline fixture, gateway probe, e2e A/B experiment, handler tests, sizing planner + raw outputs |
| `make_docs_pdf.sh`, `make_kit.sh` | rebuild the printable guides / build an offline delivery tarball |

---

## License

MIT — see [LICENSE](LICENSE). Not affiliated with the Pi project; uses Pi's public extension API.
Pi is © its authors.
