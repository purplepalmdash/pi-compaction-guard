# Changelog

## 1.1.0 — 2026-12-03

Made the fix machine-agnostic: nothing is named `arcb60` any more, and Pi versions other than 1.7.0 are covered.

### Added
- `verify/targets.py` — scans **your** `models.json`: every provider/model with reasoning flag, declared vs server
  window, `thinkingFormat`, override state, and an `AT RISK / not affected` verdict (the trigger is simply
  `model.reasoning`, which is when pi asks the summary to think). `--at-risk --ids`, `--json`, `--no-probe`,
  `PI_AGENT_DIR`. Offline fixture `verify/fixtures/models.json` + sample output `verify/out/targets-sample.md`.
- `install.sh` / `changes/apply_changes.py` target selection: `--auto` (settings default, now the default),
  `--all-at-risk`, `--targets "p/m,p2/m2"`, `--reserve`, `--keep`; the recommended `compat.thinkingFormat` is
  suggested per model (`qwen*`/`deepseek*`/`glm*`/generic self-hosted) and skipped for known cloud APIs.
- Extension scoping and politeness:
  - `PI_COMPACTION_GUARD_ONLY="p/m,bareId"` guards only the models you name;
  - `PI_COMPACTION_GUARD_THINKING_OFF=none|chat_template_kwargs` (default auto): the body flag is **not** sent to
    known cloud APIs (OpenAI / Anthropic / Google / Groq / xAI / Mistral / OpenRouter);
  - if a server rejects `chat_template_kwargs` (400 "unrecognized argument"), the flag is dropped and the same step
    retried once — handler test case **F**;
  - guard diagnostics now record `bodyThinkingFlag`, and `splitMerge` means "split was used" (was: "more than one call").
- `verify/selfcheck.sh` prints, for *your* installation: the at-risk table, the target model facts, and a **pi-internals
  verdict** — whether `core/compaction/compaction.js` still contains the thinking-inheritance line and whether the
  extension APIs / `modelOverrides` / `thinkingFormat` are present.
- Handler test cases **F** (rejected body flag) and **G** (`PI_COMPACTION_GUARD_ONLY` scoping).
- `compat.chatTemplateKwargs` handling: pi serialises that record for `thinkingFormat: "chat-template"`, and with it
  empty it sends **nothing** — so `install.sh` now writes `chatTemplateKwargs: {enable_thinking: false}` alongside that
  format, and `verify/targets.py` reports such a model as `PARTIAL` ("inert setting") instead of `config set`.
- **`verify/sizing.py` — the budget is now derived from each model's own window** instead of one fixed 128K pair:
  `reserveTokens = clamp(0.180×window, 12000, 65536)`, `keepRecentTokens = clamp(0.155×window, 12000, 0.25×window)`
  → 40960: 12000/12000 · 131072: 23592/20316 (the measured 24000/20000) · 262144: 47186/40632 · 524288: 65536/81265.
  The window is the server's `/v1/models` answer when the gateway replies (so a declared
  512K that the server caps at 128K is sized from 128K), otherwise what `models.json` declares —
  printed as `(unconfirmed)` with a note naming the failing baseUrl; `--no-probe` /
  `PI_COMPACTION_GUARD_NO_PROBE=1` skips the probe. Values too big for the window are
  clamped with a `(clamped to window N)` note, `--reserve` / `--keep` override one side, `--sizing fixed` restores the
  measured 128K pair. It also prints the guard's `MAX_DEPTH` / `MAX_CALLS` when a window needs more splitting than
  the shipped defaults (≈1M and up).
- `verify/targets.py` previews the numbers in the AT RISK note (`install.sh would size it
  reserveTokens … keepRecentTokens … (window N from server|models.json)`), so the sizing can be reviewed
  before anything is written.
- Guidance so a first-time user is never left guessing what to type: `bash install.sh --help` (all flags) and
  `bash install.sh --list` (this machine's models + one copy-paste command per model). `verify/targets.py` and
  therefore `verify/selfcheck.sh` now end with a `next:` block listing one `install.sh --targets '<p>/<m>'` command
  per pending model with the numbers it would write, plus the `/reload` and re-check steps; `--commands` prints just
  the commands. `verify/selfcheck.sh` closes with a `what to run next` section (and a `probe_gateway.sh` hint when a
  window was taken from `models.json` instead of the server).
- The table now separates "the gateway never answered" from "the gateway answered but does not serve this id":
  rows carry `this model id is NOT in the server's /v1/models list …` (a wrong `id` in models.json — pi would get
  model-not-found, and that model's window can never be verified) vs `gateway did not answer /v1/models (…)`.
  The `next:` block lists a `PROVIDER=… MODEL=… bash verify/probe_gateway.sh` line for each model whose window the
  server did not confirm, instead of selfcheck pointing at its own target.
- `compat.chatTemplateKwargs` default is now `{enable_thinking: {$var: thinking.enabled}}`, not a static `false`.
  Pi resolves `$var` per request (`resolveChatTemplateKwargValue`), so ordinary turns keep thinking and the
  summarization call — where the guard removes `reasoning`/`reasoningEffort` — goes out with `enable_thinking: false`.
  A static `false` would have switched reasoning off for the whole model. `--chat-thinking off` writes the static form.
- **A GPU host that starts serving a different model** no longer leaves debris or a blind spot: the table flags
  `this model id is NOT in the server's /v1/models list`, `server advertises <bigger> > declared …` (re-run
  `install.sh`, it re-sizes from the server), and lists `stale compaction.modelOverrides` for keys that are gone from
  `models.json`, with `python3 changes/apply_changes.py --prune-stale` to drop them (explicit flag, backed up).
- `--all-at-risk` now means "every reasoning model": the flag picks the target set and the idempotency check decides
  no-ops, so re-running it with `--reserve` / `--keep` re-sizes models that are already patched.

### Changed
- `verify/e2e_compaction.sh` works against any reasoning model (`PROVIDER=… MODEL=…`, otherwise your settings
  default); refuses non-reasoning models instead of printing a confusing pass.
- `PI_AGENT_DIR` honoured by `install.sh`, `changes/apply_changes.py`, `changes/revert_changes.py`,
  `verify/selfcheck.sh`, `verify/targets.py`, `verify/plan_for_window.py`, `verify/e2e_compaction.sh`,
  `verify/summarize_matrix.mjs`, `verify/extension_handler_test.mjs`.
- Guides (`docs/guide-en.md`, `docs/guide-zh-CN.md`) and both READMEs rewritten around the scanner: install output,
  self-check output, troubleshooting rows, §6a (no renaming needed) and §6d (per-model format suggestion).
- Verified against the published packages: the thinking-inheritance line and every API this extension uses are
  identical in **pi 1.3.0 – 1.7.0**; the upstream fix (pi#11207 proposal 1) is still unreleased.


## 1.0.0 — 2026-12-03

First public form of the fix for Pi auto-compaction failures on reasoning models behind a
self-hosted gateway (measured on Pi 1.7.0, `arcb60 / qwen3.8-flash-next-iq3_s`).

### Added
- `extension/compaction-guard.ts` — guard extension:
  - forces `thinkingLevel: "off"` for summarisation, plus a body-level second lock
    (`chat_template_kwargs.enable_thinking: false`) for gateways that need it;
  - bounded split-and-merge recovery (`left` / `right` → merge → re-summarise; default depth 3, 12 calls);
  - **cancels** the compaction rather than writing an incomplete checkpoint, and records a durable
    `compaction-guard-diagnostic` entry outside the model context;
  - keeps the latest user request verbatim in every checkpoint (goal drift protection);
  - correct `<read-files>` / `<modified-files>` sections (Pi's `preparation.fileOps` is
    `{ read, written, edited }` sets, not arrays).
- `install.sh`, `changes/apply_changes.py` (`--provider` / `--model-id` / `--thinking-format`,
  env overrides), `changes/revert_changes.py`, automatic timestamped backups.
- `verify/selfcheck.sh` — read-only environment report (versions, config state, compaction-extension
  conflicts, real server context window).
- `verify/e2e_compaction.sh` (isolated real-Pi A/B), `verify/summarize_matrix.mjs` (2×2 matrix),
  `verify/extension_handler_test.mjs` (handler tests against live gateway + stubs),
  `verify/probe_gateway.sh`, `verify/plan_for_window.py` (128K/256K/512K sizing, refuses values the
  server does not advertise), `verify/pi_paths.mjs` (locates the Pi install on any machine).
- Docs: `README.md` (EN), `README.zh-CN.md`, `docs/guide-en.md` / `.pdf`,
  `docs/guide-zh-CN.md` / `.pdf`, `docs/illustrated-zh-CN.pdf`, `docs/solution.md`,
  `docs/upstream-issue-11207.md`; generators `make_docs_pdf.sh`, `make_kit.sh`.

### Decisions
- Partial/truncated summaries are never written (upstream pi#11207 proposal 2 is *not planned*, so the
  fallback lives on the client side, but as cancel-not-degrade).
- Scope is per model via `compaction.modelOverrides`; nothing global is changed.
- Not compatible with a second `session_before_compact` owner (e.g. `pi-safe-compact`): Pi keeps the
  last handler result, so both would summarise twice per compaction.
