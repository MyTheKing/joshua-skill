# Claude Code 协作包

Claude Code CLI 可主控并向 Codex 桌面、Antigravity 桌面派单和读取本轮回执。也可在已配置的 cmux 或 macOS「终端」协作中从其他 CLI 接单。

| 内容 | 文件 |
| --- | --- |
| Claude 加载的协作规则 | [claude-team-workflow](skills/claude-team-workflow/SKILL.md) |
| 两条桌面桥的配置源 | [desktop-mcp.template.json](desktop-mcp.template.json) |
| 具体工具参数、回执和排障 | [桌面桥操作说明](skills/claude-team-workflow/references/desktop-bridges.md) |
| Codex 桌面共用程序 | [gemini-to-codex](../../desktop/bundle/gemini-to-codex/) |
| Antigravity 桌面共用程序 | [codex-to-gemini](../../desktop/bundle/codex-to-gemini/) |

在仓库根目录按实际客户端选择入口并启用协作。安装器会填入本机程序路径，把选中的 MCP 合并到 `~/.claude.json` 的 `mcpServers`。设置了 `CLAUDE_CONFIG_DIR` 时写入该目录下的 `.claude.json`。安装完成后重开 Claude CLI，会话才能读取新的工具注册。[初始化与安装](../../README.md#2-初始化并确认实际客户端)
