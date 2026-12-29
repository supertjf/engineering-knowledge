import argparse
import http.client
import io
import json
import os
import re
import sys
import zipfile
import zlib
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from handbook import SKILL, encode, read, require, sha, write

VERSION = "1.4.0"
STATE = Path.home() / ".local/state/engineering-knowledge" / ("updates-" + sha(os.fsencode(SKILL))[:16] + ".json")
LIMIT = 2 * 1024 * 1024
CHECK_ERRORS = (OSError, ValueError, http.client.HTTPException, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error)


def check(site, timeout):
    conn = http.client.HTTPSConnection(urlsplit(site).hostname, timeout=timeout)
    try:
        conn.request("GET", "/.well-known/agent-skills/index.json?files=1")
        response = conn.getresponse()
        require(response.status == 200, f"站点返回 HTTP {response.status}")
        data = response.read(65537)
        require(len(data) <= 65536, "版本清单过大")
        index = json.loads(data)
        require(isinstance(index, dict) and isinstance(index.get("skills"), list), "版本清单无效")
        package = next((item for item in index["skills"]
                        if isinstance(item, dict) and item.get("name") == "engineering-knowledge"), None)
        require(package and isinstance(package.get("digest"), str)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", package["digest"]), "安装包指纹无效")
        digest = package["digest"][7:]
        hashes = package.get("files")
        if hashes is None:
            conn.request("GET", "/.well-known/agent-skills/engineering-knowledge.zip")
            response = conn.getresponse()
            require(response.status == 200, f"站点返回 HTTP {response.status}")
            data = response.read(LIMIT + 1)
            require(len(data) <= LIMIT and sha(data) == digest, "安装包与清单不符")
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                require(sum(f.file_size for f in archive.infolist()) <= LIMIT, "安装包过大")
                hashes = {name: sha(archive.read(name)) for name in archive.namelist()}
    finally:
        conn.close()
    require(isinstance(hashes, dict) and "SKILL.md" in hashes, "安装包无效")
    different = False
    for name, expected in hashes.items():
        require(name == "SKILL.md" or re.fullmatch(r"(agents|assets|references|scripts)/[\w-][\w.-]*", name),
                "安装包包含未知路径")
        require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected), "文件指纹无效")
        path = SKILL / name
        require(not path.parent.is_symlink(), "请核对 Skill 安装目录")
        local = read(path)
        if local is None or (sha(local) != expected and sha(local.replace(b"\r\n", b"\n")) != expected):
            different = True
    return {"version": digest[:12], "updateAvailable": different}


def daily(site):
    if os.environ.get("ENGINEERING_KNOWLEDGE_NO_UPDATE_CHECK") == "1":
        return None
    today = date.today().isoformat()
    try:
        before = read(STATE)
        saved = json.loads(before) if before else {}
        if not isinstance(saved, dict) or saved.get("checked") == today:
            return None
        lock = STATE.with_suffix("." + today + ".lock")
        write(lock, b"", None)
        try:
            write(STATE, encode({"checked": today, "skip": saved.get("skip")}), before)
        finally:
            lock.unlink()
        result = check(site, 4)
        version = result["version"]
        if result["updateAvailable"] and version != saved.get("skip"):
            return (f"工程知识库发布包 {version} 与本机不同。可选择立即更新、稍后提醒或跳过此版本。"
                    f"跳过请执行 ek check-update --skip {version}。更新说明 {site}/skill#update")
    except CHECK_ERRORS:
        return None


def main(site, args):
    parser = argparse.ArgumentParser(prog="ek check-update", description="只读比对公开安装包和当前 Skill，不安装更新")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--daily", action="store_true", help="检查并记录当天提醒状态")
    mode.add_argument("--skip", metavar="版本", help="以后不再提醒这个版本")
    mode.add_argument("--later", metavar="版本", help="今天不再提醒，明天使用时再检查")
    options = parser.parse_args(args)
    if options.daily:
        notice = daily(site)
        if notice:
            print(notice)
        return
    try:
        if options.skip is not None or options.later is not None:
            version = options.skip if options.skip is not None else options.later
            require(re.fullmatch("[0-9a-f]{12}", version), "请使用提示中的 12 位版本号")
            before = read(STATE)
            saved = json.loads(before) if before else {}
            require(isinstance(saved, dict), "提醒状态无效")
            if options.skip is not None:
                saved["skip"] = version
            else:
                saved["checked"] = date.today().isoformat()
                if saved.get("skip") == version:
                    saved.pop("skip")
            write(STATE, encode(saved), before)
            print("已跳过此版本" if options.skip else "今天不再提醒，明天使用时再检查")
        else:
            print(encode(check(site, 15)).decode(), end="")
    except CHECK_ERRORS as error:
        sys.exit(f"版本检查未完成。{error}")
