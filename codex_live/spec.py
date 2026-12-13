"""Shared Blender commands for the standalone MCP service and in-app conversations."""

S = {"type": "string"}
B = {"type": "boolean"}
F = {"type": "integer", "minimum": -1048574, "maximum": 1048574}
SPAN = {
    "type": "array",
    "items": F,
    "minItems": 3,
    "maxItems": 3,
    "description": "Smooth [start, peak, end] interval in frames, at most 360 samples/batch. Transform peak is local offset (scale multiplier), shape peak is target weight. No frame or relative with range.",
}
V = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
UNIT = {"type": "number", "minimum": 0, "maximum": 1}
SID = {
    "type": "string",
    "description": "Exact session returned by blender_scene. Changes when another file is opened.",
}
OBJECT = {"type": "string", "description": "Object name in the view layer, or @active."}


def schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def operation(kind, params, *required):
    return schema({"op": {"type": "string", "enum": [kind]}, **params}, ("op", *required))


OPS = [
    operation(
        "transform",
        dict(
            object=OBJECT, bone=S, frame=F, range=SPAN, location=V, rotation_deg=V, scale=V, relative=B
        ),
    ),
    operation(
        "shape",
        dict(object=OBJECT, frame=F, range=SPAN, key=S, value={"type": "number"}),
        "key",
        "value",
    ),
    operation("material", dict(material=S, color=V, roughness=UNIT, metallic=UNIT), "material"),
    operation("marker", dict(name=S, frame=F), "name", "frame"),
    operation(
        "add",
        dict(
            name=S,
            shape={"type": "string", "enum": ["cube", "sphere", "cylinder"]},
            location=V,
            size={"type": "number", "exclusiveMinimum": 0},
        ),
        "name",
        "shape",
    ),
]
TOOLS = []


def define(method, description, properties, required=(), read=False):
    if method != "sessions":
        properties = {"session": SID, **properties}
        if not read:
            required = ("session", *required)
    TOOLS.append(
        dict(
            name="blender_" + method,
            description=description,
            inputSchema=schema(properties, required),
            annotations={"readOnlyHint": read, "openWorldHint": False},
        )
    )


define(
    "sessions",
    "List online Blender windows in this workspace, their file paths, access mode and session IDs.",
    {},
    read=True,
)
define(
    "scene",
    "Inspect the live unsaved scene, frame, selection, file, playback, markers and object names. Optional case-insensitive name filter. Start here.",
    dict(
        filter=S,
        offset={"type": "integer", "minimum": 0},
        limit={"type": "integer", "minimum": 1, "maximum": 200},
    ),
    read=True,
)
define(
    "inspect",
    "Read a named object or current selection, optional pose bone, local transform, materials, shape keys and keyed channels.",
    dict(object=OBJECT, bone=S),
    read=True,
)
define(
    "navigate",
    "Jump to a frame, play/pause (play boolean), or select objects by name (first is active, [] clears).",
    dict(frame=F, select={"type": "array", "items": S, "maxItems": 128}, play=B),
)
define(
    "edit",
    "One undoable batch, only in Object/Pose mode while paused. For transforms and shape keys, frame inserts keys; omit for a direct edit. XYZ degrees, local absolute or relative (add location, compose rotation, multiply scale). Colors are linear 0–1 RGB on named shared materials. Use expect_active to guard @active. Added objects can be targeted in the next call. No autosave.",
    dict(
        ops={"type": "array", "items": {"oneOf": OPS}, "minItems": 1, "maxItems": 120},
        expect_active={
            "type": "string",
            "description": "Reject if the active object no longer has this name.",
        },
    ),
    ("ops",),
)
define(
    "preview",
    "Capture the current Blender viewport or render the scene camera frame with reduced samples. Pauses are required. Returns PNG and local path. Replaces the Render Result only.",
    dict(
        source={"type": "string", "enum": ["viewport", "camera"]},
        size={"type": "integer", "minimum": 128, "maximum": 1280},
    ),
)
define(
    "save_copy",
    "Create a separate .blend snapshot in the Codex Live output folder. Does not overwrite the current file or switch windows.",
    {},
)
METHODS = [t["name"][8:] for t in TOOLS]
