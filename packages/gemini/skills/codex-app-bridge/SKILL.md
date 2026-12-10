---
name: codex-app-bridge
description: 从 Antigravity 桌面向同一项目的可见 Codex 对话发任务，按原派单 ID 收回公开结果。
---

# Antigravity 调用 Codex 桌面

使用统一安装注册的 `team_codex_desktop`。Codex 使用该桌面对话的模型与工具。正文写清目标、当前项目的绝对路径、允许范围、验收证据和回报对象。

| 次序 | 工具与参数 | 核对结果 |
| --- | --- | --- |
| 1 | `codex_desktop_status()` | 本机桌面服务和主窗口就绪 |
| 2 | `codex_resolve_project(directory)` | 规范化目录唯一匹配目标项目 |
| 3 | `codex_threads(directory)` | 续聊时核对原会话属于该项目。新项目可没有历史会话 |
| 4 | `codex_new(directory, message)` 或 `codex_send(directory, threadId, message)` | 记录返回的 threadId 和 dispatchId |
| 5 | `codex_result(directory, dispatchId, threadId?, waitSeconds?)` | waitSeconds 最多 45。未完成时查同一 dispatchId；完成后核对公开回复和实际产物 |

## 电脑控制与通道故障

Codex 桌面接单会话若实际加载 Computer Use（CUA），可操作本机 GUI、复用用户电脑系统已登录浏览器，并按用户明确授权通过飞书等客户端发送文件。凡涉及用户个人账号／登录态的网页或系统应用操作，**必须复用电脑系统已登录浏览器或本机应用，严禁退回 Antigravity 内置隔离浏览器让用户重登**（Antigravity 内置浏览器仅用于本地开发预览、公开免登录页面，或用户主动明确要求使用内置浏览器的场景，且不得绕过用户明确要求走系统登录态的指令）。桥接仅负责投递任务，不提供 CUA；接单方须核对自身工具、目标窗口与正确登录身份（仅用必要范围的账号标识，不要求凭据，无匹配身份时停下回报）。CLI 会话不自动继承桌面工具。发文件／对外操作须仅在用户明确授权且对象可核对时执行，核对内容／文件版本、准确账号／收件人与发送结果；无授权或对象有歧义时只推进准备、不得猜账号。

`NO_SERVICE` 或 `127.0.0.1:9229` 未监听仅是当前通道状态，不代表 Codex 的 CUA 能力不存在。区分两类故障：**发送前已确认桥不可用**（`codex_desktop_status` 返回 `NO_SERVICE` 或 `NO_TARGET`）标为**「未送达」**，保留完整交接单并如实报告；**调用 `codex_new` / `codex_send` 后若发生断线、超时或回执丢失**，标为**「送达未确认」**，先按原 `dispatchId`（`codex_result`）或以原项目／会话（`codex_resolve_project` / `codex_threads`）及消息标记（`[team-desktop-dispatch:<id>]`）查证，**仅在确认为未送达且通道恢复后才可重试**，查证不了则保留交接且不重复发单。若当前 Codex 会话已收到任务且具备工具，直接执行，无需先经桌面桥向自己派单；不得退回 Antigravity 内置浏览器让用户重登，也不得谎报已操作或改用无头 CLI 冒充桌面操作。

确需恢复本机监听时，已获重启授权且草稿已保存后，正常退出 Codex，再用安装好的 Node.js 22+ 运行：

```sh
node "$HOME/.local/share/codex-gemini-config/desktop/gemini-to-codex/launch-codex.mjs" --enable-loopback
```

恢复后重新查询服务、主窗口和项目。`PROJECT_NOT_FOUND` 时核对实际目录与已打开的项目。`ELEMENT_NOT_FOUND` 时检查目标项目在当前桌面是否可见，保留具体失败步骤。`TURN_RUNNING` 时先查原任务。续发前先核对送达状态；得到派单 ID 后沿用原 ID 收执。
