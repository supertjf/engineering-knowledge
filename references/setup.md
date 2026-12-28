# 初始化本机工程知识库

收到 `$engineering-knowledge init` 或初始化请求时，按下列顺序引导。本人只要登录时直接按[登录云端](sync.md#登录云端)执行。每人独立配置，分享包中不存放实际笔记、配置或历史。

## 检查和选择

先在 Skill 目录运行 `python3 -B scripts/setup.py`，已装 CLI 也可用 `ek setup`。不带确认指纹只预览，不登录、不上传。配置依次取脚本的 `--config 绝对路径`、环境变量 `ENGINEERING_KNOWLEDGE_CONFIG`、`~/.config/engineering-knowledge/config.json`。后续所有命令沿用同一配置，使用 ek 时将 `--config` 放在子命令前。

1. 已有入口直接复用，不再传手册参数。入口缺失或配置无效时先核对路径，不重建。换库须本人指定独立配置，不从对话内容推断切换。
2. 没有入口时，仅列出本机 Obsidian 登记的可用目录和新建选项。列表为空或不可读时允许本人指定现有 Obsidian 库或普通 Markdown 目录。不扫描整机。已有库由本人选定知识子目录和入口，相对路径用 /。含私人笔记的库建议单独建工程子目录。新建默认用 `~/Documents/工程知识库/工程知识手册.md`，也可以在选定子目录中用[模板](../assets/handbook-template.md)建手册。需要在 Obsidian 里使用时，用「打开本地仓库」选择库目录。
3. 一次说明本机将改哪些路径，让本人选需要的项目。仅本地手册即可使用。Codex 可加全局查询规则和只读 MCP，macOS 或 Linux 可加全局 CLI，彼此独立。明确只要本地时不要求登录、同步或安排复盘。已给出的明确选择不再重复询问。
4. 仅收到 init 时，同时提供「只用本地」「登录查团队知识」「登录并预览同步」三种选择，定时只读复盘单独选择，默认不开。已有绑定只说明当前状态。若选中的目录留有旧绑定，先核实账号和范围，说明复用后原有自动同步授权的影响。

## 主动确认沉淀范围

在 init 的本机选择中单独询问「你希望在哪些研发任务结束后，主动向你提出可沉淀到个人工程手册的知识建议？」即使已有手册、已开启全局查询或只用本地，只要 `collection` 为空且本人尚未选择，都要给出以下三个选项。

1. **全局沉淀（推荐）**。所有项目的研发主对话都可在任务结束时按[提炼指引](collect.md)提出建议。选用 `--collect global`。
2. **指定项目沉淀**。请本人确认一个或多个实际项目根目录，使用 `--collect projects`，每个目录追加一次 `--project "绝对路径"`。仅当本次涉及的全部项目都在名单内才主动提炼。
3. **手动沉淀**。仅在本人明确要求时提炼。选用 `--collect manual`。

只提炼当前任务，向本人逐项提议。选择范围不授权写笔记、回扫历史、访问云端、共享或创建定时任务。没有明确答复时不传 `--collect`，其余已选步骤可以继续。已保存选择时展示当前范围，沿用原选择，不反复询问。要求更改时重新预览完整范围，项目列表按本次确认的完整名单替换。

## 执行本机选择

以下是预览示例，替换为本人选择的路径，删去未选的开关。已有手册不加 `--create`。已有配置只传需要补齐的开关。

```sh
python3 -B scripts/setup.py --vault "$HOME/Documents/Notes" --root "Engineering" --entry "工程知识手册.md"
python3 -B scripts/setup.py --vault "$HOME/Documents/工程知识库" --create --agents --cli --mcp
python3 -B scripts/setup.py --collect projects --project "$HOME/Code/项目甲" --project "$HOME/Code/项目乙"
```

- `--vault` 只绑定选定的 UTF-8 手册。`--root` 默认库根目录，`--entry` 默认工程知识手册.md。仅在本人选择新建时加 `--create`。不覆盖已有入口或配置。知识目录内不通过符号链接访问笔记。
- `--agents` 向 `$CODEX_HOME/AGENTS.md`（默认 `~/.codex/AGENTS.md`）追加研发任务先查手册的规则。普通任务只读，提炼与复盘只给建议，本人确认具体条目后才备份并写入。不会授予主动云端检索权限。遇到优先规则、已有标记或独立配置时保持原样，说明跳过原因。
- `--collect` 把选择保存在当前手册的库外状态目录 `collection.json`。在 Codex 下，全局和指定项目还需本人同意在全局 AGENTS.md 追加收尾规则，和 `--agents` 分开选择。切回手动只移除工具生成的完整收尾规则。旧版原样查询规则可保留。遇到自定义冲突、优先规则或独立配置时核对 `rules` 和 `actions`，明确告知未生效项，不覆盖原规则。其他宿主不自动修改 Codex 配置。
- `--cli` 将 `~/.local/bin/ek` 链接到当前 Skill。若目录不在 PATH 中，给出可直接用的绝对路径及当前终端的 `export PATH="$HOME/.local/bin:$PATH"`，不改 shell 配置。
- `--mcp` 使用 Codex CLI 注册 `engineering-knowledge`，以当前 Python 启动 Skill 的只读服务，不依赖全局 ek。保留同名服务。未安装 Codex CLI 时报告跳过，不代装。CLI 和 MCP 都要保留当前 Skill 路径。

核对返回的入口、actions 和跳过项。仅当本次本人已同意这些具体操作，才在原命令后追加 `--confirm "本次返回的 digest"` 执行。没有 digest 就不执行。计划变化重新预览，中断后按实际状态补缺，不重做已完成项。本机指纹不能用于云端操作。

用 `python3 -B scripts/handbook.py info` 核对入口。按需复查 `ek local info` 和 `python3 -B scripts/setup.py --agents --cli --mcp` 中所选项。全局规则和 MCP 从新对话加载。区分已注册与登录后实际连通，不展示原始 MCP 配置或凭据。

沿用[配置结构](../assets/config.example.json)，默认在 `~/.local/state/engineering-knowledge/` 按知识目录隔离状态。需要指定语言或已有进度目录时，经授权用 `handbook.py init` 的 `--language`、`--state` 选项。配置和状态放在库外、Skill 外，不同库不能共用状态。

## 可选的团队功能和复盘

- 登录和同步分别选择。只查团队知识只需[登录](sync.md#登录云端)。saved_login 仅表示有保存记录，未绑定不代表未登录。复用已有身份，已有令牌用 `login --token --no-browser`，新成员用 `login --no-browser` 凭团队邀请码注册。本人在私人终端隐藏输入，绝不在聊天中索取凭据。登录失败不另行注册。
- 只有本人选择开启同步时才进入[首次同步](sync.md#首次同步)，单独预览并确认原文、范围、清单、管理员权限和持续授权。已经绑定先查状态，不重新注册或重复首传。拒绝或暂缓不影响本地使用。
- 定时只读复盘单独选择。本人明确要求并确认频率、时间、时区和资料范围后，用宿主的任务调度能力先核对同一手册已有任务，避免重复。只为确认的范围创建，回读时间和状态。任务指定当前配置、`$engineering-knowledge review` 和[只读审查](review.md)，只给建议，不改文件、进度，不上传或派发写入。没有调度权限时说明未创建，可手动执行 review，不改系统计划任务。
- 最后简要列出实际入口、已完成、跳过和待本人操作的项目。缺少团队凭据或调度能力不阻塞本机配置。
