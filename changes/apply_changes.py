#!/usr/bin/env python3
"""Apply the compaction fix (earendil-works/pi#11207) to the models YOU choose.

Nothing in this script is tied to one provider name or one GPU: the target list is
resolved from your own ~/.pi/agent. Idempotent; the original config files are copied
to changes/backup/<stamp>/ before the first write.

Changes applied per target model
  1. models.json    providers.<p>.models[<id>].compat.thinkingFormat
                    lets pi send a "no thinking for this request" flag the server honours
                    (skipped for cloud APIs and for models where pi already handles it)
  2. settings.json  compaction.modelOverrides["<p>/<id>"] = {reserveTokens, keepRecentTokens}
                    compaction starts earlier and summarizes a smaller span, so the
                    summary request itself always fits the window
  3. once:          extension/compaction-guard.ts -> ~/.pi/agent/extensions/
                    (thinking forced off for the summary call; on a token cap it splits and
                     merges; if still incomplete it CANCELS the compaction and appends a
                     diagnostic entry instead of writing a broken checkpoint)

Choosing targets
  python3 changes/apply_changes.py --auto                    # your settings default model
  python3 changes/apply_changes.py --all-at-risk             # every reasoning model you have
  python3 changes/apply_changes.py --targets "p/m,p2/m2"     # explicit list
  PROVIDER=p MODEL=m python3 changes/apply_changes.py        # single model (also --provider/--model-id)
  (no target flag)                                           # same as --auto

Other flags:  --dry-run | --thinking-format <fmt|none> | --sizing auto|fixed | --no-probe
              --prune-stale    drop compaction.modelOverrides whose "provider/model" is no longer in
                               models.json — a GPU host that started serving a different model leaves
                               the old entry behind. Only with this flag; never by default.
              --reserve N | --keep N        (either one switches that number to a fixed value)
              --chat-thinking follow|off    for thinkingFormat "chat-template": follow (default) sends
                               enable_thinking per request (ordinary turns keep thinking, summaries do not);
                               off sends false always, i.e. that model never thinks

Number sizing: unless you pass --reserve/--keep, reserveTokens/keepRecentTokens are computed
from the window that model actually has — the /v1/models answer if the gateway replies, else
what models.json declares (marked "(unconfirmed)" plus a note). See verify/sizing.py:
40960/131072/262144/524288 each get their own pair. --no-probe skips the read-only probe.
See also: verify/targets.py (what is on this machine), verify/plan_for_window.py (numbers).
"""
import json
import os
import shutil
import subprocess
import sys
import time

AGENT = os.environ.get("PI_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
MODELS = os.path.join(AGENT, "models.json")
SETTINGS = os.path.join(AGENT, "settings.json")
EXT_DIR = os.path.join(AGENT, "extensions")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXT_SRC = os.path.join(ROOT, "extension", "compaction-guard.ts")
EXT_DST = os.path.join(EXT_DIR, "compaction-guard.ts")

sys.path.insert(0, os.path.join(ROOT, "verify"))
import targets as T  # noqa: E402  (verify/targets.py)
import sizing as S   # noqa: E402  (verify/sizing.py)

dry = "--dry-run" in sys.argv


def _flag(name, default=None):
    for i, a in enumerate(sys.argv):
        if a == f"--{name}" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def log(msg):
    print(("DRY  " if dry else "APPLY") + "  " + msg)


PROBE_ERRS = {}


def resolve_rows():
    """All models on this machine, as produced by verify/targets.py. The read-only
    /v1/models probe runs so sizing can use the window the SERVER advertises instead of
    what models.json claims; it is tolerant (an unreachable gateway just costs a timeout).
    Skip it with --no-probe or PI_COMPACTION_GUARD_NO_PROBE=1."""
    probe = not ("--no-probe" in sys.argv or os.environ.get("PI_COMPACTION_GUARD_NO_PROBE"))
    rows, settings, errs = T.collect(do_probe=probe)
    PROBE_ERRS.update(errs or {})
    return rows, settings


def pick_targets(rows, settings):
    raw = _flag("targets") or os.environ.get("TARGETS") or ""
    if raw:
        wanted = [t.strip() for t in raw.split(",") if t.strip()]
    elif "--all-at-risk" in sys.argv:
        # the flag names the target set (every reasoning model); needs_change() decides no-ops,
        # so re-running with --reserve/--keep re-sizes models that are already patched
        wanted = [r["target"] for r in rows if r["reasoning"]]
    elif _flag("provider") or os.environ.get("PROVIDER") or _flag("model-id") or os.environ.get("MODEL"):
        p = _flag("provider", os.environ.get("PROVIDER", ""))
        m = _flag("model-id", os.environ.get("MODEL", ""))
        if not (p and m):
            sys.exit("--provider and --model-id must both be given (or use --auto / --targets / --all-at-risk)")
        wanted = [f"{p}/{m}"]
    else:  # default: the model this machine actually uses
        p, m = settings.get("defaultProvider"), settings.get("defaultModel")
        if not (p and m):
            sys.exit("settings.json has no defaultProvider/defaultModel — choose targets explicitly:\n"
                     "  python3 verify/targets.py            # see what you have\n"
                     "  python3 changes/apply_changes.py --all-at-risk")
        wanted = [f"{p}/{m}"]
        print(f"auto target (settings default): {wanted[0]}")
        print("  (no target flag: ONLY the model above is patched. "
              "--all-at-risk = every reasoning model here; --targets 'p/m' = pick any; "
              "bash install.sh --help)")

    by_key = {r["target"]: r for r in rows}
    missing = [t for t in wanted if t not in by_key]
    if missing:
        print(f"not found in {MODELS}: {', '.join(missing)}")
        print("providers/models on this machine:")
        for r in rows:
            print(f"  {r['target']}")
        sys.exit("pick one with --targets \"p/m,...\" (or --all-at-risk)")
    return [by_key[t] for t in wanted]


def backup(paths):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(HERE, "backup", stamp)
    if dry:
        print(f"backup (would copy to {dest} — skipped on --dry-run)")
        return dest
    for p in paths:
        if os.path.exists(p):
            os.makedirs(dest, exist_ok=True)
            shutil.copy2(p, os.path.join(dest, os.path.basename(p)))
    if not dry:
        with open(os.path.join(HERE, "backup", "LATEST"), "w") as f:
            f.write(stamp + "\n")
    print(f"backup -> {dest}")
    return dest


def main():
    if not os.path.exists(MODELS):
        sys.exit(f"no models.json at {MODELS} (PI_AGENT_DIR=/path to override)")
    rows, settings = resolve_rows()
    if "--prune-stale" in sys.argv and not any(
            a.startswith("--targets") or a in ("--auto", "--all-at-risk") for a in sys.argv):
        chosen = []
    else:
        chosen = pick_targets(rows, settings)

    ov_fixed = {}
    for key, flag, env in (("reserveTokens", "reserve", "RESERVE_TOKENS"),
                          ("keepRecentTokens", "keep", "KEEP_RECENT_TOKENS")):
        v = _flag(flag, os.environ.get(env))
        if v is not None:
            ov_fixed[key] = int(v)
    chat_thinking = _flag("chat-thinking") or os.environ.get("CHAT_THINKING") or "follow"
    if chat_thinking not in ("follow", "off"):
        sys.exit("--chat-thinking must be follow (default: thinking stays on for ordinary turns) or off")
    sizing_mode = (_flag("sizing") or os.environ.get("SIZING")
                   or ("fixed" if len(ov_fixed) == 2 else "auto"))
    if sizing_mode not in ("auto", "fixed"):
        sys.exit(f"--sizing must be auto or fixed (got {sizing_mode!r})")
    fmt_cli = _flag("thinking-format") or os.environ.get("THINKING_FORMAT")

    models_cfg = json.load(open(MODELS))
    settings_cfg = json.load(open(SETTINGS)) if os.path.exists(SETTINGS) else {}
    comp = settings_cfg.setdefault("compaction", {})
    ov_table = comp.setdefault("modelOverrides", {})

    if "--prune-stale" in sys.argv:
        live = {f"{p}/{m.get('id')}"
                for p, prov in (models_cfg.get("providers") or {}).items()
                for m in (prov.get("models") or [])}
        stale = {k: v for k, v in ov_table.items() if k not in live}
        if not stale:
            print("prune-stale: nothing to drop — every compaction.modelOverrides key matches a model "
                  "in models.json")
            sys.exit(0)
        backup([SETTINGS])
        for k, v in sorted(stale.items()):
            log(f"settings.json: remove compaction.modelOverrides[{k!r}] = {json.dumps(v)}")
            if not dry:
                del ov_table[k]
        if not dry:
            json.dump(settings_cfg, open(SETTINGS, "w"), indent=2, ensure_ascii=False)
        print(f"prune-stale: {len(stale)} entr{'y' if len(stale) == 1 else 'ies'} removed "
              f"({len(live)} models currently in models.json)")
        sys.exit(0)

    ext_ok = os.path.exists(EXT_DST)
    if not dry and ext_ok:
        ext_ok = open(EXT_DST).read() == open(EXT_SRC).read()

    def sizing_for(r):
        """(override, why) — auto derives from this model's own window."""
        ov = {} if sizing_mode == "fixed" else dict(S.auto(*(S.window_for(r)[:1]), r.get("maxTokens")))
        win, src = S.window_for(r)
        src = "explicit" if sizing_mode == "fixed" else f"window {win} from {src}"
        if sizing_mode != "fixed" and src.endswith("models.json") and not r.get("serverContext"):
            src += " (unconfirmed)"
        ov.update(ov_fixed)                     # a single --reserve/--keep wins over the derived value
        w = S.window_for(r)[0]
        clamped = False
        cap = max(1024, int(0.60 * w))
        for k in list(ov):
            if ov[k] > cap:
                ov[k], clamped = cap, True
        if ov["reserveTokens"] + ov["keepRecentTokens"] > 0.85 * w:
            ov["keepRecentTokens"] = max(1024, int(0.85 * w - ov["reserveTokens"]))
            clamped = True
        if clamped:
            src += f" (clamped to window {w})"
        if sizing_mode == "fixed" and not ov_fixed:
            ov = {"reserveTokens": 24000, "keepRecentTokens": 20000}   # --sizing fixed = the measured 128K pair
            src = "fixed 128K pair (measured)"
        return ov, src

    plan = []
    for r in chosen:
        fmt = fmt_cli if fmt_cli is not None else r["suggestFormat"]
        ov, why = sizing_for(r)
        plan.append((r, fmt if fmt != "none" else None, ov, why))

    def model_of(r):
        return next(m for m in models_cfg["providers"][r["provider"]]["models"] if m["id"] == r["model"])

    def needs_change(r, fmt, override):
        if fmt and not T.format_ok({**r, "thinkingFormat": (model_of(r).get("compat") or {}).get("thinkingFormat"),
                                    "chatTemplateKwargs": (model_of(r).get("compat") or {}).get("chatTemplateKwargs")}):
            return True
        if fmt and (model_of(r).get("compat") or {}).get("thinkingFormat") != fmt:
            return True
        if any(ov_table.get(r["target"], {}).get(k) != v for k, v in override.items()):
            return True
        return not ext_ok

    work = [x for x in plan if needs_change(*x[:3])]
    if not work:
        print("nothing to do: config and the extension are already in place for "
              + ", ".join(r["target"] for r in chosen))
        return

    print("targets: " + ", ".join(f"{r['target']} (reasoning={r['reasoning']}, "
                                  f"window={r['contextWindow']}/{r['serverContext'] or '?'})" for r, *_ in plan))
    print(f"sizing ({sizing_mode}):")
    for r, fmt, ov, why in plan:
        print(f"  {r['target']:<40} {why:<34} -> reserveTokens {ov['reserveTokens']} "
              f"keepRecentTokens {ov['keepRecentTokens']}")
        err = PROBE_ERRS.get(r["baseUrl"] or "") if sizing_mode != "fixed" else None
        if err and not r.get("serverContext"):
            print(f"  {'':<40} note: {r['baseUrl']} did not answer /v1/models ({err[:60]});")
            print(f"  {'':<40}       sized from the window models.json declares — confirm with verify/probe_gateway.sh")
        hint = S.guard_env_hint(S.window_for(r)[0], ov)
        if hint:
            print(f"  {'':<40} note: {hint}")
    if not dry:
        backup([p for p in (MODELS, SETTINGS) if os.path.exists(p)])

    for r, fmt, override, _why in plan:
        key = r["target"]
        if fmt:
            model = next(m for m in models_cfg["providers"][r["provider"]]["models"] if m["id"] == r["model"])
            compat = model.setdefault("compat", {})
            if compat.get("thinkingFormat") != fmt:
                compat["thinkingFormat"] = fmt
                log(f"models.json  : {key}.compat.thinkingFormat = {fmt!r}")
            if fmt == "chat-template" and not compat.get("chatTemplateKwargs"):
                # pi serialises compat.chatTemplateKwargs for this format; empty = nothing sent.
                # $var "thinking.enabled" follows what pi decided for THIS request: ordinary turns keep
                # thinking on, a request pi is not thinking on for (the summary call) gets an explicit
                # enable_thinking:false. A static false would switch thinking off for the whole model.
                kw = ({"enable_thinking": False} if chat_thinking == "off"
                      else {"enable_thinking": {"$var": "thinking.enabled"}})
                compat["chatTemplateKwargs"] = kw
                log(f"models.json  : {key}.compat.chatTemplateKwargs = {json.dumps(kw)} "
                    f"({'always off' if chat_thinking == 'off' else 'follows each request; summaries go out with it false'})")
        else:
            log(f"models.json  : {key} skipped compat.thinkingFormat "
                f"(cloud/native API — the extension's options-level fix is enough)")
        cur = ov_table.setdefault(key, {})
        if any(cur.get(k) != v for k, v in override.items()):
            cur.update(override)
            log(f"settings.json: compaction.modelOverrides[{key!r}] = {override}")
        if not r["reasoning"]:
            log(f"note         : {key} is not a reasoning model — pi would not ask it to think; "
                f"the override only makes compaction earlier")

    if not dry:
        for path, data in ((MODELS, models_cfg), (SETTINGS, settings_cfg)):
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
                f.write("\n")
            os.replace(tmp, path)

    if not ext_ok:
        log(f"extensions   : install {EXT_SRC} -> {EXT_DST}")
        if not dry:
            os.makedirs(EXT_DIR, exist_ok=True)
            shutil.copy2(EXT_SRC, EXT_DST)

    print("\ndone. Restart running pi sessions (or /reload) to pick up the extension.")
    print("check:   bash verify/selfcheck.sh")
    print("window sizing for a different context length: python3 verify/plan_for_window.py")


if __name__ == "__main__":
    main()
