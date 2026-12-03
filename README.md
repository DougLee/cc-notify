# cc-notify

> 零依赖、跨平台的 AI Coding Agent 生命周期通知工具 —— 同时支持 **Claude Code**、**Codex** 与 **Antigravity**。

![Agents](https://img.shields.io/badge/Agents-Claude%20Code%20%7C%20Codex%20%7C%20Antigravity-2563EB)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows%20%7C%20WSL-10B981)
![Python](https://img.shields.io/badge/Python-3.8%2B%20Zero%20Deps-F59E0B)

当你同时开着多个 AI 编程窗口跑任务时，切去查资料或写文档后常常不知道**哪个工具、哪个项目**跑完了。`cc-notify` 基于各 Agent 原生的 **Hooks 机制** 确定性触发（不靠 Prompt、不消耗 Token），在任务完成、等待权限审批或报错停止时自动播报提示音并弹出带**来源 + 项目名**的桌面通知，**点击弹窗即可一键跳回对应应用或窗口**。

```text
🔔 Antigravity · my-saas-app        ✅ 任务完成
🔔 Claude Code · api-server         🔐 需要权限审批
🔔 Codex · mobile-client            ✅ 任务完成
```

## 核心特性

- **一份脚本，三端通用**：原生适配 **Claude Code**、**Codex**（CLI & 桌面端）与 **Antigravity**，自动识别来源与协议格式。
- **来源 + 项目名一目了然**：通知标题自动展示 `<来源> · <项目名>`，并按来源与项目分组（不同任务互不覆盖，同项目不刷屏）。
- **点击弹窗直接跳转（macOS）**：配合 `terminal-notifier`，点击通知即可切回对应的宿主客户端（Antigravity / Codex 桌面端 / Ghostty / iTerm2 / Terminal / Warp 等）；在 Cursor / VS Code 或 tmux 中还能直接定位到对应项目窗口或分屏。
- **异步播放，不卡回合**：音效与通知均在独立后台进程触发，Hook 执行耗时 < 100ms，不阻塞 Agent 结束。
- **零第三方 Python 依赖**：仅使用 Python 3 标准库，开箱即用，支持 macOS / Windows / WSL。

## 快速开始

### 1. macOS 安装 `terminal-notifier`（强烈推荐）

> macOS Sequoia 及更新版本中，`osascript` 通知容易静默失败且不支持点击跳转。安装 `terminal-notifier` 后即可正常弹窗并开启**点击跳转**。

```bash
brew install terminal-notifier
```

### 2. 克隆仓库并一键配置

```bash
# 1. 克隆到本地
git clone https://github.com/DougLee/cc-notify.git ~/.cc-notify

# 2. 自动检测并配置本机已安装的 Claude Code / Codex / Antigravity
python3 ~/.cc-notify/setup.py
```

也可以按需只配置某一个端：

```bash
python3 ~/.cc-notify/setup.py --target claude
python3 ~/.cc-notify/setup.py --target codex
python3 ~/.cc-notify/setup.py --target antigravity
```

> 如果想在 Claude Code 里使用 `/cc-notify` 交互式修改配置，可再建一条软链：
> ```bash
> ln -s ~/.cc-notify ~/.claude/skills/cc-notify
> ```

<details>
<summary>不想跑安装脚本？点此查看三端手动配置片段</summary>

#### Claude Code（`~/.claude/settings.json`）

```json
{
  "hooks": {
    "Notification": [
      {
        "matcher": "",
        "hooks": [{ "type": "command", "command": "python3 ~/.cc-notify/notify.py --source claude" }]
      }
    ],
    "Stop": [
      {
        "matcher": "",
        "hooks": [{ "type": "command", "command": "python3 ~/.cc-notify/notify.py --source claude" }]
      }
    ],
    "StopFailure": [
      {
        "matcher": "",
        "hooks": [{ "type": "command", "command": "python3 ~/.cc-notify/notify.py --source claude" }]
      }
    ]
  }
}
```

#### Codex（`~/.codex/hooks.json`）

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [{ "type": "command", "command": "python3 ~/.cc-notify/notify.py --source codex" }]
      }
    ]
  }
}
```

#### Antigravity（`~/.gemini/config/hooks.json`）

```json
{
  "cc-notify": {
    "Stop": [
      {
        "type": "command",
        "command": "python3 ~/.cc-notify/notify.py --source antigravity",
        "timeout": 10
      }
    ]
  }
}
```

</details>

## 支持的事件与触发场景

| 触发场景 | Claude Code | Codex | Antigravity | 通知文案 |
| :--- | :--- | :--- | :--- | :--- |
| 任务完成 | `Stop` / `Notification` (`idle_prompt`) | `Stop` | `Stop` (`NO_TOOL_CALL`) | ✅ 任务完成 |
| 需要权限审批 | `Notification` (`permission_prompt`) | — | —（暂未开放此事件） | 🔐 需要权限审批 |
| 报错停止 | `StopFailure` | — | `Stop` (`ERROR`) | ❌ `<来源>` 遇到错误 |
| 达到上限暂停 | — | — | `Stop` (`MAX_*`) | ⚠️ 任务达到上限已暂停 |
| 手动取消 | — | — | `Stop` (`USER_CANCELED`) | 静默不打扰 |

## 来源识别与点击跳转机制

### 1. 自动识别来源与项目名

- **来源识别**：`--source` 参数 > Antigravity camelCase 字段（`hookEventName` / `workspacePaths`）> `transcript_path` 路径与环境变量（`CODEX_*` / `CLAUDE*`）。
- **项目识别**：按 `workspacePaths[0]` → `cwd` → `project_dir` → `CLAUDE_PROJECT_DIR` / `CODEX_PROJECT_DIR` 提取目录名（自动跳过家目录 `~`）。

### 2. 点击弹窗跳转策略（macOS）

`notify.py` 会按以下优先级自动选择最精准的跳转方式，无需手动配置、也不依赖系统辅助功能权限：

1. **Cursor / VS Code 集成终端**：通过 `cursor://file/<项目路径>` 或 `vscode://file/<项目路径>` 直接聚焦到对应项目窗口。
2. **tmux 会话**：检测到 `$TMUX_PANE` 时，自动切换到对应的 tmux window & pane 并激活宿主终端。
3. **桌面客户端 / 独立终端**：自动读取运行时的 `__CFBundleIdentifier` / `TERM_PROGRAM`（内置支持 **Antigravity** `com.google.antigravity`、**Codex 桌面端** `com.openai.codex`、**Ghostty** `com.mitchellh.ghostty`、iTerm2、Warp、WezTerm、Terminal 等），点击直接切回前台。

## 配置说明

配置文件读取顺序：
1. `~/.claude/notify-config.json`（用户全局配置，三端共用，优先）
2. `<repo>/notify-config.json`（仓库默认配置，兜底）

完整配置示例：

```json
{
  "sound": {
    "enabled": true,
    "file_macos": "notify.mp3",
    "file_windows": "",
    "repeat": 1
  },
  "desktop_notification": {
    "enabled": true
  },
  "click_action": {
    "enabled": true,
    "bundle_ids": {
      "Antigravity": "com.google.antigravity",
      "Codex": "com.openai.codex",
      "Claude Code": "com.mitchellh.ghostty"
    }
  }
}
```

### 自定义音效

将音频文件（`.mp3` / `.wav` / `.aiff`）放入项目的 `audio/` 目录，在 `file_macos` 或 `file_windows` 中填文件名即可（也支持绝对路径；留空则使用系统默认提示音）。`repeat` 可控制连续播放次数。

### 支持平台对照

| 平台 | 音效播放 | 桌面通知 | 点击跳转 |
| :--- | :--- | :--- | :--- |
| **macOS** | `afplay`（异步） | `terminal-notifier`（推荐）/ `osascript` | ✅（需 `terminal-notifier`） |
| **Windows** | PowerShell `SoundPlayer` | `NotifyIcon` BalloonTip | — |
| **WSL** | `powershell.exe` | `powershell.exe` BalloonTip | — |

## 快速测试

```bash
# 1. Dry-run：仅检查解析出的来源、项目名和跳转参数（不响铃不弹窗）
echo '{"hookEventName":"Stop","terminationReason":"NO_TOOL_CALL","workspacePaths":["/path/to/my-app"]}' \
  | python3 ~/.cc-notify/notify.py --dry-run

# 2. 实际测试 Antigravity 通知与跳转
echo '{"hookEventName":"Stop","terminationReason":"NO_TOOL_CALL","workspacePaths":["/path/to/my-app"]}' \
  | python3 ~/.cc-notify/notify.py --source antigravity

# 3. 实际测试 Claude Code / Codex 通知
echo '{"hook_event_name":"Stop","cwd":"/path/to/my-app"}' \
  | python3 ~/.cc-notify/notify.py --source claude
```

## 常见问题（FAQ）

**Q：macOS 听到声音了，但没看到桌面弹窗？**
1. 确认已安装 `brew install terminal-notifier`。
2. 首次触发后，打开 **系统设置 → 通知 → terminal-notifier**，开启「允许通知」；推荐将提醒样式设为 **提醒（Alerts）**，弹窗会常驻直到你点击跳转或关闭。

**Q：修改 `~/.codex/hooks.json` 后 Codex 提示需要重新信任 Hook？**
这是 Codex 的安全校验机制（`trusted_hash`），在提示框中重新确认信任即可。

**Q：在 Ghostty 里开了多个 Tab，点击弹框能切到具体 Tab 吗？**
目前 Ghostty 未开放 AppleScript 切换 Tab 的接口，点击会稳定切回 Ghostty 前台；如果你使用 `tmux` 管理多项目分屏，`cc-notify` 会自动切到对应的 tmux pane。

## 项目结构

```text
cc-notify/
├── notify.py           # 核心通知脚本（三端识别、异步音效、点击跳转）
├── setup.py            # 一键配置脚本（支持 Claude Code / Codex / Antigravity）
├── notify-config.json  # 默认配置模板
├── SKILL.md            # Claude Code /cc-notify 交互配置 Skill
├── audio/
│   └── notify.mp3      # 内置默认提示音
└── README.md
```

## 致谢

灵感来自 [crossoverJie 的 agent-notifier](https://github.com/crossoverJie/skills/tree/main/skills/agent-notifier) —— Hooks > Prompts 的设计理念与跨平台通知方案。
