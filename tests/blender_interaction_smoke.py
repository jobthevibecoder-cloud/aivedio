from __future__ import annotations

import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender"))

from render_previs import (
    HELPERS,
    apply_shot_interactions,
    clear_scene,
    spawn_story_props,
)
from character_builder import animate_character, build_character


clear_scene()
profile = {
    "name": "Achieng",
    "skin_tone": "deep brown",
    "hairstyle": "short natural curls",
    "hair_color": "black",
    "wardrobe": {
        "top_color": "teal",
        "bottom_color": "dark blue",
        "shoes_color": "black",
        "accent_color": "gold",
    },
    "signature_accessory": "small gold earrings",
}
actor = build_character(profile, -0.65, HELPERS)
receiver_profile = {
    "name": "Malik",
    "skin_tone": "medium brown",
    "hairstyle": "short hair",
    "hair_color": "black",
    "wardrobe": {"top_color": "red", "bottom_color": "charcoal", "shoes_color": "white"},
}
receiver = build_character(receiver_profile, 0.65, HELPERS)
animate_character(actor, {
    "character": "Achieng",
    "action": "pick up",
    "facial_expression": "worried",
    "intensity": 0.8,
}, 48)
animate_character(receiver, {"character": "Malik", "action": "reach", "intensity": 0.7}, 48)
actors = {"achieng": actor, "malik": receiver}
props = spawn_story_props([{
    "name": "Electricity bill",
    "type": "paper",
    "position": [0.45, -0.18, 0.82],
    "color": "paper",
}], actors, {"characters": ["Achieng"]})
assert "electricity bill" in props
bill = props["electricity bill"]
assert bill.type == "MESH"
assert bill.dimensions.x > 0 and bill.dimensions.z > 0

apply_shot_interactions({
    "interactions": [
        {
            "character": "Achieng",
            "prop": "Electricity bill",
            "action": "pick_up",
            "hand": "R",
            "start_frame": 10,
            "end_frame": 24,
        },
        {
            "character": "Achieng",
            "prop": "Electricity bill",
            "action": "put_down",
            "hand": "R",
            "start_frame": 30,
            "end_frame": 43,
            "end_position": [0.70, -0.10, 0.78],
        },
        {
            "character": "Achieng",
            "to_character": "Malik",
            "prop": "Electricity bill",
            "action": "hand_over",
            "hand": "R",
            "to_hand": "L",
            "start_frame": 8,
            "transfer_frame": 26,
            "end_frame": 45,
        },
    ],
    actors,
    props,
    48,
)
assert bill.animation_data is not None
assert bill.animation_data.action is not None
assert len(bpy.context.scene.objects) >= 25

print("PASS: story prop constructed and attached to the interaction timeline.")
print("PASS: character-to-prop pickup and put-down interactions created Blender animation.")
