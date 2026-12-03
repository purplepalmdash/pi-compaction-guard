#!/usr/bin/env python3
"""Apply the compaction fix for provider `arcb60` (issue earendil-works/pi#11207).

Idempotent. Backs up the original files to changes/backup/<stamp>/ before the
first modification.

Changes applied:
  1. ~/.pi/agent/models.json   -> providers.arcb60.models[qwen3.8-flash-next-iq3_s].compat.thinkingFormat
                                  = "qwen-chat-template"
                                  (lets Pi actually turn server-side thinking off;
                                   verified on the gateway, see verify/probe_gateway.sh)
  2. ~/.pi/agent/settings.json -> compaction.modelOverrides["arcb60/qwen3.8-flash-next-iq3_s"]
                                  reserveTokens / keepRecentTokens
                                  (compaction starts earlier, summarized span is smaller,
                                   so the summarization request itself always fits the window)
  3. installs extension/compaction-guard.ts into ~/.pi/agent/extensions/
     (summary forced thinking-off; on token cap it splits in halves and retries;
      if still incomplete it CANCELS the compaction and appends a diagnostic entry)

Override the target (other machine / different model name):
  PROVIDER=other MODEL=other-model python3 changes/apply_changes.py
  python3 changes/apply_changes.py --provider other --model-id other-model
  python3 changes/apply_changes.py --thinking-format chat-template   # non-Qwen chat template
Usage:  python3 changes/apply_changes.py [--dry-run]
"""
import json
import os
import shutil
import sys
import time

AGENT = os.path.expanduser("~/.pi/agent")
MODELS = os.path.join(AGENT, "models.json")
SETTINGS = os.path.join(AGENT, "settings.json")
EXT_DIR = os.path.join(AGENT, "extensions")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXT_SRC = os.path.join(ROOT, "extension", "compaction-guard.ts")
EXT_DST = os.path.join(EXT_DIR, "compaction-guard.ts")

def _flag(name, default):
    for i, a in enumerate(sys.argv):
        if a == f"--{name}" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default

PROVIDER = _flag("provider", os.environ.get("PROVIDER", "arcb60"))
MODEL_ID = _flag("model-id", os.environ.get("MODEL", "qwen3.8-flash-next-iq3_s"))
KEY = f"{PROVIDER}/{MODEL_ID}"
THINKING_FORMAT = _flag("thinking-format", os.environ.get("THINKING_FORMAT", "qwen-chat-template"))
COMPACT_OVERRIDE = {"reserveTokens": 24000, "keepRecentTokens": 20000}

dry = "--dry-run" in sys.argv


def log(msg):
    print(("DRY  " if dry else "APPLY") + "  " + msg)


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


def needs_change():
    models = json.load(open(MODELS))
    settings = json.load(open(SETTINGS)) if os.path.exists(SETTINGS) else {}
    prov = models.get("providers", {}).get(PROVIDER)
    model = next((m for m in (prov or {}).get("models", []) if m.get("id") == MODEL_ID), None)
    if model is None:
        provs = ", ".join(sorted((models.get("providers") or {}).keys()))
        sys.exit(f"model {KEY} not found in {MODELS}\nknown providers: {provs}\n"
                 f"override with:  PROVIDER=... MODEL=... python3 changes/apply_changes.py")
    compat = model.get("compat") or {}
    c1 = compat.get("thinkingFormat") != THINKING_FORMAT
    ov = (((settings.get("compaction") or {}).get("modelOverrides") or {}).get(KEY)) or {}
    c2 = any(ov.get(k) != v for k, v in COMPACT_OVERRIDE.items())
    ext_ok = os.path.exists(EXT_DST)
    if not dry and ext_ok:
        ext_ok = open(EXT_DST).read() == open(EXT_SRC).read()
    return c1, c2, (not ext_ok), models, settings


def main():
    c1, c2, c3, models, settings = needs_change()
    if not (c1 or c2 or c3):
        print("nothing to do: models.json, settings.json and the extension are already in place")
        return
    if not dry:
        backup([p for p in (MODELS, SETTINGS) if os.path.exists(p)])

    if c1:
        model = next(m for m in models["providers"][PROVIDER]["models"] if m["id"] == MODEL_ID)
        compat = model.setdefault("compat", {})
        compat["thinkingFormat"] = THINKING_FORMAT
        log(f"models.json  : {KEY}.compat.thinkingFormat = {THINKING_FORMAT!r}")
        if not dry:
            tmp = MODELS + ".tmp"
            with open(tmp, "w") as f:
                json.dump(models, f, indent=1, ensure_ascii=False)
                f.write("\n")
            os.replace(tmp, MODELS)

    if c2:
        comp = settings.setdefault("compaction", {})
        ov = comp.setdefault("modelOverrides", {})
        cur = ov.setdefault(KEY, {})
        cur.update(COMPACT_OVERRIDE)
        log(f"settings.json: compaction.modelOverrides[{KEY!r}] = {COMPACT_OVERRIDE}")
        if not dry:
            tmp = SETTINGS + ".tmp"
            with open(tmp, "w") as f:
                json.dump(settings, f, indent=1, ensure_ascii=False)
                f.write("\n")
            os.replace(tmp, SETTINGS)

    if c3:
        log(f"extensions   : install {EXT_SRC} -> {EXT_DST}")
        if not dry:
            os.makedirs(EXT_DIR, exist_ok=True)
            shutil.copy2(EXT_SRC, EXT_DST)

    print("\ndone. Restart running pi sessions (or /reload) to pick up the extension.")


if __name__ == "__main__":
    main()
