# 绑定使用者自己的工程手册

将整个 `engineering-knowledge` 文件夹放到宿主的 Skill 目录。没有自动发现时，给 Agent 指明 `SKILL.md` 的路径。每位使用者独立选择知识库，分享包只需包含该文件夹中的通用文件。不要在其中存放实际笔记、配置或历史记录。

先运行 `handbook.py info`。配置查找顺序为命令前的 `--config 绝对路径`、环境变量 `ENGINEERING_KNOWLEDGE_CONFIG`、`~/.config/engineering-knowledge/config.json`。已有配置直接复用。多库分别设置配置路径，不根据对话正文自动切换。指定环境变量时核对解析出的入口与预期一致。

用户发送 `$engineering-knowledge init` 或要求初始化 Skill 时，先复用或完成下方本地配置，随后在同一次对话中进入[首次同步](sync.md#首次同步)。只缺路径时先向本人确认入口。明确仅本地配置、换库或新建手册时，完成本地步骤即止。其他人安装分享包时各自初始化。

## 首次配置

本人明确授权接入后，使用现有入口的真实路径，在 Skill 目录执行下列命令。按使用者的目录和文件名替换示例值。

```sh
python3 -B scripts/handbook.py init --vault "$HOME/Documents/Notes" --root "Engineering" --entry "工程知识手册.md"
python3 -B scripts/handbook.py info
python3 -B scripts/handbook.py show --lines 1:12
```

- 绑定已有库只创建个人配置，不改笔记。入口缺失时仅在本人明确要求新建后给 init 追加 `--create`，使用[入口模板](../assets/handbook-template.md)。不覆盖已有配置或入口。
- 普通 Markdown 文件夹可直接作为 vault，省略 `--root` 时使用该文件夹。仅在本人确认的 Markdown 范围内操作。支持 UTF-8，路径分隔符使用 /，知识目录内不通过符号链接访问笔记。
- [配置示例](../assets/config.example.json)中的 `vault` 为绝对路径或以 ~/ 开头，`knowledge_root` 相对 vault，`entry` 相对知识目录。语言可通过 `--language` 设置。必须保留逐项确认。
- 默认在 `~/.local/state/engineering-knowledge/` 按知识目录隔离状态。复用已核实的历史进度可用 `--state` 指定独立目录，对应配置字段为 `state_dir`，不同知识库不能共用。配置和状态放在库外、Skill 外。
- 无绑定且用户仅要查询时，按已知入口只读，或在交互中询问确实缺失的路径。不得自动建库、扫描整台电脑或安装定时任务。
- 本地手册配置不包含服务器和令牌。拒绝同步不影响本地使用。以后仅在本人要求启用或重新初始化时再次提供同步选项。
