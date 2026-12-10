# Codex 主控协作流程

Codex 按本机实测能力派单。用户要求实施 UI/UX 时，无论整页、局部还是续聊新增项，都由 Gemini 直接设计并修改已授权的前端源码。Codex 负责任务拆分、核对差异、集成和实页验收。视觉参考、交互原型、产品文案和长资料梳理等匹配 Gemini 能力的任务，也按专长交它执行。

两端都可按任务拆出独立子任务，在同项目新建前台会话继续派发，保留已有授权与逐层验收。MCP 发送原派单正文和一个任务编号。前台可见指任务出现在接收端的桌面项目里，发送与收结果由 Skill 和 MCP 完成。

## 协作流程

```mermaid
flowchart LR
    A[用户需求] --> B[Codex 核对现状和项目约束]
    B -->|依赖与后续工程| E[Codex 协调集成]
    B -->|UI 实施或其他匹配专长的任务| C[Gemini 前台直接执行]
    B -->|高返工决策| D[Codex 与 Gemini 独立拟案]
    C --> F[Codex 核对产物与技术契约]
    D --> F
    F -->|只要方案| H[交付方案]
    F -->|收回实施结果| E
    E --> G[Codex 集成及真实入口验收]
```

## 文件与依赖

| 文件 | 用途 |
| --- | --- |
| [Codex 全局规则片段](rules/codex-AGENTS.snippet.md) | 可按需追加到用户级或项目级 `AGENTS.md`，引用 Skill、约束和 MCP。 |
| [工作流 Skill](skills/codex-gemini-workflow/SKILL.md) | 三路分流、设计派单、回收和验收。 |
| [协作约束](skills/codex-gemini-workflow/references/constraints.md) | 项目绑定、授权、多层协作与工具分工。 |
| [设计与实施派单](skills/codex-gemini-workflow/references/design-handoff.md) | 写清谁改源文件、按什么验证、如何交回。 |
| [Gemini 能力与默认分工](skills/codex-gemini-workflow/references/gemini-capabilities.md) | 核对目标机能力，指定合适执行人。 |
| [Gemini 规则片段](rules/gemini-helper.snippet.md) | 选装的副手角色条款，适合目标机已启用反向 Codex 协作时使用。 |
| [MCP 源文件](skills/codex-gemini-workflow/scripts/server.py) | 两个本机 stdio 工具，通过 Antigravity Sidecar 创建和读取专用会话。 |
| [桥接包](transport/README.md) | 现有 `gemini-read-write` Skill、Sidecar 安装器与离线测试。 |

工作流需要 Python 3.10+ 和 Codex。桌面 Gemini 需要已启动并支持 Sidecar 的 Antigravity、本地 Unix 域套接字，以及实际目录对应的唯一项目。在 macOS 苹果自带「终端」中可用 `agy` 时，通过共享 `team-workflow` 即可在新的终端窗口拉起 `agy` 工作并回传结果；其他系统的终端可按随附传输 Skill 操作，桌面链路以目的机的 Sidecar 支持为准。MCP 使用 Python 标准库，协议参考 [stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) 与 [初始化规范](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)。

## 安装与启用

从仓库根目录安装，安装器按当前机器可用的入口配置两端。

```bash
python3 sync.py sync --target auto
python3 sync.py status --target auto
```

在业务项目里直接发任务。Orca 和 cmux 在当前工作区内协作，苹果自带「终端」（macOS）会在新的终端窗口拉起对端工作并回传结果，桌面使用同项目的可见会话。详见 [协作入口](skills/codex-gemini-workflow/references/routing.md) 与 [Orca 分屏及逐级回执](skills/codex-gemini-workflow/references/orca.md)。

## MCP 用法

| 工具 | 参数 | 结果 |
| --- | --- | --- |
| `submit_task` | 真实绝对路径 `workdir`、`title`、有范围的 `message` | `conversation_id`、`task_id` 和核实的 `project_id`。这是接收回执。 |
| `read_result` | 同一 `workdir`、回执中的 `conversation_id` 和 `task_id` | 当前 `state`。`ready=true` 时提供完整的 `reply`。 |

默认新建专用 Gemini 桌面会话。MCP 校验项目与任务标记，只取该任务后、下一条用户消息前的回复。Sidecar 不可用、会话未结束、记录未落盘或已截断时，按 [协作约束](skills/codex-gemini-workflow/references/constraints.md) 处理。原会话追问继续走 `$gemini-read-write`。读写与协作依照本轮任务授权。必须强制只读的场景使用真实权限隔离。

## 试用与自检

可直接用这一条在测试项目里试跑。

> 请设计并实现订单筛选抽屉的桌面和移动端交互，照顾长分类名、加载和失败状态。接入现有筛选接口，再从真实入口验收。

离线自检运行 `python3 check.py`。测试覆盖安装预览、重复安装、冲突保护、规则和配置原样保留，以及 MCP 握手、项目校验、任务与回复匹配。联机验收再确认得到本轮专用会话的实际回复。
