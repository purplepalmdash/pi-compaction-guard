# E2E on a real llama.cpp-style gateway (host `bread`, 2026-12-03)

`PROVIDER=strata MODEL=swift-1.5-iq3_xxs PI_COMPACTION_GUARD_VERBOSE=1 bash verify/e2e_compaction.sh`

Target server: `http://10.171.172.146:8080/v1`, model `swift-1.5-iq3_xxs`, real window 262144
(confirmed via `/v1/models`). The script copies `models.json` into a throwaway agent dir and shrinks
that copy to `contextWindow=24000 maxTokens=200` so the token cap is reached in a couple of minutes;
the live config is not touched. Pi 1.7.0, thinking level `high`.

## RUN A — pi's own compaction (`PI_COMPACTION_GUARD=0`)

```
COMPACT_OK      reason=threshold  fromExtension=false  summaryChars=402
COMPACT_FAILED  reason=threshold  aborted=false  error=Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete
COMPACT_FAILED  reason=overflow   aborted=false  error=Context overflow recovery failed: Summarization failed: generation hit the token cap and the summary is incomplete
```

The first line is the point: a small transcript still fits, so it "succeeds"; as soon as the transcript
grows, pi 1.7.0 discards the partial summary and the session keeps failing the same way — the exact
failure this repository exists to stop.

## RUN B — compaction-guard active (`PI_COMPACTION_GUARD=1`)

```json
{"version":2,"thinkingLevel":"off (forced)","outputTokens":1500,"inputBudgetTokens":14308,
 "calls":1,"splitMerge":false,"bodyThinkingFlag":"chat_template_kwargs",
 "attempts":[{"step":"pi-default+thinking-off","depth":0,"maxTokens":1500,"messages":1,"chars":83,
              "stopReason":"stop","output":169,"reasoning":0}]}
```

```
COMPACT_OK reason=threshold fromExtension=true summaryChars=504
COMPACTION ok: tokensBefore=28648 fromHook=True summaryChars=504 guardSteps=['pi-default+thinking-off']
```

One call, no split needed: removing `reasoning`/`reasoningEffort` from the summarization options (and
sending `chat_template_kwargs` with thinking off) is enough for a clean checkpoint on the first try.

## Gateway parameter matrix (`verify/probe_gateway.sh` against the same server)

| request | thinking | prompt tokens |
|---|---|---|
| default (no thinking params) | ON | 54 |
| `chat_template_kwargs: {enable_thinking: false}` | **OFF** | 14 |
| `chat_template_kwargs: {enable_thinking: true}` | ON | 54 |
| top-level `enable_thinking: false` | ON (ignored) | 54 |
| `reasoning_effort: none` | OFF | 14 |
| unknown parameter | ON (ignored, request still 200) | 54 |

So `chat-template` + `chatTemplateKwargs` is the right container for this server; a top-level
`enable_thinking` does nothing. `install.sh` writes
`{"enable_thinking": {"$var": "thinking.enabled"}}`, which keeps thinking on for ordinary turns and off
for the summarization request (pi resolves `$var` per request; the guard drops the reasoning options).
