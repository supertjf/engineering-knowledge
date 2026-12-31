import argparse
import atexit
import base64
import getpass
import http.client
import io
import json
import os
import re
import stat
import sys
import unicodedata
import webbrowser
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from urllib.parse import urlencode, urlsplit

sys.dont_write_bytecode = True
from handbook import DEFAULT, SKILL, absolute, document, encode, load, mask, mask_results, read, require, settings, sha, write

LIMIT = 10 * 1024 * 1024
CLOUD = "https://engineering-knowledge-hub-tbb.wukai9091.chatgpt.site"
used_cloud = False
connection = None
last_session = None
LOGIN = Path.home() / ".config/engineering-knowledge/site-login.json"
ATTACHMENTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}
EXCLUDED = {"backup", "backups", "node_modules", "dist", "build", "vendor", "src", "scripts", "logs", "备份", "聊天"}
WARNING = ("授权范围内的笔记按原文同步，不脱敏、不按内容或敏感词筛选。账号、验证码等原文会保留在云端历史中。"
           "无论是否加入团队，本站超级管理员都能在网页端查看、检索和下载已同步的个人库及历史版本。自建站点按其权限规则处理。"
           "确认后同步本次清单，后续 apply 自动同步完整变更文件和已托管删除，失败项在下次 apply 时重试。")


class AuthorizationError(ValueError):
    pass


def endpoint(server):
    url = urlsplit(server)
    require(url.hostname and url.path in ("", "/") and url.username is None and not url.query and not url.fragment
            and not re.search(r"[\s\\\x00-\x1f\x7f]", server), "仅允许站点根地址")
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    require(url.scheme == "https" or local and url.scheme == "http", "非本机站点必须使用 HTTPS")
    return url


@atexit.register
def close_connection():
    global connection
    if connection:
        connection[2].close()
        connection = None


def request(binding, route, payload=None, archive=False, method=None, raw=False):
    global used_cloud, connection, last_session
    url = endpoint(binding["server"])
    client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    query = route in ("session", "mcp") or route.startswith("search?")
    reuse = query and connection and connection[0] == url and monotonic() < connection[1]
    if reuse:
        conn = connection[2]
        connection = None
    else:
        close_connection()
        conn = client(url.hostname, url.port, timeout=8 if query else 20)
    try:
        headers = {"Content-Type": "application/json"}
        if binding["server"].rstrip("/") == CLOUD:
            headers["X-EK-Update-Check"] = "1"
        if route == "mcp":
            headers["Accept"] = "application/json, text/event-stream"
            params = payload.get("params", {})
            version = params.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion")
            if version:
                headers["MCP-Protocol-Version"] = version
                headers["Mcp-Method"] = payload["method"]
                if payload["method"] == "tools/call":
                    headers["Mcp-Name"] = params["name"]
        if route not in ("invitations/redeem", "register"):
            headers["Authorization"] = "Bearer " + binding["token"]
        body = encode(payload) if payload is not None else None
        verb = method or ("POST" if body is not None else "GET")
        try:
            conn.request(verb, "/api/" + route, body, headers)
            response = conn.getresponse()
        except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
            if not reuse:
                raise
            conn.close()
            conn.request(verb, "/api/" + route, body, headers)
            response = conn.getresponse()
        if route == "invitations/redeem":
            require(response.status != 403, "邀请无效、已使用、已过期或已被撤销")
        if route == "register" and not 200 <= response.status < 300:
            reason = "尝试次数过多，请稍后重试" if response.status == 429 else "未收到可识别的站点错误详情"
            if response.getheader("Content-Type", "").split(";")[0].strip().lower() == "application/json":
                try:
                    result = json.loads(response.read(4096))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    result = None
                detail = result.get("error") if isinstance(result, dict) else None
                if isinstance(detail, str) and detail.strip() and detail.isprintable() and "<" not in detail:
                    if "invite" in payload:
                        detail = detail.replace(payload["invite"], "***")
                    reason = re.sub(r"[A-Za-z0-9_-]{43,}", "***", mask(detail.strip()))[:200]
            raise ValueError(f"注册失败（HTTP {response.status}）。{reason}")
        if route == "join":
            require(response.status not in (400, 403, 409), "邀请码不可用、人数已满或账号已加入团队")
        if response.status == 403 and (route.startswith("libraries/public") or route.startswith("search?")):
            raise ValueError("无权访问该知识库。团队公共库需要先加入团队，请使用 ek login --invite")
        if response.status == 401:
            last_session = None
            raise AuthorizationError("令牌无效或账号已停用，请核实授权")
        require(response.status != 429, "尝试次数过多，请稍后重试")
        require(response.status != 413, "请求过大，请缩小同步范围或分批上传")
        require(response.status != 409, "远端已发生变化，请重新预览")
        require(200 <= response.status < 300, f"站点返回 HTTP {response.status}，请核实地址、授权和文件范围")
        if "X-EK-Update-Check" in headers:
            used_cloud = True
        data = response.read(6 * LIMIT + 1)
        require(len(data) <= 6 * LIMIT, "响应过大")
        if archive:
            require(data.startswith((b"PK\003\004", b"PK\005\006")), "响应不是 ZIP 文件")
            return data
        if raw:
            return data
        result = json.loads(data)
        if query and not response.will_close:
            connection = (url, monotonic() + 5, conn)
        return result
    finally:
        if not connection:
            conn.close()


def session_user(binding):
    global last_session
    key = (binding["server"], binding["token"])
    if last_session and last_session[0] == key and monotonic() < last_session[1]:
        return last_session[2]
    user = request(binding, "session")["user"]
    if user and user["active"]:
        last_session = (key, monotonic() + 5, user)
    return user


def check_account(binding):
    user = session_user(binding)
    if not user or not user["active"]:
        raise AuthorizationError("令牌无效或账号已停用，请核实授权")
    if user["username"] != binding["username"] or user["id"] != binding.get("userId", user["id"]):
        raise AuthorizationError("账号与授权不匹配")
    return user["id"]


def prompt_token(invite=False):
    variable = "ENGINEERING_KNOWLEDGE_INVITE" if invite else "ENGINEERING_KNOWLEDGE_TOKEN"
    label = "团队邀请码" if invite else "本人令牌"
    token = os.environ.get(variable)
    if token is None:
        require(sys.stdin.isatty(), f"请在个人终端输入{label}，或配置 {variable}。已有账号请使用 login --token")
        token = getpass.getpass(label + "（隐藏输入）")
    require(re.fullmatch(r"[!-~]{1,256}", token), label + "格式不正确")
    return token


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    if os.name == "nt":
        from win_acl import is_private
        return not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and is_private(path)
    return info.st_uid == os.getuid() and info.st_mode & 0o777 == 0o600


def cloud_account(config, manual=False, register=False, new_only=False, readonly=False, invite=False):
    if os.path.lexists(LOGIN):
        require(private_file(LOGIN), "登录文件必须为本人独立的私密文件，请核对 Windows ACL 或 600 权限")
    before = read(LOGIN)
    saved = None
    if before is not None:
        saved = json.loads(before)
        require(isinstance(saved, dict) and saved.get("server") == CLOUD, "登录文件与站点不匹配")
    elif config.is_file():
        root, state = settings(load(config))
        path = state / "sync.json"
        if path.exists() or path.is_symlink():
            _, sync = bound(root, path)
            if sync["server"].rstrip("/") == CLOUD:
                saved = sync
    require(not new_only or saved is None, "登录身份已变化，请重新预览")
    user_id = saved.get("userId") if saved is not None else None
    if manual:
        token = prompt_token()
        if saved is not None and user_id is None:
            require(saved["token"] == token, "无法核对原账号，请先确认原身份")
    elif saved is not None:
        token = saved["token"]
    else:
        require(register, "尚未登录云端，请先运行 sync.py login")
        registration = {"invite": prompt_token(invite=True)} if invite else {}
        lock = LOGIN.with_suffix(".lock")
        lock.mkdir(mode=0o700, parents=True)
        try:
            require(read(LOGIN) is None, "登录状态已变化，请重试")
            result = request({"server": CLOUD}, "register", registration)
            token, new = result["token"], result["user"]
            require(new["role"] == "member" and new["active"] and type(new["id"]) is int
                    and re.fullmatch(r"[\w-]{43}", token, re.ASCII), "站点返回的注册信息无效")
            user_id = new["id"]
            before = encode({"server": CLOUD, "token": token, "userId": user_id})
            write(LOGIN, before, None, private=True)
        finally:
            lock.rmdir()
    require(re.fullmatch(r"[\w-]{43}", token, re.ASCII), "云端令牌格式不正确")
    auth = {"server": CLOUD, "token": token}
    user = session_user(auth)
    require(user and user["active"] and type(user["id"]) is int, "令牌无效或账号已停用，请联系超级管理员")
    require(user_id is None or user_id == user["id"], "令牌属于其他账号，已保留原身份")
    if invite and saved is not None and not user.get("team"):
        user = request(auth, "join", {"invite": prompt_token(invite=True)})["user"]
        require(user["id"] == user_id and user["team"], "加入团队后账号未核实")
    auth["userId"] = user["id"]
    if manual and config.is_file():
        root, state = settings(load(config))
        path = state / "sync.json"
        if path.exists() or path.is_symlink():
            prior, binding = bound(root, path)
            if binding["server"].rstrip("/") == CLOUD:
                require(binding["userId"] == user["id"] and binding["username"] == user["username"],
                        "新令牌与本地同步账号不一致，已保留原身份")
                binding["token"] = token
                if binding.pop("paused", None) and binding.get("original") is True:
                    binding["enabled"] = True
                if encode(binding) != prior:
                    write(path, encode(binding), prior, private=True)
    if not readonly and encode(auth) != before:
        require(before is not None or not LOGIN.with_suffix(".lock").exists(), "正在注册，请稍后再试")
        write(LOGIN, encode(auth), before, private=True)
    return auth, user


def cloud_command(args, config):
    login = args.command == "login"
    auth, user = cloud_account(config, manual=login and args.token, register=login, invite=login and args.invite)
    if not login:
        user = request(auth, "profile", {"name": args.name.strip()}, method="PATCH")["user"]
        status = "已更新显示名称"
    elif args.no_browser:
        status = "已验证登录身份"
    else:
        ticket = request(auth, "login-ticket", {})["ticket"]
        require(re.fullmatch(r"[\w-]{43}", ticket, re.ASCII), "登录票据格式错误")
        require(webbrowser.open(CLOUD + "/#skill-login=" + ticket), "无法打开浏览器，已保留账号，请在图形环境重试")
        status = "已请求浏览器登录"
    return {"status": status, "server": CLOUD, "username": user["username"], "role": user["role"],
            "team": user.get("team")}


def selected(name, binding):
    name = unicodedata.normalize("NFC", name)
    return (any(base == "." or name.startswith(unicodedata.normalize("NFC", base) + "/") for base in binding["directories"])
            or any(name == unicodedata.normalize("NFC", item) for item in binding["include"]))


def in_scope(name, binding):
    ext = Path(name).suffix.lower()
    return (selected(name, binding) and not ignored(name)
            and (ext == ".md" or binding["attachments"] and ext in ATTACHMENTS))


def ignored(name):
    return any(part.startswith(".") or part.lower() in EXCLUDED or re.search(
        r"(?:^|[-._ ])(?:bak|backup|备份)(?:$|[-._ ])", part, re.I)
               for part in name.split("/"))


def candidates(root, binding):
    names = set()
    for name in binding["include"]:
        target = document(root, name, True)
        if name not in binding["directories"]:
            names.add(name)
            continue
        for folder, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if not ignored(d) and not (Path(folder) / d).is_symlink()]
            for file in files:
                names.add((Path(folder) / file).relative_to(root).as_posix())
    existing = {unicodedata.normalize("NFC", name) for name in names}
    return names | (binding["tracked"].keys() - existing)


def scan(root, binding, pending=None):
    require(root.is_dir(), "知识目录不存在")
    tracked = binding["tracked"]
    names = candidates(root, binding) if pending is None else pending.keys()
    contents, local, skipped, deleted, paths = {}, {}, [], [], {}
    total = 0
    for name in sorted(names):
        if not in_scope(name, binding):
            continue
        if (root / name).is_symlink():
            skipped.append(name)
            continue
        path = document(root, name, True)
        key = unicodedata.normalize("NFC", name)
        require(key not in paths, "存在规范化后重名的文件")
        paths[key] = name
        if not path.exists():
            if pending is not None and pending[name] != "absent":
                skipped.append(name)
            elif key in tracked or key in binding.get("attempted", {}):
                deleted.append(key)
        else:
            require(path.is_file() and path.stat().st_nlink == 1 and path.stat().st_size <= LIMIT, "仅可同步单个不超过 10 MiB 的独立普通文件")
            data = read(path)
            digest = sha(data)
            if pending is not None and digest != pending[name]:
                skipped.append(name)
                continue
            if name.lower().endswith(".md"):
                data.decode("utf-8")
            total += len(data)
            require(total <= 5 * LIMIT and len(local) < 2000, "知识库上限为 50 MiB 和 2000 个文件")
            contents[key] = data
            local[key] = digest
    return contents, local, skipped, deleted, paths


def changes(root, binding, pending=None, new_account=False):
    contents, local, skipped, removed, paths = scan(root, binding, pending)
    tracked = binding["tracked"]
    if new_account:
        snapshot = {"version": 0, "files": []}
    elif pending is not None and not local and not removed:
        return {"skipped": skipped, "status": "未上传"}, None
    else:
        check_account(binding)
        snapshot = request(binding, "libraries/me")
    remote = {f["path"]: f["sha256"] for f in snapshot["files"]}
    deleted = sorted(set(removed) & remote.keys())
    changed = sorted(k for k in local if local[k] != remote.get(k))
    attempted = binding.get("attempted", {})
    conflicts = [k for k in changed + deleted if tracked.get(k) != remote.get(k)
                 and attempted.get(k) != remote.get(k, "absent")]
    remote_only = [] if pending is not None else sorted(
        k for k in remote.keys() - local.keys() - tracked.keys() if in_scope(k, binding))
    summary = {"server": binding["server"], "username": binding["username"], "version": snapshot["version"],
               "include": binding["include"], "attachments": binding["attachments"], "original": True,
               "changed": changed, "deleted": deleted, "conflicts": conflicts, "skipped": skipped,
               "remoteOnly": remote_only,
               "adopt": sorted(k for k in local if k not in tracked and remote.get(k) == local[k])}
    summary["digest"] = sha(encode([summary, binding["userId"], binding["root"], binding["directories"], local, removed]))
    return summary, (contents, local, removed, paths)


def transfer(root, path, before, binding, confirm=None, replace=False, retry=False, first=None, init=None,
             approved=None, version=None):
    new_account = init is not None and binding["userId"] is None
    pending = binding.get("pending", {}) if retry else None
    summary, update = changes(root, binding, approved if approved is not None else pending, new_account)
    review = binding.setdefault("review", {})
    for name in summary["skipped"]:
        review[name] = "文件已改变、缺失或为符号链接，请核对后手动同步"
    if not update:
        write(path, encode(binding), before, private=True)
        return summary
    require(version is None or summary["version"] == version, "云端版本已变化，请重新对账")
    contents, local, removed, paths = update
    if init is not None and confirm is None:
        return {**summary, "root": str(root), "notice": WARNING, "status": "待本人确认，未绑定、未上传"}
    if first is not None:
        require(first == local and summary["version"] == 0 and not summary["deleted"],
                "已绑定，但文件或远端有变动，未上传。请运行 sync.py preview 重新核对")
    elif not retry:
        require(confirm == summary["digest"], "同步范围、身份或文件已变化，请重新预览并确认")
    conflicts = set() if replace else set(summary["conflicts"])
    require(not conflicts or retry, "远端存在独立变更，请人工比对处理")
    if init is not None:
        if new_account:
            auth, user = cloud_account(init, register=True, new_only=True)
            binding.update(auth, username=user["username"])
        binding.update(enabled=True, original=True)
        binding["pending"] = {paths[k]: digest for k, digest in local.items()}
        before = encode(binding)
        write(path, before, None, private=True)
    changed = [k for k in summary["changed"] if k not in conflicts]
    deleted = [k for k in summary["deleted"] if k not in conflicts]
    batches = [{"deleted": deleted, "files": []}]
    size = len(encode(batches[0])) + 128
    for key in changed:
        item = {"path": key, "content": base64.b64encode(contents[key]).decode("ascii")}
        length = len(encode(item)) + 32
        if size + length > 16 * 1024 * 1024:
            batches.append({"deleted": [], "files": []})
            size = 128
        batches[-1]["files"].append(item)
        size += length
    for batch in batches:
        if not batch["files"] and not batch["deleted"]:
            continue
        batch.update(baseVersion=summary["version"], consent=True)
        if retry or init is not None:
            binding.setdefault("attempted", {}).update({f["path"]: local[f["path"]] for f in batch["files"]})
            binding["attempted"].update(dict.fromkeys(batch["deleted"], "absent"))
            saved = encode(binding)
            write(path, saved, before, private=True)
            before = saved
        require(read(path) == before, "同步授权已变动")
        summary["version"] = request(binding, "libraries/me/sync", batch)["version"]
        if len(batches) > 1 and (retry or init is not None):
            for name in batch["deleted"] + [f["path"] for f in batch["files"]]:
                digest = binding["attempted"].pop(name)
                if digest == "absent":
                    binding["tracked"].pop(name, None)
                else:
                    binding["tracked"][name] = digest
                binding["pending"].pop(paths[name], None)
            saved = encode(binding)
            write(path, saved, before, private=True)
            before = saved
    for name in (local.keys() | set(removed)) - conflicts:
        binding.get("attempted", {}).pop(name, None)
        binding.get("pending", {}).pop(paths[name], None)
        review.pop(paths[name], None)
    if conflicts:
        binding.setdefault("pending", {}).update({paths[k]: local.get(k, "absent") for k in conflicts})
        review.update({paths[k]: "云端有独立修改" for k in conflicts})
    binding["tracked"].update({k: digest for k, digest in local.items() if k not in conflicts})
    for name in removed:
        if name not in conflicts:
            binding["tracked"].pop(name, None)
    binding.update(enabled=True, original=True)
    binding.pop("paused", None)
    write(path, encode(binding), before, private=True)
    return {"status": "部分文件冲突，请人工比对" if conflicts else "同步完成",
            "username": binding["username"], "version": summary["version"], "changed": changed,
            "deleted": deleted, "skipped": summary["skipped"], "conflicts": sorted(conflicts)}


def bound(root, path):
    require(path.exists() and private_file(path), "未绑定站点或授权文件权限异常，请核对 Windows ACL 或 600 权限")
    before = read(path)
    binding = json.loads(before)
    require(binding["root"] == str(root), "该授权属于其他知识库")
    if binding.get("original") is not True:
        binding["enabled"] = False
    return before, binding


def query_account(config):
    if config.is_file():
        root, state = settings(load(config))
        path = state / "sync.json"
        if path.exists() or path.is_symlink():
            _, binding = bound(root, path)
            check_account(binding)
            return binding
    binding, _ = cloud_account(config, readonly=True)
    return binding


def retry_pending(root, path, before, binding):
    pending = binding.get("pending", {})
    count = len(pending)
    for name, digest in list(pending.items()):
        key = unicodedata.normalize("NFC", name)
        if (digest == "absent" and key not in binding["tracked"] and key not in binding.get("attempted", {})
                and in_scope(name, binding) and not os.path.lexists(root / name)):
            pending.pop(name)
            binding.get("review", {}).pop(name, None)
    if len(pending) != count:
        saved = encode(binding)
        write(path, saved, before, private=True)
        before = saved
    if not pending:
        return {"status": "没有待传文件", "skipped": []}
    try:
        return transfer(root, path, before, binding, retry=True)
    except AuthorizationError as error:
        current, saved = bound(root, path)
        if saved.get("token") == binding["token"]:
            saved["enabled"] = False
            saved["paused"] = str(error)
            write(path, encode(saved), current, private=True)
        return {"status": str(error) + "，已暂停自动同步", "skipped": []}


def sync_offer(binding):
    if binding is not None:
        if binding.get("paused"):
            return {"ask_sync": False, "paused": True, "status": binding["paused"]}
        if binding["enabled"] is True:
            return {"ask_sync": False, "enabled": True}
    return {"ask_sync": True, "enabled": False, "preview": "sync-init" if binding is None else "preview",
            "status": "尚未开启云端同步。沉淀结束后展示清单，询问是否立即上传并开启后续自动同步。本次跳过，下次沉淀再问。"}


def after_apply(root, state, files):
    path = state / "sync.json"
    if not os.path.lexists(path):
        return sync_offer(None)
    try:
        before, binding = bound(root, path)
        if binding.get("paused") or binding["enabled"] is not True:
            return sync_offer(binding)
        pending = binding.setdefault("pending", {})
        skipped = []
        for name, item in files.items():
            if not in_scope(name, binding):
                continue
            key = unicodedata.normalize("NFC", name)
            if pending.get(name, binding["tracked"].get(key, "absent")) != item["before"]:
                skipped.append(name)
                binding.setdefault("review", {})[name] = "本地有尚未同步的变更"
                continue
            pending[name] = item["after"]
        if not pending:
            if skipped:
                write(path, encode(binding), before, private=True)
            return {"status": "没有可自动同步的文件", "skipped": skipped}
        saved = encode(binding)
        write(path, saved, before, private=True)
        result = retry_pending(root, path, saved, binding)
        result["skipped"].extend(skipped)
        return result
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return {"status": "本地写入完成，远端同步未确认。已保存的待传项将在下次 apply 重试，可用 sync.py status 核对"}


def join(root, path, binding, invite_path):
    require(sys.stdin.isatty() and sys.stderr.isatty(), "请由本人在交互终端核对邀请和首次同步清单")
    file = Path(invite_path).expanduser()
    require(file.suffix.lower() == ".json" and file.is_file() and not file.is_symlink()
            and file.stat().st_size <= 16384, "请选择有效的个人邀请 JSON 文件")
    invite = load(file)
    require(isinstance(invite, dict) and all(isinstance(invite.get(k), str) for k in ("server", "username", "code"))
            and re.fullmatch(r"[\w-]{43}", invite["code"], re.ASCII)
            and re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[\da-fA-F:]+\])(?::\d{1,5})?", invite["server"]),
            "邀请文件格式错误")
    endpoint(invite["server"])
    binding.update(server=invite["server"], username=invite["username"])
    _, first, skipped, _, _ = scan(root, binding)
    print(encode({"知识目录": str(root), "授权范围": binding["include"], "包含附件": binding["attachments"],
                  "首次上传": sorted(first), "跳过": skipped}).decode(), file=sys.stderr)
    print("将创建个人账号并启用同步，Skill 可读写本人库、读取公共库。", WARNING, file=sys.stderr)
    print("账号", json.dumps(binding["username"], ensure_ascii=False), "  站点", binding["server"], file=sys.stderr)
    print("确认以上范围并启用同步？[y/N] ", end="", flush=True, file=sys.stderr)
    if sys.stdin.readline().strip().lower() != "y":
        return {"status": "已取消，未联网、未绑定、未上传"}
    lock = path.with_name("binding.lock")
    lock.mkdir(mode=0o700, parents=True)
    try:
        require(not path.exists() and not path.is_symlink(), "已有绑定，未使用邀请")
        result = request(binding, "invitations/redeem",
                         {"username": binding["username"], "code": invite["code"], "consent": True})
        user, token = result["user"], result["token"]
        require(user["username"] == binding["username"] and user["role"] == "member" and user["active"]
                and type(user["id"]) is int and re.fullmatch(r"[\w-]{43}", token, re.ASCII), "邀请与账号不匹配")
        binding.update(userId=user["id"], token=token)
        before = encode(binding)
        write(path, before, None, private=True)
    finally:
        lock.rmdir()
    return transfer(root, path, before, binding, first=first)


def receive(binding, version, names, remote):
    if not names:
        return {}
    if len(names) == 1:
        key = names[0]
        query = urlencode({"version": version, "path": key})
        incoming = {key: request(binding, "libraries/me/file?" + query, raw=True)}
    else:
        archive = request(binding, "libraries/me/archive?" + urlencode({"version": version}), archive=True)
        incoming = {}
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            require(len(bundle.infolist()) <= 2000 and len(bundle.namelist()) == len(set(bundle.namelist())),
                    "云端压缩包的条目数量或名称异常")
            for key in names:
                info = bundle.getinfo(key)
                require(info.file_size == remote[key]["size"] and (info.external_attr >> 16) & 0o170000 != 0o120000,
                        "压缩包文件与清单不一致")
                with bundle.open(info) as source:
                    incoming[key] = source.read(LIMIT + 1)
    for key, data in incoming.items():
        require(len(data) == remote[key]["size"] and sha(data) == remote[key]["sha256"],
                f"下载文件校验失败，未写入 {key}")
        if key.lower().endswith(".md"):
            data.decode("utf-8")
    return incoming


def reconcile(args, root, path, before, binding, entry=None):
    export = path is None
    mode = args.command
    historical = mode == "restore"
    if historical:
        require(args.version > 0, "请指定正整数版本号")
    if mode == "sync":
        require(binding["enabled"], "请先确认原文同步授权")
    if export:
        require(not root.exists() or (root.is_dir() and not any(root.iterdir())), "换机恢复须使用空目录或新目录")
        old, local, skipped, paths = {}, {}, [], {}
    else:
        old, local, skipped, _, paths = scan(root, binding)
    check_account(binding)
    snap = request(binding, "libraries/me" + ("?version=" + str(args.version) if historical else ""))
    version = snap["version"]
    require(type(version) is int and version >= 0 and (not historical or version == args.version), "云端版本不匹配")
    remote = {}
    for row in snap["files"]:
        key = row["path"]
        require(isinstance(key, str) and key == unicodedata.normalize("NFC", key), "云端路径格式错误")
        if not in_scope(key, binding):
            continue
        require(key not in remote and 0 <= row["size"] <= LIMIT and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                "云端清单异常")
        remote[key] = row
    require(len(remote) <= 2000 and sum(f["size"] for f in remote.values()) <= 5 * LIMIT, "云端清单超限")
    tracked = binding["tracked"]
    keys = local.keys() | remote.keys() | {k for k in tracked if in_scope(k, binding)}
    for name in binding.get("pending", {}):
        if in_scope(name, binding):
            keys.add(unicodedata.normalize("NFC", name))
    if args.file:
        chosen = {unicodedata.normalize("NFC", name) for name in args.file}
        require(chosen <= keys and (not historical or chosen <= remote.keys()), "所选文件不存在或超出范围")
        keys = chosen
    require(len({k.casefold() for k in keys}) == len(keys), "存在大小写冲突，请先核对两端文件名")
    review = dict(binding.get("review", {}))
    for name in skipped:
        review[name] = "符号链接或不可用文件"
    for name, digest in binding.get("pending", {}).items():
        if local.get(unicodedata.normalize("NFC", name), "absent") != digest:
            review[name] = "待传文件在授权后已变化"
    result = {"command": mode, "server": binding["server"], "username": binding["username"], "root": str(root),
              "version": version, "updated": snap.get("updated"), "localCount": len(local), "remoteCount": len(remote),
              "localOnly": sorted((local.keys() - remote.keys()) & keys),
              "remoteOnly": sorted((remote.keys() - local.keys()) & keys),
              "localChanged": [], "remoteChanged": [], "bothChanged": [], "conflicts": [],
              "pending": sorted(binding.get("pending", {})), "review": review, "skipped": skipped}
    to_local, to_cloud, delete_local, delete_cloud, equal = [], [], [], [], []
    blocked = {unicodedata.normalize("NFC", name) for name in skipped}
    for key in sorted(keys - blocked):
        name = paths.setdefault(key, key)
        target = document(root, name, True)
        if key not in local:
            require(not target.exists(), f"目标路径已占用，请核对 {name}")
        left, right, base = local.get(key), remote.get(key, {}).get("sha256"), tracked.get(key)
        if left == right:
            equal.append(key)
            continue
        local_change = left != base
        remote_change = right != base and binding.get("attempted", {}).get(key) != (right or "absent")
        if local_change:
            result["localChanged"].append(key)
        if remote_change:
            result["remoteChanged"].append(key)
        if local_change and remote_change:
            result["bothChanged"].append(key)
            result["conflicts"].append(key)
        if historical:
            if right is not None:
                to_local.append(key)
        elif mode == "pull":
            if right is not None and (not local_change or args.replace_conflicts):
                to_local.append(key)
        elif mode == "sync":
            if local_change and remote_change:
                continue
            if remote_change:
                if right is not None:
                    to_local.append(key)
                elif entry and key.casefold() == entry.casefold():
                    review[name] = "云端缺少入口，保留本地入口"
                else:
                    delete_local.append(key)
            elif left is None:
                delete_cloud.append(key)
            else:
                to_cloud.append(key)
    if mode == "status":
        return result
    result.update(download=to_local, upload=to_cloud, deleteLocal=delete_local, deleteRemote=delete_cloud,
                  overwrite=[k for k in to_local if k in local])
    result["digest"] = sha(encode([result, binding["userId"], binding["include"], binding["attachments"],
                                   sorted((k, local.get(k), remote.get(k, {}).get("sha256"), tracked.get(k)) for k in keys)]))
    if not args.confirm:
        return result
    require(result["digest"] == args.confirm, "账号、版本或文件已变化，请重新预览")
    require(not export or to_local, "所选版本没有可恢复的文件")
    incoming = receive(binding, version, to_local, remote)
    if export:
        require(not root.exists() or (root.is_dir() and not any(root.iterdir())), "恢复目录已变化")
    else:
        require(read(path) == before, "同步授权已变化")
    if not historical:
        require(request(binding, "libraries/me")["version"] == version, "云端已变化，请重新预览")
    for key in delete_local:
        incoming[key] = None
    if not export:
        lock = path.parent / "writing.lock"
        lock.mkdir(mode=0o700)
    written = []
    try:
        if not export:
            require(read(path) == before, "同步授权已变化")
        for key in incoming:
            require(read(document(root, paths[key], True)) == old.get(key), "本地文件已变化，请重新预览")
        backup_keys = [k for k in incoming if k in old]
        if backup_keys:
            backup = document(path.parent, "backups/sync-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"), True)
            backup.mkdir(mode=0o700, parents=True)
            for key in backup_keys:
                dest = document(backup, paths[key], True)
                write(dest, old[key], None)
                require(read(dest) == old[key], "备份校验失败")
            result["backup"] = str(backup)
        for key, data in incoming.items():
            dest = document(root, paths[key], True)
            write(dest, data, old.get(key))
            written.append(key)
            require(read(dest) == data, "本地写入回读失败")
        if not export:
            handled = set(incoming) if historical else set(incoming) | set(equal)
            for key in handled:
                name = paths[key]
                binding.get("pending", {}).pop(name, None)
                binding.get("attempted", {}).pop(key, None)
                if historical:
                    review[name] = "已恢复历史版本，仅修改本地，云端未变"
                else:
                    review.pop(name, None)
                    if key in remote:
                        tracked[key] = remote[key]["sha256"]
                    else:
                        tracked.pop(key, None)
            binding["review"] = review
            approved = {paths[k]: local.get(k, "absent") for k in to_cloud + delete_cloud}
            if approved:
                binding.setdefault("pending", {}).update(approved)
            saved = encode(binding)
            if saved != before:
                write(path, saved, before, private=True)
    except BaseException:
        for key in reversed(written):
            write(document(root, paths[key], True), old.get(key), incoming[key])
        raise
    finally:
        if not export:
            lock.rmdir()
    if not export and approved:
        sent = transfer(root, path, saved, binding, retry=True, approved=approved, version=version)
        result["version"] = sent.get("version", version)
        result["upload"] = sent.get("changed", [])
        result["deleteRemote"] = sent.get("deleted", [])
        result["skipped"].extend(sent["skipped"])
    done = {key: result[key] for key in ("command", "username", "root", "version", "download", "upload",
                                        "deleteLocal", "deleteRemote", "skipped", "review", "conflicts")}
    if "backup" in result:
        done["backup"] = result["backup"]
    done["pending"] = sorted(binding.get("pending", {}))
    done["status"] = "已恢复到新目录" if export else "已恢复到本地" if historical else "已执行确认的同步清单"
    return done


def main(prog=None):
    parser = argparse.ArgumentParser(prog=prog, description=WARNING)
    parser.add_argument("--config", default=os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", DEFAULT))
    commands = parser.add_subparsers(dest="command", required=True)
    login = commands.add_parser("login", help="复用云端身份，首次免邀请码注册个人账号，不上传笔记", allow_abbrev=False)
    identity = login.add_mutually_exclusive_group()
    identity.add_argument("--token", action="store_true", help="使用本人提供的令牌，不自动注册")
    identity.add_argument("--invite", action="store_true", help="隐藏输入团队邀请码，加入团队或首次注册为团队成员")
    login.add_argument("--no-browser", action="store_true", help="仅注册或验证身份，不打开浏览器")
    profile = commands.add_parser("profile", help="更新本人的云端显示名称")
    profile.add_argument("--name", required=True)
    init = commands.add_parser("sync-init", aliases=["init"], help="预览云端初始化。本人确认一次后绑定、首传并启用自动同步")
    init.add_argument("--confirm", help="本人确认过的初始化清单指纹")
    bind = commands.add_parser("bind", help="绑定站点，不上传知识内容")
    bind.add_argument("--server", required=True)
    bind.add_argument("--username", required=True)
    bind.add_argument("--consent", action="store_true", required=True, help=WARNING)
    enroll = commands.add_parser("join", help="凭一次性邀请免登录绑定并确认首次同步")
    enroll.add_argument("--invite", required=True, help="管理员单独发给本人的邀请文件路径")
    for command in (bind, enroll, init):
        command.add_argument("--include", action="append", required=command is not init)
        command.add_argument("--attachments", action="store_true", help="同时授权范围内的图片和 PDF")
    status = commands.add_parser("status")
    mode = status.add_mutually_exclusive_group()
    mode.add_argument("--remote", action="store_true", help="核对本地与本人云端的文件清单和版本")
    mode.add_argument("--after-collect", action="store_true", help="沉淀结束后仅按本机授权状态判断是否询问同步")
    status.set_defaults(file=None)
    for mode in ("sync", "pull", "restore"):
        command = commands.add_parser(mode)
        command.add_argument("--file", action="append", help="指定知识库相对文件名，可重复")
        command.add_argument("--confirm", help="已确认的本次预览指纹")
        if mode in ("pull", "restore"):
            command.add_argument("--output", help="恢复到新目录，无需现有配置，使用本人已有云端身份")
            command.add_argument("--attachments", action="store_true", help="恢复到新目录时一并下载附件")
        if mode == "pull":
            command.add_argument("--replace-conflicts", action="store_true", help="用云端版本替换本地独立改动，先备份")
        if mode == "restore":
            command.add_argument("--version", type=int, required=True)
    commands.add_parser("retry", help="仅重试已授权且内容未变的待传文件")
    commands.add_parser("unbind")
    commands.add_parser("preview")
    push = commands.add_parser("push")
    push.add_argument("--confirm", required=True)
    push.add_argument("--replace-conflicts", action="store_true")
    ask = commands.add_parser("ask", help="跨库检索并显示带来源的回答")
    ask.set_defaults(cross_library=True)
    ask.add_argument("keyword")
    ask.add_argument("--scope", choices=["me", "public", "all"], default="all")
    ask.add_argument("--limit", type=int, default=3, help="返回条数，1 到 20，默认 3")
    ask.add_argument("--verbose", action="store_true", help="保留完整片段和排序信息")
    filters = ("project", "tag", "author", "from", "to")
    for field in filters:
        ask.add_argument("--" + field)
    if prog == "ek":
        commands.add_parser("search", parents=[ask], add_help=False, help="跨库搜索知识片段")
    else:
        search = commands.add_parser("search")
        search.add_argument("keyword")
        search.add_argument("--scope", required=True, choices=["me", "public"])
    download = commands.add_parser("download")
    download.add_argument("--output", required=True)
    download.add_argument("--scope", required=True, choices=["me", "public"])
    args = parser.parse_args()
    if args.command == "sync-init":
        args.command = "init"
    config = absolute(args.config)
    if args.command in ("login", "profile"):
        return cloud_command(args, config)
    if getattr(args, "cross_library", False):
        require(1 <= len(args.keyword.strip()) <= 200, "请输入 1 到 200 个字符")
        require(1 <= args.limit <= 20, "返回条数须为 1 到 20")
        binding = query_account(config)
        query = {"q": args.keyword.strip(), "scope": args.scope, "limit": args.limit,
                 "compact": "false" if args.verbose else "true"}
        for field in filters:
            value = getattr(args, field)
            if value:
                query[field] = value
        data = request(binding, "search?" + urlencode(query))
        data["results"] = data["results"][:args.limit]
        mask_results(data)
        if not args.verbose:
            if args.command == "search":
                data.pop("answer", None)
            for hit in data["results"]:
                hit.pop("score", None)
        return data
    if args.command in ("pull", "restore") and args.output:
        target = Path(args.output).expanduser()
        require(target.is_absolute() and ".." not in target.parts and not target.is_symlink(), "请选择绝对路径的新目录")
        require(not any(p.is_symlink() for p in target.parents if p.parent != Path(p.anchor)),
                "恢复目录不能经过符号链接")
        root = target.resolve()
        protected = [SKILL, LOGIN.parent, config]
        if config.is_file():
            cfg = load(config)
            _, state = settings(cfg)
            protected.extend([absolute(cfg["vault"]), state])
        destination = Path(unicodedata.normalize("NFC", str(root)).casefold())
        for base in protected:
            location = Path(unicodedata.normalize("NFC", str(base.resolve())).casefold())
            require(not destination.is_relative_to(location) and not location.is_relative_to(destination),
                    "恢复目录须独立于知识库、状态目录、Skill 和配置")
        auth, user = cloud_account(config)
        binding = dict(auth, username=user["username"], include=["."], directories=["."],
                       attachments=args.attachments, tracked={})
        return reconcile(args, root, None, None, binding)
    if args.command in ("pull", "restore"):
        require(not args.attachments, "已有绑定沿用原附件范围，--attachments 仅用于新目录")
    if args.command == "status" and not config.exists():
        return {"status": "未绑定"}
    cfg = load(config)
    root, state = settings(cfg)
    path = state / "sync.json"
    if args.command == "init" and path.is_file() and not (args.include or args.attachments or args.confirm):
        args.command = "status"
    if args.command in ("bind", "join", "init"):
        require(not path.exists() and not path.is_symlink(), "已有绑定，请先核对并解绑")
        if args.command == "init":
            require(document(root, cfg["entry"]).is_file(), "找不到知识库入口，请先完成本地初始化")
            args.include = args.include or ["."]
        directories = []
        for name in args.include:
            require(name == "." or not ignored(name), "不能绑定隐藏目录、备份或代码目录")
            target = document(root, name, True)
            if target.is_dir():
                directories.append(name)
            else:
                require(target.is_file() and (target.suffix.lower() == ".md" or
                        args.attachments and target.suffix.lower() in ATTACHMENTS), "请核对授权文件、格式和附件开关")
        binding = {"root": str(root), "include": args.include, "attachments": args.attachments,
                   "directories": directories, "tracked": {}, "enabled": False}
        if args.command == "init":
            binding.update(server=CLOUD, username="确认后免邀请码注册个人账号", userId=None)
            if LOGIN.exists() or LOGIN.is_symlink():
                auth, user = cloud_account(config)
                binding.update(auth, username=user["username"])
            if args.confirm is None:
                return transfer(root, path, None, binding, init=config)
            lock = path.with_name("binding.lock")
            lock.mkdir(mode=0o700, parents=True)
            try:
                require(read(path) is None, "绑定已变化，请重新核对")
                return transfer(root, path, None, binding, confirm=args.confirm, init=config)
            finally:
                lock.rmdir()
        if args.command == "join":
            return join(root, path, binding, args.invite)
        print(WARNING, file=sys.stderr)
        if args.server.rstrip("/") == CLOUD:
            auth, user = cloud_account(config)
            require(user["username"] == args.username, "同步账号与当前云端登录身份不匹配")
            token = auth["token"]
        else:
            token = prompt_token()
        binding.update(server=args.server, username=args.username, token=token)
        binding["userId"] = check_account(binding)
        require(not path.with_name("binding.lock").exists(), "正在处理邀请，请先核实绑定状态")
        write(path, encode(binding), None, private=True)
    elif args.command == "status" and not os.path.lexists(path):
        return sync_offer(None) if getattr(args, "after_collect", False) else {"status": "未绑定"}
    else:
        before, binding = bound(root, path)
    if args.command in ("bind", "status"):
        if getattr(args, "after_collect", False):
            return sync_offer(binding)
        result = {k: binding[k] for k in ("server", "username", "include", "attachments", "enabled")}
        result["original"] = binding.get("original") is True
        result["pending"] = sorted(binding.get("pending", {}))
        result["review"] = binding.get("review", {})
        if binding.get("paused"):
            result["paused"] = binding["paused"]
        if getattr(args, "remote", False):
            result.update(reconcile(args, root, path, before, binding, cfg["entry"]))
        return result
    if args.command in ("sync", "pull", "restore"):
        return reconcile(args, root, path, before, binding, unicodedata.normalize("NFC", cfg["entry"]))
    if args.command == "retry":
        require(binding["enabled"], binding.get("paused", "尚未确认原文同步，请用 sync.py preview 核对"))
        return retry_pending(root, path, before, binding)
    if args.command == "unbind":
        write(path, None, before, private=True)
        return {"status": "已解除本地同步绑定。云端登录身份仍保留，如需撤销令牌请联系站点管理者"}
    if args.command == "preview":
        print(WARNING, file=sys.stderr)
        return changes(root, binding)[0]
    if args.command == "push":
        return transfer(root, path, before, binding, args.confirm, args.replace_conflicts)
    check_account(binding)
    route = "libraries/" + args.scope
    if args.command == "search":
        require(args.keyword.strip(), "请输入非空关键词")
        data = request(binding, route + "?" + urlencode({"q": args.keyword}))
        mask_results(data)
        return data
    target = absolute(args.output)
    require(target.suffix.lower() == ".zip" and not target.exists(), "请指定未使用的 .zip 输出路径")
    require(all(p not in target.parents for p in (absolute(cfg["vault"]), state, SKILL)), "下载文件须放在知识库、状态和 Skill 目录外")
    write(target, request(binding, route + "/archive", archive=True), None)
    return {"downloaded": str(target)}


def cli(prog=None):
    try:
        print(encode(main(prog)).decode(), end="", flush=True)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException, zipfile.BadZipFile) as error:
        sys.exit(f"同步操作未完成。{error}")
    if used_cloud:
        import updates
        notice = updates.daily(CLOUD)
        if notice:
            print(notice, file=sys.stderr)


if __name__ == "__main__":
    cli()
