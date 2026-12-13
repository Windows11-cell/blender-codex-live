"""Run an isolated, end-to-end test on the ZIP. Only --chat contacts Codex."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def check_stdio(env, pid):
    def request(i, method, **params):
        message = dict(jsonrpc="2.0", method=method, params=params)
        if i:
            message["id"] = i
        return json.dumps(message) + "\n"

    end = time.monotonic() + 35
    cmd = [sys.executable, "-E", "-s", str(ROOT / "live.py")]
    while time.monotonic() < end:
        result = subprocess.check_output([*cmd, "sessions"], env=env)
        sessions = json.loads(result)["sessions"]
        if len(sessions) == 1 and sessions[0]["pid"] == pid:
            break
        time.sleep(0.3)
    else:
        raise RuntimeError("Test Blender did not start the isolated add-on")
    sid = sessions[0]["session"]
    query = request(
        1,
        "initialize",
        protocolVersion="2025-06-18",
        capabilities={},
        clientInfo={"name": "package-test", "version": "1"},
    )
    query += request(None, "notifications/initialized")
    query += request(2, "tools/list")
    query += request(3, "tools/call", name="blender_scene", arguments={"session": sid})
    out = subprocess.check_output([*cmd, "mcp"], env=env, input=query.encode(), timeout=22)
    init, listed, read = [json.loads(line)["result"] for line in out.splitlines()]
    assert init["serverInfo"]["version"] == sessions[0]["version"]
    assert len(listed["tools"]) == 7
    assert not read["isError"], read
    state = json.loads(read["content"][0]["text"])["state"]
    assert state["file"] is None and state["object_count"] == 3
    print("PASS: CLI, MCP handshake and live scene read", flush=True)


def run(args, profile):
    env = os.environ.copy()
    for subdir in ("config", "scripts", "tmp", "extensions"):
        (profile / subdir).mkdir()
    env.update(
        BLENDER_USER_RESOURCES=str(profile),
        BLENDER_USER_SCRIPTS=str(profile / "scripts"),
        BLENDER_USER_CONFIG=str(profile / "config"),
        BLENDER_USER_EXTENSIONS=str(profile / "extensions"),
        CODEX_LIVE_TEST_ROOT=str(profile),
        CODEX_LIVE_WORKSPACE=str(profile / "workspace"),
        TEMP=str(profile / "tmp"),
        TMP=str(profile / "tmp"),
    )
    with ZipFile(args.archive) as z:
        assert z.testzip() is None
        assert all(
            len(Path(n).parts) == 2
            and n.startswith("codex_live/")
            and n.endswith((".py", ".md"))
            and "\\" not in n
            for n in z.namelist()
        )
    base = str(Path(args.blender).resolve())
    subprocess.run(
        [
            base,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(TESTS / "install.py"),
            "--",
            str(args.archive.resolve()),
        ],
        cwd=profile,
        env=env,
        check=True,
        timeout=60,
    )
    if args.chat:
        (profile / "chat").touch()
    startup = None
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
    p = subprocess.Popen(
        [
            base,
            "--window-geometry",
            "100",
            "100",
            "1300",
            "840",
            "--python-exit-code",
            "1",
            "--python",
            str(TESTS / "exercise.py"),
        ],
        env=env,
        cwd=profile,
        startupinfo=startup,
    )
    try:
        check_stdio(env, p.pid)
        (profile / "go").touch()
        assert p.wait(timeout=200) == 0
        assert (profile / "passed").exists(), "Blender tests failed. Inspect the traceback above."
    finally:
        if p.poll() is None:
            (profile / "stop").touch()
            try:
                p.wait(timeout=12)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", required=True, help="Path to Blender 5.2 executable")
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--chat", action="store_true", help="Use the current Codex account for an online test"
    )
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without -O so that test assertions are enabled")
    with tempfile.TemporaryDirectory(prefix="codex-live-test-") as folder:
        run(args, Path(folder).resolve())
    print("PASS: package validated")
