#!/usr/bin/env python3
"""Plan Pi compaction numbers for a different contextWindow (128K / 256K / 512K).

Reads the live gateway's advertised limits, the current ~/.pi/agent config, and prints the
exact settings.json block + extension env to use. Nothing is written unless --apply is given.

  python3 verify/plan_for_window.py                 # table for 128K/256K/512K (read-only)
  python3 verify/plan_for_window.py --measure       # time one 4k-token prefill on this gateway first
  python3 verify/plan_for_window.py --apply 262144  # write models.json + settings.json (takes a backup)
  python3 verify/plan_for_window.py --out verify/out/sizing-plan.md   # also save the table to a file
"""
import argparse, datetime, json, math, os, shutil, subprocess, sys, time, urllib.request

class _Tee:
    def __init__(self, *fos): self.fos = fos
    def write(self, s):
        for f in self.fos: f.write(s)
    def flush(self):
        for f in self.fos: f.flush()

if "--out" in sys.argv:
    _i = sys.argv.index("--out")
    _path = sys.argv[_i + 1] if _i + 1 < len(sys.argv) and not sys.argv[_i + 1].startswith("--") else         os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "sizing-plan.md")
    os.makedirs(os.path.dirname(_path) or ".", exist_ok=True)
    sys.stdout = _Tee(sys.__stdout__, open(_path, "w"))
    sys.argv.pop(_i + 1) if _path != sys.argv[_i + 1] or True else None
    sys.argv.pop(_i)

AGENT = os.environ.get("PI_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
PROVIDER = os.environ.get("PROVIDER", "arcb60")
MODEL = os.environ.get("MODEL", "")      # empty = first model of that provider


def pick_model(cfg):
    ms = cfg.get("models") or []
    return next((x for x in ms if x.get("id") == MODEL), ms[0] if ms else {})
PREFILL_TOK_S = 1270          # measured on this gateway (verify/out/gateway-probe.md)
MAX_CALLS = 12              # PI_COMPACTION_GUARD_MAX_CALLS default
MAX_DEPTH = 3             # PI_COMPACTION_GUARD_MAX_DEPTH default
DEFAULT_CEILING = 96000       # PI_COMPACTION_GUARD_MAX_INPUT_TOKENS default


def gateway_limits():
    cfg = json.load(open(f"{AGENT}/models.json"))["providers"][PROVIDER]
    m = pick_model(cfg)
    req = urllib.request.Request(cfg["baseUrl"].rstrip("/") + "/models",
                                 headers={"Authorization": f"Bearer {cfg['apiKey']}"})
    body = json.load(urllib.request.urlopen(req, timeout=30))
    entry = next((x for x in body.get("data", []) if x.get("id") == m["id"]), {})
    limit = entry.get("limit") or {}
    return {
        "model": m["id"],
        "api": m.get("api"),
        "reasoning": m.get("reasoning"),
        "declared_window": m.get("contextWindow"),
        "declared_max_tokens": m.get("maxTokens"),
        "compat": {**(cfg.get("compat") or {}), **(m.get("compat") or {})},
        "server_context": limit.get("context") or entry.get("context_length") or (entry.get("meta") or {}).get("n_ctx"),
        "server_output": limit.get("output") or entry.get("max_model_len"),
    }


def measure_prefill():
    cfg = json.load(open(f"{AGENT}/models.json"))["providers"][PROVIDER]
    m = pick_model(cfg)
    payload = json.dumps({
        "model": m["id"], "max_completion_tokens": 1, "chat_template_kwargs": {"enable_thinking": False},
        "messages": [{"role": "user", "content": "x " * 16000 + "\nSay OK"}],
    }).encode()
    req = urllib.request.Request(cfg["baseUrl"].rstrip("/") + "/chat/completions", data=payload,
                                 headers={"Authorization": f"Bearer {cfg['apiKey']}", "Content-Type": "application/json"})
    t0 = time.time()
    body = json.load(urllib.request.urlopen(req, timeout=300))
    dt = time.time() - t0
    pt = body.get("usage", {}).get("prompt_tokens", 0)
    return round(pt / max(dt, 0.001))


def plan(window, max_tokens, prefills):
    reserve = min(max(round(1.5 * max_tokens), 8192), int(0.35 * window))
    rows = []
    for policy, keep, ceiling in (
        # (A) use the big window: keep a long verbatim tail, let the guard trim the middle
        ("A 用满窗口", min(max(round(window / 6), 12000), int(0.2 * window)), DEFAULT_CEILING),
        # (B) bounded compaction: transcript stays at the ceiling, so one summary prefill stays fast
        ("B 限额压缩", max(12000, window - reserve - DEFAULT_CEILING), DEFAULT_CEILING),
    ):
        trigger = window - reserve
        transcript_raw = trigger - keep
        summarized = min(transcript_raw, ceiling)
        rows.append({
            "policy": policy, "reserveTokens": reserve, "keepRecentTokens": keep,
            "trigger_at": trigger, "transcript_raw": transcript_raw,
            "trimmed_by_guard": transcript_raw - summarized,
            "summary_prefill_s": round(summarized / prefills),
            "context_after_compaction": keep + 1500,
            "MAX_INPUT_TOKENS": ceiling,
            # halves are retried recursively: depth/calls must cover transcript/ceiling
            "needed_depth": max(0, math.ceil(math.log2(max(1.0, transcript_raw / ceiling)))),
            "MAX_DEPTH": max(MAX_DEPTH, math.ceil(math.log2(max(1.0, transcript_raw / ceiling))) + 1),
            "MAX_CALLS": max(MAX_CALLS, 2 ** (math.ceil(math.log2(max(1.0, transcript_raw / ceiling))) + 1) - 1),
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", type=int, default=0, help="apply plans for this contextWindow")
    ap.add_argument("--measure", action="store_true", help="measure prefill tok/s first")
    a = ap.parse_args()

    lim = gateway_limits()
    prefills = measure_prefill() if a.measure else PREFILL_TOK_S
    print("# Compaction sizing plan")
    print(f"- gateway model: {lim['model']}  api={lim['api']}  reasoning={lim['reasoning']}")
    print(f"- server advertises: context={lim['server_context']}  output={lim['server_output']}")
    print(f"- models.json declares: contextWindow={lim['declared_window']}  maxTokens={lim['declared_max_tokens']}")
    print(f"- compat in effect: {json.dumps(lim['compat'])}")
    print(f"- prefill used for estimates: {prefills} tok/s" + ("" if a.measure else "  (measured earlier; --measure to re-time)"))
    if lim["server_context"] and lim["declared_window"] and lim["declared_window"] > lim["server_context"]:
        print(f"- WARNING: models.json contextWindow {lim['declared_window']} > server {lim['server_context']} → 请求会溢出，必须先让网关按更大的 n_ctx 重启")
    print()
    for window in ([a.apply] if a.apply else [131072, 262144, 524288]):
        note = "  (server limit!)" if lim["server_context"] and window > lim["server_context"] else ""
        print(f"## contextWindow = {window}{note}")
        if lim["server_context"] and window > lim["server_context"]:
            print(f"   服务端目前只有 {lim['server_context']}；要 {window} 必须先在服务端扩 n_ctx（KV 显存约 x{window // lim['server_context']}）\n")
        for r in plan(window, lim["declared_max_tokens"] or 16384, prefills):
            print(f"### policy {r['policy']}")
            print("```jsonc")
            print('// ~/.pi/agent/settings.json -> compaction.modelOverrides["%s/%s"]' % (PROVIDER, lim["model"]))
            print('{ "reserveTokens": %d, "keepRecentTokens": %d }' % (r["reserveTokens"], r["keepRecentTokens"]))
            print("```")
            print(f"  自动压缩触发点 = {r['trigger_at']}（窗口的 {r['trigger_at'] / window * 100:.0f}%）")
            print(f"  待摘要 transcript = {r['transcript_raw']}" + (f" → 超过输入上限，需分半 {r['needed_depth']} 层" if r["trimmed_by_guard"] else "（一次即可）"))
            print(f"  一次摘要请求 prefill ≈ {r['summary_prefill_s']} s")
            print(f"  压缩后立即可用上下文 ≈ keep + 摘要 ≈ {r['context_after_compaction']}")
            print(f"```sh")
            print(f"export PI_COMPACTION_GUARD_MAX_INPUT_TOKENS={r['MAX_INPUT_TOKENS']}")
            print(f"export PI_COMPACTION_GUARD_MAX_DEPTH={r['MAX_DEPTH']}")
            print(f"export PI_COMPACTION_GUARD_MAX_CALLS={r['MAX_CALLS']}")
            print("```")
            if r["MAX_INPUT_TOKENS"] < r["transcript_raw"]:
                print(f"  ⚠ transcript 超过输入上限：摘要会先分半重试（{r['needed_depth']} 层 / 最多 {r['MAX_CALLS']} 次调用）。"
                      f"MAX_DEPTH/MAX_CALLS 若小于这个数，这次压缩会被取消（保留原上下文，不写清单）。")
            print()
        print(f"同时需要（与窗口大小无关，换模型/换网关时要重新确认）：")
        print(f'  models.json: "contextWindow": {window}' + ("" if not lim["server_context"] or window <= lim["server_context"] else "  ← 只有服务端扩了 n_ctx 才能写"))
        print(f'  models.json: "compat": {{ "thinkingFormat": "qwen-chat-template" }}（若新模型仍走同一 llama.cpp 网关；换网关需重新 probe）')
        print()

    if a.apply:
        if lim["server_context"] and a.apply > lim["server_context"]:
            print(f"refusing to apply: server advertises only {lim['server_context']}")
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "changes", "backup", stamp)
        os.makedirs(bdir, exist_ok=True)
        for n in ("models.json", "settings.json"):
            shutil.copy2(f"{AGENT}/{n}", f"{bdir}/{n}")
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "changes", "backup", "LATEST"), "w") as f:
            f.write(stamp)
        row = plan(a.apply, lim["declared_max_tokens"] or 16384, prefills)[1]  # policy B by default
        mj = json.load(open(f"{AGENT}/models.json"))
        for m in mj["providers"][PROVIDER]["models"]:
            if m["id"] == lim["model"]:
                m["contextWindow"] = a.apply
                m.setdefault("compat", {})["thinkingFormat"] = "qwen-chat-template"
        json.dump(mj, open(f"{AGENT}/models.json", "w"), indent=2)
        sj = json.load(open(f"{AGENT}/settings.json"))
        sj.setdefault("compaction", {}).setdefault("modelOverrides", {})[f"{PROVIDER}/{lim['model']}"] = {
            "reserveTokens": row["reserveTokens"], "keepRecentTokens": row["keepRecentTokens"]}
        json.dump(sj, open(f"{AGENT}/settings.json", "w"), indent=2)
        print(f"applied policy B for {a.apply}; backup at changes/backup/{stamp}/ (revert: python3 changes/revert_changes.py {stamp})")


if __name__ == "__main__":
    main()
