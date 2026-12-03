
########## RUN A: pi default compaction (PI_COMPACTION_GUARD=0)
COMPACT_FAILED reason=threshold aborted=false fromExtension=false error=Auto-compaction failed: Turn prefix summarization failed: generation hit the token cap and the summary is incomplete
COMPACT_FAILED reason=threshold aborted=false fromExtension=false error=Auto-compaction failed: Turn prefix summarization failed: generation hit the token cap and the summary is incomplete
COMPACT_FAILED reason=overflow aborted=false fromExtension=false error=Context overflow recovery failed: Turn prefix summarization failed: generation hit the token cap and the summary is incomplete
--- compaction entries written:

########## RUN B: compaction-guard active (PI_COMPACTION_GUARD=1)
[compaction-guard] {"version":2,"thinkingLevel":"off (forced)","outputTokens":1500,"inputBudgetTokens":14308,"calls":1,"splitMerge":false,"verbatimUserRequestChars":0,"attempts":[{"step":"pi-default+thinking-off","depth":0,"maxTokens":1500,"messages":1,"chars":83,"stopReason":"stop","output":246,"reasoning":0}]}
COMPACT_OK reason=threshold fromExtension=true summaryChars=921
[compaction-guard] {"version":2,"thinkingLevel":"off (forced)","outputTokens":1500,"inputBudgetTokens":14308,"calls":1,"splitMerge":false,"verbatimUserRequestChars":0,"attempts":[{"step":"pi-default+thinking-off","depth":0,"maxTokens":1500,"messages":2,"chars":2117,"stopReason":"stop","output":222,"reasoning":0}]}
COMPACT_OK reason=threshold fromExtension=true summaryChars=903
[compaction-guard] {"version":2,"thinkingLevel":"off (forced)","outputTokens":1500,"inputBudgetTokens":14308,"calls":1,"splitMerge":false,"verbatimUserRequestChars":0,"attempts":[{"step":"pi-default+thinking-off","depth":0,"maxTokens":1500,"messages":2,"chars":2129,"stopReason":"stop","output":211,"reasoning":0}]}
COMPACT_OK reason=threshold fromExtension=true summaryChars=851
--- compaction entries written:
   COMPACTION ok: tokensBefore=15784 fromHook=True summaryChars=921 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=19855 fromHook=True summaryChars=903 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=8227 fromHook=True summaryChars=851 guardSteps=['pi-default+thinking-off']
EXIT=0
