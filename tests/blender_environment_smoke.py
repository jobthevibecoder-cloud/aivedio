from __future__ import annotations

import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "blender"))

from environment_builder import build_environment
from render_previs import mat, cube, sphere, cylinder_between, add_text

HELPERS = {
    "mat": mat,
    "cube": cube,
    "sphere": sphere,
    "cylinder": cylinder_between,
    "text": add_text,
}

LOCATIONS = [
    {"name": "Achieng family home", "environment_type": "home", "description": "Kitchen with cabinets and dining table", "lighting_mood": "golden evening"},
    {"name": "Mama's living room", "environment_type": "home", "description": "Lived-in family room with sofa, television and rug"},
    {"name": "Achieng's bedroom", "environment_type": "home", "description": "Bedroom with bed, pillows and bedside lamp"},
    {"name": "Iron House Gym", "environment_type": "gym", "description": "Weight room with squat rack, dumbbells and mirrors"},
    {"name": "Kariobangi Market", "environment_type": "shop", "description": "Busy retail shop with counter and shelving"},
    {"name": "Mwangaza Primary School", "environment_type": "school", "description": "Classroom with teaching board and student desks"},
    {"name": "County Referral Hospital", "environment_type": "medical", "description": "Patient ward with hospital bed and monitor"},
    {"name": "Main Street", "environment_type": "street", "description": "Exterior road, footpath, shopfront and bus stop"},
    {"name": "Sagana Depot", "environment_type": "warehouse", "description": "Industrial storage racks and cartons"},
    {"name": "Nairobi Office", "environment_type": "office", "description": "Executive boardroom with computer and bookcases"},
    {"name": "Old community hall", "environment_type": "interior", "description": "Plain hall that needs a coherent fallback environment"},
]


def clear_objects():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


for location in LOCATIONS:
    clear_objects()
    profile = build_environment(location, HELPERS)
    count = len(bpy.context.scene.objects)
    assert profile["archetype"] == location["environment_type"], (location["name"], profile)
    assert count >= 15, (location["name"], count)
    assert "key" in profile["lighting"]
    print(f"PASS {profile['archetype']}: {location['name']} ({count} objects)")

print("PASS: all procedural environment archetypes built successfully in Blender.")
