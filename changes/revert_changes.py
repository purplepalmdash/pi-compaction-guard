#!/usr/bin/env python3
"""Restore ~/.pi/agent/{models.json,settings.json} from a changes/backup/<stamp>/ copy.

Usage: python3 changes/revert_changes.py [backup-stamp]   # default: changes/backup/LATEST
The extension file is only reported, never deleted (remove it manually if you want it gone).
"""
import json, os, shutil, sys

AGENT = os.environ.get("PI_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
BACKUPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup")
stamp = sys.argv[1] if len(sys.argv) > 1 else open(os.path.join(BACKUPS, "LATEST")).read().strip()
src = os.path.join(BACKUPS, stamp)
if not os.path.isdir(src):
    sys.exit(f"no backup at {src}")
for name in ("models.json", "settings.json"):
    s, d = os.path.join(src, name), os.path.join(AGENT, name)
    shutil.copy2(d, d + f".pre-revert-{stamp}")
    shutil.copy2(s, d)
    print(f"restored {d} from {s}")
m = json.load(open(os.path.join(AGENT, "models.json")))["providers"]["arcb60"]["models"][0]
print("models.json model compat now:", json.dumps(m.get("compat")))
print("settings.json compaction now:", json.dumps(json.load(open(os.path.join(AGENT, "settings.json"))).get("compaction")))
ext = os.path.join(AGENT, "extensions", "compaction-guard.ts")
print("extension still installed (delete manually to disable):", ext, "exists" if os.path.exists(ext) else "missing")
