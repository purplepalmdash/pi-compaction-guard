model=qwen3.8-flash-next-iq3_s forced maxTokens=1500 contextWindow=131072

thinkingFormat=(none, today) thinkingLevel=medium
   -> OK (summary 3255 chars, output 1259 tok, of which reasoning 436 tok)
thinkingFormat=(none, today) thinkingLevel=off
   -> FAILED: Summarization failed: generation hit the token cap and the summary is incomplete
thinkingFormat=qwen-chat-template thinkingLevel=medium
   -> FAILED: Summarization failed: generation hit the token cap and the summary is incomplete
thinkingFormat=qwen-chat-template thinkingLevel=off
   -> OK (summary 2171 chars, output 499 tok, of which reasoning 0 tok)
