# Claude Code CLI 的桌面派单

需要桌面端接手时，先核对当前 CLI 的真实工作区、协作记录和已加载的 MCP。每张任务写明目标、项目、允许的读写范围和完成证据。只读要求写入正文，实际执行遵守接单会话的权限与审批。

## Codex 桌面

使用 `team_codex_desktop`。

1. 运行 `codex_desktop_status` 确认桥在线，再用 `codex_resolve_project(directory)` 核对当前工作区。决定复用会话时用 `codex_threads(directory)` 查同项目会话。
2. 用 `codex_new(directory, message)` 创建接单会话，或用 `codex_send(directory, threadId, message)` 向已核对的同项目会话续发。保存返回的 `dispatchId`。新建时 `threadId` 可能暂为空，继续用原 `dispatchId` 查询即可。
3. 用 `codex_result(directory, dispatchId)` 读取回执。已知 `threadId` 可一并传入。收到 `matched: true`、`status: done` 后核对正文和验收证据。

## Antigravity 桌面

使用 `team_gemini_desktop`。Antigravity 应有与发起端实际目录唯一匹配的项目，Sidecar 应已加载。核对接单会话实际使用的 Gemini 型号。

1. 用 `submit_task(workdir, title, message)` 创建同项目接单会话。保存 `project_id`、`conversation_id` 和 `task_id`。
2. 用 `read_result(workdir, conversation_id, task_id)` 读取本轮回执。返回 `ready: true` 后再按 `reply` 正文验收。

## 受阻时向用户反馈

桥未加载时，说明缺少哪条 MCP 注册、客户端或 Sidecar，给出具体恢复动作。目录匹配失败时，说明发起端真实目录和报错。用户可以确认在桌面端打开同一现有目录。目录信任或权限停在接单端时，主动告诉用户哪个客户端在等待、请求针对哪个目录或操作、需要怎样确认。

发送前确认无法投递时标记「未送达」。发送后超时或回执丢失时标记「送达未确认」，先沿原编号查证并保留任务记录。恢复后核对原任务状态，继续尚未完成的步骤。
