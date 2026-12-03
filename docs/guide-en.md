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

- Pi already installed and working (`pi --version` prints something; tested on 1.3.0 – 1.7.0)
- The model already usable in Pi, i.e. it appears in `~/.pi/agent/models.json` under **any** provider name you chose
  (`ollama`, `vllm-lan`, `gpu2`, `arcb60`, …). Nothing in this repository assumes a name.
- The model must be a **reasoning** model — that is the only case where Pi asks the summary to "think". `verify/selfcheck.sh`
  tells you which of your models are reasoning models.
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
--- every model on this machine, and whether it needs the fix (verify/targets.py)
  lan-ollama/qwen3:14b            True      40960/-      8192   -                AT RISK  *
    → no compat.thinkingFormat (try 'qwen-chat-template'; confirm with verify/probe_gateway.sh); no
      compaction.modelOverrides — install.sh would size it reserveTokens 12000 keepRecentTokens 12000 (window 40960 from models.json)
  lan-ollama/nomic-embed-text     False      2048/-       512   -                not affected
  * = your settings default. at risk: 1

--- target model: lan-ollama/qwen3:14b
  thinkingFormat : not set — install.sh picks a format from the model name; confirm with verify/probe_gateway.sh
  compaction.modelOverrides[lan-ollama/qwen3:14b] = not set (install.sh will add it)

--- pi internals (does THIS pi version have the bug, and the APIs the extension needs?)
  inherits the session thinking level when summarizing: YES -> compaction can hit the token cap; the guard is needed
  extension API generateSummaryWithUsage: present
```

The note previews the numbers `install.sh` will write: it derives `reserveTokens`/`keepRecentTokens` from that model's
own window (the gateway's `/v1/models` answer when it replies, else what `models.json` declares — see `verify/sizing.py`).
`AT RISK` just means "reasoning model, nothing patched yet" — that is what you expected to see. `*` marks the model Pi
uses by default here, which is what `bash install.sh` will patch. If the `pi internals` line says **no** ("this pi already
has upstream pi#11207 proposal 1"), your Pi is new enough that the config change alone may be sufficient — still
install the extension, it is what protects you when a summary is too long (§0, change C).

### Step 2 — install (idempotent: running it twice is safe)

```bash
bash install.sh                  # your settings default model
bash install.sh --all-at-risk    # …or every reasoning model listed above
bash install.sh --targets "lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4"
bash install.sh --list             # every model here + one ready-to-run command each (with the numbers)
bash install.sh --help             # every flag, incl. --dry-run / --thinking-format / --sizing
```

Step 1 already ended with a `next:` block listing one command per at-risk model — copy a line from there;
`install.sh --list` and `verify/targets.py --commands` print the same thing.

Success looks like this (if everything is already in place you get `nothing to do`):

```
[1/4] models on this host (read-only)
…
[2/4] config (models.json compat.thinkingFormat + settings.json compaction.modelOverrides)
auto target (settings default): lan-ollama/qwen3:14b
backup -> <your-checkout>/changes/backup/20261203-091701
APPLY  models.json  : lan-ollama/qwen3:14b.compat.thinkingFormat = 'qwen-chat-template'
sizing (auto):
  lan-ollama/qwen3:14b    window 40960 from models.json -> reserveTokens 12000 keepRecentTokens 12000
APPLY  settings.json: compaction.modelOverrides['lan-ollama/qwen3:14b'] = {'reserveTokens': 12000, 'keepRecentTokens': 12000}
APPLY  extensions   : install <your-checkout>/extension/compaction-guard.ts -> ~/.pi/agent/extensions/compaction-guard.ts
[3/4] extension -> ~/.pi/agent/extensions/compaction-guard.ts
[4/4] done.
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
  lan-ollama/qwen3:14b            True      40960/-      8192   qwen-chat-template  {"reserveTokens":12000,…}  config set
  thinkingFormat : OK (qwen-chat-template)
  compaction.modelOverrides[lan-ollama/qwen3:14b] = {"reserveTokens": 12000, "keepRecentTokens": 12000}
  needing config: 0   config set: 1   guard extension: installed
  compaction-guard.ts
  ⚠ owns session_before_compact: compaction-guard.ts
```

`AT RISK` → `PARTIAL` → `config set` is the progress bar for the **config** half. The extension is a separate line:
it is what catches you when a summary is too long even though nothing should be thinking.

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
bash verify/e2e_compaction.sh                       # your settings default model
PROVIDER=ollama MODEL="qwen3:14b" bash verify/e2e_compaction.sh   # any other reasoning model
```

(It copies your `models.json` into `/tmp/pi-e2e-agent`, renames the provider to `<name>-tiny`, and shrinks the window.
If the model you pick is not a reasoning model, the script says so and stops — the bug cannot appear there.)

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
| The table says `this model id is NOT in the server's /v1/models list` | the `id` in your `models.json` is not what that server serves (and its window can never be verified). List the real ids: `curl -s <baseUrl>/v1/models`, then fix `models.json` and re-run `bash verify/selfcheck.sh` |
| `install.sh` / `apply_changes.py` says `not found in …: <name>/<model>` | it prints the provider/model names you actually have — pick one: `bash install.sh --targets "<name>/<model>"` (or `--all-at-risk`) → §6a |
| `selfcheck` prints `not affected` for a model | correct: it is not a reasoning model, Pi never asks it to think while summarising. Find the reasoning model you are actually using with `python3 verify/targets.py` |
| Pi notifies `server rejected chat_template_kwargs; continuing without the body flag` | your server does not accept that parameter. Harmless: the guard drops it and continues; run `verify/probe_gateway.sh` to find the parameter your server does accept (§6b) |
| The original error persists after `/reload` | ① re-run `bash verify/selfcheck.sh` and check those three lines; ② make sure you edited the `~/.pi/agent` of **this** machine (containers / remote hosts need their own install); ③ `pi --version` |
| `selfcheck` reports **two** compaction-event owners | remove the redundant one (keep `compaction-guard.ts`, or keep the other and delete this one) |
| You see `Original context retained` | the model could not finish even the split pieces: re-run `bash install.sh --targets '<p>/<m>' --reserve <bigger> --keep <smaller>` (the numbers live in `settings.json` → `compaction.modelOverrides`), or ask for a bigger server window (§6c) |
| Pi prints an extension error at start-up and the original error returns | Pi's extension API changed after an upgrade. Run `bash verify/e2e_compaction.sh`; note that Pi falls back to stock compaction when an extension throws — i.e. the old behaviour, not a hang |
| You want a quick A/B | `PI_COMPACTION_GUARD=0 pi …` (disables the guard for that one run); full log: `PI_COMPACTION_GUARD_VERBOSE=1 pi …` |
| You want it all gone | §7 |

---

## 6. Different machine / different model id / different gateway / bigger window

### 6a Different model or provider id (most common)

There is nothing to rename: `selfcheck.sh` and `install.sh` read **your** `~/.pi/agent/models.json` and, with no
arguments, take the model from `settings.json` (`defaultProvider` / `defaultModel`).

```bash
bash install.sh --all-at-risk                     # every reasoning model you have
bash install.sh --targets "ollama/qwen3:14b,gpu2/deepseek-r1"
bash install.sh --provider ollama --model-id "qwen3:14b"
bash install.sh --list                              # what to run, one line per model on this host
python3 verify/targets.py                         # what is on this machine + verdicts
PI_AGENT_DIR=/srv/pi/.pi/agent bash install.sh    # Pi config directory elsewhere (containers, shared installs)
```

The same `PI_AGENT_DIR` / `PROVIDER` / `MODEL` environment variables work for `verify/selfcheck.sh`,
`verify/targets.py`, `verify/plan_for_window.py` and `verify/e2e_compaction.sh`.

### 6b Not sure whether your gateway can disable thinking at all

```bash
bash verify/probe_gateway.sh
```

It sends a handful of tiny requests and reports which parameter your gateway actually honours.

- Honours `chat_template_kwargs.enable_thinking` (typical llama.cpp) → `qwen-chat-template` or `chat-template` both work; keep what `install.sh` chose.
- Scope of the flag with `chat-template`: `install.sh` writes `{"enable_thinking": {"$var": "thinking.enabled"}}`, so pi sends
  `true` on ordinary turns (you keep reasoning) and `false` on requests it is not thinking on for — which is what the guard's
  summarization call is. If you want that model to never reason, pass `--chat-thinking off` (writes a static `false`).
- Honours a different field → `python3 changes/apply_changes.py --targets "<p>/<m>" --thinking-format chat-template`,
  then put the key your template understands into that model's `compat.chatTemplateKwargs` (e.g. `{"thinking": false}`).
- Honours none of them → `--thinking-format none`: the config half is skipped, and the extension's
  remove-reasoning + split-and-cancel logic still stops the error.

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

`install.sh` notices this for you and prints a note when a target's window is much larger than the 128K these
defaults were measured on. The defaults stay safe (they compact early); to size them properly:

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
(`install.sh` already sizes them from the window — 256K gives `reserveTokens 47186 / keepRecentTokens 40632`. `plan_for_window.py` prints the alternatives, e.g. the bounded-transcript policy `24576 / 87568`; details in `verify/out/sizing-plan.md`.)

### 6d Non-Qwen models

`install.sh` suggests the format from the model name (`qwen*` → `qwen-chat-template`, `deepseek*` → `deepseek`,
`glm*` → `zai`, other self-hosted → `chat-template`) and skips the change for known cloud APIs. The suggestion is a
starting point, not a measurement — confirm with §6b, and override with
`--thinking-format <value|none>` per run.

---

### 6d That GPU host now serves a different model

A provider entry describes a model, not a machine: when the host starts serving something else, the `id`, the window
and the `compaction.modelOverrides` key all go stale at once. The extension itself is model-agnostic (it reads the
model at runtime), so only config needs attention:

```bash
bash verify/selfcheck.sh                    # flags "this model id is NOT in the server's /v1/models list"
                                            # and "server advertises <bigger> > declared …"
curl -s http://<host>:<port>/v1/models | grep '"id"'    # the ids the server really serves
# fix id / contextWindow in models.json, then:
bash install.sh --all-at-risk               # re-derives reserve/keep from what the server advertises now
python3 changes/apply_changes.py --prune-stale          # drop overrides for models that no longer exist
```

`--prune-stale` prints every entry it removes, backs up `settings.json` first, and is never run by default.

## 7. Uninstall / roll back

```bash
cd <your-checkout>
python3 changes/revert_changes.py                      # restores models.json + settings.json from the backup
rm ~/.pi/agent/extensions/compaction-guard.ts          # the extension is never deleted automatically (safer)
```

(If your Pi config lives elsewhere: `PI_AGENT_DIR=/srv/pi/.pi/agent python3 changes/revert_changes.py`.)
Then `/reload`. Your untouched originals live in `changes/backup/<timestamp>/` forever.

---

## 8. Exactly what changes on your machine

Changed (only these):

1. `~/.pi/agent/models.json`: adds `compat.thinkingFormat` on **the model(s) you targeted** (with no arguments: your
   settings default model; with `--all-at-risk`: every reasoning model)
2. `~/.pi/agent/settings.json`: adds `compaction.modelOverrides["<provider>/<model>"] = {reserveTokens, keepRecentTokens}`
   for those same targets, sized from each model's own window (`verify/sizing.py`; `--reserve`/`--keep` to override)
3. New file: `~/.pi/agent/extensions/compaction-guard.ts` (one file, works on every model; restrict it with
   `PI_COMPACTION_GUARD_ONLY` if you want)

Not changed: API keys, default provider/model, `maxTokens` / `contextWindow` (unless you run §6c yourself), models you
did not target, and **not one line of Pi's own code**.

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
| `install.sh` | one-shot installer (idempotent); `--all-at-risk` / `--targets` / `--provider` |
| `extension/compaction-guard.ts` | the guard extension — the part that actually stops the error |
| `changes/apply_changes.py` | idempotent config writer (`--auto` / `--all-at-risk` / `--targets` / `--thinking-format` / `--reserve` / `--keep`) |
| `changes/revert_changes.py` | rollback |
| `changes/backup/` | created at install time: your originals (contains your API key — keep it private) |
| `verify/selfcheck.sh` | read-only environment report (models, config, Pi internals, extension conflicts); paste it when asking for help |
| `verify/targets.py` | lists every provider/model on this machine and says which ones need the fix |
| `verify/fixtures/models.json` | offline example config used to generate the samples above |
| `verify/probe_gateway.sh` | which "disable thinking" parameter your gateway honours |
| `verify/e2e_compaction.sh` | isolated before/after experiment in a real Pi session |
| `verify/summarize_matrix.mjs`, `verify/extension_handler_test.mjs`, `verify/pi_paths.mjs` | 2×2 matrix, handler unit tests, path resolution |
| `verify/plan_for_window.py` | computes sizing for 128K / 256K / 512K |
| `verify/out/*.md` | raw output of the experiments above: `targets-sample*.md` from the offline fixture, `e2e-live-strata.md` from a real llama.cpp-style gateway (256K, Pi 1.7.0) — the before/after transcript and the gateway's thinking-parameter matrix |
