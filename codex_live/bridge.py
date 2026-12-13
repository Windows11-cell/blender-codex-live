"""One timer per interactive Blender process. No worker threads touch Blender."""

from pathlib import Path
import os
import time
import uuid
import traceback

import bpy
from bpy.app.handlers import persistent
from . import chat_ui, scene, wire
from .chat import LABELS as _LABELS

_enabled = True
_read_only = False
_session = None
_beat = 0.0
_last = "等待指令"
_last_time = ""
_busy = False
_current = None
_reply = None


def redraw():
    for w in bpy.context.window_manager.windows:
        for area in w.screen.areas:
            if area.type in (
                "VIEW_3D",
                "PROPERTIES",
                "DOPESHEET_EDITOR",
                "GRAPH_EDITOR",
                "OUTLINER",
                "TIMELINE",
            ):
                area.tag_redraw()


def announce():
    global _beat
    if not _session:
        return
    wire.put(
        _session / "session.json",
        dict(
            session=_session.name,
            pid=os.getpid(),
            version=wire.VERSION,
            blender=bpy.app.version_string,
            file=bpy.data.filepath or None,
            read_only=_read_only,
        ),
    )
    _beat = time.monotonic()


def disconnect():
    global _session
    chat_ui.reset()
    old, _session = _session, None
    if old:
        try:
            (old / "session.json").unlink(missing_ok=True)
            old.rmdir()
        except OSError:
            pass


def connect():
    global _session, _last, _last_time
    disconnect()
    if _enabled:
        _session = wire.home(scene.ROOT) / uuid.uuid4().hex
        _session.mkdir(parents=True, exist_ok=False)
        _last = "等待指令"
        _last_time = ""
        announce()


@persistent
def loaded(*_):
    global _read_only
    # A saved file may come from anywhere. Let its owner opt in to edits.
    _read_only = bool(bpy.data.filepath)
    connect()


@persistent
def saved(*_):
    if _session:
        announce()


class CODEXLIVE_OT_switch(bpy.types.Operator):
    bl_idname = "codex_live.switch"
    bl_label = "切换本机连接"
    bl_description = "暂停会结束当前对话，保留已完成的场景修改"

    def execute(self, context):
        global _enabled
        _enabled = not _enabled
        connect()
        redraw()
        return {"FINISHED"}


class CODEXLIVE_OT_access(bpy.types.Operator):
    bl_idname = "codex_live.access"
    bl_label = "切换权限"
    bl_description = "只读时仅允许查询场景和对象，不调整选择、播放或输出文件"

    def execute(self, context):
        global _read_only
        _read_only = not _read_only
        announce()
        redraw()
        return {"FINISHED"}


class CODEXLIVE_OT_output(bpy.types.Operator):
    bl_idname = "codex_live.output"
    bl_label = "打开输出目录"
    bl_description = "在文件管理器中查看预览和工程副本"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        try:
            return bpy.ops.wm.path_open(filepath=str(scene.output_dir()))
        except (OSError, RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class CODEXLIVE_OT_change(bpy.types.Operator):
    bl_idname = "codex_live.change"
    bl_label = "Codex · 场景修改"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        global _reply
        if _current is None:
            return {"CANCELLED"}
        try:
            _reply = scene.apply_batch(context, _current)
        except Exception as e:
            traceback.print_exc()
            # Finish the undo step so the caller can revert all partial writes.
            _reply = e
        return {"FINISHED"}


class CODEXLIVE_PT_panel(bpy.types.Panel):
    bl_idname = "CODEXLIVE_PT_panel"
    bl_label = "Codex 对话"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Codex"

    def draw(self, context):
        layout = self.layout
        if not _enabled:
            box = layout.box()
            box.label(text="连接已暂停", icon="PAUSE")
            box.operator("codex_live.switch", text="开启连接", icon="PLAY")
            return
        if not _session:
            layout.label(text="正在连接", icon="TIME")
            return
        header = layout.row(align=True)
        header.label(text="只读" if _read_only else "可编辑", icon="LOCKED" if _read_only else "LINKED")
        header.label(text=f"第 {context.scene.frame_current} 帧", icon="TIME")
        layout.label(
            text=context.active_object.name if context.active_object else "无活动对象",
            icon="OBJECT_DATA",
            translate=False,
        )
        chat_ui.draw(layout, context)
        layout.separator()
        row = layout.row(align=True)
        row.operator(
            "codex_live.access",
            text="允许编辑" if _read_only else "切到只读",
            icon="LOCKED" if _read_only else "UNLOCKED",
        )
        row.operator("codex_live.switch", text="暂停", icon="PAUSE")


class CODEXLIVE_PT_status(bpy.types.Panel):
    bl_idname = "CODEXLIVE_PT_status"
    bl_label = "连接信息"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Codex"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.label(text="Codex Live  " + wire.VERSION, icon="INFO")
        if _session:
            col.label(text=f"PID {os.getpid()}  /  {_session.name[:8]}")
            col.label(text=chat_ui.client.model or "发消息时连接 Codex", icon="USER")
            col.label(text=_last_time + "  " + _last)
        col.separator()
        col.label(text="Ctrl Z  撤销一批编辑")
        col.label(text="Ctrl S  保存当前工程")
        col.label(text="暂停或换工程会清空对话")
        col.separator()
        col.operator("codex_live.output", icon="FILE_FOLDER")


def edit(ctx, args):
    global _current, _reply
    _current = scene.prepare(ctx, args)
    _reply = None
    try:
        done = bpy.ops.codex_live.change("EXEC_DEFAULT", True)
        scene.require("FINISHED" in done and _reply is not None, "Blender 未执行本次编辑")
        if isinstance(_reply, Exception):
            error = str(_reply)
            scene.require("FINISHED" in bpy.ops.ed.undo(), f"请检查撤销栈，写入失败：{error}")
            raise RuntimeError("写入失败，已回滚：" + error)
        return _reply
    finally:
        _current = _reply = None


def dispatch(method, args):
    scene.require(method in _LABELS, "未知命令")
    if _read_only and method not in ("scene", "inspect"):
        raise PermissionError("窗口已切到只读，可在 N 面板的 Codex 页签允许编辑。")
    ctx = bpy.context
    windows = list(ctx.window_manager.windows)
    choices = [(w, a) for w in windows for a in w.screen.areas if a.type == "VIEW_3D"]
    scene.require(choices, "请打开包含三维视图的工作区")
    win, area = max(choices, key=lambda pair: pair[1].width * pair[1].height)
    region = next(r for r in area.regions if r.type == "WINDOW")
    routes = {
        "scene": scene.scene_info,
        "inspect": scene.inspect_object,
        "edit": edit,
        "navigate": scene.navigate,
        "preview": scene.preview,
        "save_copy": scene.save_copy,
    }
    with ctx.temp_override(window=win, area=area, region=region):
        if method in ("edit", "navigate"):
            chat_ui.client.preview = None
        payload = routes[method](ctx, args)
        return dict(ok=True, session=_session.name, state=scene.snapshot(ctx), result=payload)


def chat_dispatch(method, args):
    global _last, _last_time
    client = chat_ui.client
    if method == "preview" and not _read_only:
        # Only reuse a preview within one answer, never across user messages.
        state = bpy.context.scene
        key = (state.name, state.frame_current, state.frame_subframe, args)
        if client.preview and client.preview[0] == key:
            last = client.preview[1]
            if Path(last["result"]["path"]).is_file():
                return last
    data = dispatch(method, args)
    if method == "preview":
        client.preview = (key, data)
    _last = _LABELS[method] + "完成"
    _last_time = time.strftime("%H:%M:%S")
    if method not in ("scene", "inspect"):
        redraw()
    return data


def receive(path):
    global _last, _last_time
    claimed = path.with_suffix(".working")
    try:
        path.rename(claimed)
    except OSError:
        return
    label = "请求"
    try:
        msg = wire.read(claimed)
        scene.require(msg["session"] == _session.name, "窗口已变化，请重读场景")
        ttl = msg["expires"] - time.time()
        scene.require(0 < ttl <= wire.START_TTL + 0.5, "请求已过期")
        label = _LABELS.get(msg["method"], "请求")
        answer = dispatch(msg["method"], msg["args"])
        _last = label + "完成"
    except Exception as e:
        if not isinstance(e, (ValueError, PermissionError)):
            traceback.print_exc()
        answer = dict(ok=False, error=str(e) or type(e).__name__)
        _last = label + "失败"
    finally:
        claimed.unlink(missing_ok=True)
    _last_time = time.strftime("%H:%M:%S")
    try:
        wire.put(path.with_suffix(".res"), answer)
    except ValueError as e:
        wire.put(path.with_suffix(".res"), dict(ok=False, error=str(e)))
    if label in ("读取场景", "检查对象"):
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == "VIEW_3D":
                    for r in a.regions:
                        if r.type == "UI":
                            r.tag_redraw()
    else:
        redraw()


def poll():
    global _busy, _beat
    if not _enabled or _busy:
        return 0.3
    _busy = True
    try:
        if not _session or not _session.exists():
            loaded()
        if time.monotonic() - _beat > 1.5:
            stamp = _session / "session.json"
            if stamp.exists():
                stamp.touch()
                _beat = time.monotonic()
            else:
                announce()
            for f in _session.glob("*.res"):
                if wire.is_id(f.stem) and time.time() - f.stat().st_mtime > 180:
                    f.unlink(missing_ok=True)
        if bpy.context.window_manager.is_interface_locked or bpy.app.is_job_running("RENDER"):
            return 0.2
        chat_ui.tick(_session.name, chat_dispatch)
        jobs = [p for p in _session.glob("*.req") if wire.is_id(p.stem)]
        if jobs:
            receive(min(jobs, key=lambda p: p.stat().st_mtime_ns))
            return 0.025
    except Exception:
        traceback.print_exc()
        return 0.65
    finally:
        _busy = False
    return 0.035 if chat_ui.client.busy else 0.08


CLASSES = (
    CODEXLIVE_OT_switch,
    CODEXLIVE_OT_access,
    CODEXLIVE_OT_output,
    CODEXLIVE_OT_change,
    CODEXLIVE_PT_panel,
    CODEXLIVE_PT_status,
)


def register():
    chat_ui.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_post.append(loaded)
    bpy.app.handlers.save_post.append(saved)
    bpy.app.timers.register(poll, first_interval=0.25, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(poll):
        bpy.app.timers.unregister(poll)
    for group, fn in [(bpy.app.handlers.load_post, loaded), (bpy.app.handlers.save_post, saved)]:
        if fn in group:
            group.remove(fn)
    disconnect()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    chat_ui.unregister()
