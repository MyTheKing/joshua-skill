# Gemini 主控协作流程

你把需求发给 Gemini 后，由它负责拆分任务和最终交付。Gemini 负责设计、前端交互和文案。涉及独立后端接口、数据存储或自动化测试时，它把工作交给同一项目里的 Codex。Codex 回报改动和测试结果后，Gemini 集成前后端，从实际入口验收，并安排独立复核。

## 协作流程

```mermaid
flowchart LR
    A[用户需求] --> B[Gemini 核对项目与验收目标]
    B -->|界面、交互与文案| C[Gemini 设计并实现]
    B -->|后端、存储与测试| D[Codex 实现并验证]
    C --> E[Gemini 集成并从实际入口验收]
    D -->|按任务编号回报| E
    E --> F[另一会话独立复核]
    F -->|通过| G[Gemini 交付]
    F -->|发现问题| H[对应执行方修复]
    H --> E
```

## 安装与使用

安装共享技能（`team-workflow`、`implementation-verification-loop`）与双端完整配置，请统一在顶层仓库根目录运行 `python3 sync.py sync --target auto`。本目录的 `python3 install.py` 内部也会委托顶层 `sync.py sync --target antigravity` 安装共享技能、Antigravity / `agy` 规则与 Gemini Skills。在根目录用 `python3 sync.py status --target antigravity` 检查结果。

在业务项目里向 Gemini 直接描述需求。Orca 和 cmux 在项目工作区内打开接单端，苹果自带「终端」使用独立窗口，桌面应用通过同一项目的对话协作。

## 工作流文件

- [协作规则](rules/gemini-codex-workflow.md)
- [Gemini 主控 Skill](skills/gemini-codex-workflow/SKILL.md)
- [各入口的派单与回执](skills/gemini-codex-workflow/references/routing.md)
- [实施、审查与验收模板](skills/gemini-codex-workflow/references/templates.md)
