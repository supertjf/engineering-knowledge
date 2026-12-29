# 初始化本机工程知识库

仅在使用目的不明时，给出「查云端知识」和「管理个人手册」两项。只查云端直接按[登录云端](sync.md#登录云端)或[团队检索](cloud-query.md)执行，无需本机初始化。`$engineering-knowledge init` 进入个人手册配置，登录、同步、CLI 和 MCP 在本人需要时再引导。每人独立配置，分享包中不存放实际笔记、配置或历史。

## 检查和选择

先在 Skill 目录运行 `python3 -B scripts/setup.py`，已装 CLI 也可用 `ek setup`。不带确认指纹只预览，不登录、不上传。配置依次取脚本的 `--config 绝对路径`、环境变量 `ENGINEERING_KNOWLEDGE_CONFIG`、`~/.config/engineering-knowledge/config.json`。后续所有命令沿用同一配置，使用 ek 时将 `--config` 放在子命令前。

Windows 先在 PowerShell 用 `py -3 -X utf8 -B scripts/ek.py doctor` 或已安装的 `ek doctor` 核实运行环境。若 `python` 或 `python3` 只是 WindowsApps 商店占位程序，优先复用已登记 MCP 的 Python、`py -0p` 或 `uv python list --only-installed` 中现有的 Python 3.9+。用 `& '解释器绝对路径' -X utf8 -B '脚本绝对路径' doctor` 实际验证，不自动安装第二套运行时。后续和中断摘要保留 `doctor` 或初始化预览返回的 `python` 和 `cli_script` 绝对路径，在同一设备继续用该解释器启动该脚本。不要根据 PATH 缺少别名判定 Python 未安装。

1. 已有入口直接复用，不再传手册参数。入口缺失或配置无效时先核对路径，不重建。换库须本人指定独立配置，不从对话内容推断切换。
2. 没有入口时，仅列出本机 Obsidian 登记的可用目录和新建选项。列表为空或不可读时允许本人指定现有 Obsidian 库或普通 Markdown 目录。不扫描整机。已有库由本人选定知识子目录和入口，相对路径用 /。含私人笔记的库建议单独建工程子目录。新建默认用 `~/Documents/工程知识库/工程知识手册.md`，也可以在选定子目录中用[模板](../assets/handbook-template.md)建手册。需要在 Obsidian 里使用时，用「打开本地仓库」选择库目录。
3. 首次只问缺失的手册选择、历史来源、收尾沉淀范围和每日复盘偏好，能一次选择就合并询问。沿用已给出的明确选择和已有配置，说明本次会改哪些路径。若所选目录留有旧绑定，先核实账号、范围和原有自动同步授权的影响。仅本地使用无需登录。全局查询规则、CLI、只读 MCP、同步和定时复盘彼此独立，不默认开启。

## 历史来源

首次初始化或已安装但未选过来源时，展示多选「☑ Codex　☐ Claude Code　☐ Gemini CLI　☐ WorkBuddy」。每项覆盖本机该工具可访问的全部用户会话，不限日期、项目或工作目录，Codex 包括归档。纯云端、已删除、无法读取或格式不支持的记录不在可提炼范围内。只取用户提问和助手回答。说明会分批审查并在库外记进度，原始会话不上传知识站点。

预览里 `history_sources` 为空值表示尚未设置，空列表表示已关闭。首次绑定默认预选 Codex，沿用已确认的完整名单。新建或绑定时可同时传 `--history codex claude gemini workbuddy`，已有手册用 `ek setup --history codex gemini` 等按选择替换，全部取消用 `--history none`。新增来源首次全量，取消暂停，重选沿用进度。与下方 `--collect` 独立。

按下方指纹流程确认并执行后，首次启用或新增、重选来源时直接按[历史提炼](collect.md#历史提炼)开始处理。仅预览、普通查询、安装 CLI 或配置 MCP 不触发历史读取。

## 主动确认沉淀范围

在 init 的本机选择中询问「你希望在哪些研发任务结束后，主动向你提出可沉淀到个人工程手册的知识建议？」即使已有手册、已开启全局查询或只用本地，只要 `collection` 为空且本人尚未选择，都要给出以下三个选项。

1. **全局沉淀（推荐）**。所有项目的研发主对话都可在任务结束时按[提炼指引](collect.md)提出建议。选用 `--collect global`。
2. **指定项目沉淀**。请本人确认一个或多个实际项目根目录，使用 `--collect projects`，每个目录追加一次 `--project "绝对路径"`。仅当本次涉及的全部项目都在名单内才主动提炼。
3. **手动沉淀**。仅在本人明确要求时提炼。选用 `--collect manual`。

收尾时仅主动提炼当前任务，向本人逐项提议。收尾规则中的「不回扫历史」仅限这个触发场景，不关闭已选历史来源，不阻止本人明确要求的历史提炼或续扫。选择范围不授权写笔记、回扫历史、访问云端、共享或创建定时任务。没有明确答复时不传 `--collect`，其余已选步骤可以继续。已保存选择时展示当前范围，沿用原选择，不反复询问。要求更改时重新预览完整范围，项目列表按本次确认的完整名单替换。

## 每日复盘

首次初始化或已有手册尚未选择时，先核对该手册已有的定时任务。已有任务时沿用原设置，不主动创建、改时或暂停。没有任务时将每日偏好列为单独一项询问「是否每天按本机时间 17:30 自动提炼已选来源的新对话，生成知识更新建议？确认后才写入手册。」给出「每天 17:30」「其他时间」「不开启」。列出已选工具和本机时区。来源全关时不创建。未安装 CLI 时用已核实的 Python 和脚本路径代替 `ek`。默认关闭，未明确选择时不传参数，不用「都同意」推断启用可选项，其他配置照常继续。已保存偏好不重复询问。修改来源时说明每日任务也跟随变更。

1. 本人同意后，默认用 `ek setup --daily`，自定义用 `ek setup --daily 19:00`，明确不开启或要求关闭用 `ek setup --daily off`。可与手册和来源一起配置。按下方预览指纹执行。不因选择每日复盘开启同步或自动写入。
2. 确认后先处理 `host_task`，再开始耗时的历史提炼。中断后先查宿主状态，已有明确授权但缺少任务参数时可沿用原选择重新生成。本机 `daily` 仅记录偏好，空值表示尚未选择。CLI 只生成任务参数，由有权读取该设备会话的宿主实际调度。按手册入口和任务名核对已有任务。遇到多个匹配或已有不同范围的复盘，先核实，不覆盖或重复创建。
3. `ensure` 时，按宿主本地时区每天运行一次，包含周末，沿用返回的 name、time、prompt。Codex 使用 `automation_update` 创建启用的 heartbeat，结果发到当前对话。同一任务已启用且一致就复用，改时间或恢复时更新原任务，保留原 ID、目标对话和其他设置。`pause` 仅暂停用户明确要求关闭的对应任务，不存在则不创建。
4. 回读宿主任务的 ID、时间、时区、状态和目标对话，核实后再报告启用或暂停。CLI 返回 `daily_status` 未核实时只证明本地已保存偏好。无调度能力、未完成授权或未核实成功时如实说明，不改系统计划任务。可用相同的配置命令重新生成任务。运行时按[每日复盘](review.md#每日复盘)处理。

## 执行本机选择

以下是预览示例，替换为本人选择的路径，删去未选的开关。已有手册不加 `--create`。已有配置只传需要补齐的开关。

```sh
python3 -B scripts/setup.py --vault "$HOME/Documents/Notes" --root "Engineering" --entry "工程知识手册.md"
python3 -B scripts/setup.py --vault "$HOME/Documents/工程知识库" --create --collect manual
python3 -B scripts/setup.py --collect projects --project "$HOME/Code/项目甲" --project "$HOME/Code/项目乙"
```

- `--vault` 只绑定选定的 UTF-8 手册。`--root` 默认库根目录，`--entry` 默认工程知识手册.md。仅在本人选择新建时加 `--create`。不覆盖已有入口或配置。知识目录内不通过符号链接访问笔记。
- `--agents` 向 `$CODEX_HOME/AGENTS.md`（默认 `~/.codex/AGENTS.md`）追加研发任务先查手册的规则。普通任务只读，提炼与复盘只给建议，本人确认具体条目后才备份并写入。不会授予主动云端检索权限。遇到优先规则、已有标记或独立配置时保持原样，说明跳过原因。
- `--collect` 把选择保存在当前手册的库外状态目录 `collection.json`。在 Codex 下，全局和指定项目还需本人同意在全局 AGENTS.md 追加收尾规则，和 `--agents` 分开选择。切回手动只移除工具生成的完整收尾规则。兼容旧版原样查询规则，不重复追加。旧版收尾规则在本人确认同一范围的 `--collect global` 或 `--collect projects` 预览后原位更新，不更改历史来源。遇到自定义冲突、优先规则或独立配置时核对 `rules` 和 `actions`，明确告知未生效项，不覆盖原规则。其他宿主不自动修改 Codex 配置。
- `--cli` 在 macOS/Linux 将 `~/.local/bin/ek` 链接到当前 Skill，在 Windows 创建 `~/.local/bin/ek.cmd`，固定当前 Python 和脚本的绝对路径，启用 UTF-8。已有其他同名命令或文件时保留原状。目录不在 PATH 时，可直接用 `doctor` 返回的 `cli_path`。仅在当前终端临时启用可用 `export PATH="$HOME/.local/bin:$PATH"`，PowerShell 用 `$env:Path = "$HOME\.local\bin;$env:Path"`。不改系统 PATH 或 shell 配置。
- `--mcp` 使用 Codex CLI 注册 `engineering-knowledge`，以当前 Python 启动 Skill 的只读服务，不依赖全局 ek。保留同名服务。未安装 Codex CLI 时报告跳过，不代装。CLI 和 MCP 都要保留当前 Skill 路径。

核对返回的入口、actions 和跳过项。仅当本次本人已同意这些具体操作，才在原命令后追加 `--confirm "本次返回的 digest"` 执行。没有 digest 就不执行。计划变化重新预览，中断后按实际状态补缺，不重做已完成项。本机指纹不能用于云端操作。

用 `python3 -B scripts/handbook.py info` 核对入口。按需复查 `ek local info` 和 `python3 -B scripts/setup.py --agents --cli --mcp` 中所选项。全局规则和 MCP 从新对话加载。区分已注册与登录后实际连通，不展示原始 MCP 配置或凭据。

沿用[配置结构](../assets/config.example.json)，默认在 `~/.local/state/engineering-knowledge/` 按知识目录隔离状态。需要指定语言或已有进度目录时，经授权用 `handbook.py init` 的 `--language`、`--state` 选项。配置和状态放在库外、Skill 外，不同库不能共用状态。

## 可选的团队功能和复盘

- 登录和同步分别选择。查云端知识只需[登录](sync.md#登录云端)。`saved_login` 仅表示有保存记录，未绑定不代表未登录。`ek login` 复用已有身份，首次可免邀请码注册个人账号。已有令牌用 `ek login --token`，加入团队或凭邀请注册用 `ek login --invite`。仅核实身份可追加 `--no-browser`。本人在私人终端隐藏输入，绝不在聊天中索取凭据。登录失败不另行注册。
- 只有本人选择开启同步时才进入[首次同步](sync.md#首次同步)，单独预览并确认原文、范围、清单和持续授权。个人库和历史版本仅本人可读，加入团队后仍需本人主动提交共享，管理员仅可审核提交的版本和文档。已经绑定先查状态，不重新注册或重复首传。拒绝或暂缓不影响本地使用。
- 最后简要列出实际入口、已完成、跳过和待本人操作的项目。缺少团队凭据或调度能力不阻塞本机配置。
