### default (no thinking params)
  thinking  : ON
  reasoning_tokens: 30
  prompt_tokens   : 54
### chat_template_kwargs enable_thinking=false
  thinking  : OFF
  reasoning_tokens: 0
  prompt_tokens   : 14
### chat_template_kwargs enable_thinking=true
  thinking  : ON
  reasoning_tokens: 26
  prompt_tokens   : 54
### top-level enable_thinking=false
  thinking  : ON
  reasoning_tokens: 26
  prompt_tokens   : 54
### reasoning_effort=none
  thinking  : OFF
  reasoning_tokens: 0
  prompt_tokens   : 14
### unknown parameter (must be ignored)
  thinking  : ON
  reasoning_tokens: 19
  prompt_tokens   : 54
### thinking on, no budget cap
  thinking: ON | reasoning_tokens: 56 | completion_tokens: 109 | content_chars: 267
### chat_template_kwargs thinking_budget=80
  thinking: ON | reasoning_tokens: 98 | completion_tokens: 163 | content_chars: 354
### top-level thinking_token_budget=80
  thinking: ON | reasoning_tokens: 63 | completion_tokens: 104 | content_chars: 219
### top-level thinking_budget=80
  thinking: ON | reasoning_tokens: 49 | completion_tokens: 95 | content_chars: 230
