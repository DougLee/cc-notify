#!/usr/bin/env python3
"""
cc-notify: Cross-platform notification for Claude Code, Codex, and Antigravity.
Called by lifecycle hooks via stdin JSON.
"""

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
from urllib.parse import quote

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))

SOURCE_LABELS = {
    "claude": "Claude Code",
    "cc": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "agy": "Antigravity",
}

EVENT_MESSAGES = {
    "idle_prompt": "✅ 任务完成",
    "stop": "✅ 任务完成",
    "permission_prompt": "🔐 需要权限审批",
    "stop_failure": "❌ {source} 遇到错误",
    "stopfailure": "❌ {source} 遇到错误",
}

DEFAULT_MACOS_BUNDLE_IDS = {
    "Antigravity": "com.google.antigravity",
    "Codex": "com.openai.codex",
    "Claude Code": "com.mitchellh.ghostty",
}

IDE_URL_SCHEMES = {
    "com.todesktop.230313mzl4w4u92": "cursor",
    "com.microsoft.VSCode": "vscode",
    "com.microsoft.VSCodeInsiders": "vscode-insiders",
}

TERM_PROGRAM_BUNDLE_IDS = {
    "ghostty": "com.mitchellh.ghostty",
    "iTerm.app": "com.googlecode.iterm2",
    "Apple_Terminal": "com.apple.Terminal",
    "WezTerm": "com.github.wez.wezterm",
    "WarpTerminal": "dev.warp.Warp-Stable",
    "vscode": "com.microsoft.VSCode",
}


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


def load_config():
    global_path = os.path.expanduser("~/.claude/notify-config.json")
    if os.path.exists(global_path):
        with open(global_path, encoding="utf-8") as f:
            return json.load(f)
    local_path = os.path.join(SKILL_DIR, "notify-config.json")
    if os.path.exists(local_path):
        with open(local_path, encoding="utf-8") as f:
            return json.load(f)
    return {"sound": {"enabled": True}, "desktop_notification": {"enabled": True}}


def detect_source(data, cli_source=None):
    """Identify which coding agent triggered the hook."""
    if cli_source:
        key = cli_source.strip().lower()
        return SOURCE_LABELS.get(key, cli_source.strip())

    # Antigravity uses camelCase (protojson) payload keys
    agy_keys = ("hookEventName", "conversationId", "workspacePaths", "terminationReason", "transcriptPath")
    if any(k in data for k in agy_keys):
        return "Antigravity"

    env_bid = os.environ.get("__CFBundleIdentifier", "").strip()
    transcript = str(data.get("transcript_path") or data.get("transcriptPath") or "").lower()
    if "antigravity" in transcript or env_bid == "com.google.antigravity":
        return "Antigravity"
    if "/.codex/" in transcript or "\\.codex\\" in transcript or env_bid == "com.openai.codex":
        return "Codex"
    if "turn_id" in data or "thread_id" in data:
        return "Codex"
    if any(k.startswith("CODEX_") for k in os.environ):
        return "Codex"
    if "/.claude/" in transcript or "\\.claude\\" in transcript:
        return "Claude Code"
    if "CLAUDECODE" in os.environ or "CLAUDE_PROJECT_DIR" in os.environ:
        return "Claude Code"

    return "Claude Code"


def detect_project_path(data):
    """Extract normalized project directory path from hook payload or environment."""
    candidates = []
    workspace_paths = data.get("workspacePaths")
    if isinstance(workspace_paths, list):
        candidates.extend(p for p in workspace_paths if isinstance(p, str) and p.strip())

    for key in ("cwd", "project_dir", "projectDir", "workspace"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            candidates.append(val)

    for env_key in ("CLAUDE_PROJECT_DIR", "CODEX_PROJECT_DIR"):
        val = os.environ.get(env_key)
        if val and val.strip():
            candidates.append(val)

    home_dir = os.path.normpath(os.path.expanduser("~"))
    for raw_path in candidates:
        norm = os.path.normpath(os.path.expanduser(raw_path.strip()))
        if not norm or norm in (home_dir, os.path.sep, "."):
            continue
        return norm
    return ""


def detect_project(data, cli_project=None):
    """Extract a clean project name from hook payload or environment."""
    if cli_project:
        return cli_project.strip()
    project_path = detect_project_path(data)
    return os.path.basename(project_path) if project_path else ""


def detect_macos_bundle_id(source, config, cli_activate=None):
    """Resolve the macOS app bundle ID to focus when the notification is clicked."""
    if cli_activate:
        return cli_activate.strip()

    configured = config.get("click_action", {}).get("bundle_ids", {})
    if isinstance(configured, dict) and configured.get(source):
        return str(configured[source]).strip()

    env_bid = os.environ.get("__CFBundleIdentifier", "").strip()
    # Ignore unrelated launcher bundle IDs if the source is explicitly a different desktop app
    if env_bid and env_bid != "nl.superalloy.oss.terminal-notifier":
        if source == "Antigravity" and env_bid != "com.google.antigravity":
            return DEFAULT_MACOS_BUNDLE_IDS["Antigravity"]
        if source == "Codex" and env_bid == "com.google.antigravity":
            return DEFAULT_MACOS_BUNDLE_IDS["Codex"]
        return env_bid

    term_prog = os.environ.get("TERM_PROGRAM", "").strip()
    if source == "Claude Code" and term_prog in TERM_PROGRAM_BUNDLE_IDS:
        return TERM_PROGRAM_BUNDLE_IDS[term_prog]

    default_bid = DEFAULT_MACOS_BUNDLE_IDS.get(source, "")
    if source == "Claude Code" and default_bid == "com.mitchellh.ghostty":
        if not os.path.exists("/Applications/Ghostty.app"):
            return "com.apple.Terminal"
    return default_bid


def build_click_action(source, project_path, config, cli_activate=None):
    """
    Build terminal-notifier click action arguments for macOS.
    Priority:
      1. Cursor / VS Code IDE -> -open "<scheme>://file/<project_path>" (exact project window)
      2. Inside tmux ($TMUX_PANE) -> -execute "tmux select-window/pane && open -b <bundle_id>"
      3. Default -> -activate <bundle_id> (reliable, zero Accessibility prompts)
    """
    click_cfg = config.get("click_action", {})
    if click_cfg.get("enabled") is False:
        return []

    bundle_id = detect_macos_bundle_id(source, config, cli_activate)

    # 1. IDE URL scheme for exact project window focus
    if project_path and bundle_id in IDE_URL_SCHEMES:
        scheme = IDE_URL_SCHEMES[bundle_id]
        url = f"{scheme}://file{quote(project_path)}"
        return ["-open", url]

    # 2. tmux pane jump + terminal activation
    tmux_pane = os.environ.get("TMUX_PANE", "").strip()
    tmux_bin = shutil.which("tmux")
    if tmux_pane and tmux_bin and bundle_id:
        pane_q = shlex.quote(tmux_pane)
        tmux_q = shlex.quote(tmux_bin)
        bid_q = shlex.quote(bundle_id)
        cmd = f"{tmux_q} select-window -t {pane_q}; {tmux_q} select-pane -t {pane_q}; /usr/bin/open -b {bid_q}"
        return ["-execute", cmd]

    # 3. Direct app activation (Antigravity, Codex Desktop, Ghostty, etc.)
    if bundle_id:
        return ["-activate", bundle_id]

    return []


def build_message(data, source):
    """Return (should_notify, message) based on agent payload."""
    # Antigravity Stop contract
    if source == "Antigravity" or "terminationReason" in data:
        reason = str(data.get("terminationReason") or "").upper()
        err = str(data.get("error") or "").strip()

        if reason == "USER_CANCELED":
            return False, ""
        if reason == "ERROR" or err:
            suffix = f"：{err[:60]}" if err else ""
            return True, f"❌ {source} 遇到错误{suffix}"
        if reason in ("MAX_INVOCATIONS", "MAX_FORCED_INVOCATIONS", "MAX_TOKEN_BUDGET_EXCEEDED"):
            return True, f"⚠️ 任务达到上限已暂停 ({reason})"
        return True, "✅ 任务完成"

    # Claude Code / Codex contract
    raw_event = (
        data.get("notification_type")
        or data.get("hook_event_name")
        or data.get("hook_event")
        or "stop"
    )
    event_key = str(raw_event).strip().lower()
    template = EVENT_MESSAGES.get(event_key)
    if template:
        return True, template.format(source=source)
    return True, f"📢 {raw_event}"


def resolve_sound_file(config, platform_key):
    """Resolve sound file path: audio/ filename > absolute path > default."""
    filename = config.get("sound", {}).get(platform_key, "")
    if not filename:
        return "/System/Library/Sounds/Glass.aiff" if platform_key == "file_macos" else ""
    audio_dir = os.path.join(SKILL_DIR, "audio")
    candidate = os.path.join(audio_dir, filename)
    if os.path.exists(candidate):
        return candidate
    if os.path.isabs(filename):
        return filename
    return filename


def play_sound(config):
    """Play notification sound asynchronously so synchronous hooks never stall."""
    if not config.get("sound", {}).get("enabled"):
        return
    repeat = max(1, int(config.get("sound", {}).get("repeat", 1)))
    p = get_platform()
    try:
        if p == "darwin":
            sound_file = resolve_sound_file(config, "file_macos")
            if not sound_file:
                return
            subprocess.Popen(
                ["sh", "-c", 'i=0; while [ "$i" -lt "$1" ]; do afplay "$2"; i=$((i+1)); done', "_", str(repeat), sound_file],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        elif p in ("windows", "wsl"):
            sound_file = resolve_sound_file(config, "file_windows")
            exe = "powershell.exe" if p == "wsl" else "powershell"
            if sound_file and os.path.exists(sound_file):
                cmd = f'1..{repeat} | ForEach-Object {{ (New-Object Media.SoundPlayer "{sound_file}").PlaySync() }}'
            else:
                cmd = f'1..{repeat} | ForEach-Object {{ [System.Media.SystemSounds]::Asterisk.Play(); Start-Sleep -Milliseconds 500 }}'
            subprocess.Popen(
                [exe, "-Command", cmd],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    except FileNotFoundError:
        pass


def escape_applescript(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def escape_powershell(text):
    return text.replace("`", "``").replace('"', '`"')


def send_notification(title, message, config, click_args=None, group_id=""):
    if not config.get("desktop_notification", {}).get("enabled"):
        return
    p = get_platform()
    if p == "darwin":
        if shutil.which("terminal-notifier"):
            cmd = [
                "terminal-notifier",
                "-title", title,
                "-message", message,
                "-sound", "default",
            ]
            if group_id:
                cmd.extend(["-group", group_id])
            if click_args:
                cmd.extend(click_args)
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        else:
            t = escape_applescript(title)
            m = escape_applescript(message)
            subprocess.Popen(
                ["osascript", "-e", f'display notification "{m}" with title "{t}"'],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    elif p in ("windows", "wsl"):
        t = escape_powershell(title)
        m = escape_powershell(message)
        ps_script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            f'$n.ShowBalloonTip(5000, "{t}", "{m}", [System.Windows.Forms.ToolTipIcon]::Info)'
        )
        exe = "powershell.exe" if p == "wsl" else "powershell"
        subprocess.Popen(
            [exe, "-Command", ps_script],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def emit_hook_output(data, source):
    """Emit required JSON stdout for Antigravity hooks."""
    if source != "Antigravity" and "hookEventName" not in data:
        return
    event_name = data.get("hookEventName", "Stop")
    if event_name == "Stop":
        print(json.dumps({"decision": "stop"}))
    else:
        print(json.dumps({}))


def parse_args():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--source", default=None)
    parser.add_argument("--project", default=None)
    parser.add_argument("--activate", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args, _ = parser.parse_known_args()
    return args


def main():
    args = parse_args()

    raw_stdin = ""
    if not sys.stdin.isatty():
        raw_stdin = sys.stdin.read()

    try:
        data = json.loads(raw_stdin) if raw_stdin.strip() else {}
    except (json.JSONDecodeError, ValueError):
        data = {}

    if not isinstance(data, dict):
        data = {}

    config = load_config()
    source = detect_source(data, args.source)
    project_path = detect_project_path(data)
    project = detect_project(data, args.project)
    should_notify, message = build_message(data, source)

    title = f"{source} · {project}" if project else source
    group_id = f"cc-notify:{source}:{project or 'default'}"
    click_args = build_click_action(source, project_path, config, args.activate)

    if args.dry_run:
        print(json.dumps({
            "source": source,
            "project": project,
            "project_path": project_path,
            "title": title,
            "message": message,
            "group_id": group_id,
            "click_args": click_args,
            "should_notify": should_notify,
        }, ensure_ascii=False))
        return

    if should_notify:
        play_sound(config)
        send_notification(title, message, config, click_args=click_args, group_id=group_id)

    emit_hook_output(data, source)


if __name__ == "__main__":
    main()
