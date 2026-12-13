"""Codex Live MCP server (stdio) and optional terminal client."""

import argparse
import base64
import json
from pathlib import Path
import sys

from codex_live import wire
from codex_live.spec import METHODS, TOOLS

ROOT = wire.workspace()


def call(method, params, mcp=False):
    if method not in METHODS or not isinstance(params, dict):
        raise ValueError("Unknown Blender method or invalid parameters")
    if method == "sessions":
        return {"ok": True, "sessions": wire.sessions(ROOT)}
    options = params.copy()
    sid = options.pop("session", None)
    if (mcp and method not in ("scene", "inspect")) or sid is not None:
        if not wire.is_id(sid):
            raise ValueError("请先用 blender_scene 取得当前窗口的 session。")
    limit = 90 if method in ("preview", "save_copy") else 15
    return wire.request(ROOT, method, options, session=sid, timeout=limit)


def encode(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def tool_call(params):
    try:
        name = params["name"]
        if not name.startswith("blender_"):
            raise ValueError("Unknown tool")
        result = call(name[8:], params.get("arguments", {}), True)
        parts = [dict(type="text", text=encode(result))]
        if name == "blender_preview":
            path = Path(result["result"]["path"]).resolve()
            if (
                path.parent == ROOT / "blender-output"
                and path.suffix == ".png"
                and path.stat().st_size < 7_000_000
            ):
                parts.append(
                    dict(
                        type="image",
                        mimeType="image/png",
                        data=base64.b64encode(path.read_bytes()).decode(),
                    )
                )
        return {"content": parts, "isError": False}
    except Exception as e:
        return {"content": [dict(type="text", text=str(e) or type(e).__name__)], "isError": True}


def rpc(message):
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
    ):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    method = message["method"]
    params = message.get("params", {})
    response = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        negotiated = params.get("protocolVersion")
        if negotiated not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            negotiated = "2025-11-25"
        result = {
            "protocolVersion": negotiated,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "blender-live", "version": wire.VERSION},
            "instructions": "Use blender_scene before editing. Work in the current live session. Re-inspect after manual changes. Save a copy only on request.",
        }
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result = tool_call(params)
    elif method == "ping":
        result = {}
    elif method in ("resources/list", "resources/templates/list", "prompts/list"):
        result = {
            ("resourceTemplates" if method == "resources/templates/list" else method.split("/")[0]): []
        }
    else:
        response["error"] = {"code": -32601, "message": "Method not found"}
        return response
    response["result"] = result
    return response


def serve():
    for line in sys.stdin.buffer:
        try:
            response = rpc(json.loads(line))
        except (ValueError, UnicodeError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        except Exception as e:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(e)}}
        if response is not None:
            sys.stdout.buffer.write((encode(response) + "\n").encode())
            sys.stdout.buffer.flush()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("method", choices=METHODS + ["mcp"])
    p.add_argument("payload", nargs="?", default="{}", help="JSON object, '-' reads UTF-8 stdin")
    p.add_argument("--session", help="Blender session ID")
    cli = p.parse_args()
    if cli.method == "mcp":
        return serve()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        args = json.loads(
            sys.stdin.buffer.read().decode("utf-8-sig") if cli.payload == "-" else cli.payload
        )
        if cli.session:
            args["session"] = cli.session
        print(encode(call(cli.method, args)))
    except Exception as e:
        print(encode({"ok": False, "error": str(e)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
