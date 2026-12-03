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

Other flags:  --dry-run | --thinking-format <fmt|none> | --reserve N | --keep N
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

dry = "--dry-run" in sys.argv


def _flag(name, default=None):
    for i, a in enumerate(sys.argv):
        if a == f"--{name}" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def log(msg):
    print(("DRY  " if dry else "APPLY") + "  " + msg)


def resolve_rows():
    """All models on this machine, as produced by verify/targets.py (no network probes
    unless needed: probing is read-only and tolerant)."""
    rows, settings, _errs = T.collect(do_probe=False)
    return rows, settings


def pick_targets(rows, settings):
    raw = _flag("targets") or os.environ.get("TARGETS") or ""
    if raw:
        wanted = [t.strip() for t in raw.split(",") if t.strip()]
    elif "--all-at-risk" in sys.argv:
        wanted = [r["target"] for r in rows if T.needs_config(r)]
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
    chosen = pick_targets(rows, settings)

    reserve = int(_flag("reserve", os.environ.get("RESERVE_TOKENS", 24000)))
    keep = int(_flag("keep", os.environ.get("KEEP_RECENT_TOKENS", 20000)))
    override = {"reserveTokens": reserve, "keepRecentTokens": keep}
    fmt_cli = _flag("thinking-format") or os.environ.get("THINKING_FORMAT")

    models_cfg = json.load(open(MODELS))
    settings_cfg = json.load(open(SETTINGS)) if os.path.exists(SETTINGS) else {}
    comp = settings_cfg.setdefault("compaction", {})
    ov_table = comp.setdefault("modelOverrides", {})

    ext_ok = os.path.exists(EXT_DST)
    if not dry and ext_ok:
        ext_ok = open(EXT_DST).read() == open(EXT_SRC).read()

    plan = []
    for r in chosen:
        fmt = fmt_cli if fmt_cli is not None else r["suggestFormat"]
        plan.append((r, fmt if fmt != "none" else None))

    def model_of(r):
        return next(m for m in models_cfg["providers"][r["provider"]]["models"] if m["id"] == r["model"])

    def needs_change(r, fmt):
        if fmt and not T.format_ok({**r, "thinkingFormat": (model_of(r).get("compat") or {}).get("thinkingFormat"),
                                    "chatTemplateKwargs": (model_of(r).get("compat") or {}).get("chatTemplateKwargs")}):
            return True
        if fmt and (model_of(r).get("compat") or {}).get("thinkingFormat") != fmt:
            return True
        if any(ov_table.get(r["target"], {}).get(k) != v for k, v in override.items()):
            return True
        return not ext_ok

    work = [(r, fmt) for r, fmt in plan if needs_change(r, fmt)]
    if not work:
        print("nothing to do: config and the extension are already in place for "
              + ", ".join(r["target"] for r in chosen))
        return

    print("targets: " + ", ".join(f"{r['target']} (reasoning={r['reasoning']}, "
                                  f"window={r['contextWindow']}/{r['serverContext'] or '?'})" for r, _ in plan))

    big = [r["target"] for r, _ in plan if (r["contextWindow"] or 0) >= 196608
           and any(ov_table.get(r["target"], {}).get(k) != v for k, v in override.items())]
    if big:
        print("note: these targets have a window much larger than the 128K these defaults were measured on: "
              + ", ".join(big))
        print('      the defaults (reserveTokens 24000 / keepRecentTokens 20000) are safe but compact early;')
        print("      for larger windows: python3 verify/plan_for_window.py   (or pass --reserve / --keep)")
    if not dry:
        backup([p for p in (MODELS, SETTINGS) if os.path.exists(p)])

    for r, fmt in plan:
        key = r["target"]
        if fmt:
            model = next(m for m in models_cfg["providers"][r["provider"]]["models"] if m["id"] == r["model"])
            compat = model.setdefault("compat", {})
            if compat.get("thinkingFormat") != fmt:
                compat["thinkingFormat"] = fmt
                log(f"models.json  : {key}.compat.thinkingFormat = {fmt!r}")
            if fmt == "chat-template" and not compat.get("chatTemplateKwargs"):
                # pi serialises compat.chatTemplateKwargs for this format; empty = nothing sent.
                compat["chatTemplateKwargs"] = {"enable_thinking": False}
                log(f"models.json  : {key}.compat.chatTemplateKwargs = {{'enable_thinking': false}} "
                    f"(required by thinkingFormat='chat-template'; confirm the key with verify/probe_gateway.sh)")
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
