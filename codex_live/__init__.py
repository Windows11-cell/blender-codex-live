bl_info = {
    "name": "Codex Live | 实时控制",
    "author": "Codex Live contributors",
    "version": (1, 1, 1),
    "doc_url": "https://github.com/Windows11-cell/blender-codex-live#readme",
    "tracker_url": "https://github.com/Windows11-cell/blender-codex-live/issues",
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > Codex",
    "description": "在三维视图里与 Codex 对话，读取并编辑当前场景",
    "category": "Animation",
}


def register():
    import bpy

    if not bpy.app.background:
        # Blender's Reload Scripts only reloads the package entry point.
        import importlib
        import sys

        for name in ("wire", "spec", "scene", "chat", "chat_ui", "bridge"):
            mod = sys.modules.get(__name__ + "." + name)
            if mod:
                importlib.reload(mod)
        from . import bridge

        bridge.register()


def unregister():
    import bpy

    if not bpy.app.background:
        from . import bridge

        bridge.unregister()
