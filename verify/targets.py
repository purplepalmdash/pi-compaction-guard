#!/usr/bin/env python3
"""verify/targets.py — which models on THIS machine need the compaction fix?

Read-only. Every model in ~/.pi/agent/models.json is listed with the facts that
matter for earendil-works/pi#11207 (pi asks the summary for reasoning whenever
`model.reasoning` is true and the session thinking level is not "off"):

    reasoning flag | declared window | server window | maxTokens | thinkingFormat | override

Nothing is named "arcb60" here: it reads whatever providers you actually have.
A provider's /v1/models is queried once (8s timeout, never sent any payload), and
failures are reported as "-" instead of aborting.

Usage
  python3 verify/targets.py                 # table + which ones are at risk
  python3 verify/targets.py --at-risk --ids # only "provider/model" lines, for piping
  python3 verify/targets.py --json          # machine-readable
  python3 verify/targets.py --no-probe      # skip /v1/models (fully offline)
  PI_AGENT_DIR=/path python3 verify/targets.py

Then install for exactly those models:
  python3 changes/apply_changes.py --targets "$(python3 verify/targets.py --at-risk --ids | paste -sd, -)"
"""
import json
import os
import re
import sys

import sizing as S  # noqa: E402  (verify/sizing.py — same directory)
import urllib.request

AGENT = os.environ.get("PI_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
MODELS = os.path.join(AGENT, "models.json")
SETTINGS = os.path.join(AGENT, "settings.json")

# pi's compat.thinkingFormat values that mean "this server takes a chat-template
# flag to turn thinking off". Only a guess until verify/probe_gateway.sh confirms.
FORMAT_HINTS = [
    (re.compile(r"qwen|qwq", re.I), "qwen-chat-template"),
    (re.compile(r"deepseek-?r1|deepseek", re.I), "deepseek"),
    (re.compile(r"glm[- ]?\d|chatglm|zhipu", re.I), "zai"),
    (re.compile(r"internlm|yi-|moonshot|kimi", re.I), "chat-template"),
]
CLOUD = re.compile(r"api\.openai\.com|azure\.openai|openai\.azure|api\.anthropic\.com|"
                   r"generativelanguage\.google\.com|api\.groq\.com|x\.ai|api\.mistral\.ai|"
                   r"openrouter\.ai", re.I)

probe_cache = {}


def probe(base_url, api_key):
    """Return {id: {context, output}} from /v1/models, or {} when unreachable."""
    key = (base_url or "").rstrip("/")
    if not key or key in probe_cache:
        return probe_cache[key]
    out = {}
    try:
        req = urllib.request.Request(key + "/models",
                                     headers={"Authorization": f"Bearer {api_key}"} if api_key else {})
        body = json.load(urllib.request.urlopen(req, timeout=8))
        for e in body.get("data", []) or []:
            lim = e.get("limit") or {}
            meta = e.get("meta") or {}
            out[e.get("id")] = {
                "context": lim.get("context") or e.get("context_length") or meta.get("n_ctx"),
                "output": lim.get("output") or e.get("max_model_len"),
            }
    except Exception as exc:                                   # noqa: BLE001
        out = {"_error": f"{type(exc).__name__}: {exc}"}
    probe_cache[key] = out
    return out


def thinking_format(model_id, provider, base_url):
    """Recommended compat.thinkingFormat for this model ('none' = skip that change)."""
    if CLOUD.search(base_url or "") or "anthropic" in (provider.get("api") or ""):
        return "none"
    for rx, fmt in FORMAT_HINTS:
        if rx.search(model_id or ""):
            return fmt
    return "chat-template"


def override_for(overrides, pname, mid):
    """pi looks compaction.modelOverrides up by "provider/modelId"; accept a provider
    wildcard or a bare model id too, so an existing override is never missed."""
    for k in (f"{pname}/{mid}", f"{pname}/*", mid):
        if k in overrides:
            return overrides[k] or {}, k
    return {}, None


def collect(do_probe=True):
    if not os.path.exists(MODELS):
        sys.exit(f"no models.json at {MODELS} (set PI_AGENT_DIR if pi lives elsewhere)")
    cfg = json.load(open(MODELS))
    settings = json.load(open(SETTINGS)) if os.path.exists(SETTINGS) else {}
    overrides = ((settings.get("compaction") or {}).get("modelOverrides") or {})
    rows = []
    for pname, prov in sorted((cfg.get("providers") or {}).items()):
        base = prov.get("baseUrl") or ""
        limits = probe(base, prov.get("apiKey")) if do_probe else {}
        for m in prov.get("models") or []:
            mid = m.get("id") or "?"
            key = f"{pname}/{mid}"
            srv = limits.get(mid) or {}
            probe_err = limits.get("_error")
            # None = we did not ask, or the server listed nothing: never claim the id is missing
            in_list = None if (probe_err or not limits) else (mid in limits)
            compat = {**(prov.get("compat") or {}), **(m.get("compat") or {})}
            rows.append({
                "target": key,
                "provider": pname,
                "model": mid,
                "api": m.get("api") or prov.get("api") or "",
                "baseUrl": base,
                "reasoning": bool(m.get("reasoning", prov.get("reasoning", False))),
                "contextWindow": m.get("contextWindow"),
                "maxTokens": m.get("maxTokens"),
                "serverContext": srv.get("context"),
                "serverOutput": srv.get("output"),
                "probeError": probe_err,
                "idInServerList": in_list,
                "thinkingFormat": compat.get("thinkingFormat"),
                "chatTemplateKwargs": compat.get("chatTemplateKwargs") or {},
                "suggestFormat": thinking_format(mid, prov, base),
                "modelOverride": override_for(overrides, pname, mid)[0],
                "modelOverrideKey": override_for(overrides, pname, mid)[1],
                "isDefault": (pname == settings.get("defaultProvider")
                              and mid == settings.get("defaultModel")),
            })
    return rows, settings, {k: v.get("_error") for k, v in probe_cache.items() if isinstance(v, dict) and v.get("_error")}


def format_ok(r):
    """Does this model's compat.thinkingFormat actually change what goes over the wire?

    pi's "chat-template" format serialises compat.chatTemplateKwargs; with that record empty
    (or missing) pi omits chat_template_kwargs entirely, so the setting is inert."""
    fmt = r["thinkingFormat"]
    if not fmt:
        return False
    if fmt == "chat-template" and not r.get("chatTemplateKwargs"):
        return False
    return True


def needs_config(r):
    """A reasoning model whose config changes (compat.thinkingFormat + compaction.modelOverrides)
    are not both in place yet."""
    return bool(r["reasoning"]) and (not format_ok(r) or not r["modelOverride"])


def verdict(r):
    """State of one model on this machine.

    not affected  pi never asks it to reason while summarizing (model.reasoning is false)
    AT RISK       reasoning model, neither config change present -> compaction can hit the token cap
    PARTIAL       one of the two config changes present
    config set    both present: pi stops asking for thinking and Pi budgets the summary itself
                  (the guard extension still adds the split/cancel safety net)
    """
    if not r["reasoning"]:
        return "not affected", "non-reasoning model: pi does not ask it to think in summaries"
    notes = []
    if not r["thinkingFormat"]:
        notes.append(f"no compat.thinkingFormat (try {r['suggestFormat']!r}; confirm with verify/probe_gateway.sh)")
    elif not format_ok(r):
        notes.append("compat.thinkingFormat=\"chat-template\" but compat.chatTemplateKwargs is empty — "
                     "pi sends nothing; add e.g. \"chatTemplateKwargs\": {\"enable_thinking\": false} "
                     "or use the format your probe showed")
    if not r["modelOverride"]:
        w, src = S.window_for(r)
        ov = S.auto(w, r.get("maxTokens"))
        notes.append(f"no compaction.modelOverrides — install.sh would size it "
                     f"reserveTokens {ov['reserveTokens']} keepRecentTokens {ov['keepRecentTokens']} "
                     f"(window {w} from {src})")
    if r.get("idInServerList") is False:
        notes.append("this model id is NOT in the server's /v1/models list — the id in models.json likely "
                     "differs from what the server serves (list them: curl -s <baseUrl>/v1/models); "
                     "pi would get model-not-found when it calls this one, and the window stays unverified")
    elif r.get("probeError") and not r["serverContext"]:
        notes.append(f"gateway did not answer /v1/models ({str(r['probeError'])[:60]}) — window taken from models.json")
    if r["serverContext"] and r["contextWindow"] and int(r["serverContext"]) < int(r["contextWindow"]):
        notes.append(f"declared window {r['contextWindow']} > server {r['serverContext']} — lower it or fix models.json")
    if r["serverContext"] and r["contextWindow"] and int(r["serverContext"]) > int(r["contextWindow"]):
        notes.append(f"server advertises {r['serverContext']} > declared {r['contextWindow']} — this host now "
                     f"serves a bigger model/window: re-run install.sh (it sizes from the server) and update models.json")
    if notes:
        return ("AT RISK" if not r["thinkingFormat"] and not r["modelOverride"] else "PARTIAL"), "; ".join(notes)
    return "config set", ("pi will not be asked to think for this model; the guard extension still forces "
                          "thinking off and recovers oversized summaries")


def command_lines(rows):
    """Ready-to-run install commands for the models on THIS machine, each annotated with
    the numbers install.sh would derive for it. Copy-paste is the point."""
    out = []
    for r in rows:
        if not needs_config(r):
            continue
        w, src = S.window_for(r)
        ov = S.auto(w, r.get("maxTokens"))
        out.append((f"bash install.sh --targets '{r['target']}'",
                    f"window {w} ({src}) -> reserve {ov['reserveTokens']} keep {ov['keepRecentTokens']}, "
                    f"thinkingFormat '{r['suggestFormat']}'"))
    return out


def main():
    args = sys.argv[1:]
    rows, settings, errs = collect(do_probe="--no-probe" not in args)
    if "--at-risk" in args:
        rows = [r for r in rows if needs_config(r)]
    if "--ids" in args:
        print("\n".join(r["target"] for r in rows))
        return
    if "--commands" in args:
        print("\n".join(c for c, _ in command_lines(rows)))
        return
    if "--json" in args:
        for r in rows:
            r["verdict"], r["notes"] = verdict(r)
        print(json.dumps({"default": f"{settings.get('defaultProvider')}/{settings.get('defaultModel')}",
                          "probeErrors": errs, "models": rows}, indent=2, ensure_ascii=False))
        return

    print(f"agent dir: {AGENT}")
    print(f"default model (settings.json): {settings.get('defaultProvider')}/{settings.get('defaultModel')}")
    print(f"providers on this machine: {len({r['provider'] for r in rows})}  models: {len(rows)}\n")
    hdr = f"{'TARGET':<44} {'reaso':5} {'window':>15} {'maxTok':>7} {'thinkingFormat':<19} {'override':<22} verdict"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        v, notes = verdict(r)
        win = f"{r['contextWindow'] or '-'}/{r['serverContext'] or '-'}"
        ov = json.dumps(r["modelOverride"]) if r["modelOverride"] else "-"
        star = " *" if r["isDefault"] else "  "
        print(f"{r['target']:<44} {str(r['reasoning']):5} {win:>15} {str(r['maxTokens'] or '-'):>7} "
              f"{str(r['thinkingFormat'] or '-'):<19} {ov:<22} {v}{star}")
        if notes:
            print(f"{'':44} {'':5} {'':15} {'':7} {'':19} {'':22}   → {notes}")
    for base, err in errs.items():
        print(f"\nprobe note: {base} /v1/models unreachable ({err})")
    risky = [r["target"] for r in rows if needs_config(r)]
    set_ = [r["target"] for r in rows if r["reasoning"] and not needs_config(r)]
    ext = os.path.exists(os.path.join(AGENT, "extensions", "compaction-guard.ts"))
    glob = (settings.get("compaction") or {})
    print(f"\n* = your settings default.")
    print(f"needing config: {len(risky)}   config set: {len(set_)}   "
          f"guard extension: {'installed' if ext else 'NOT installed'} (agent dir extensions/compaction-guard.ts)")
    if glob.get("reserveTokens") or glob.get("keepRecentTokens"):
        print(f"global compaction settings: {json.dumps({k: v for k, v in glob.items() if k != 'modelOverrides'})}")
    # keys left behind when a host starts serving a different model
    live = {r["target"] for r in rows}
    stale = {k: v for k, v in (glob.get("modelOverrides") or {}).items() if k not in live}
    if stale:
        print("\nstale compaction.modelOverrides (no such model in models.json any more — that host now "
              "serves something else):")
        for k, v in sorted(stale.items()):
            print(f"  {k:<44} {json.dumps(v)}")

    cmds = command_lines(rows)
    if cmds:
        print("\nnext: copy one of these (each line patches ONE model, numbers derived from "
              "that model's own window):")
        for cmd, note in cmds[:15]:
            print(f"  {cmd:<56} # {note}")
        if len(cmds) > 15:
            print(f"  ... {len(cmds) - 15} more: python3 verify/targets.py --commands")
        print(f"  all of them at once:  bash install.sh --targets '{','.join(risky)}'")
        print("  (or: bash install.sh --all-at-risk)")
        print("  then: /reload in every running pi session, and re-run: bash verify/selfcheck.sh")
        if stale:
            print("  drop those stale entries:  python3 changes/apply_changes.py --prune-stale")
        unconf = [r for r in rows if r["reasoning"] and not r["serverContext"]]
        if unconf:
            print("  confirm a window the server did not report:")
            for r in unconf[:10]:
                print(f"    PROVIDER={r['provider']} MODEL={r['model']} bash verify/probe_gateway.sh")
            if len(unconf) > 10:
                print(f"    … {len(unconf) - 10} more: python3 verify/targets.py --json | "
                      f"python3 -c \"import json,sys; [print(m['provider'],m['model']) for m in "
                      f"json.load(sys.stdin)['models'] if m['reasoning'] and not m['serverContext']]\"")
    else:
        if stale:
            print("  drop those stale entries:  python3 changes/apply_changes.py --prune-stale")
        print("next: nothing to install - every reasoning model here is already patched. "
              "Proof it holds on your server: PROVIDER=<p> MODEL=<m> bash verify/e2e_compaction.sh")


if __name__ == "__main__":
    main()
