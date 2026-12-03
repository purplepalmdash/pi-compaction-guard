
########## RUN A: pi default compaction (PI_COMPACTION_GUARD=0)
COMPACT_OK reason=threshold fromExtension=false summaryChars=353
COMPACT_FAILED reason=threshold aborted=false fromExtension=false error=Auto-compaction failed: Summarization failed: generation hit the token cap and the summary is incomplete
COMPACT_FAILED reason=overflow aborted=false fromExtension=false error=Context overflow recovery failed: Summarization failed: generation hit the token cap and the summary is incomplete
--- compaction entries written:
   COMPACTION ok: tokensBefore=15797 fromHook=False summaryChars=353 guardSteps=-

########## RUN B: compaction-guard active (PI_COMPACTION_GUARD=1)
COMPACT_OK reason=threshold fromExtension=true summaryChars=1038
COMPACT_OK reason=threshold fromExtension=true summaryChars=1902
--- compaction entries written:
   COMPACTION ok: tokensBefore=16037 fromHook=True summaryChars=1038 guardSteps=['pi-default+thinking-off']
   COMPACTION ok: tokensBefore=14137 fromHook=True summaryChars=1902 guardSteps=['pi-default+thinking-off']
EXIT=0
