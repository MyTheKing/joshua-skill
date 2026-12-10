# Orca 内的 Codex 与 Gemini 协作

## 每层的主控

- 以当前 Orca 会话实际运行的模型和本轮消息来源判定角色。直接收到用户目标的终端是本次任务的主控。接到 Orca 派单时保存原 Task ID 和 Dispatch ID，作为当前终端向上游交付的凭据。Orca 设置中的默认 Agent 只决定新会话的默认模型。
- 接单方先独立检查任务和现有实现，再决定自己做哪些、需要谁协助。派出独立且可验收的子任务时，接单方同时成为子任务的主控。允许 Gemini A → Codex B → Gemini C，也允许反向或继续递归。C 交给 B，B 核对并整合后交给 A，A 做整体联调并向用户交付。向直接上游询问或回报使用原派单渠道。
- 保留现有 Skill 的独立复核、独立拟案、实现、审查和验收规则。只有子任务有明确产物或独立验证价值时才开新终端。跟进同一交付时用原 Dispatch。每次下发比父任务更具体的范围，传递已有授权和读写边界，不重复派发祖先任务，不把新的子任务投到正在等结果的上游会话。递归深度使用 Orca 设置。

## 定位与派发

1. 根据 Orca 启动环境识别调用方。CLI 终端使用 `ORCA_TERMINAL_HANDLE`，通过 `orca terminal show --terminal <handle> --json` 核对实际终端和工作区。Orca Chat 根据 `ORCA_AGENT_SESSION_ID` 和本轮 Orca 上下文定位。仅目录重合、目前选中的工作区和终端标题都不能证明调用方身份。启动环境缺身份时按 Orca 返回的身份诊断处理。优先使用 `ORCA_CLI_COMMAND` 指向的 CLI，然后查找 `orca`。macOS 安装在默认位置且 PATH 找不到时，可用 `/Applications/Orca.app/Contents/Resources/bin/orca`。
2. 先读当前版本的 `orca skills get orca-cli` 和 `orca skills get orchestration`。对自定义布局读 `orca skills get orchestration --reference references/low-level-topology.md`。将实际目录与上一步查到的发起方工作区核对，必要时用 `orca worktree current --json` 补查。双模型 ID 为 `codex` 和 `antigravity`，终端命令分别为 `codex` 和 `agy`。派单正文写清目标、原任务来源、绝对目录、可读写范围、验收证据和回报给谁。使用本轮授权和已有项目规则。
3. **CLI 中严格右侧并排**。从当前终端调用 `orca terminal split --terminal "$ORCA_TERMINAL_HANDLE" --direction vertical --command '<接单方命令>' --json`。从回执取得新增终端 handle，再用 `orca terminal list --include-visual-layouts --json` 核对两者属于同一工作区、同一终端标签，且新增叶节点在调用方右侧。用 `orca terminal wait --terminal <新 handle> --for tui-idle --timeout-ms 30000 --json` 等待接单方就绪，再用 `orca orchestration worker-start --environment local --terminal <新 handle> --spec-file <派单文件> --json` 绑定任务。复用空闲且权限模式匹配的协作窗格时省略 split。模型、档位与权限在启动接单 CLI 时设定。
4. **Orca Chat 或允许使用同工作区新标签时**。用 `orca orchestration worker-start --environment local --worktree current --agent <codex|antigravity> --spec-file <派单文件> --json`。此命令按 Orca 的 Chat/CLI 设置打开会话。Chat 没有终端 handle，不能拿它调用 terminal split。若用户要求严格右侧，只有确证同一布局内的实际位置才能汇报右侧成功。默认复用同一检出，共享检出时明确互不重叠的写入范围。用户授权隔离工作时再按项目规则使用独立 worktree。
5. 子工作从接单方当前身份发起，通常省略 `--run`，让 Orca 将新派单绑定到这一层的 Run。不要把父 Run ID 或父 Task ID 当成自己的新派单目标。记录本层 Run、子任务 Task/Dispatch ID 和实际工作区。派出后按 Orca 指示让出当前轮，等待唤醒。使用 `orchestration check` 读取唤醒提示指定的收件箱，用 `worker-show` / `worker-read` 查对应 Dispatch。复盘时可看原有收件记录。收单成功和任务完成分别查证。
6. 收到子任务结果后核实产物、文件差异和实测证据。作为接单方最终只用原 Task/Dispatch ID 向直接上游发送一次 `worker_done`，说明成果、验证、改动和阻塞。作为用户直派主控，负责统一验收、取舍和最终汇报。

如果窗口位置、启动和派单回执有任一不明确，按对应 Orca 错误提示核对原 handle、布局和 Dispatch，遵循回执提供的重放方式，避免重复启动或发单。Orca 内的工程派单使用 Orca 通道。用户指定外部桌面工具或任务确实需要其专属功能时，沿用对应桌面桥的授权与项目绑定。

## 右侧窗格的权限模式

Orca 的 `terminal split --command` 直接运行给定命令。它不会附上 Orca 原生 Agent 启动器配置里的权限参数。用户已为当前 Orca 协作明确授权「完全访问、免逐次审批」时，在新右侧窗格启动时传入对应参数，并在允许继续派发的子任务里传递这一授权。

| 接单模型 | 在明确授权下的终端启动命令 |
| --- | --- |
| Codex | `codex --sandbox danger-full-access --ask-for-approval never` |
| Gemini | `agy --dangerously-skip-permissions --settings '{"trustedWorkspaces":["<已授权项目的绝对路径>"]}'` |

Gemini 的工具审批与目录信任是两个启动步骤。免工具审批不会消除新目录的信任提示。确认用户授权覆盖当前目录后，可用 `--settings` 仅为这个进程信任该目录。用 JSON 序列化准确路径，再把设置作为一个 CLI 参数交给 shell。已有原生会话为项目建立信任时，仍应核对右侧进程就绪。

如果 Gemini 已启动但 Orca 一直在等待就绪，且右侧输入提示以省略号结尾，先给右侧终端留足宽度。可以收起右侧资源管理器或扩大终端窗格，等提示完整后再运行 `terminal wait --for tui-idle`。旧派单状态不明时先查原 Dispatch。

参数只作用于由这次派单启动的本地进程。任务内容仍须遵守原有目录、操作范围和只读约定。未授权该模式的会话使用自身权限配置。如果旧窗格已经停在审批菜单，变更启动参数需要打开新进程，在派单前核对原任务状态。需要完成后仍能看见或继续使用接单窗格时，按 Orca 指南使用 `--keep-open`。
