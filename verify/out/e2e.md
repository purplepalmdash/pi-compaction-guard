
########## RUN A: pi default compaction (PI_COMPACTION_GUARD=0)
COMPACT_FAILED reason=threshold aborted=false fromExtension=false error=Auto-compaction failed: Turn prefix summarization failed: generation hit the token cap and the summary is incomplete
COMPACT_OK reason=overflow fromExtension=false summaryChars=445
COMPACT_FAILED reason=overflow aborted=false fromExtension=false error=Truncated response recovery failed after one compact-and-retry attempt.
--- compaction entries written:
   COMPACTION ok: tokensBefore=28404 fromHook=False summaryChars=445 guardSteps=-

########## RUN B: compaction-guard active (PI_COMPACTION_GUARD=1)
COMPACT_OK reason=threshold fromExtension=true summaryChars=610
COMPACT_OK reason=threshold fromExtension=true summaryChars=676
COMPACT_OK reason=threshold fromExtension=true summaryChars=1166
COMPACT_OK reason=threshold fromExtension=true summaryChars=1274
--- compaction entries written:
   COMPACTION ok: tokensBefore=15783 fromHook=True summaryChars=610 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=14082 fromHook=True summaryChars=676 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=6590 fromHook=True summaryChars=1166 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=6200 fromHook=True summaryChars=1274 guardSteps=['pi-default+thinking-off']
