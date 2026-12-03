agent dir: verify/fixtures  (before installing)
default model (settings.json): lan-ollama/qwen3:14b
providers on this machine: 3  models: 4

TARGET                                       reaso          window  maxTok thinkingFormat      override               verdict
-----------------------------------------------------------------------------------------------------------------------------
cloud-gateway/reasoner-pro                   True         200000/-   16384 openrouter          -                      PARTIAL  
                                                                                                                        → no compaction.modelOverrides — install.sh would size it reserveTokens 36000 keepRecentTokens 31000 (window 200000 from models.json)
lan-ollama/qwen3:14b                         True          40960/-    8192 -                   -                      AT RISK *
                                                                                                                        → no compat.thinkingFormat (try 'qwen-chat-template'; confirm with verify/probe_gateway.sh); no compaction.modelOverrides — install.sh would size it reserveTokens 12000 keepRecentTokens 12000 (window 40960 from models.json)
lan-ollama/nomic-embed-text                  False          2048/-     512 -                   -                      not affected  
                                                                                                                        → non-reasoning model: pi does not ask it to think in summaries
lan-vllm/DeepSeek-R1-Q4                      True         163840/-   32768 -                   -                      AT RISK  
                                                                                                                        → no compat.thinkingFormat (try 'deepseek'; confirm with verify/probe_gateway.sh); no compaction.modelOverrides — install.sh would size it reserveTokens 29491 keepRecentTokens 25395 (window 163840 from models.json)

* = your settings default.
needing config: 3   config set: 0   guard extension: NOT installed (agent dir extensions/compaction-guard.ts)

next: copy one of these (each line patches ONE model, numbers derived from that model's own window):
  bash install.sh --targets 'cloud-gateway/reasoner-pro'   # window 200000 (models.json) -> reserve 36000 keep 31000, thinkingFormat 'chat-template'
  bash install.sh --targets 'lan-ollama/qwen3:14b'         # window 40960 (models.json) -> reserve 12000 keep 12000, thinkingFormat 'qwen-chat-template'
  bash install.sh --targets 'lan-vllm/DeepSeek-R1-Q4'      # window 163840 (models.json) -> reserve 29491 keep 25395, thinkingFormat 'deepseek'
  all of them at once:  bash install.sh --targets 'cloud-gateway/reasoner-pro,lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4'
  (or: bash install.sh --all-at-risk)
  then: /reload in every running pi session, and re-run: bash verify/selfcheck.sh
  confirm a window the server did not report:
    PROVIDER=cloud-gateway MODEL=reasoner-pro bash verify/probe_gateway.sh
    PROVIDER=lan-ollama MODEL=qwen3:14b bash verify/probe_gateway.sh
    PROVIDER=lan-vllm MODEL=DeepSeek-R1-Q4 bash verify/probe_gateway.sh
