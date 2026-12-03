
=== A: live gateway, compat WITHOUT thinkingFormat, maxTokens=1200 (expect 1 clean step, thinking off)
   notify: compaction-guard: checkpoint written (1503 chars, 1 call, thinking off)
   -> usage from summary calls: {"input":5012,"output":345,"cacheRead":0,"cacheWrite":0,"reasoning":0,"totalTokens":5357,"cost":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0,"total":0,"totalFromProvider":false}}
   -> firstKeptEntryId=kept-entry-1 tokensBefore=42000
   -> summary 1503 chars; sections: Goal..CriticalContext present
   -> verbatimUserRequestChars=87 splitMerge=false
   -> file lists: read=2 modified=1
   -> attempts: pi-default+thinking-off[maxTok=1200,stop=stop,out=345,reasoning=0]
   -> thinking param sent to provider: reasoning=[null] chat_template_kwargs=[{"enable_thinking":false}]
   -> summary head: ## Goal Make auto-compaction resilient for the `arcb60` model by patching multiple compaction modules (`part0.ts` through `part11.ts`) while ensuring behavior r

=== B: stub that always hits the cap (expect cancel + diagnostic, no checkpoint)
   notify: compaction-guard: summarizing in 2 parts (18 + 18 messages, depth 1)
   notify: compaction-guard: summarizing in 2 parts (9 + 9 messages, depth 2)
   notify: compaction-guard: summarizing in 2 parts (6 + 3 messages, depth 3)
   notify: compaction-guard: summarizing in 2 parts (6 + 3 messages, depth 3)
   notify: compaction-guard: summarizing in 2 parts (9 + 9 messages, depth 2)
   notify: compaction-guard: summarizing in 2 parts (6 + 3 messages, depth 3)
   notify: compaction-guard: Summarization failed: generation hit the token cap and the summary is incomplete Original context retained; no partial checkpoint was written.
   -> appended compaction-guard-diagnostic: outcome=failed calls=12 msg="Summarization failed: generation hit the token cap and the summary is incomplete"
      attempts: pi-default+thinking-off[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.left.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.left.right[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.right[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.right.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.left.right.right[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.right[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.right.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.right.left.left[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete] pi-default+thinking-off.right.left.right[stop=-,Summarization failed: generation hit the token cap and the summary is incomplete]
   -> RESULT: { cancel: true }  (original context retained, no checkpoint written)

=== D: stub length-stops requests over 12k chars (expect split/merge checkpoint)
   notify: compaction-guard: summarizing in 2 parts (18 + 18 messages, depth 1)
   notify: compaction-guard: summarizing in 2 parts (9 + 9 messages, depth 2)
   notify: compaction-guard: summarizing in 2 parts (9 + 9 messages, depth 2)
   notify: compaction-guard: checkpoint written (479 chars, 10 calls, thinking off)
   -> usage from summary calls: {"input":700,"output":2800,"reasoning":0,"cacheRead":0,"cacheWrite":0}
   -> firstKeptEntryId=kept-entry-1 tokensBefore=42000
   -> summary 479 chars; sections: Goal..CriticalContext present
   -> verbatimUserRequestChars=87 splitMerge=true
   -> file lists: read=2 modified=1
   -> attempts: pi-default+thinking-off[maxTok=1200,stop=-,out=0,reasoning=0,Summarization failed: generation hit the token cap and the summary is incomplete]
              pi-default+thinking-off.left[maxTok=1200,stop=-,out=0,reasoning=0,Summarization failed: generation hit the token cap and the summary is incomplete]
              pi-default+thinking-off.left.left[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.left.right[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.left.merge[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.right[maxTok=1200,stop=-,out=0,reasoning=0,Summarization failed: generation hit the token cap and the summary is incomplete]
              pi-default+thinking-off.right.left[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.right.right[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.right.merge[maxTok=1200,stop=stop,out=400,reasoning=0]
              pi-default+thinking-off.merge[maxTok=1200,stop=stop,out=400,reasoning=0]
   -> thinking param sent to provider: reasoning=[null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null] chat_template_kwargs=[{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false},{"enable_thinking":false}]
   -> summary head: ## Goal Prove split/merge recovery. ## Constraints & Preferences - none ## Progress ### Done - [x] stub ### In Progress - [ ] merge ### Blocked - (none) ## Key 

=== E: stub provider error (expect exactly 1 call, then cancel — no split storm)
   notify: compaction-guard: Summarization failed: 401 unauthorized Original context retained; no partial checkpoint was written.
   -> appended compaction-guard-diagnostic: outcome=failed calls=1 msg="Summarization failed: 401 unauthorized"
      attempts: pi-default+thinking-off[stop=-,Summarization failed: 401 unauthorized]
   -> RESULT: { cancel: true }  (original context retained, no checkpoint written)
