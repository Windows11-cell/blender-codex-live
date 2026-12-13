"""Blender main-thread commands. Public arguments are data only."""

from math import degrees, isfinite, radians
import time
import uuid

import bpy
import bmesh
from mathutils import Euler, Vector

from . import wire

ROOT = wire.workspace()
OUTPUT = ROOT / "blender-output"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(data, allowed):
    require(isinstance(data, dict), "参数必须是对象")
    unknown = data.keys() - set(allowed.split())
    require(not unknown, f"未知字段 {sorted(unknown)}")


def name(x):
    require(isinstance(x, str) and x.strip() and len(x) <= 255 and "\x00" not in x, "请指定有效名称")
    return x


def number(x, low=-1e6, high=1e6):
    require(type(x) in (float, int) and low <= x <= high and isfinite(x), f"数值范围为 {low} 到 {high}")
    return x


def vec(v, low=-1e6, high=1e6):
    require(isinstance(v, list) and len(v) == 3, "需要三个数值组成的向量")
    return [number(x, low, high) for x in v]


def integer(x, low, high):
    require(type(x) is int and low <= x <= high, f"需要 {low} 到 {high} 的整数")
    return x


def frame(x):
    return integer(x, -1048574, 1048574)


def target(ctx, key):
    ob = ctx.view_layer.objects.active if key == "@active" else ctx.view_layer.objects.get(name(key))
    require(ob is not None, f"当前视图层没有对象 {key}")
    return ob


def snapshot(ctx):
    s = ctx.scene
    return dict(
        file=bpy.data.filepath or None,
        scene=s.name,
        dirty=bpy.data.is_dirty,
        active=ctx.active_object.name if ctx.active_object else None,
        selected=[x.name for x in ctx.selected_objects][:100],
        mode=ctx.mode,
        active_bone=ctx.active_pose_bone.name if ctx.active_pose_bone else None,
        frame=s.frame_current,
        range=[s.frame_start, s.frame_end],
        fps=s.render.fps / s.render.fps_base,
        playing=ctx.screen.is_animation_playing,
        camera=s.camera.name if s.camera else None,
        object_count=len(ctx.view_layer.objects),
    )


def scene_info(ctx, args):
    fields(args, "filter offset limit")
    search = args.get("filter", "")
    require(isinstance(search, str), "filter 需要字符串")
    offset = integer(args.get("offset", 0), 0, 10**8)
    limit = integer(args.get("limit", 60), 1, 200)
    rows = [o for o in ctx.view_layer.objects if search.casefold() in o.name.casefold()]
    return dict(
        total=len(rows),
        offset=offset,
        objects=[
            dict(name=o.name, type=o.type, parent=o.parent.name if o.parent else None)
            for o in rows[offset : offset + limit]
        ],
        markers=[
            (m.frame, m.name) for m in sorted(ctx.scene.timeline_markers, key=lambda m: m.frame)[:100]
        ],
    )


def angles(obj):
    if obj.rotation_mode == "QUATERNION":
        rot = obj.rotation_quaternion.to_euler("XYZ")
    elif obj.rotation_mode == "AXIS_ANGLE":
        from mathutils import Quaternion

        a, *axis = obj.rotation_axis_angle
        rot = Quaternion(axis, a).to_euler("XYZ")
    else:
        rot = obj.rotation_euler.to_matrix().to_euler("XYZ")
    return [round(degrees(x), 5) for x in rot]


def animation(block, prefix=""):
    ad = block.animation_data if block else None
    if not ad or not ad.action or not ad.action_slot:
        return None
    channels = []
    for layer in ad.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(ad.action_slot)
            if not bag:
                continue
            for fc in bag.fcurves:
                if not fc.data_path.startswith(prefix):
                    continue
                pts = fc.keyframe_points
                channels.append(
                    dict(
                        path=fc.data_path,
                        component=fc.array_index,
                        keys=len(pts),
                        range=[pts[0].co.x, pts[-1].co.x] if pts else [],
                    )
                )
                if len(channels) >= 48:
                    break
    return dict(action=ad.action.name, slot=ad.action_slot.identifier, channels=channels[:48])


def inspect_object(ctx, args):
    fields(args, "object bone")
    ob = target(ctx, args.get("object", "@active"))
    part = ob
    if "bone" in args:
        part = pose_bone(ob, args["bone"])
    keys = getattr(ob.data, "shape_keys", None)
    mats = [a.material for a in ob.material_slots if a.material]
    return dict(
        name=ob.name,
        type=ob.type,
        parent=ob.parent.name if ob.parent else None,
        children=[o.name for o in ob.children[:80]],
        world_location=list(ob.matrix_world.translation),
        dimensions=list(ob.dimensions),
        location=list(part.location),
        scale=list(part.scale),
        rotation_deg=angles(part),
        rotation_mode=part.rotation_mode,
        bone=args.get("bone"),
        bones=list(ob.pose.bones.keys())[:200] if ob.pose else [],
        materials=[dict(name=m.name, color=list(m.diffuse_color)) for m in mats[:32]],
        shape_keys={k.name: k.value for k in keys.key_blocks[:100]} if keys else {},
        animation=animation(ob, part.path_from_id() if part != ob else ""),
        shape_animation=animation(keys),
    )


def pose_bone(ob, bone):
    require(ob.pose and ob.pose.bones.get(name(bone)), f"{ob.name} 没有骨骼 {bone}")
    return ob.pose.bones[bone]


def navigate(ctx, args):
    fields(args, "frame select play")
    s = ctx.scene
    if "frame" in args:
        frame(args["frame"])
    if "play" in args:
        require(type(args["play"]) is bool, "play 应为布尔值")
    if "select" in args:
        require(ctx.mode == "OBJECT", "请先回到物体模式再切换选择")
        sel = args["select"]
        require(isinstance(sel, list) and len(sel) <= 128, "select 是对象名数组")
        chosen = [target(ctx, k) for k in sel]
        require(all(o.visible_get() and not o.hide_select for o in chosen), "目标隐藏或禁止选择")
    if ctx.screen.is_animation_playing and ("frame" in args or args.get("play") is False):
        bpy.ops.screen.animation_cancel(restore_frame=False)
    if "frame" in args:
        s.frame_set(args["frame"])
    if "select" in args:
        for ob in list(ctx.selected_objects):
            ob.select_set(False)
        for ob in chosen:
            ob.select_set(True)
        ctx.view_layer.objects.active = chosen[0] if chosen else None
    if args.get("play") and not ctx.screen.is_animation_playing:
        bpy.ops.screen.animation_play()
    return {"updated": list(args)}


def material_nodes(mat):
    node = (
        next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if mat.node_tree
        else None
    )
    require(node is not None, "材质需要 Principled BSDF 节点")
    return node


def prepare(ctx, args):
    """Resolve all references and validate all values before any mutation."""
    fields(args, "ops expect_active")
    require(ctx.mode in ("OBJECT", "POSE"), "编辑前请回到物体或姿态模式")
    require(not ctx.screen.is_animation_playing, "请先暂停播放")
    require(ctx.preferences.edit.use_global_undo, "请先打开 Blender 全局撤销")
    if "expect_active" in args:
        actual = ctx.active_object.name if ctx.active_object else None
        require(actual == args["expect_active"], "活动对象已经变化，请重新读取选择")
    ops = args.get("ops")
    require(isinstance(ops, list) and 1 <= len(ops) <= 120, "每批支持 1 至 120 个操作")
    created = set()
    spans = 0
    for step in ops:
        require(isinstance(step, dict), "操作必须是对象")
        kind = step.get("op")
        if "frame" in step:
            frame(step["frame"])
        if kind in ("transform", "shape"):
            ob = target(ctx, step.get("object", "@active"))
            require(ob.is_editable, f"{ob.name} 只读")
            step["object"] = ob.name
            if "range" in step:
                window = step["range"]
                require(
                    "frame" not in step and "relative" not in step, "区间编辑与 frame、relative 互斥"
                )
                require(
                    isinstance(window, list) and len(window) == 3, "range 需要 [起始帧, 峰值帧, 结束帧]"
                )
                start, peak, end = map(frame, window)
                require(start < peak < end, "需要起始帧 < 峰值帧 < 结束帧")
                spans += end - start + 1
                require(spans <= 360, "单批区间编辑最多采样 360 帧")
        if kind == "transform":
            fields(step, "op object bone location rotation_deg scale frame relative range")
            part = pose_bone(ob, step["bone"]) if "bone" in step else ob
            require(type(step.get("relative", False)) is bool, "relative 应为布尔值")
            require(any(k in step for k in ("location", "rotation_deg", "scale")), "缺少变换值")
            for key, locks in (
                ("location", part.lock_location),
                ("rotation_deg", part.lock_rotation),
                ("scale", part.lock_scale),
            ):
                if key in step:
                    vec(step[key])
                    require(not any(locks), f"{part.name} 的 {key} 存在锁定通道")
        elif kind == "shape":
            fields(step, "op object key value frame range")
            keys = getattr(ob.data, "shape_keys", None)
            key = keys.key_blocks.get(name(step.get("key"))) if keys else None
            require(key and key != keys.reference_key and keys.is_editable, "找不到可编辑的形态键")
            number(step.get("value"), key.slider_min, key.slider_max)
        elif kind == "material":
            fields(step, "op material color roughness metallic")
            mat = bpy.data.materials.get(name(step.get("material")))
            require(mat and mat.is_editable, "没有可编辑的同名材质")
            bsdf = material_nodes(mat)
            require(any(k in step for k in ("color", "roughness", "metallic")), "缺少材质属性")
            for prop, socket in (
                ("color", "Base Color"),
                ("roughness", "Roughness"),
                ("metallic", "Metallic"),
            ):
                if prop in step:
                    require(not bsdf.inputs[socket].is_linked, f"{socket} 已由节点连接驱动")
                    if prop == "color":
                        vec(step[prop], 0, 1)
                    else:
                        number(step[prop], 0, 1)
        elif kind == "marker":
            fields(step, "op name frame")
            name(step.get("name"))
            frame(step.get("frame"))
        elif kind == "add":
            fields(step, "op name shape location size")
            label = name(step.get("name"))
            require(label not in created and not bpy.data.objects.get(label), "对象名称已使用")
            created.add(label)
            require(
                step.get("shape") in ("cube", "sphere", "cylinder"), "请选择 cube、sphere 或 cylinder"
            )
            number(step.get("size", 1), 0.0001, 1e4)
            vec(step.get("location", [0, 0, 0]))
        else:
            raise ValueError(f"不支持操作 {kind}")
    return ops


def set_rotation(part, values, relative):
    q = Euler(tuple(radians(a) for a in values), "XYZ").to_quaternion()
    if relative:
        q = Euler(tuple(radians(a) for a in angles(part)), "XYZ").to_quaternion() @ q
    mode = part.rotation_mode
    if mode == "QUATERNION":
        if part.rotation_quaternion.dot(q) < 0:
            q.negate()
        part.rotation_quaternion = q
        return "rotation_quaternion"
    if mode == "AXIS_ANGLE":
        axis, ang = q.to_axis_angle()
        part.rotation_axis_angle = (ang, *axis)
        return "rotation_axis_angle"
    part.rotation_euler = q.to_euler(mode, part.rotation_euler)
    return "rotation_euler"


def perform(ctx, step):
    op = step["op"]
    at = step.get("frame")

    def keyframe(item, path):
        if at is not None:
            require(item.keyframe_insert(data_path=path, frame=at), f"无法写入 {path} 关键帧")

    if op == "transform":
        ob = target(ctx, step["object"])
        part = pose_bone(ob, step["bone"]) if "bone" in step else ob
        rel = step.get("relative", False)
        if "location" in step:
            value = Vector(step["location"])
            part.location = part.location + value if rel else value
            keyframe(part, "location")
        if "rotation_deg" in step:
            keyframe(part, set_rotation(part, step["rotation_deg"], rel))
        if "scale" in step:
            part.scale = [a * b for a, b in zip(part.scale, step["scale"])] if rel else step["scale"]
            keyframe(part, "scale")
    elif op == "shape":
        key = target(ctx, step["object"]).data.shape_keys.key_blocks[step["key"]]
        key.value = step["value"]
        keyframe(key, "value")
    elif op == "material":
        mat = bpy.data.materials[step["material"]]
        bsdf = material_nodes(mat)
        if "color" in step:
            rgba = (*step["color"], bsdf.inputs["Base Color"].default_value[3])
            mat.diffuse_color = rgba
            bsdf.inputs["Base Color"].default_value = rgba
        for prop in ("roughness", "metallic"):
            if prop in step:
                setattr(mat, prop, step[prop])
                bsdf.inputs[prop.title()].default_value = step[prop]
    elif op == "marker":
        ctx.scene.timeline_markers.new(step["name"], frame=step["frame"])
    elif op == "add":
        mesh = bpy.data.meshes.new(step["name"])
        bm = bmesh.new()
        size = step.get("size", 1)
        try:
            if step["shape"] == "cube":
                bmesh.ops.create_cube(bm, size=size)
            elif step["shape"] == "sphere":
                bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=size / 2)
            else:
                bmesh.ops.create_cone(
                    bm, segments=48, radius1=size / 2, radius2=size / 2, depth=size, cap_ends=True
                )
            bm.to_mesh(mesh)
        finally:
            bm.free()
        ob = bpy.data.objects.new(step["name"], mesh)
        ctx.scene.collection.objects.link(ob)
        ob.location = step.get("location", [0, 0, 0])


def samples(ctx, op):
    """Read the unmodified motion first. Zero weight at each boundary avoids a jump."""
    if "range" not in op:
        return [op]
    start, peak, end = op["range"]
    ob = target(ctx, op["object"])
    part = pose_bone(ob, op["bone"]) if "bone" in op else ob
    rows = []
    for f in range(start, end + 1):
        ctx.scene.frame_set(f)
        u = (f - start) / (peak - start) if f <= peak else (end - f) / (end - peak)
        w = u * u * (3 - 2 * u)
        single = {k: v for k, v in op.items() if k != "range"}
        single["frame"] = f
        if op["op"] == "shape":
            base = ob.data.shape_keys.key_blocks[op["key"]].value
            single["value"] = base + w * (op["value"] - base)
        if "location" in op:
            single["location"] = list(part.location + Vector(op["location"]) * w)
        if "scale" in op:
            single["scale"] = [x * (1 + w * (y - 1)) for x, y in zip(part.scale, op["scale"])]
        if "rotation_deg" in op:
            before = Euler(tuple(radians(v) for v in angles(part)), "XYZ")
            offset = Euler(tuple(radians(v * w) for v in op["rotation_deg"]), "XYZ")
            single["rotation_deg"] = [
                degrees(v) for v in (before.to_quaternion() @ offset.to_quaternion()).to_euler("XYZ")
            ]
        rows.append(single)
    return rows


def apply_batch(ctx, ops):
    s = ctx.scene
    original = (s.frame_current, s.frame_subframe)
    keyed = [
        op for op in ops if op["op"] in ("transform", "shape") and ("frame" in op or "range" in op)
    ]
    try:
        keys = [row for op in keyed for row in samples(ctx, op)]
        for op in keys:
            if s.frame_current != op["frame"] or s.frame_subframe:
                s.frame_set(op["frame"])
            perform(ctx, op)
    finally:
        if keyed:
            s.frame_set(original[0], subframe=original[1])
    for op in ops:
        if op not in keyed:
            perform(ctx, op)
    ctx.view_layer.update()
    return dict(
        applied=len(ops),
        keyed=len(keys),
        targets=[op.get("object") or op.get("material") or op.get("name") for op in ops][:20],
    )


def output_dir():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    require(OUTPUT.resolve() == OUTPUT, "请选择直接位于工作目录内的输出目录")
    return OUTPUT


def output_file(suffix):
    output_dir()
    return OUTPUT / ("live-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8] + suffix)


def save_copy(ctx, args):
    fields(args, "")
    require(not ctx.screen.is_animation_playing, "请先暂停播放")
    file = output_file(".blend")
    require(not file.exists(), "输出文件冲突")
    result = bpy.ops.wm.save_as_mainfile(
        filepath=str(file), copy=True, relative_remap=True, compress=True
    )
    require("FINISHED" in result and file.exists(), "保存副本失败")
    return {"path": str(file)}


def preview(ctx, args):
    fields(args, "source size")
    source = args.get("source", "viewport")
    require(source in ("viewport", "camera"), "请选择 viewport 或 camera")
    require(not ctx.screen.is_animation_playing, "请先暂停播放")
    size = integer(args.get("size", 720), 128, 1280)
    s = ctx.scene
    require(source == "viewport" or s.camera, "找不到相机")
    r = s.render
    img = r.image_settings
    file = output_file(".png")
    prior = (
        r.resolution_x,
        r.resolution_y,
        r.resolution_percentage,
        r.filepath,
        r.use_sequencer,
        img.media_type,
        img.file_format,
        img.color_mode,
        s.cycles.samples,
    )
    ratio = min(1.0, size / max(prior[:2]))
    try:
        r.resolution_x = max(4, round(prior[0] * ratio))
        r.resolution_y = max(4, round(prior[1] * ratio))
        r.resolution_percentage = 100
        r.filepath = str(file)
        r.use_sequencer = False
        img.media_type = "IMAGE"
        img.file_format = "PNG"
        img.color_mode = "RGB"
        if source == "camera":
            s.cycles.samples = min(s.cycles.samples, 12)
            result = bpy.ops.render.render(write_still=True, scene=s.name)
        else:
            result = bpy.ops.render.opengl(view_context=True, write_still=True)
        require("FINISHED" in result and file.is_file(), "预览失败，请检查当前三维视图")
    finally:
        r.resolution_x, r.resolution_y, r.resolution_percentage, r.filepath, r.use_sequencer = prior[:5]
        img.media_type = prior[5]
        img.file_format = prior[6]
        img.color_mode = prior[7]
        s.cycles.samples = prior[8]
    return {"path": str(file), "source": source, "frame": s.frame_current}
