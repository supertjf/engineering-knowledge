import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from links import issues

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")

SKILL = Path(__file__).resolve().parents[1]
DEFAULT = "~/.config/engineering-knowledge/config.json"


SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|(?P<label>(?:(?<![a-z0-9])(?:password|passwd|access[_-]?token|refresh[_-]?token|token|api[_-]?key|client[_-]?secret|secret|cookie|authorization)"
    r"|密码|口令|令牌|密钥|验证码|邀请码)[\"']?[ \t]*[:=：](?!=)[ \t]*(?:(?:bearer|basic)[ \t]+)?"
    r"|(?<![a-z0-9])bearer[ \t]+)(?P<value>\"[^\"\r\n]+\"|'[^'\r\n]+'|[^\s,;，；。|}\]]+)"
    r"|(?<![a-z0-9])(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9_]{20,}|github_pat_[a-z0-9_]{20,})"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)|(?<![a-z0-9._%+-])[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,}", re.I)


def mask(text):
    def replace(match):
        label, value = match["label"] or "", match["value"] or match[0]
        if label and value.lower() in ("string", "number", "boolean", "null", "undefined", "true", "false", "token"):
            return match[0]
        if re.match(r"^(?:token|令牌)[\"']?[ \t]*[:：]", label, re.I) and re.fullmatch(r"[\u4e00-\u9fff]+", value):
            return match[0]
        return label + re.sub(r"[^\r\n]", "*", value)
    return SECRET.sub(replace, text)


def masked_lines(source):
    private_key = False
    for line in source:
        if private_key:
            end = re.search(r"-----END [A-Z ]*PRIVATE KEY-----", line, re.I)
            if not end:
                yield "***"
                continue
            private_key = False
            line = "***" + line[end.end():]
        if "-----" in line:
            private_key = bool(re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", line, re.I)
                               and not re.search(r"-----END [A-Z ]*PRIVATE KEY-----", line, re.I))
        yield mask(line)


def mask_results(data):
    for hit in data.get("results", data.get("files", [])):
        for key in ("heading", "snippet"):
            if key in hit:
                hit[key] = mask(hit[key])
    for key in ("answer", "text"):
        if key in data:
            data[key] = mask(data[key])


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def sha(data):
    return "absent" if data is None else hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def absolute(name):
    path = Path(name).expanduser()
    require(path.is_absolute(), "请使用绝对路径或 ~/ 路径")
    return path.resolve()


def document(root, name, directory=False):
    if directory and name == ".":
        return root
    require(isinstance(name, str) and name and not re.search(r"[\\:\x00-\x1f]", name), "请使用相对路径和 /")
    require(directory or name.lower().endswith(".md"), "仅支持 Markdown 文档")
    path = root
    for part in name.split("/"):
        require(part and not part.startswith(".") and part == part.rstrip(". "), "路径包含非法或隐藏目录")
        path /= part
        require(not path.is_symlink(), "范围内不允许符号链接")
    require(root in path.resolve().parents, "超出知识目录")
    return path


def settings(cfg):
    require(cfg.get("require_confirmation", True) is True, "不支持关闭逐项确认")
    vault = absolute(cfg["vault"])
    root = document(vault, cfg["knowledge_root"], True)
    require(root != SKILL and SKILL not in root.parents and root not in SKILL.parents, "知识目录必须独立于 Skill")
    document(root, cfg["entry"])
    key = sha(os.fsencode(root))[:20]
    state = absolute(cfg.get("state_dir", f"~/.local/state/engineering-knowledge/{key}"))
    for base in (vault, SKILL):
        require(state != base and base not in state.parents and state not in base.parents, "状态目录必须独立于知识库与 Skill")
    return root, state


def sync_status(root, state):
    path = state / "sync.json"
    try:
        if not path.exists() and not path.is_symlink():
            return {"enabled": False, "paused": False}
        from sync import bound
        _, binding = bound(root, path)
        return {"enabled": binding["enabled"] is True, "paused": bool(binding.get("paused"))}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"enabled": False, "paused": True, "error": "请核对本地同步授权与文件权限"}


def write(path, data, before, *, private=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if data is None:
        require(read(path) == before, f"删除前文件发生变化 {path.name}")
        path.unlink()
        return
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(f.name)
    try:
        with f:
            if private and os.name == "nt":
                from win_acl import restrict
                restrict(temp)
            f.write(data)
        require(read(path) == before, f"写入前文件发生变化 {path.name}")
        if before is not None:
            if not private or os.name != "nt":
                temp.chmod(path.stat().st_mode & 0o777)
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read(path):
    require(not path.is_symlink(), "不读写符号链接")
    return path.read_bytes() if path.exists() else None


def setup(args, config):
    cfg = {"vault": args.vault, "knowledge_root": args.root, "entry": args.entry,
           "language": args.language, "require_confirmation": True}
    if args.state:
        cfg["state_dir"] = args.state
    root, state = settings(cfg)
    require(not config.exists() and not config.is_symlink(), "配置已存在，请使用独立配置")
    require(all(p not in config.parents for p in [absolute(args.vault), state, SKILL]), "请将配置放在知识库、状态目录和 Skill 之外")
    entry = document(root, cfg["entry"])
    if args.create:
        require(not entry.exists(), "入口已存在，请直接绑定")
        write(entry, (SKILL / "assets/handbook-template.md").read_bytes(), None)
    require(entry.is_file(), "入口不存在。仅在获准新建时使用 --create")
    write(config, encode(cfg), None)
    return {"config": str(config), "entry": str(entry), "state_dir": str(state)}


def check_section(text, start, section):
    if section == "@document":
        return
    offset = text.index(start)
    boundary = len(text)
    headings = list(re.finditer(r"(?m)^\ufeff? {0,3}(#{1,6})[ \t]+(.+)$", text))
    for heading in reversed(headings):
        if heading.start() > offset or heading[2].strip() != section:
            continue
        for following in headings:
            if following.start() > heading.start() and len(following[1]) <= len(heading[1]):
                boundary = following.start()
                break
        if offset + len(start) <= boundary:
            return
    raise ValueError("原文位置与提案章节不符")


def prepare(root, entry, plan, runs):
    batch, items = plan["batch"], plan["items"]
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", batch) and items, "批次格式错误或未选择条目")
    completed = {i["item"] for r in runs if r["source_run"] == batch for i in r["completed"]}
    old, new, records, ids = {}, {}, [], []
    for item in items:
        i, name = item["id"], item["file"]
        require(type(i) is int and i > 0 and i not in ids and i not in completed, "编号有误、重复或已完成")
        ids.append(i)
        path = document(root, name)
        if name not in old:
            old[name] = new[name] = read(path)
        require(sha(old[name]) == item["base"], f"基线已变化，请重新核对 {name}")
        start, end = item["old"], item["new"]
        section, source = item["section"], item["source"]
        require(all(isinstance(v, str) and v.strip() and "\n" not in v for v in (section, source)), "缺少章节或来源标识")
        require(start != end and (end is None or isinstance(end, str) and end.strip()), "替换内容无效")
        if start is None:
            require(old[name] is None and new[name] is None, "新增文件已经存在")
            new[name] = end.encode()
        else:
            require(isinstance(start, str) and start and new[name] is not None, "缺少目标或原文")
            text = new[name].decode()
            require(text.count(start) == 1, f"原文未唯一命中 {name}")
            if end is None:
                require(not path.samefile(entry) and text == start and new[name] == old[name], "仅可删除完整的非入口原件")
                new[name] = None
            else:
                check_section(text, start, section)
                new[name] = text.replace(start, end, 1).encode()
        if start is None or end is None:
            require(section == "@document", "新增或删除整篇文档时章节须填 @document")
        records.append({"item": i, "sections": [name + " / " + section], "source": source})
    return batch + ":" + ",".join(map(str, ids)), old, new, records


def restore(root, state, version, runs):
    require(re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", version), "请指定本工具生成的备份版本")
    backup = document(state, "backups/" + version, True)
    run = next((r for r in runs if r["backup_version"] == version), None)
    require(run and run.get("files"), "未找到可恢复的成功记录")
    old, new = {}, {}
    for name, info in run["files"].items():
        old[name] = read(document(root, name))
        new[name] = read(document(backup, name))
        require(sha(old[name]) == info["after"], f"当前内容已变更，不能覆盖 {name}")
        require(sha(new[name]) == info["before"], f"备份内容不匹配 {name}")
    return "restore:" + version, old, new, []


def change(args, cfg, root, state):
    progress = state / "progress.json"
    prior = read(progress)
    history = json.loads(prior) if prior is not None else {"runs": []}
    require(history.get("knowledge_root", str(root)) == str(root), "维护进度属于其他知识库")
    runs = history["runs"]
    entry = document(root, cfg["entry"])
    proposal = None
    if args.command == "restore":
        key, old, new, records = restore(root, state, args.version, runs)
        require(all(data is not None or not (root / n).samefile(entry) for n, data in new.items()), "不能移除当前入口")
    else:
        plan = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        proposal = sha(json.dumps([str(root), str(state), cfg["entry"], sorted(set(args.check)), plan],
                                  ensure_ascii=False, sort_keys=True).encode())
        if args.command == "preview":
            require((args.select is None) == (args.proposal is None), "部分预览须同时提供 --select 和原提案 --proposal")
            if args.proposal is not None:
                require(args.proposal == proposal, "原提案指纹不匹配，请核对批次、原文及检查范围")
            selection = args.select
        else:
            selection = args.confirm.partition(":")[2]
        if selection is not None:
            ids = selection.split(",")
            items = [item for item in plan["items"] if str(item["id"]) in ids]
            require([str(item["id"]) for item in items] == ids, "请按原提案顺序指定已确认的编号")
            plan["items"] = items
        key, old, new, records = prepare(root, entry, plan, runs)
    require(len({os.path.normcase(str(document(root, n))).casefold() for n in old}) == len(old), "同一文件请使用统一大小写")
    require(all(old[n] != new[n] for n in old), "存在没有实际修改的文件")
    files = {n: {"before": sha(old[n]), "after": sha(new[n])} for n in old}
    scope = sorted(set(old) | {cfg["entry"]} | set(args.check))
    for name in args.check:
        require(name in new or document(root, name).is_file(), f"引用文件不存在 {name}")
    baseline = issues(root, scope, {})
    expected = issues(root, scope, {n: b.decode() if b is not None else None for n, b in new.items()})
    require(not expected - baseline, f"出现新失效链接 {sorted(expected - baseline)}")
    proof = [str(root), str(state), key, files, records, scope]
    if proposal:
        proof.append(proposal)
    digest = sha(encode(proof))
    report = {"confirm": key, "digest": digest, "files": files, "items": records, "existing_link_issues": len(expected)}
    if args.command == "preview":
        return dict(report, proposal=proposal)
    if args.command == "restore" and args.confirm is None:
        return report
    require(args.confirm == key and args.digest == digest, "确认范围或预览指纹不匹配")
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = state / "backups" / version
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = state / "writing.lock"
    lock.mkdir(mode=0o700)
    written = []
    try:
        require(read(progress) == prior and not backup.parent.is_symlink(), "进度变化或备份目录无效")
        backup.mkdir(mode=0o700, parents=True)
        for name, data in old.items():
            if data is not None:
                target = document(backup, name)
                write(target, data, None)
                require(read(target) == data, "备份验证失败")
        for name, data in new.items():
            write(document(root, name), data, old[name])
            written.append(name)
        require(all(read(document(root, n)) == b for n, b in new.items()), "写入后文件验证失败")
        require(issues(root, scope, {}) == expected, "回读链接检查未通过")
        history["knowledge_root"] = str(root)
        runs.append({"verified_at": datetime.now(timezone.utc).isoformat(),
                     "source_run": key.split(":")[0] if records else key,
                     "backup_version": version, "completed": records, "files": files})
        write(progress, encode(history), prior)
    except BaseException:
        for name in reversed(written):
            write(document(root, name), old[name], new[name])
        raise
    finally:
        lock.rmdir()
    result = {"verified": key, "backup_version": version, "files": files}
    if args.command == "apply" and not args.local_only and (state / "sync.json").is_file():
        from sync import after_apply
        result["sync"] = after_apply(root, state, files)
    return result


def main(prog=None):
    parser = argparse.ArgumentParser(prog=prog, description="工程知识库本地维护")
    parser.add_argument("--config", default=os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", DEFAULT))
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="绑定现有手册，明确新建时加 --create")
    init.add_argument("--vault", required=True)
    init.add_argument("--root", default=".")
    init.add_argument("--entry", required=True)
    init.add_argument("--state")
    init.add_argument("--language", default="zh-CN")
    init.add_argument("--create", action="store_true")
    commands.add_parser("info", help="查看入口与进度位置")
    commands.add_parser("context", help="只读查看入口导航、语言和本地同步状态")
    search = commands.add_parser("search", help="在指定手册中定位关键词，默认查入口")
    search.add_argument("keyword")
    search.add_argument("file", nargs="?")
    search.add_argument("--limit", type=int, default=3, metavar="1-20", help="最多返回的匹配行数，默认 3")
    search.add_argument("--verbose", action="store_true", help="增加匹配行的上下文长度")
    show = commands.add_parser("show", help="默认只读标题与文件指纹")
    show.add_argument("file", nargs="?")
    show.add_argument("--lines", metavar="START:END")
    commands.add_parser("check", help="检查指定文档的本地链接").add_argument("files", nargs="*")
    audit = commands.add_parser("audit", help="只读检查所选文档中的重复内容、规则冲突、失效引用和复核周期")
    audit.add_argument("files", nargs="*")
    audit.add_argument("--days", type=int, default=90, help="长期未更新的参考天数")
    for mode in ("preview", "apply", "restore"):
        sub = commands.add_parser(mode)
        sub.add_argument("--check", action="append", default=[], help="额外核对的引用文档，可重复")
        if mode == "preview":
            sub.add_argument("--select", help="从完整提案中按原顺序选取已确认编号，如 1,3")
            sub.add_argument("--proposal", help="部分预览时校验首次预览的完整提案指纹")
        if mode == "restore":
            sub.add_argument("version")
        if mode == "apply":
            sub.add_argument("--local-only", action="store_true", help="本次只写本地，不触发站点同步")
        if mode != "preview":
            sub.add_argument("--confirm", required=mode == "apply")
            sub.add_argument("--digest", required=mode == "apply")
    args = parser.parse_args()
    config = absolute(args.config)
    if args.command == "init":
        return setup(args, config)
    require(config.is_file(), "尚未绑定手册，请参阅 references/setup.md")
    cfg = load(config)
    root, state = settings(cfg)
    entry = document(root, cfg["entry"])
    require(entry.is_file(), "找不到知识库入口")
    if args.command == "info":
        return {"entry": str(entry), "root": str(root), "language": cfg.get("language", "zh-CN"),
                "progress": str(state / "progress.json"), "backups": str(state / "backups")}
    if args.command == "context":
        navigation, headings = [], []
        with entry.open(encoding="utf-8-sig") as source:
            for number, line in enumerate(masked_lines(source), 1):
                if number > 48 or len(navigation) == 7:
                    break
                line = line.strip()
                target = ""
                if line.startswith("|") and ("[[" in line or "](" in line or "章" in line):
                    title, _, destination = line[1:].partition("|")
                    title = title.strip()
                    link = re.search(r"\[\[([^#|\\\]]+)", destination)
                    if link:
                        target = link[1]
                    elif "章" in destination:
                        target = destination.split("章", 1)[0].strip() + "章"
                elif re.match(r"^[-*+] +\[", line):
                    title = line[2:].strip()
                elif re.match(r"^#{2,3}\s", line):
                    headings.append(f"{number} {line.lstrip('# ')[:38]}")
                    continue
                else:
                    continue
                title = re.sub(r"\[\[([^\]]+)\]\]", lambda m: m[1].split("|")[-1].lstrip("#"), title)
                title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
                if title:
                    item = f"{number} {title[:38]}"
                    if target and len(target) <= 22:
                        item += " → " + target
                    navigation.append(item)
        result = {"entry": str(entry), "language": cfg.get("language", "zh-CN"), "sync": sync_status(root, state),
                  "navigation": navigation or headings[:7]}
        while result["navigation"] and len(encode(result).decode()) > 500:
            result["navigation"].pop()
        return result
    if args.command == "search":
        keyword = args.keyword.strip().lower()
        require(keyword, "请输入非空关键词")
        require(1 <= args.limit <= 20, "--limit 须为 1 到 20")
        name = args.file or cfg["entry"]
        results = []
        heading = ""
        width = 200 if args.verbose else 72
        with document(root, name).open(encoding="utf-8-sig") as source:
            for number, line in enumerate(masked_lines(source), 1):
                text = line.strip()
                if re.match(r"^#{1,6}\s", line):
                    heading = text.lstrip("# ")[:80]
                index = text.lower().find(keyword)
                if index < 0:
                    continue
                start = max(0, index - width // 3)
                results.append({"line": number, "heading": heading, "snippet": text[start:start + width]})
                if len(results) == args.limit:
                    break
        return {"file": name, "results": results}
    if args.command == "show":
        name = args.file or cfg["entry"]
        data = read(document(root, name))
        lines = mask(data.decode("utf-8-sig")).splitlines() if data is not None else []
        if args.lines:
            start, end = map(int, args.lines.split(":"))
            require(1 <= start <= end, "行号从 1 开始且终点不小于起点")
            selected = list(enumerate(lines[start-1:end], start))
        else:
            selected = [(i, s) for i, s in enumerate(lines, 1) if re.match(r"^#{1,6}\s", s)]
        print(f"{name}  {sha(data)}")
        for i, s in selected:
            print(f"{i}  {s}")
        return
    if args.command == "audit":
        require(args.days > 0, "复核天数须为正数")
        files = sorted(set(args.files or [cfg["entry"]]))
        now = datetime.now(timezone.utc).timestamp()
        repeats, rules, stale, conflicts, missing = {}, {}, [], [], []
        for name in files:
            path = document(root, name)
            require(path.is_file(), f"文件不存在 {name}")
            age = int((now - path.stat().st_mtime) / 86400)
            if age >= args.days:
                stale.append({"file": name, "days": age})
            fence = None
            for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
                if marker:
                    if fence is None:
                        fence = marker[1]
                    elif marker[1].startswith(fence):
                        fence = None
                    continue
                if fence or not line.strip():
                    continue
                location = [name, number]
                for ref in re.findall(r"`((?:~/|/Users/)[^`]+)`", line):
                    if not re.search(r"[*?<>$|{}]", ref) and not Path(ref).expanduser().exists():
                        missing.append(location)
                        break
                normalized = re.sub(r"[\s`*_#|]+", "", line).strip("-> ")
                if len(normalized) >= 18:
                    repeats.setdefault(sha(normalized.encode()), []).append(location)
                action = re.search(r"禁止|不得|不允许|允许|必须|可以|启用|关闭|停用", normalized)
                if action and len(normalized) >= 10:
                    key = normalized[:action.start()] + normalized[action.end():]
                    negative = action[0] in ("禁止", "不得", "不允许", "关闭", "停用")
                    if key in rules and rules[key][0] != negative:
                        conflicts.append([rules[key][1], location])
                    rules[key] = (negative, location)
        broken = issues(root, files, {})
        return {"checked": files, "duplicates": [v for v in repeats.values() if len(v) > 1],
                "possibleConflicts": conflicts, "stale": stale, "missingPaths": missing,
                "brokenLinks": len(broken), "affectedFiles": sorted({item.split(" -> ")[0] for item in broken})}
    if args.command == "check":
        files = args.files or [cfg["entry"]]
        for name in files:
            require(document(root, name).is_file(), f"文件不存在 {name}")
        broken = sorted(issues(root, files, {}))
        print(encode({"checked": files, "unresolved": broken}).decode(), end="")
        if broken:
            sys.exit(1)
        return
    return change(args, cfg, root, state)


def cli(prog=None):
    try:
        result = main(prog)
        if result is not None:
            print(encode(result).decode(), end="")
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"未完成操作，原因是 {error}")


if __name__ == "__main__":
    cli()
