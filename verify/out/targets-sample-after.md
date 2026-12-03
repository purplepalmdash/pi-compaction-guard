# same fixture, after: PI_AGENT_DIR=<copy of verify/fixtures> bash install.sh --all-at-risk
# (reserveTokens/keepRecentTokens are derived per model from its own window — verify/sizing.py)
agent dir: verify/fixtures  (after installing)
default model (settings.json): lan-ollama/qwen3:14b
providers on this machine: 3  models: 4

TARGET                                       reaso          window  maxTok thinkingFormat      override               verdict
-----------------------------------------------------------------------------------------------------------------------------
cloud-gateway/reasoner-pro                   True         200000/-   16384 chat-template       {"reserveTokens": 36000, "keepRecentTokens": 31000} config set  
                                                                                                                        → pi will not be asked to think for this model; the guard extension still forces thinking off and recovers oversized summaries
lan-ollama/qwen3:14b                         True          40960/-    8192 qwen-chat-template  {"reserveTokens": 12000, "keepRecentTokens": 12000} config set *
                                                                                                                        → pi will not be asked to think for this model; the guard extension still forces thinking off and recovers oversized summaries
lan-ollama/nomic-embed-text                  False          2048/-     512 -                   -                      not affected  
                                                                                                                        → non-reasoning model: pi does not ask it to think in summaries
lan-vllm/DeepSeek-R1-Q4                      True         163840/-   32768 deepseek            {"reserveTokens": 29491, "keepRecentTokens": 25395} config set  
                                                                                                                        → pi will not be asked to think for this model; the guard extension still forces thinking off and recovers oversized summaries

* = your settings default.
needing config: 0   config set: 3   guard extension: installed (agent dir extensions/compaction-guard.ts)
next: nothing to install - every reasoning model here is already patched. Proof it holds on your server: PROVIDER=<p> MODEL=<m> bash verify/e2e_compaction.sh
