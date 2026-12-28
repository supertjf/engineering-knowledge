#!/usr/bin/env python3
import argparse
import http.client
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import sync
import updates


def error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def mcp(config):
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
            else:
                request_id = payload["id"]
                try:
                    if binding is None:
                        binding = sync.query_account(config)
                    response = sync.request(binding, "mcp", payload)
                    if (not isinstance(response, dict) or response.get("jsonrpc") != "2.0"
                            or response.get("id") != request_id or ("result" in response) == ("error" in response)):
                        response = error(request_id, -32603, "站点返回了无效的 MCP 响应")
                    elif (payload["method"] == "tools/call" and binding["server"].rstrip("/") == sync.CLOUD
                          and isinstance(response.get("result"), dict) and not response["result"].get("isError")):
                        result = response["result"]
                        data = result.get("structuredContent")
                        if isinstance(data, dict) and result.get("content") and "updateNotice" not in data:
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
  ek setup                               检查本机配置，按需初始化手册、规则、CLI 和 MCP
  ek check-update                        只读检查 Skill 更新，不安装
  ek local info                          查看本地手册入口
  ek local show --lines 1:15             读取指定行
  ek login --token                       隐藏输入已有令牌
  ek status --remote                     核对本地与云端状态
  ek search "发布验收" --scope public    检索知识，范围可选 me、public、all
  ek sync                                预览双向同步
  ek pull                                预览拉取
  ek restore --version 2                 预览恢复到指定版本
  ek mcp                                 以标准输入输出连接只读 MCP

使用 ek local --help 查看本地命令，ek <命令> --help 查看参数。""")
    parser.add_argument("--config", help="配置文件绝对路径")
    parser.add_argument("command", nargs="?", metavar="命令")
    parser.add_argument("args", nargs=argparse.REMAINDER, metavar="参数")
    if any(arg.startswith("--token=") for arg in sys.argv[1:]):
        parser.error("请用 ek login --token，在提示后隐藏输入令牌")
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return
    if "--token" in args.args and args.command != "login":
        parser.error("--token 仅适用于 ek login，令牌需在提示后隐藏输入")
    if args.command == "check-update":
        return updates.main(sync.CLOUD, args.args)
    if args.command == "mcp":
        if args.args in (["--help"], ["-h"]):
            print("ek [--config 绝对路径] mcp  通过标准输入输出连接只读 MCP，复用已有登录身份")
            return
        if args.args:
            parser.error("ek mcp 不接受额外参数")
        try:
            config = sync.absolute(args.config or os.environ.get("ENGINEERING_KNOWLEDGE_CONFIG", sync.DEFAULT))
        except ValueError as exc:
            parser.error(str(exc))
        return mcp(config)
    if args.command == "login" and any(arg not in ("--token", "--no-browser", "-h", "--help") for arg in args.args):
        parser.error("登录参数仅支持 --token 和 --no-browser，令牌需在提示后隐藏输入")
    tools = {"local": "handbook.py", "setup": "setup.py"}
    script = Path(__file__).resolve().with_name(tools.get(args.command, "sync.py"))
    forwarded = ["--config", args.config] if args.config is not None else []
    if args.command not in tools:
        forwarded.append("ask" if args.command == "search" else args.command)
    os.execv(sys.executable, [sys.executable, "-B", str(script), *forwarded, *args.args])


if __name__ == "__main__":
    main()
