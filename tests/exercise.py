"""Runs only in the dedicated, disposable GUI process from check_package.py."""

import os
from pathlib import Path
import time
import traceback

import bpy
import codex_live
from codex_live import bridge, chat_ui, scene

profile = Path(os.environ["CODEX_LIVE_TEST_ROOT"]).resolve()
assert Path(bpy.utils.user_resource("CONFIG")).resolve() == profile / "config"
assert Path(codex_live.__file__).resolve().is_relative_to(profile / "scripts")
assert scene.ROOT == profile / "workspace"
assert not bpy.data.filepath
assert not bpy.app.background and bpy.app.timers.is_registered(bridge.poll)
deadline = time.monotonic() + 180


def checks():
    while not (profile / "go").exists():
        yield 0.15
    w = bpy.context.window_manager.windows[0]
    a = next(a for a in w.screen.areas if a.type == "VIEW_3D")
    r = next(r for r in a.regions if r.type == "WINDOW")
    a.spaces.active.show_region_ui = True
    yield 0.4
    with bpy.context.temp_override(window=w, area=a, region=r):
        next(r for r in a.regions if r.type == "UI").active_panel_category = "Codex"
    yield 0.4
    call = bridge.chat_dispatch
    name = call("scene", {})["state"]["active"]
    assert bpy.data.objects[name].type == "MESH"
    call(
        "edit",
        {
            "expect_active": name,
            "ops": [
                {"op": "transform", "object": "@active", "range": [1, 16, 31], "location": [0, 0, 2]},
                {"op": "marker", "name": "Peak", "frame": 16},
            ],
        },
    )
    for frame, z in ((1, 0), (16, 2), (31, 0)):
        call("navigate", {"frame": frame})
        assert abs(call("inspect", {})["result"]["location"][2] - z) < 1e-5
    with bpy.context.temp_override(window=w, area=a, region=r):
        assert bpy.ops.ed.undo() == {"FINISHED"}
    assert not call("scene", {})["result"]["markers"]
    assert not call("inspect", {})["result"]["animation"]
    call("navigate", {"frame": 16})
    print("PASS: interval keyframes, inspection and single-step undo", flush=True)
    with bpy.context.temp_override(window=w, area=a, region=r):
        bpy.ops.codex_live.access()
    assert bridge._read_only
    try:
        call("navigate", {"frame": 8})
    except PermissionError:
        pass
    else:
        raise AssertionError("read-only navigation was not refused")
    if (profile / "chat").exists():
        bpy.context.window_manager.codex_live_prompt = "只读检查，请读取当前场景，只回复当前帧号。"
        with bpy.context.temp_override(window=w, area=a, region=r):
            assert bpy.ops.codex_live.send() == {"FINISHED"}
        while chat_ui.client.busy:
            yield 0.1
        turn = chat_ui.client.history[-1]
        assert "scene" in turn.actions and "16" in turn.answer and not turn.note, turn
        print("PASS: online chat via the Blender panel", flush=True)
    with bpy.context.temp_override(window=w, area=a, region=r):
        bpy.ops.codex_live.access()
    snap = call("preview", {"source": "viewport", "size": 256})["result"]
    png = Path(snap["path"])
    assert png.parent == scene.OUTPUT and png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    copy = Path(call("save_copy", {})["result"]["path"])
    assert copy.is_file() and copy.parent == scene.OUTPUT and not bpy.data.filepath
    print("PASS: access control, viewport capture, separate .blend copy", flush=True)
    old = bridge._session
    bpy.ops.wm.open_mainfile(filepath=str(copy))
    yield 0.6
    assert bridge._read_only and old != bridge._session and not chat_ui.client.history
    assert call("scene", {})["state"]["frame"] == 16
    print("PASS: file change creates fresh read-only session", flush=True)
    (profile / "passed").touch()


run = checks()


def step():
    try:
        if not (profile / "stop").exists():
            if time.monotonic() > deadline:
                raise TimeoutError("Package check exceeded 180 seconds")
            return next(run)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(step, first_interval=1, persistent=True)
