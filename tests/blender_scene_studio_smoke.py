from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "blender"))

from app.scene_studio import validate_scene_spec
from scene_builder import build_scene_spec


SPEC = {
    "title": "Scene Studio prop lab",
    "creative_brief": "A small warm apartment corner with a handmade table, a framed notice, and a small stool.",
    "environment": {
        "name": "Apartment corner",
        "environment_type": "home",
        "description": "A compact family living room with cream plaster walls, a warm timber floor, a window, a fabric sofa and a coffee table.",
        "lighting_mood": "warm late-afternoon sunlight and a soft practical lamp",
        "reusable_elements": ["fabric sofa", "wooden coffee table", "framed notice"],
    },
    "assets": [
        {
            "name": "Handmade side table",
            "description": "A small timber table with four square legs and a thick top.",
            "position": [0.5, -0.2, 0],
            "rotation": [0, 0, -8],
            "components": [
                {"name": "tabletop", "primitive": "cube", "position": [0, 0, 0.78],
                 "dimensions": [1.45, 0.78, 0.13], "bevel": 0.035,
                 "material": {"color": "#80502D", "roughness": 0.78}},
                *[
                    {"name": f"leg {index}", "primitive": "cube", "position": [x, y, 0.36],
                     "dimensions": [0.10, 0.10, 0.72], "material": {"color": [0.28, 0.13, 0.06]}}
                    for index, (x, y) in enumerate(((-0.60, -0.30), (0.60, -0.30), (-0.60, 0.30), (0.60, 0.30)))
                ],
            ],
        },
        {
            "name": "Electricity bill notice",
            "description": "A paper notice with a red heading and small printed lines.",
            "position": [0.45, -0.15, 0.86],
            "components": [
                {"name": "paper", "primitive": "cube", "position": [0, 0, 0.018],
                 "dimensions": [0.40, 0.55, 0.025], "material": {"color": "#E9E2CD"}},
                {"name": "heading", "primitive": "text", "body": "POWER BILL", "font_size": 0.055,
                 "position": [0, -0.01, 0.04], "material": {"color": "#9A2020"}},
                {"name": "stamp ring", "primitive": "torus", "radius": 0.07, "minor_radius": 0.012,
                 "position": [0.10, 0.18, 0.045], "rotation": [0, 0, 0],
                 "material": {"color": "#9A2020"}},
            ],
        },
        {
            "name": "Wooden stool",
            "description": "A simple low stool with a round top and three legs.",
            "position": [-1.3, 0.35, 0],
            "components": [
                {"name": "seat", "primitive": "cylinder", "radius": 0.30, "depth": 0.12,
                 "position": [0, 0, 0.62], "material": {"color": "#754221"}},
                {"name": "central support", "primitive": "cone", "radius": 0.14, "depth": 0.52,
                 "position": [0, 0, 0.30], "material": {"color": "#754221"}},
                {"name": "custom foot rest", "primitive": "mesh",
                 "vertices": [[-0.18,-0.18,0], [0.18,-0.18,0], [0.18,0.18,0], [-0.18,0.18,0], [0,0,0.08]],
                 "faces": [[0,1,4], [1,2,4], [2,3,4], [3,0,4]],
                 "position": [0, 0, 0.22], "material": {"color": "#8B5A32"}},
            ],
        },
    ],
    "camera": {"position": [8, -11, 7], "target": [0, 0.5, 1], "lens": 48},
}


with tempfile.TemporaryDirectory(prefix="scene-studio-smoke-") as tmp:
    # The production API validates and normalises JSON before invoking Blender.
    result = build_scene_spec(validate_scene_spec(SPEC), Path(tmp))
    assert result["asset_count"] == 3, result
    assert result["component_count"] == 11, result
    assert result["object_count"] >= 35, result
    assert (Path(tmp) / "preview.png").is_file()
    assert (Path(tmp) / "scene.blend").is_file()
    assert any("Handmade side table" in item.name for item in bpy.data.objects)
    assert any("Electricity bill notice" in item.name for item in bpy.data.objects)
    assert any(item.type == "FONT" for item in bpy.data.objects)
    print("PASS: custom scene assets, geometry primitives, materials and text rendered.")
    print("PASS: Blender preview and editable .blend scene saved.")
    print("PASS: Scene Studio custom asset builder works in headless Blender 5.")


if __name__ == "__main__":
    pass
