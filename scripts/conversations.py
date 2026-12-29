import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
from handbook import DEFAULT, absolute, document, encode, load, mask, read, require, settings, sha, write

HOME = Path.home()
CODEX = Path(os.environ.get("CODEX_HOME", HOME / ".codex")).expanduser()
CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR", HOME / ".claude")).expanduser()
GEMINI = Path(os.environ.get("GEMINI_CLI_HOME", HOME)).expanduser() / ".gemini"
SOURCES = {
    "codex": [CODEX / "sessions", CODEX / "archived_sessions"],
    "claude": [CLAUDE / "projects"],
    "gemini": [GEMINI / "tmp"],
    "workbuddy": [HOME / ".workbuddy/projects", HOME / ".workbuddy-ai/projects"],
}
INJECTED = re.compile(
    r"# AGENTS\.md instructions[^\n]*\s*<INSTRUCTIONS>.*?</INSTRUCTIONS>"
    r"|<skill>\s*<name>[^<]*</name>\s*<path>[^<]*</path>.*?</skill>"
    r"|<(?P<tag>environment_context|permissions instructions|system-reminder|command-name|"
    r"local-command-stdout|context_checkpoint)>.*?</(?P=tag)>", re.S)
EXCLUDE = re.compile(r"不记录本次|本次不记录|不要(?:记录|保存|沉淀)(?:本次|这次|本轮|这段)|禁止记录|do not record this", re.I)


def selection(data, entry):
    value = json.loads(data)
    names = value["sources"]
    require(value["entry"] == str(entry) and isinstance(names, list) and all(k in SOURCES for k in names),
            "请核实本机历史来源配置")
    return names


def records(path, start):
    with path.open("rb") as f:
        if path.suffix == ".json":
            items = json.load(f)["messages"]
            require(isinstance(items, list), "会话格式无效")
            yield from enumerate(items[start:], start)
        else:
            f.seek(start)
            for line in f:
                if line.strip():
                    yield start, json.loads(line)
                start += len(line)


def clean_user(text):
    while block := INJECTED.match(text.lstrip()):
        text = text.lstrip()[block.end():]
    return text


def transcript(name, path, start):
    for pos, item in records(path, start):
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        event = name == "codex" and kind == "event_msg"
        if name == "codex":
            if kind not in ("response_item", "event_msg"):
                continue
            data = item["payload"]
            if data.get("phase") == "commentary":
                continue
            if event:
                role = {"user_message": "user", "agent_message": "assistant"}.get(data.get("type"))
            elif data.get("type") == "message":
                role = data.get("role")
            else:
                continue
        elif name == "claude":
            if kind not in ("user", "assistant") or item.get("isMeta"):
                continue
            data = item["message"]
            role = data.get("role", kind)
        elif name == "gemini":
            data = item
            role = "assistant" if kind == "gemini" else kind
        else:
            if kind != "message":
                continue
            data = item
            role = data.get("role")
        if role not in ("user", "assistant"):
            continue
        content = data.get("message" if event else "content")
        if isinstance(content, list):
            content = "\n".join(clean_user(part["text"]) if role == "user" else part["text"]
                                for part in content if isinstance(part, dict)
                                and part.get("type") in (None, "text", "input_text", "output_text")
                                and not part.get("thought") and isinstance(part.get("text"), str))
        if not isinstance(content, str):
            continue
        text = content.strip()
        if role == "user":
            text = clean_user(text).strip()
            if name == "codex" and text.startswith("Another language model started to solve this problem and produced a summary"):
                text = text.partition("## My request:")[2].strip()
        elif name == "codex" and re.fullmatch(r"::browser-complete\{[^\n]*\}", text):
            continue
        if text:
            yield event, pos, role, text, item.get("timestamp")


def messages(name, path, cursor):
    if cursor:
        return cursor["event"], transcript(name, path, cursor["pos"])
    output, events = [], []
    for row in transcript(name, path, 0):
        event, _, role, text, _ = row
        if role == "user" and EXCLUDE.search(text):
            return False, None
        (events if event else output).append(row)
    use_events = bool(events) and {row[2] for row in events} > {row[2] for row in output}
    rows = events if use_events else output
    require(any(row[2] == "user" for row in rows), "没有可提炼的用户消息")
    return use_events, rows


def turns(rows, use_events, since):
    turn, recent = [], False
    for event, pos, role, text, timestamp in rows:
        if event != use_events:
            continue
        if role == "user":
            if turn and recent:
                yield turn
            turn, recent = [pos, text], since is None
        elif turn:
            turn.append(text)
        if turn and not recent:
            if isinstance(timestamp, str) and timestamp:
                timestamp = (int(timestamp) if timestamp.isdigit() else
                             datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp())
            if isinstance(timestamp, (int, float)) and timestamp > 10**12:
                timestamp /= 1000
            if not timestamp or timestamp >= since:
                recent = True
    if turn and recent:
        yield turn


def inventory(names, files, since=None):
    counts, pending = {}, []
    current = os.environ.get("CODEX_THREAD_ID")
    for name in names:
        info = {"files": 0, "pending": 0, "active": 0, "unavailable": 0, "errors": 0}
        counts[name] = info
        for root in SOURCES[name]:
            if not root.is_absolute() or not root.is_dir() or root.is_symlink() or root.parent.is_symlink():
                info["unavailable"] += 1
                continue
            def failed(error):
                info["errors"] += 1

            for folder, dirs, names_in_dir in os.walk(root, onerror=failed):
                folder = Path(folder)
                if folder != root and name != "codex":
                    dirs[:] = ["chats"] if name == "gemini" and folder.parent == root and "chats" in dirs else []
                dirs[:] = sorted(d for d in dirs if not (folder / d).is_symlink())
                for filename in sorted(names_in_dir):
                    path = folder / filename
                    if name == "gemini":
                        if (folder.name != "chats" or not filename.startswith("session-")
                                or path.suffix not in (".json", ".jsonl")):
                            continue
                    elif path.suffix != ".jsonl" or (name != "codex" and folder == root):
                        continue
                    try:
                        if path.is_symlink() or not path.is_file():
                            continue
                        st = path.stat()
                    except OSError:
                        info["errors"] += 1
                        continue
                    key = sha(os.fsencode(path))
                    stamp = [st.st_size, st.st_mtime_ns]
                    info["files"] += 1
                    if files.get(key) != stamp and (since is None or st.st_mtime >= since):
                        if name == "codex" and current and (path.stem == current or path.stem.endswith("-" + current)):
                            info["active"] += 1
                            continue
                        info["pending"] += 1
                        pending.append((name, path, key, stamp))
    return counts, pending


def main(prog):
    parser = argparse.ArgumentParser(prog=prog, description="按工具全量或增量提炼本机历史，默认只显示文件统计")
    parser.add_argument("--config", default=os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", DEFAULT))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--next", action="store_true", help="只读返回下一批用户提问与回答")
    group.add_argument("--ack", metavar="批次指纹", help="仅确认已审查批次的本机进度，不写手册")
    group.add_argument("--daily", metavar="HH:MM", help="只读复盘已启用的每日任务，不更新进度")
    parser.add_argument("--page", type=int, help="定时复盘页码，从 1 开始")
    parser.add_argument("--since", help="定时复盘上次成功执行的起始时间，使用 ISO 日期时间")
    args = parser.parse_args()
    require(args.daily is not None or (args.page is None and args.since is None), "仅定时复盘可指定页码和起始时间")
    require(args.page is None or args.page >= 1, "页码从 1 开始")
    cfg = load(absolute(args.config))
    root, state = settings(cfg)
    entry = document(root, cfg["entry"])
    require(entry.is_file(), "找不到知识库入口")
    config = state / "history.json"
    before = read(config)
    require(before is not None, "请先用 ek setup 选择历史来源并确认")
    names = selection(before, entry)
    since = None
    if args.daily is not None:
        saved = read(state / "daily.json")
        daily = json.loads(saved) if saved is not None else None
        require(daily and daily["entry"] == str(entry) and daily["time"] == args.daily != "off",
                "定时复盘未启用或时间已变更")
        now = datetime.now().astimezone()
        if args.since:
            start = args.since
        else:
            prior_runs = read(state / "progress.json")
            history = json.loads(prior_runs) if prior_runs else {"runs": []}
            require(history.get("knowledge_root", str(root)) == str(root), "维护进度属于其他知识库")
            start = next((run["verified_at"] for run in reversed(history["runs"]) if run["completed"]),
                         daily["enabled_at"])
        since = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        require(since <= now.timestamp(), "起始时间不能晚于当前时间")
    checkpoint = state / "history-progress.json"
    prior = read(checkpoint)
    progress = json.loads(prior) if prior else {"entry": str(entry), "files": {}, "seen": []}
    require(progress["entry"] == str(entry), "历史进度属于其他手册")
    counts, pending = inventory(names, progress["files"], since)
    report = {"sources": counts, "pending": len(pending)}
    if not (args.next or args.ack or args.daily):
        return report
    seen = set(progress["seen"])
    batch, completed = [], []
    page = 1
    size = skipped = duplicates = 0
    full = False
    resume = progress.pop("resume", None) if not args.daily else None
    for name, path, key, stamp in pending:
        if not args.daily and (len(completed) >= 25 or size >= 12000):
            break
        try:
            cursor = resume if resume and resume["key"] == key and resume["stamp"] == stamp else None
            event, rows = messages(name, path, cursor)
            st = path.stat()
            require([st.st_size, st.st_mtime_ns] == stamp, "文件更新中")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            counts[name]["errors"] += 1
            continue
        if rows is None:
            skipped += 1
        start = cursor["offset"] if cursor else 0
        for pos, prompt, *answers in turns(rows or [], event, since):
            question = mask(prompt)
            answer = mask("\n".join(answers))
            text = question + ("\n\n回答\n" + answer if answer else "")
            text = re.sub(r"(?m)^[ \t]*`?[A-Za-z0-9_-]{43}`?[ \t]*(?=\r?$)", "***", text)
            turn_id = sha(question.encode())
            for offset in range(start, len(text), 3000):
                fragment = text[offset:offset + 3000]
                digest = sha(encode([turn_id, offset, fragment]))
                if digest in seen:
                    duplicates += 1
                    continue
                if size + len(fragment) > 12000 or len(batch) == 30:
                    if args.daily and page < (args.page or 1):
                        page += 1
                        batch, size = [], 0
                    else:
                        full = True
                        if not args.daily:
                            progress["resume"] = {"key": key, "stamp": stamp, "pos": pos, "event": event, "offset": offset}
                        break
                batch.append({"source": name, "session": key[:16], "turn": turn_id[:16],
                              "part": offset // 3000 + 1,
                              "text": fragment})
                size += len(fragment)
                seen.add(digest)
            start = 0
            if full:
                break
        if cursor:
            st = path.stat()
            require([st.st_size, st.st_mtime_ns] == stamp, "续扫文件已更新，请重新读取")
        if full:
            break
        progress["files"][key] = stamp
        completed.append(key)
    report.update(excluded=skipped, duplicates=duplicates, completed=len(completed))
    if args.daily:
        require(page == (args.page or 1), "本次复盘没有该页，请重新核实范围")
        return dict(report, items=batch, next_page=page + 1 if full else None,
                    since=datetime.fromtimestamp(since).astimezone().isoformat(), started=now.isoformat())
    digest = sha(encode([sha(before), sha(prior), completed, batch, progress.get("resume")])) if completed or batch else None
    if not args.ack:
        return dict(report, batch=digest, items=batch)
    require(digest and args.ack == digest and read(config) == before, "历史来源、批次或进度已变化，请重新读取")
    progress["seen"] = sorted(seen)
    write(checkpoint, encode(progress), prior)
    return {"acknowledged": digest, "remaining": len(pending) - len(completed)}


def cli(prog="ek history"):
    try:
        print(json.dumps(main(prog), ensure_ascii=False, separators=(",", ":")))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(f"历史提炼未完成。{exc}")


if __name__ == "__main__":
    cli()
