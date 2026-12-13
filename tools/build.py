"""Build the installable legacy Blender add-on from an explicit file list."""

import ast
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "bridge", "chat", "chat_ui", "scene", "spec", "wire")


def value(module, name):
    tree = ast.parse((ROOT / "codex_live" / f"{module}.py").read_text(encoding="utf-8"))
    return next(
        ast.literal_eval(stmt.value)
        for stmt in tree.body
        if isinstance(stmt, ast.Assign) and getattr(stmt.targets[0], "id", "") == name
    )


def build():
    version = ".".join(str(n) for n in value("__init__", "bl_info")["version"])
    if value("wire", "VERSION") != version:
        raise ValueError("bl_info and wire.VERSION disagree")
    files = {f"{m}.py": ROOT / "codex_live" / f"{m}.py" for m in MODULES}
    files["QUICKSTART.md"] = ROOT / "docs" / "quickstart.md"
    dest = ROOT / "dist" / f"codex-live-v{version}.zip"
    dest.parent.mkdir(exist_ok=True)
    with ZipFile(dest, "w") as archive:
        for name, path in files.items():
            data = path.read_text(encoding="utf-8").encode()
            if name.endswith(".py"):
                compile(data, name, "exec")
            info = ZipInfo("codex_live/" + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(dest) as archive:
        if archive.testzip() or archive.namelist() != ["codex_live/" + f for f in files]:
            raise RuntimeError("Unexpected package contents")
    checksum = hashlib.sha256(dest.read_bytes()).hexdigest()
    sums = dest.with_suffix(".zip.sha256")
    sums.write_bytes(f"{checksum}  {dest.name}\n".encode("ascii"))
    print(f"{dest.name}  SHA256 {checksum}")
    return dest


if __name__ == "__main__":
    build()
