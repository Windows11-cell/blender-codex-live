"""Blender-native conversation UI. Chat content never goes into scene data."""

import time
import unicodedata
from pathlib import Path

import bpy
import bpy.utils.previews

from . import chat, scene

client = chat.Chat(scene.ROOT)
_index = -1
_page = 0
_thumbs = None
_last_refresh = None
_STARTERS = {
    "scene": "看看当前场景。现在是第几帧，活动对象是什么，有哪些物体？简短回答，只查看。",
    "inspect": "检查当前活动对象，告诉我它的动画通道和适合调整的地方。只查看，简短回答。",
}


def _redraw():
    for w in bpy.context.window_manager.windows:
        for area in w.screen.areas:
            if area.type == "VIEW_3D":
                for region in area.regions:
                    if region.type == "UI":
                        region.tag_redraw()


def reset():
    global _index, _page
    client.reset()
    _index, _page = -1, 0
    if _thumbs is not None:
        _thumbs.clear()
    wm = getattr(bpy.context, "window_manager", None)
    if wm and hasattr(wm, "codex_live_prompt"):
        wm.codex_live_prompt = ""


def tick(session, dispatch):
    global _last_refresh
    client.tick(session, dispatch)
    stamp = (client.revision, int(time.monotonic()) if client.busy else 0)
    if stamp != _last_refresh:
        _last_refresh = stamp
        _redraw()


def _turn():
    return client.history[_index] if client.history else None


def _submit(context, text):
    global _index, _page
    from . import bridge

    session = bridge._session
    if not session or not client.send(text, session.name, bridge._read_only):
        return {"CANCELLED"}
    _index, _page = -1, 0
    _redraw()
    return {"FINISHED"}


class CODEXLIVE_OT_send(bpy.types.Operator):
    bl_idname = "codex_live.send"
    bl_label = "发送"
    bl_description = "使用本机 Codex 登录发送消息，可按需读取和操作当前场景"
    bl_options = {"INTERNAL"}

    starter: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        wm = context.window_manager
        result = _submit(context, _STARTERS.get(self.starter, wm.codex_live_prompt))
        if not self.starter and "FINISHED" in result:
            wm.codex_live_prompt = ""
        return result


class CODEXLIVE_OT_compose(bpy.types.Operator):
    bl_idname = "codex_live.compose"
    bl_label = "打开对话窗口"
    bl_description = "在宽窗口中阅读对话和输入消息，回车发送"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(
            self, width=530, title="与 Codex 对话", confirm_text="发送"
        )

    def draw(self, context):
        layout = self.layout
        _transcript(layout, context, wide=True)
        row = layout.row()
        row.activate_init = True
        row.scale_y = 1.4
        row.prop(context.window_manager, "codex_live_prompt", text="", placeholder="输入消息，回车发送")

    def execute(self, context):
        return bpy.ops.codex_live.send("EXEC_DEFAULT")


class CODEXLIVE_OT_chat_control(bpy.types.Operator):
    bl_idname = "codex_live.chat_control"
    bl_label = "对话操作"
    bl_options = {"INTERNAL"}

    action: bpy.props.StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        return {
            "stop": "停止当前回复，已经执行的编辑可以用 Ctrl Z 撤销",
            "clear": "结束当前对话并清空本窗口的消息，保留场景改动",
            "prev": "查看上一轮",
            "next": "查看下一轮",
            "up": "上一页",
            "down": "下一页",
            "copy": "复制完整回复",
            "reuse": "把这条消息放回输入框",
        }.get(properties.action, "对话操作")

    def invoke(self, context, event):
        if self.action == "clear" and client.history:
            return context.window_manager.invoke_confirm(
                self,
                event,
                title="开始新对话？",
                message="现有消息将清空，场景改动会保留。",
                confirm_text="新对话",
            )
        return self.execute(context)

    def execute(self, context):
        global _index, _page
        action = self.action
        if action == "stop":
            client.stop()
        elif action == "clear":
            reset()
        elif not client.history:
            return {"CANCELLED"}
        elif action in {"prev", "next"}:
            _index = max(-len(client.history), min(-1, _index + (1 if action == "next" else -1)))
            _page = 0
        elif action in {"up", "down"}:
            _page = max(0, _page + (1 if action == "down" else -1))
        elif action == "copy":
            context.window_manager.clipboard = _turn().answer
            self.report({"INFO"}, "已复制完整回复")
        elif action == "reuse":
            context.window_manager.codex_live_prompt = _turn().prompt
        _redraw()
        return {"FINISHED"}


def _button(row, key, icon, text="", enabled=True):
    slot = row.row(align=True)
    slot.enabled = enabled
    slot.operator("codex_live.chat_control", text=text, icon=icon).action = key


def _wrap(text, width):
    # CJK characters and Latin letters share lines at different widths.
    for para in text.splitlines():
        line, length = "", 0
        for ch in para.strip():
            size = (
                0
                if unicodedata.combining(ch)
                else (2 if unicodedata.east_asian_width(ch) in "WFA" else 1)
            )
            if line and length + size > width:
                yield line
                line, length = "", 0
            line += ch
            length += size
        if line:
            yield line


def _picture(box, path):
    if not path or _thumbs is None:
        return
    try:
        if path not in _thumbs:
            if not Path(path).is_file():
                return
            if len(_thumbs) > 5:
                _thumbs.clear()
            _thumbs.load(path, path, "IMAGE")
        row = box.row()
        row.alignment = "CENTER"
        row.template_icon(icon_value=_thumbs[path].icon_id, scale=6.5)
    except (OSError, RuntimeError):
        box.label(text="预览已输出", icon="IMAGE_DATA")


def _transcript(layout, context, wide=False):
    turn = _turn()
    if turn is None:
        box = layout.box()
        box.label(text="想调整什么？", icon="BLENDER")
        col = box.column(align=True)
        col.label(text="选中物体，描述动作或表情。")
        col.label(text="例如，让它在 30 帧内点头。")
        if not wide:
            row = box.row(align=True)
            row.operator("codex_live.send", text="查看场景", icon="VIEWZOOM").starter = "scene"
            row.operator("codex_live.send", text="分析对象", icon="OBJECT_DATA").starter = "inspect"
        return
    n = len(client.history)
    top = layout.row(align=True)
    _button(top, "prev", "TRIA_LEFT", enabled=_index > -n)
    top.label(text=f"对话 {n + _index + 1} / {n}")
    _button(top, "next", "TRIA_RIGHT", enabled=_index < -1)
    _button(top, "reuse", "FILE_REFRESH")
    _button(top, "copy", "COPYDOWN", enabled=bool(turn.answer))
    width = (
        70
        if wide
        else max(14, int((context.region.width / context.preferences.system.ui_scale - 48) / 7.2))
    )
    lines = [("你", t) for t in _wrap(turn.prompt, width)]
    lines += [("Codex", t) for t in _wrap(turn.answer, width)]
    if turn.note:
        lines += [("提示", t) for t in _wrap(turn.note, width)]
    count = 18 if wide else 13
    pages = max(1, (len(lines) + count - 1) // count)
    page = min(pages - 1, _page)
    prev = None
    for who, text in lines[page * count : (page + 1) * count]:
        if who != prev:
            box = layout.box()
            box.label(text=who, icon={"你": "USER", "Codex": "BLENDER", "提示": "INFO"}[who])
            col = box.column(align=True)
            prev = who
        col.label(text=text, translate=False)
    if pages > 1:
        row = layout.row(align=True)
        _button(row, "up", "TRIA_UP", enabled=page > 0)
        row.label(text=f"第 {page+1} / {pages} 页")
        _button(row, "down", "TRIA_DOWN", enabled=page + 1 < pages)
    if turn.image:
        _picture(layout, turn.image)


def draw(layout, context):
    wm = context.window_manager
    _transcript(layout, context)
    if client.busy:
        t = int(time.monotonic() - client.started)
        layout.label(text=f"{client.status}  ·  {t} 秒", icon="TIME")
    col = layout.column(align=True)
    row = col.row()
    row.scale_y = 1.45
    row.prop(wm, "codex_live_prompt", text="", placeholder="输入给 Codex 的消息…")
    row = col.row(align=True)
    row.scale_y = 1.2
    if client.busy:
        _button(row, "stop", "CANCEL", text="停止", enabled=not client.stopping)
    else:
        row.operator("codex_live.send", text="发送", icon="PLAY")
        row.operator("codex_live.compose", text="对话窗口", icon="WINDOW")
        _button(row, "clear", "ADD", enabled=bool(client.history or wm.codex_live_prompt))


CLASSES = (CODEXLIVE_OT_send, CODEXLIVE_OT_compose, CODEXLIVE_OT_chat_control)


def register():
    global _thumbs
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.codex_live_prompt = bpy.props.StringProperty(
        name="消息",
        description="告诉 Codex 想做什么，再点发送。窗口按钮可展开输入",
        options={"SKIP_SAVE"},
    )
    _thumbs = bpy.utils.previews.new()


def unregister():
    global _thumbs
    reset()
    if _thumbs is not None:
        bpy.utils.previews.remove(_thumbs)
        _thumbs = None
    del bpy.types.WindowManager.codex_live_prompt
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
