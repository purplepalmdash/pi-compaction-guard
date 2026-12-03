# generated from verify/fixtures (offline example config, RFC5737 addresses, no keys)
#   PI_AGENT_DIR=$PWD/verify/fixtures python3 verify/targets.py --no-probe  >  this file
agent dir: verify/fixtures  (before installing)
default model (settings.json): lan-ollama/qwen3:14b
providers on this machine: 3  models: 4

TARGET                                       reaso          window  maxTok thinkingFormat      override               verdict
-----------------------------------------------------------------------------------------------------------------------------
cloud-gateway/reasoner-pro                   True         200000/-   16384 openrouter          -                      PARTIAL  
                                                                                                                        → no compaction.modelOverrides
lan-ollama/qwen3:14b                         True          40960/-    8192 -                   -                      AT RISK *
                                                                                                                        → no compat.thinkingFormat (try 'qwen-chat-template'; confirm with verify/probe_gateway.sh); no compaction.modelOverrides
lan-ollama/nomic-embed-text                  False          2048/-     512 -                   -                      not affected  
                                                                                                                        → non-reasoning model: pi does not ask it to think in summaries
lan-vllm/DeepSeek-R1-Q4                      True         163840/-   32768 -                   -                      AT RISK  
                                                                                                                        → no compat.thinkingFormat (try 'deepseek'; confirm with verify/probe_gateway.sh); no compaction.modelOverrides

* = your settings default.
needing config: 3   config set: 0   guard extension: NOT installed (agent dir extensions/compaction-guard.ts)
install for exactly those:
  bash install.sh --targets 'cloud-gateway/reasoner-pro,lan-ollama/qwen3:14b,lan-vllm/DeepSeek-R1-Q4'
