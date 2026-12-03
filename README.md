# pi-compaction-guard

**Stop `Auto-compaction failed: … hit the token cap and the summary is incomplete` from wrecking long Pi sessions.**

Pi's auto-compaction asks the model to summarise the older part of a conversation. For reasoning models served by a
self-hosted gateway (llama.cpp / vLLM / SGLang), that summary request **inherits the session's thinking level**, and
thinking **shares one output budget** with the summary itself. The model spends the budget on thinking, the summary
stops mid-sentence (`stopReason: "length"`), Pi treats an incomplete summary as unusable, and **no checkpoint is
written at all**. The same failure then repeats on every later turn until the context is force-truncated — the model
starts forgetting your goal, and tool-heavy sessions degrade fast.

Measured on **Pi 1.7.0** with provider `arcb60`, model `qwen3.8-flash-next-iq3_s` (llama.cpp gateway, 128K window).
The approach is generic; see [Other models and gateways](docs/guide-en.md#6-different-machine--different-model-id--different-gateway--bigger-window).

> **New here?** Start with the beginner guide: **[docs/guide-en.md](docs/guide-en.md)** · printable
> **[docs/guide-en.pdf](docs/guide-en.pdf)** · 中文：**[docs/guide-zh-CN.md](docs/guide-zh-CN.md)** /
> **[docs/guide-zh-CN.pdf](docs/guide-zh-CN.pdf)** · 图解：**[docs/illustrated-zh-CN.pdf](docs/illustrated-zh-CN.pdf)**

---

## Quick start

```bash
git clone <this-repo> pi-compaction-guard && cd pi-compaction-guard
bash verify/selfcheck.sh     # 1. read-only: what your machine looks like now (costs no tokens)
bash install.sh              # 2. apply config + install the extension (backs up your configs first)
# 3. in every already-running Pi session:
#      /reload
bash verify/selfcheck.sh     # 4. confirm: thinkingFormat OK, modelOverrides set, extension present
```

Different provider or model id? Nothing to edit — pass them in:

```bash
PROVIDER=yourProvider MODEL=yourModel bash install.sh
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
| A | `compat.thinkingFormat: "qwen-chat-template"` — makes "don't think for this request" effective on this gateway (`chat_template_kwargs.enable_thinking: false`; a top-level `enable_thinking` is ignored by llama.cpp) | `~/.pi/agent/models.json` (that one model only) |
| B | `compaction.modelOverrides["<provider>/<model>"] = {reserveTokens: 24000, keepRecentTokens: 20000}` — compact earlier and summarise a smaller span, so a summary fits the budget it is given | `~/.pi/agent/settings.json` |
| C | The **guard extension**: forces `thinkingLevel: "off"` for the summarisation call (a second lock, in case `compat` is absent), retries with a **bounded split-and-merge** if the summary still hits the cap, and otherwise **cancels the compaction** instead of writing a broken checkpoint | `~/.pi/agent/extensions/compaction-guard.ts` |

Untouched: API keys, your default provider/model, other providers/models, `maxTokens` / `contextWindow`, and **every
line of Pi's own code**. Pi's summariser prompt, checkpoint format, cut point and `previousSummary` merging are used
as-is — the extension only changes the *budget* and the *thinking level*.

Config alone is **not** enough on 1.7.0, and the extension alone leaves the gateway asking for thinking it should not
request. The 2×2 matrix in `verify/summarize_matrix.mjs` shows only the "both" cell succeeds.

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

Bigger server window (128K / 256K / 512K)? Let the planner compute the numbers, and it refuses to write anything the
server does not actually advertise:

```bash
python3 verify/plan_for_window.py                    # read-only suggestions
python3 verify/plan_for_window.py --apply 262144 --out verify/out/sizing-plan.md
```

---

## Compatibility & limitations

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
| `verify/` | selfcheck, gateway probe, e2e A/B experiment, handler tests, sizing planner + raw outputs |
| `make_docs_pdf.sh`, `make_kit.sh` | rebuild the printable guides / build an offline delivery tarball |

---

## License

MIT — see [LICENSE](LICENSE). Not affiliated with the Pi project; uses Pi's public extension API.
Pi is © its authors.
