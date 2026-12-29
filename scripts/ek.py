#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import handbook


def error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def mcp(config, minimal=False):
    import http.client
    from handbook import mask_results
    import sync
    import updates

    visible = ("knowledge_search", "knowledge_read")
    binding = None
    for line in sys.stdin.buffer:
        try:
            payload = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            response = error(None, -32700, "无法解析 JSON")
        else:
            if (not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0"
                    or not isinstance(payload.get("method"), str)):
                response = error(None, -32600, "无效的 JSON-RPC 请求")
            elif "id" not in payload:
                continue
            elif type(payload["id"]) not in (int, str):
                response = error(None, -32600, "无效的请求编号")
            elif (not isinstance(payload.get("params", {}), dict)
                  or not isinstance(payload.get("params", {}).get("_meta", {}), dict)):
                response = error(payload["id"], -32602, "参数须为 JSON 对象")
            elif (minimal and payload["method"] == "tools/call"
                  and payload.get("params", {}).get("name") not in visible):
                response = error(payload["id"], -32602, "精简模式仅支持 knowledge_search 和 knowledge_read")
            else:
                request_id = payload["id"]
                try:
                    if binding is None:
                        binding = sync.query_account(config)
                    response = sync.request(binding, "mcp", payload)
                    if (not isinstance(response, dict) or response.get("jsonrpc") != "2.0"
                            or response.get("id") != request_id or ("result" in response) == ("error" in response)):
                        response = error(request_id, -32603, "站点返回了无效的 MCP 响应")
                    elif minimal and payload["method"] == "tools/list" and "result" in response:
                        result = response["result"]
                        result["tools"] = [tool for tool in result["tools"] if tool["name"] in visible]
                    elif (payload["method"] == "tools/call"
                          and isinstance(response.get("result"), dict) and not response["result"].get("isError")):
                        result = response["result"]
                        data = result.get("structuredContent")
                        if isinstance(data, dict) and result.get("content"):
                            mask_results(data)
                            if binding["server"].rstrip("/") == sync.CLOUD and "updateNotice" not in data:
                                notice = updates.daily(sync.CLOUD)
                                if notice:
                                    data["updateNotice"] = notice
                            result["content"][0]["text"] = json.dumps(data, ensure_ascii=False)
                except sync.AuthorizationError:
                    binding = None
                    response = error(request_id, -32001, "登录已失效，请在个人终端运行 ek login --token")
                except (OSError, http.client.HTTPException):
                    response = error(request_id, -32603, "无法连接知识站点，请检查网络及本地配置")
                except (ValueError, KeyError, TypeError):
                    response = error(request_id, -32603, "请检查 ek 登录状态、配置和站点 MCP 服务")
        print(json.dumps(response), flush=True)


def main():
    parser = argparse.ArgumentParser(
        prog="ek", description="工程知识管理", allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例
  ek init                                注册或登录并列出手册目录，随后由 Skill 引导沉淀
  ek setup                               预览本地手册和可选配置
  ek setup --daily                       预览每天本地 17:30 的复盘任务，可指定 HH:MM 或 off
  ek history                             查看已选工具的历史会话增量，不显示正文
  ek history --next                      读取下一批待提炼内容，审查后用 --ack 确认进度
  ek doctor                              离线检查本地安装、手册、登录记录、同步和 MCP
  ek check-update                        只读检查 Skill 更新，不安装
  ek local info                          查看本地手册入口
  ek local context                       查看精简导航和同步状态
  ek local search "发布" [文件.md]       查指定文档，默认查入口，支持 --limit 和 --verbose
  ek local show --lines 1:15             读取指定行
  ek login                               复用登录，首次免邀请码创建个人账号
  ek login --invite                      隐藏输入邀请码，加入团队或注册团队成员
  ek login --token                       隐藏输入已有令牌
  ek status --remote                     核对本地与云端状态
  ek search "发布验收" --scope public    云端检索，默认 3 条，支持 --limit 和 --verbose
  ek sync-init                           沉淀后预览首次云端同步清单
  ek sync                                预览双向同步
  ek pull                                预览拉取
  ek restore --version 2                 预览恢复到指定版本
  ek mcp                                 以标准输入输出连接只读 MCP
  ek mcp --minimal                       仅提供 knowledge_search 和 knowledge_read

使用 ek local --help 查看本地命令，ek <命令> --help 查看参数。""")
    parser.add_argument("--config", help="配置文件绝对路径")
    parser.add_argument("--version", action="store_true", help="显示本地版本")
    parser.add_argument("command", nargs="?", metavar="命令")
    parser.add_argument("args", nargs=argparse.REMAINDER, metavar="参数")
    if any(arg.startswith("--token=") for arg in sys.argv[1:]):
        parser.error("请用 ek login --token，在提示后隐藏输入令牌")
    args = parser.parse_args()
    if args.version:
        from updates import VERSION
        print("ek", VERSION)
        return
    if not args.command:
        parser.print_help()
        return
    if "--token" in args.args and args.command not in ("login", "init"):
        parser.error("--token 仅适用于 ek init 和 ek login，令牌需在提示后隐藏输入")
    if args.command == "check-update":
        import sync
        import updates
        return updates.main(sync.CLOUD, args.args)
    if args.command == "mcp":
        command = argparse.ArgumentParser(prog="ek mcp", description="通过标准输入输出连接只读 MCP，复用已有登录身份",
                                          allow_abbrev=False)
        command.add_argument("--minimal", action="store_true", help="仅提供 knowledge_search 和 knowledge_read")
        options = command.parse_args(args.args)
        try:
            config = handbook.absolute(args.config or os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", handbook.DEFAULT))
        except ValueError as exc:
            parser.error(str(exc))
        return mcp(config, options.minimal)
    if args.command == "doctor":
        import setup
        command = argparse.ArgumentParser(prog="ek doctor", description="只读检查本机配置，不联网验证登录状态")
        command.parse_args(args.args)
        config = Path(args.config or os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", setup.DEFAULT)).expanduser()
        if not config.is_absolute():
            parser.error("请使用绝对路径或 ~/ 路径")
        print(setup.encode(setup.doctor(config)).decode(), end="")
        return
    if args.command == "init" and any(arg.split("=")[0] in ("--include", "--attachments", "--confirm") for arg in args.args):
        args.command = "sync-init"
    if args.command in ("init", "login") and any(arg not in ("--token", "--invite", "--no-browser", "-h", "--help") for arg in args.args):
        parser.error("登录参数仅支持 --token、--invite 和 --no-browser，令牌或邀请码需在提示后隐藏输入")
    forwarded = ["--config", args.config] if args.config is not None else []
    if args.command == "init":
        import setup
        command = argparse.ArgumentParser(prog="ek init", allow_abbrev=False,
                                          description="复用登录或免邀请码注册，列出手册目录。选好目录后用 ek setup 配置，不开启同步")
        identity = command.add_mutually_exclusive_group()
        identity.add_argument("--token", action="store_true", help="隐藏输入已有令牌，不创建新账号")
        identity.add_argument("--invite", action="store_true", help="隐藏输入邀请码并加入团队")
        command.add_argument("--no-browser", action="store_true", help="仅登录 CLI（默认）")
        login = command.parse_args(args.args)
        sys.argv[1:] = forwarded
        return setup.cli("ek setup", login=login)
    if args.command == "local":
        import handbook as tool
        prog = "ek local"
    elif args.command == "history":
        import conversations as tool
        prog = "ek history"
    elif args.command == "setup":
        import setup as tool
        prog = "ek setup"
    else:
        import sync as tool
        prog = "ek"
        forwarded.append(args.command)
    sys.argv[1:] = [*forwarded, *args.args]
    tool.cli(prog)


if __name__ == "__main__":
    main()
