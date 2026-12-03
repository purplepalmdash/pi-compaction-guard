# Pi keeps failing to compact? A copy‑paste fix for beginners

> **Symptom you are trying to get rid of** — a red line that keeps appearing in long sessions:
> `Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete`
> (or `Turn prefix summarization failed: …`, `Context overflow recovery failed: …`),
> after which Pi force-truncates your context and the model starts "forgetting" what you told it.
>
> **Worked example:** Pi + a self-hosted llama.cpp gateway serving `arcb60 / qwen3.8-flash-next-iq3_s`.
> The same procedure works for any Pi + reasoning model whose gateway does not disable "thinking"
> for summaries — see §6 for other models and gateways.
>
> You only have to follow **4 steps**. This does **not** touch your API key, your default model, any other
> provider, or Pi's own installation.

---

## 0. Three words, one minute (so the rest makes sense)

| Term | What it means here |
|---|---|
| **Compaction** | When a session gets too long, Pi condenses the older part of the conversation into a **checkpoint** (a summary) to free up room |
| **Checkpoint** | That summary: goal / constraints / progress / decisions / next steps / critical context |
| **Thinking** (a.k.a. "the draft") | The reasoning the model writes **before** its actual answer. This model does it **by default**, and thinking and the answer **share one budget** (one output allowance) |

The failure chain: the model's thinking runs long → the checkpoint gets squeezed out and stops mid-sentence →
Pi treats an incomplete checkpoint as **invalid** → **nothing is written at all** → every turn hits the same wall
→ that is the error line you keep seeing.

The fix is three parts: **tell the gateway not to think for summaries** + **compact earlier (summarise less at a time)**
+ **a "guard" extension** (forces thinking off while writing the checkpoint, splits the transcript in half if it
doesn't fit, and refuses to compact rather than write a broken checkpoint).

### What exactly is "thinking" (the thing I call "the draft")?

It is **the model's own reasoning text** — not your notes, not a draft folder anywhere.

- Technical names: `thinking` / `reasoning`; in the API response the field is `reasoning_content`. In Pi's UI it shows
  up as *thinking*, and `/thinking` changes how much of it you ask for.
- The model writes it **before** answering. It is not the answer; it is scaffolding. That is why the illustrated
  version of this guide calls it "a draft on the back of the page before the clean copy is written on the front".
- The important bit: **thinking and the checkpoint share the same output allowance**. Measured on our gateway before
  the fix: of a 1259-token response, **436 tokens were thinking**, leaving 823 for the checkpoint. A slightly longer
  thinking phase and the checkpoint gets cut off → the error you see.

### Does turning thinking off make the summaries dumber?

No. Three reasons:

1. **It is off only while writing the checkpoint.** Your normal turns keep whatever thinking level you set; you will
   notice no change in day-to-day behaviour.
2. **Writing a checkpoint does not need long reasoning.** It is a summarising task, not a puzzle. With thinking off,
   checkpoints still came out with all six sections present, the longest being 2359 characters, with **0 reasoning
   tokens**.
3. **Pi upstream agrees**: PR #11213 "disable thinking for compaction summarization by default" is already merged on
   upstream main (not yet released as of pi 1.7.0). We are just applying the official fix early.

The one case where it could be marginally weaker: extremely long histories where deciding "what mattered" needs
extended reasoning. Our safety net: **if the checkpoint hits the cap, the transcript is split in half** — each half is
smaller and needs even less reasoning; and if even the halves cannot be written completely, **that compaction is
cancelled** (your full context stays intact) instead of quietly saving a degraded checkpoint.

To see it yourself, run Pi with `PI_COMPACTION_GUARD_VERBOSE=1 pi …`: the log line shows `reasoning=0` while the
checkpoint length stays normal.

---

## 1. What you need

- Pi already installed and working (`pi --version` prints something; tested on 1.7.0)
- The model already usable in Pi, i.e. it appears in `~/.pi/agent/models.json`
  (in our example under provider `arcb60`, model `qwen3.8-flash-next-iq3_s`)
- Network access to your model gateway, with the same credentials
- `python3` (for the config step). `node` ≥ 20 only if you want to run the verification scripts

Clone or copy this repository somewhere **you will not delete later** — the installer reads files from it:

```bash
git clone <this-repo> pi-compaction-guard
cd pi-compaction-guard
```

---

## 2. Four steps, then it is active

### Step 1 — check your machine (read-only, changes nothing, costs no tokens)

```bash
bash verify/selfcheck.sh
```

Lines that matter:

```
  model   compat : {}                                        ← not fixed yet, expected
  >>> model.compat.thinkingFormat should be "qwen-chat-template": not set (install.sh will add it)
  compaction.modelOverrides[arcb60/qwen3.8-flash-next-iq3_s] = not set (install.sh will add it)
  qwen3.8-flash-next-iq3_s: server context=131072  output=131064
```

If it says `provider 'arcb60' not found` or `model '…' is not under provider '…'`, jump to **§6a** before continuing.
The last line, `server context=…`, is your gateway's **real** context window — you need it if you change sizes later.

### Step 2 — install (idempotent: running it twice is safe)

```bash
bash install.sh
```

Success looks like this (three `APPLY` lines; if already installed you get `nothing to do`):

```
[1/3] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)
backup -> <your-checkout>/changes/backup/20261203-091701
APPLY  models.json  : arcb60/qwen3.8-flash-next-iq3_s.compat.thinkingFormat = 'qwen-chat-template'
APPLY  settings.json: compaction.modelOverrides['arcb60/qwen3.8-flash-next-iq3_s'] = {'reserveTokens': 24000, 'keepRecentTokens': 20000}
APPLY  extensions   : install <your-checkout>/extension/compaction-guard.ts -> ~/.pi/agent/extensions/compaction-guard.ts

done. Restart running pi sessions (or /reload) to pick up the extension.
```

**Keep that `backup -> …` path.** It holds your untouched `models.json` / `settings.json`, so you can undo everything
in one command (§7).

### Step 3 — make running sessions pick it up

In each **already open** Pi session, type:

```
/reload
```

(Freshly started sessions load it automatically.)

### Step 4 — confirm it is in place

```bash
bash verify/selfcheck.sh
```

You should now see:

```
  model   compat : {"thinkingFormat": "qwen-chat-template"}
  >>> model.compat.thinkingFormat should be "qwen-chat-template": OK
  compaction.modelOverrides[arcb60/qwen3.8-flash-next-iq3_s] = {"reserveTokens": 24000, "keepRecentTokens": 20000}
  compaction-guard.ts
  ⚠ owns session_before_compact: compaction-guard.ts
```

That `⚠` line is **not an error**. It reminds you that **only one extension may own the compaction event**. If you had
installed a similar extension before (for example `pi-safe-compact`), keep **one**, not both: Pi runs every
`session_before_compact` handler and keeps the last result, so two of them summarise twice per compaction — double
cost, unpredictable outcome.

---

## 3. How you can tell it actually worked

| What you see | Meaning |
|---|---|
| The `Auto-compaction failed: … token cap …` line **never comes back** | goal reached |
| A long session shows `Auto-compacting…` and then continues, with earlier content still respected | the checkpoint really landed |
| `compaction-guard: summarizing in 2 parts (18 + 18 messages, depth 1)` | **working as intended**: the checkpoint was too big, so the transcript is being summarised in halves and merged |
| `compaction-guard: … Original context retained` | **this compaction was skipped** (the model could not finish even the smaller pieces). Nothing was lost — tune the numbers per §5 |
| Your thinking / tool-calling behaviour is unchanged | thinking is suppressed only for the checkpoint request |

Low-effort hygiene: run `bash verify/selfcheck.sh` once in a while (read-only, no tokens).

---

## 4. (Optional, ~10 minutes) reproduce "broken vs fixed" yourself

This experiment **never touches your real config**: it builds a throwaway Pi in a temp directory with
`--agent-dir`, shrinks the window on purpose to amplify the failure, and runs the same task twice.

```bash
bash verify/e2e_compaction.sh
```

Reference result from our machine:

```
RUN A (guard off, stock Pi)
  COMPACT_FAILED … generation hit the token cap and the summary is incomplete   (×2)
  COMPACT_FAILED … Context overflow recovery failed: … hit the token cap …
  --- compaction entries written: (empty)          ← not one checkpoint was saved

RUN B (guard on)
  COMPACT_OK reason=threshold fromExtension=true summaryChars=921  calls=1 reasoning=0
  COMPACT_OK reason=threshold fromExtension=true summaryChars=903  calls=1 reasoning=0
  COMPACT_OK reason=overflow  fromExtension=true summaryChars=851  calls=1 reasoning=0
```

And proof that half-measures do not work:

```bash
node --experimental-strip-types verify/summarize_matrix.mjs
```

```
thinkingFormat=(none)  thinkingLevel=medium            -> FAILED
thinkingFormat=(none)  thinkingLevel=off               -> FAILED
thinkingFormat=qwen-chat-template thinkingLevel=medium -> FAILED
thinkingFormat=qwen-chat-template thinkingLevel=off    -> OK   (checkpoint 2359 chars, of which 0 reasoning)
```

Only the cell where **both** the gateway parameter is right **and** thinking is off during summarisation succeeds —
which is exactly why `install.sh` does both.

---

## 5. If something goes wrong

| Symptom | What to do |
|---|---|
| `install.sh` says `model arcb60/… not found in models.json` | your provider/model ids differ → §6a |
| The original error persists after `/reload` | ① re-run `bash verify/selfcheck.sh` and check those three lines; ② make sure you edited the `~/.pi/agent` of **this** machine (containers / remote hosts need their own install); ③ `pi --version` |
| `selfcheck` reports **two** compaction-event owners | remove the redundant one (keep `compaction-guard.ts`, or keep the other and delete this one) |
| You see `Original context retained` | the model could not finish even the split pieces: lower `keepRecentTokens` (e.g. `20000 → 12000`) and raise `reserveTokens` (e.g. `24000 → 32000`) for that model in `settings.json`, or ask for a bigger server window (§6c) |
| Pi prints an extension error at start-up and the original error returns | Pi's extension API changed after an upgrade. Run `bash verify/e2e_compaction.sh`; note that Pi falls back to stock compaction when an extension throws — i.e. the old behaviour, not a hang |
| You want a quick A/B | `PI_COMPACTION_GUARD=0 pi …` (disables the guard for that one run); full log: `PI_COMPACTION_GUARD_VERBOSE=1 pi …` |
| You want it all gone | §7 |

---

## 6. Different machine / different model id / different gateway / bigger window

### 6a Different model or provider id (most common)

Override with environment variables — `install.sh` passes them through:

```bash
PROVIDER=yourProvider MODEL=yourModel bash install.sh
PROVIDER=yourProvider MODEL=yourModel bash verify/selfcheck.sh
```

Or explicitly: `python3 changes/apply_changes.py --provider yourProvider --model-id yourModel`

### 6b Not sure whether your gateway can disable thinking at all

```bash
bash verify/probe_gateway.sh
```

It sends a handful of tiny requests and reports which parameter your gateway actually honours.

- Honours `chat_template_kwargs.enable_thinking` (typical llama.cpp) → keep the default `qwen-chat-template`, change nothing.
- Honours a different field → use the generic form:
  `python3 changes/apply_changes.py --thinking-format chat-template`,
  then put the key your template understands into that model's `compat.chatTemplateKwargs` (e.g. `{"thinking": false}`).
- Honours none of them → the config half is a no-op, but the extension's split-and-cancel logic still stops the error.

For reference, the `compat.thinkingFormat` values Pi 1.7.0 knows and the field each one sends:

| `thinkingFormat` | Sends | Fits |
|---|---|---|
| `qwen` | top-level `enable_thinking` | Qwen-style servers (vLLM etc.) |
| `qwen-chat-template` | `chat_template_kwargs: {enable_thinking, preserve_thinking}` | models whose **chat template accepts `enable_thinking`** (Qwen3 and derivatives) |
| `chat-template` | `chat_template_kwargs: <your own keys>` | generic: any server supporting `chat_template_kwargs` (llama.cpp / vLLM / SGLang), any key name |
| `deepseek` / `zai` / `together` / `openrouter` / `string-thinking` / `baseten` | `thinking{type}` / `reasoning{}` / `chat_template_args` … | each vendor's convention |
| *(unset)* | top-level `reasoning_effort` | OpenAI-style; **useless on our gateway** (`supportsReasoningEffort: false`) |

So: the **container** (`chat_template_kwargs`) is generic, the **key** (`enable_thinking`) is Qwen-templated. Whether it
actually disables thinking depends on the server's chat template honouring that key — hence the probe.

### 6c Your gateway serves a bigger window (e.g. 256K)

```bash
python3 verify/plan_for_window.py                 # suggestions only (read-only)
python3 verify/plan_for_window.py --measure       # also re-time this gateway (optional)
python3 verify/plan_for_window.py --apply 262144 --out verify/out/sizing-plan.md   # writes config (backs up first)
```

If the server does not actually advertise the bigger window, the script refuses and tells you why (this is a guard, not a bug):

```
refusing to apply: server advertises only 131072
```

Order matters: first make the server report the new window (`selfcheck` shows `server context=262144`), then write it into
`models.json`. Declaring 262144 while the server only has 131072 gives you request overflow, not a longer session.
(Recommended values at 256K: `reserveTokens 24576`, `keepRecentTokens 87568`; details in `verify/out/sizing-plan.md`.)

### 6d Non-Qwen models

`qwen-chat-template` sends `chat_template_kwargs: {enable_thinking: …}` — that key belongs to Qwen-style templates. For
other families switch `thinkingFormat` to a matching value (`chat-template` is the generic one, plus `deepseek`, `zai`,
`together`, `openrouter`, `string-thinking`, `baseten`). Decide with the probe in §6b.

---

## 7. Uninstall / roll back

```bash
cd <your-checkout>
python3 changes/revert_changes.py                      # restores models.json + settings.json from the backup
rm ~/.pi/agent/extensions/compaction-guard.ts          # the extension is never deleted automatically (safer)
```

Then `/reload`. Your untouched originals live in `changes/backup/<timestamp>/` forever.

---

## 8. Exactly what changes on your machine

Changed (only these):

1. `~/.pi/agent/models.json`: adds `compat.thinkingFormat` on **that one model**
2. `~/.pi/agent/settings.json`: adds `compaction.modelOverrides["<provider>/<model>"] = {reserveTokens: 24000, keepRecentTokens: 20000}`
3. New file: `~/.pi/agent/extensions/compaction-guard.ts`

Not changed: API keys, default provider/model, any other provider or model, `maxTokens` / `contextWindow`
(unless you run §6c yourself), and **not one line of Pi's own code**.

---

## 9. What to paste when asking for help

```bash
bash verify/selfcheck.sh | tee selfcheck.txt    # paste the whole block (the script never prints your key)
pi --version
```

plus: the exact error line, what task you were doing, and roughly how long the session was.

---

## 10. Repository tour

| Path | Purpose |
|---|---|
| `docs/guide-en.md` / `docs/guide-en.pdf` | this guide (printable A4) |
| `docs/guide-zh-CN.md` / `.pdf` | the same guide in Chinese |
| `docs/illustrated-zh-CN.pdf` | 6-page illustrated explainer (analogy → cause → fix → result) |
| `docs/solution.md` | full technical write-up: root cause, the three changes, verification |
| `docs/upstream-issue-11207.md` | upstream issue pi#11207, its six proposals, and what we did with each |
| `install.sh` | one-shot installer (idempotent) |
| `extension/compaction-guard.ts` | the guard extension — the part that actually stops the error |
| `changes/apply_changes.py` | idempotent config writer (`--provider` / `--model-id` / `--thinking-format`) |
| `changes/revert_changes.py` | rollback |
| `changes/backup/` | created at install time: your originals (contains your API key — keep it private) |
| `verify/selfcheck.sh` | read-only environment report; paste it when asking for help |
| `verify/probe_gateway.sh` | which "disable thinking" parameter your gateway honours |
| `verify/e2e_compaction.sh` | isolated before/after experiment in a real Pi session |
| `verify/summarize_matrix.mjs`, `verify/extension_handler_test.mjs`, `verify/pi_paths.mjs` | 2×2 matrix, handler unit tests, path resolution |
| `verify/plan_for_window.py` | computes sizing for 128K / 256K / 512K |
| `verify/out/*.md` | raw output of the experiments above |
