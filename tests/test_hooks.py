#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structural validation for execution-gate/hooks.template.json.

Antigravity's hooks.json format is NOT the Claude Code format:
  - top level is an object keyed by hook NAME (e.g. "execution-gate")
  - each hook name maps to event keys
  - PreToolUse/PostToolUse are grouped: [{matcher, hooks:[...]}]
  - SessionStart/PreInvocation/PostInvocation/Stop are flat: [handler, ...]

Run: py -3 tests/test_hooks.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
TEMPLATE = os.path.join(PLUGIN, "hooks.template.json")
MANIFEST = os.path.join(PLUGIN, "plugin.json")

ALLOWED_EVENTS = {"SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop"}
FLAT_EVENTS = {"SessionStart", "PreInvocation", "PostInvocation", "Stop"}
GROUPED_EVENTS = {"PreToolUse", "PostToolUse"}

PASS = 0
FAIL = 0


def check(label, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


def main():
    data = json.load(open(TEMPLATE, encoding="utf-8-sig"))
    check("top level is not an event name", "SessionStart" not in data and "hooks" not in data, list(data))
    check("exactly one hook bundle", len(data) == 1, list(data))
    hook = data.get("execution-gate") or {}
    check("hook bundle exists", bool(hook), list(data))
    check("event names are valid", set(hook) <= ALLOWED_EVENTS, set(hook) - ALLOWED_EVENTS)

    for event in FLAT_EVENTS & set(hook):
        handlers = hook[event]
        check(event + " is a flat list", isinstance(handlers, list), type(handlers))
        for h in handlers:
            check(event + " handler has command", isinstance(h, dict) and isinstance(h.get("command"), str), h)

    for event in GROUPED_EVENTS & set(hook):
        groups = hook[event]
        check(event + " is grouped", isinstance(groups, list), type(groups))
        for g in groups:
            check(event + " group has matcher", isinstance(g, dict) and "matcher" in g, g)
            check(event + " group has hooks list", isinstance(g.get("hooks"), list), g)
            for h in g.get("hooks", []):
                check(event + " handler has command", isinstance(h.get("command"), str), h)

    commands = json.dumps(hook, ensure_ascii=False)
    check("commands call agate.py", "agate.py" in commands, commands[:200])
    check("all four lifecycle events wired",
          {"SessionStart", "PreToolUse", "PostToolUse", "Stop"} <= set(hook), set(hook))

    manifest = json.load(open(MANIFEST, encoding="utf-8-sig"))
    check("manifest name is execution-gate", manifest.get("name") == "execution-gate", manifest.get("name"))
    check("manifest has version", bool(manifest.get("version")), manifest)

    rules_path = os.path.join(PLUGIN, "rules", "AGENTS.md")
    check("no rules/AGENTS.md", not os.path.exists(rules_path), rules_path)
    check("no rules directory", not os.path.isdir(os.path.dirname(rules_path)), rules_path)
    check("no UserPromptSubmit event", "UserPromptSubmit" not in hook, set(hook))
    check("no AGENTS.md reference", "AGENTS.md" not in commands, commands[:200])

    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
