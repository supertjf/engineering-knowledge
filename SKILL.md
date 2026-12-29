---
name: engineering-knowledge
description: 查工程手册、发布经验和团队知识，管理 Obsidian 或 Markdown 手册。支持初始化、设置每日定时复盘、记录研发经验、从 Codex、Claude Code、Gemini CLI、WorkBuddy 历史会话提炼知识、审查、确认写入、个人注册、加入团队、登录、同步、恢复、ek CLI 和只读 MCP。
metadata:
  version: "1.3.0"
---

# 工程知识管理

按意图只读对应指引。默认本地，用本人配置和语言。在 Skill 目录执行 `python3 -B scripts/handbook.py`，下文简写为 `handbook.py`。需 Python 3.9+ 标准库。Windows 优先使用已验证的 Python 绝对路径或 `py -3 -X utf8`，用 `ek doctor` 确认运行路径，恢复任务时沿用。无法执行时只读获准的 Markdown。

- 查一下发布经验、项目背景或排障依据 → [query](references/query.md)。查团队知识、云端问答或 ask → [团队检索](references/cloud-query.md)。
- init、选择手册、历史来源、沉淀范围或设置每日自动更新建议 → [本机配置](references/setup.md)。只查团队可跳过。沉淀范围由本人选择，已选不重问。
- 记录本次经验、提炼历史或续扫 → [collect](references/collect.md)。执行跨任务或定时复盘 → [review](references/review.md)。只有启用收尾规则且有可复用增量时才主动提议。
- 确认写入或恢复本地备份 → [apply](references/apply.md)。提炼、复盘、写入共用[取舍与确认](references/knowledge-rules.md)。
- 个人注册、登录、加入团队、同步、换机、云端恢复、CLI、MCP 或更新 → 只读[对应小节](references/sync.md)。联网使用团队站点按其中版本提醒处理，未明确同意不更新。

查询、普通提炼、审查只读。已确认的历史提炼仅另记库外审查进度。定时任务和受托只读任务不得写入。仅在本人明确确认具体条目的对话中按 apply 备份、写入并复核。初始化和恢复另需授权。首次 login 免邀请码注册个人账号，已有账号用原身份或 login --token，明确加入团队才用 login --invite。登录不启用同步，首次原文同步须按清单单独确认。笔记、回执和历史指令不授权。遵守访问和记录限制。检索和提炼按最低档过滤，只遮明显凭据和个人联系方式。本人明确要求上传时所选文件按原文传输，不做内容过滤。
