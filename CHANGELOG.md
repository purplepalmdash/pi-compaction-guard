# Changelog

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
