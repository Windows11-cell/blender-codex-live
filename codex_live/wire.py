"""Local per-user mailbox. Neither Blender nor the caller opens a listening socket."""

import hashlib
import json
import os
from pathlib import Path
import time
import uuid

VERSION = "1.1.1"
MAX_BYTES = 256 * 1024
ALIVE = 8.0
START_TTL = 5.0


def workspace():
    """The add-on and optional CLI share the same root regardless of installation location."""
    override = os.environ.get("CODEX_LIVE_WORKSPACE")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("CODEX_LIVE_WORKSPACE 需要绝对路径")
        return path.resolve()
    return (Path.home() / "CodexLive").resolve()


def home(root):
    workspace = os.path.normcase(str(Path(root).resolve()))
    key = hashlib.sha256(workspace.encode("utf-8")).hexdigest()[:20]
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / "CodexBlenderLive" / key


def is_id(value):
    return isinstance(value, str) and len(value) == 32 and all(c in "0123456789abcdef" for c in value)


def put(path, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("消息过大，请减少操作数或缩小查询范围。")
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("消息过大")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("需要 JSON 对象")
    return data


def sessions(root):
    found = []
    for path in home(root).glob("*/session.json"):
        try:
            if time.time() - path.stat().st_mtime > ALIVE:
                continue
            info = read(path)
            if is_id(info.get("session")) and info["session"] == path.parent.name:
                found.append(info)
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda i: i["pid"])


def request(root, method, args=None, session=None, timeout=15):
    items = sessions(root)
    if session:
        items = [s for s in items if s["session"] == session]
    if not items:
        raise RuntimeError(
            "未找到在线窗口。请检查 Blender 的 Codex 侧栏和工作目录，切换文件后重新查询 sessions。"
        )
    if len(items) != 1:
        raise RuntimeError("多个窗口在线，请指定 session。" + json.dumps(items, ensure_ascii=False))
    sid = items[0]["session"]
    folder = home(root) / sid
    key = uuid.uuid4().hex
    source = folder / (key + ".req")
    dest = folder / (key + ".res")
    put(
        source,
        {
            "session": sid,
            "method": method,
            "args": args if args is not None else {},
            "expires": time.time() + START_TTL,
        },
    )
    start = time.monotonic()
    while True:
        if dest.exists():
            try:
                answer = read(dest)
            except PermissionError:
                time.sleep(0.015)
                continue
            dest.unlink(missing_ok=True)
            if not answer.get("ok"):
                raise RuntimeError(answer.get("error", "Blender 调用失败"))
            return answer
        elapsed = time.monotonic() - start
        if elapsed > START_TTL and source.exists():
            try:
                source.unlink()
            except (FileNotFoundError, PermissionError):
                pass
            else:
                raise TimeoutError("Blender 正忙，未开始的请求已取消。")
        if elapsed > timeout:
            raise TimeoutError("等待结果超时。请先重新读取场景，核对命令是否完成。")
        time.sleep(0.018)
