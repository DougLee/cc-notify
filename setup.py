#!/usr/bin/env python3
"""
cc-notify setup: detect platform and configure lifecycle hooks for
Claude Code, Codex, and Antigravity.
"""

import argparse
import json
import os
import platform
import sys

CLAUDE_SETTINGS_PATH = os.path.expanduser("~/.claude/settings.json")
CODEX_HOOKS_PATH = os.path.expanduser("~/.codex/hooks.json")
ANTIGRAVITY_HOOKS_PATH = os.path.expanduser("~/.gemini/config/hooks.json")


def is_wsl():
    try:
        with open("/proc/version") as f:
            return "microsoft" in f.read().lower()
    except FileNotFoundError:
        return False


def get_platform():
    system = platform.system()
    if system == "Linux" and is_wsl():
        return "wsl"
    return system.lower()


def hook_exists_grouped(hook_list, marker):
    for h in hook_list:
        for hook in h.get("hooks", []):
            if marker in hook.get("command", ""):
                return True
    return False


def configure_claude(script_path):
    if not os.path.exists(CLAUDE_SETTINGS_PATH):
        print(f"  [Claude Code] skipped ({CLAUDE_SETTINGS_PATH} not found)")
        return

    with open(CLAUDE_SETTINGS_PATH, encoding="utf-8") as f:
        settings = json.load(f)

    notify_cmd = f"python3 {script_path} --source claude"
    marker = "cc-notify/notify.py"
    hooks = settings.get("hooks", {})
    changed = False

    for event in ("Notification", "Stop", "StopFailure"):
        event_hooks = hooks.get(event, [])
        if not hook_exists_grouped(event_hooks, marker):
            event_hooks.append({
                "matcher": "",
                "hooks": [{"type": "command", "command": notify_cmd}],
            })
            hooks[event] = event_hooks
            print(f"  ✓ [Claude Code] {event} hook configured")
            changed = True
        else:
            print(f"  · [Claude Code] {event} hook already exists")

    if changed:
        settings["hooks"] = hooks
        with open(CLAUDE_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
        print(f"  → Written to {CLAUDE_SETTINGS_PATH}")


def configure_codex(script_path):
    codex_dir = os.path.dirname(CODEX_HOOKS_PATH)
    if not os.path.exists(codex_dir):
        print(f"  [Codex] skipped ({codex_dir} not found)")
        return

    data = {}
    if os.path.exists(CODEX_HOOKS_PATH):
        with open(CODEX_HOOKS_PATH, encoding="utf-8") as f:
            data = json.load(f)

    notify_cmd = f"python3 {script_path} --source codex"
    marker = "cc-notify/notify.py"
    hooks = data.get("hooks", {})
    stop_hooks = hooks.get("Stop", [])

    if not hook_exists_grouped(stop_hooks, marker):
        stop_hooks.append({
            "hooks": [{"type": "command", "command": notify_cmd}],
        })
        hooks["Stop"] = stop_hooks
        data["hooks"] = hooks
        with open(CODEX_HOOKS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"  ✓ [Codex] Stop hook configured → {CODEX_HOOKS_PATH}")
    else:
        print("  · [Codex] Stop hook already exists")


def configure_antigravity(script_path):
    agy_dir = os.path.dirname(ANTIGRAVITY_HOOKS_PATH)
    if not os.path.exists(agy_dir):
        print(f"  [Antigravity] skipped ({agy_dir} not found)")
        return

    data = {}
    if os.path.exists(ANTIGRAVITY_HOOKS_PATH):
        with open(ANTIGRAVITY_HOOKS_PATH, encoding="utf-8") as f:
            data = json.load(f)

    notify_cmd = f"python3 {script_path} --source antigravity"
    existing = data.get("cc-notify", {})
    stop_hooks = existing.get("Stop", [])
    already = any("notify.py" in h.get("command", "") for h in stop_hooks if isinstance(h, dict))

    if not already:
        stop_hooks.append({
            "type": "command",
            "command": notify_cmd,
            "timeout": 10,
        })
        existing["Stop"] = stop_hooks
        data["cc-notify"] = existing
        with open(ANTIGRAVITY_HOOKS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"  ✓ [Antigravity] Stop hook configured → {ANTIGRAVITY_HOOKS_PATH}")
    else:
        print("  · [Antigravity] Stop hook already exists")


def main():
    parser = argparse.ArgumentParser(description="Configure cc-notify hooks.")
    parser.add_argument(
        "--target",
        choices=["all", "claude", "codex", "antigravity"],
        default="all",
        help="Which agent(s) to configure (default: all detected).",
    )
    args = parser.parse_args()

    p = get_platform()
    platform_names = {
        "darwin": "macOS",
        "windows": "Windows",
        "wsl": "Windows (WSL)",
    }
    print(f"Platform: {platform_names.get(p, p)}")

    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notify.py")

    if args.target in ("all", "claude"):
        configure_claude(script_path)
    if args.target in ("all", "codex"):
        configure_codex(script_path)
    if args.target in ("all", "antigravity"):
        configure_antigravity(script_path)

    print("\nSetup complete! Test with:")
    print(f'  echo \'{{"hookEventName":"Stop","terminationReason":"NO_TOOL_CALL","workspacePaths":["/path/to/my-app"]}}\' | python3 {script_path} --source antigravity')


if __name__ == "__main__":
    main()
