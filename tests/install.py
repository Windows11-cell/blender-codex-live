"""Install the release archive into a fresh, isolated Blender profile."""

import os
from pathlib import Path
import sys

import bpy


if not bpy.app.background:
    raise RuntimeError("Run tests/check_package.py from a terminal.")

archive = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
profile = Path(os.environ["CODEX_LIVE_TEST_ROOT"]).resolve()
scripts = profile / "scripts"
assert Path(bpy.utils.user_resource("SCRIPTS")).resolve() == scripts
assert Path(bpy.utils.user_resource("CONFIG")).resolve() == profile / "config"
target = scripts / "addons" / "codex_live"
assert not target.exists() and "codex_live" not in sys.modules
assert bpy.ops.preferences.addon_install(
    filepath=str(archive), overwrite=False, enable_on_install=True
) == {"FINISHED"}
import codex_live

assert Path(codex_live.__file__).resolve() == target / "__init__.py"
assert "codex_live" in bpy.context.preferences.addons
assert "codex_live.bridge" not in sys.modules
assert (target / "QUICKSTART.md").exists()
bpy.context.preferences.view.show_splash = False
assert {"FINISHED"} == bpy.ops.wm.save_userpref()
print("PASS: isolated installation from ZIP", codex_live.bl_info["version"])
