import os
import posixpath
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote


def issues(root, files, overlay):
    @lru_cache(None)
    def exists(name):
        if name.startswith(("/", "../")) or "\\" in name or ":" in name or "\0" in name:
            return False
        path = root
        for part in name.split("/"):
            if part in ("", ".", ".."):
                return False
            path = path / part
            if path.is_symlink():
                return False
        return overlay[name] is not None if name in overlay else path.is_file()

    @lru_cache(None)
    def index():
        names = set(overlay)
        for directory, dirs, entries in os.walk(root):
            relative = Path(directory).relative_to(root)
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            names.update((relative / f).as_posix() for f in entries if f.lower().endswith(".md"))
        by_name = {}
        for name in names:
            if exists(name):
                by_name.setdefault(posixpath.basename(name), []).append(name)
        return by_name

    def resolve(source, target, wiki):
        if not target:
            return source
        local = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
        if exists(local):
            return local
        if wiki:
            if exists(target):
                return target
            if "/" not in target:
                matches = index().get(target, [])
                if len(matches) == 1:
                    return matches[0]

    @lru_cache(None)
    def content(name):
        text = overlay[name] if name in overlay else (root / name).read_text(encoding="utf-8-sig")
        return re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[~`]*[ \t]*$|\Z)", "", text)

    @lru_cache(None)
    def anchors(name):
        result = set()
        for title in re.findall(r"(?m)^ {0,3}#{1,6}[ \t]+(.+)$", content(name)):
            title = re.sub(r"\s+#+$", "", title.strip()).casefold()
            result.add(title)
            title = re.sub(r"[`*]", "", title)
            result.add(title)
            result.add(re.sub(r"[^\w\s-]", "", title).replace(" ", "-"))
        return result

    broken = set()
    pattern = re.compile(r"\[\[([^\]\n]+)\]\]|\]\(\s*(<[^>\n]+>|(?:[^\s()]|\([^()\n]*\))+)(?:\s+['\"][^)\n]*['\"])?\)")
    for source in files:
        if not exists(source):
            continue
        text = re.sub(r"(`+)[^\n]*?\1", "", content(source))
        for wiki, md in pattern.findall(text):
            raw = wiki.split("|", 1)[0].rstrip("\\") if wiki else md.strip("<>")
            target, _, anchor = raw.strip().partition("#")
            target = unquote(target.split("?", 1)[0])
            if target.startswith("/") or any(c in target for c in ("\\", ":", "\0")):
                continue
            if target and not target.lower().endswith(".md"):
                if not wiki or re.search(r"\.[a-zA-Z0-9]+$", target):
                    continue
                target += ".md"
            name = resolve(source, target, wiki)
            heading = unquote(anchor).strip().casefold()
            if not name or (heading and not heading.startswith("^") and heading not in anchors(name)):
                broken.add(f"{source} -> {raw}")
    return broken
