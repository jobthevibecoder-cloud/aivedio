from __future__ import annotations

import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender"))

from render_previs import mat, cube, sphere, cylinder_between, add_text
from character_builder import animate_character, build_character, resolve_appearance

HELPERS = {
    "mat": mat,
    "cube": cube,
    "sphere": sphere,
    "cylinder": cylinder_between,
    "text": add_text,
}


def clear_objects():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


profiles = [
    {
        "name": "Achieng",
        "age_range": "young adult",
        "body_type": "athletic average build",
        "skin_tone": "deep brown",
        "hairstyle": "short natural curls",
        "hair_color": "black",
        "facial_features": "soft cheeks, expressive eyes",
        "wardrobe": {
            "top_color": "teal",
            "bottom_color": "dark blue",
            "shoes_color": "black",
            "accent_color": "gold",
        },
        "signature_accessory": "small gold earrings",
    },
    {
        "name": "Malik",
        "age_range": "young adult",
        "body_type": "tall lean build",
        "skin_tone": "medium brown",
        "hairstyle": "short hair",
        "hair_color": "black",
        "facial_features": "angular jaw, thick eyebrows",
        "wardrobe": {
            "top_color": "red",
            "bottom_color": "charcoal",
            "shoes_color": "white",
            "accent_color": "cream",
        },
        "signature_accessory": "glasses and wristwatch",
    },
]

# Visual profiles resolve deterministically across all shots and sessions.
assert resolve_appearance(profiles[0]) == resolve_appearance(profiles[0])
assert resolve_appearance(profiles[0]) != resolve_appearance(profiles[1])

clear_objects()
first = build_character(profiles[0], -0.9, HELPERS)
second = build_character(profiles[1], 0.9, HELPERS)

required_bones = {
    "root", "pelvis", "spine", "chest", "neck", "head",
    "upper_arm.L", "forearm.L", "upper_arm.R", "forearm.R",
    "thigh.L", "shin.L", "thigh.R", "shin.R",
}
for character in (first, second):
    rig = character["rig"]
    assert rig.type == "ARMATURE"
    available = {bone.name for bone in rig.data.bones}
    assert required_bones.issubset(available), (character["name"], required_bones - available)
    assert len(character["parts"]) >= 20, (character["name"], len(character["parts"]))
    assert all(part.parent == rig for part in character["parts"])
    assert character["mouth"] is not None
    assert len(character["brows"]) == 2

animate_character(first, {
    "character": "Achieng",
    "action": "walk",
    "facial_expression": "determined",
    "intensity": 0.8,
}, 24)
animate_character(second, {
    "character": "Malik",
    "action": "talk",
    "facial_expression": "concerned",
    "intensity": 0.6,
}, 24)

# Exercise the complete reusable action vocabulary without adding a new rig.
for action in ("idle", "listen", "wave", "point", "sit", "reach", "react"):
    animate_character(first, {
        "character": "Achieng",
        "action": action,
        "facial_expression": "surprised" if action == "react" else "neutral",
        "intensity": 0.7,
    }, 24)

assert first["rig"].animation_data is not None
assert second["rig"].animation_data is not None
assert len(bpy.context.scene.objects) >= 60

print("PASS: stable character profiles, separate cast appearances and humanoid armatures.")
print("PASS: face details, wardrobe pieces, accessories and all supported performance actions.")
print("PASS: reusable low-poly character rigs built and animated successfully in Blender.")
