import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from environment_builder import build_environment
from character_builder import build_character, animate_character


HELPERS = {
    "mat": None,
    "cube": None,
    "sphere": None,
    "cylinder": None,
    "text": None,
}


def get_args():
    rest = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args(rest)


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for collection in (
        bpy.data.meshes, bpy.data.curves, bpy.data.materials,
        bpy.data.cameras, bpy.data.lights, bpy.data.armatures, bpy.data.actions,
    ):
        for block in list(collection):
            if block.users == 0:
                collection.remove(block)


def mat(name, color, roughness=0.72, metallic=0.0):
    value = bpy.data.materials.new(name)
    value.diffuse_color = (*color, 1)
    value.use_nodes = True
    shader = value.node_tree.nodes.get("Principled BSDF") if value.node_tree else None
    if shader:
        shader.inputs["Base Color"].default_value = (*color, 1)
        shader.inputs["Roughness"].default_value = roughness
        shader.inputs["Metallic"].default_value = metallic
    return value


def cube(name, loc, dims, material, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if isinstance(material, tuple):
        material = mat(name + " material", material)
    obj.data.materials.append(material)
    if bevel:
        mod = obj.modifiers.new("Soft edge", "BEVEL")
        mod.width = bevel
        mod.segments = 3
    return obj


def sphere(name, loc, scale, material):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    if isinstance(material, tuple):
        material = mat(name + " material", material)
    obj.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return obj


def cylinder_between(name, start, end, radius, material):
    direction = Vector(end) - Vector(start)
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=radius, depth=direction.length,
                                        location=(Vector(start) + Vector(end)) / 2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    if isinstance(material, tuple):
        material = mat(name + " material", material)
    obj.data.materials.append(material)
    return obj


def add_text(body, location, material, size=0.32):
    bpy.ops.object.text_add(location=location, rotation=(math.radians(90), 0, 0))
    obj = bpy.context.object
    obj.name = "Set signage · " + str(body)[:36]
    obj.data.body = str(body)[:36]
    obj.data.align_x = "CENTER"
    obj.data.size = size
    obj.data.extrude = 0.002
    if isinstance(material, tuple):
        material = mat("Set sign lettering", material)
    obj.data.materials.append(material)
    return obj


HELPERS.update({"mat": mat, "cube": cube, "sphere": sphere, "cylinder": cylinder_between, "text": add_text})


def add_environment_lighting(profile):
    lighting = profile.get("lighting", {})
    world = bpy.data.worlds.new("Story world illumination") if not bpy.data.worlds else bpy.data.worlds[0]
    bpy.context.scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background:
        background.inputs["Color"].default_value = (*lighting.get("world", (.065, .082, .11)), 1)
        background.inputs["Strength"].default_value = 0.35
    bpy.ops.object.light_add(type="AREA", location=(-3.8, -4.5, 7.0))
    key = bpy.context.object
    key.name = "Environment · key softbox"
    key.data.energy = float(lighting.get("energy", 900))
    key.data.color = lighting.get("key", (.78, .86, 1.0))
    key.data.shape = "DISK"
    key.data.size = 5.0
    bpy.ops.object.light_add(type="AREA", location=(4.4, 1.4, 4.6))
    fill = bpy.context.object
    fill.name = "Environment · practical fill"
    fill.data.energy = 420
    fill.data.color = lighting.get("fill", (.58, .72, 1.0))
    fill.data.size = 4.0
    bpy.ops.object.light_add(type="AREA", location=(0, 4.0, 5.2))
    rim = bpy.context.object
    rim.name = "Environment · back rim"
    rim.data.energy = 500
    rim.data.color = (1.0, .78, .55)
    rim.data.size = 3.0


def resolve_location(shot, manifest):
    location = shot.get("scene_location") or {}
    if not location:
        wanted = str(shot.get("location", "")).lower()
        location = next((item for item in manifest.get("locations", [])
                         if str(item.get("name", "")).lower() == wanted), {})
    if not location:
        location = {
            "name": shot.get("location") or "Story location",
            "description": shot.get("visual_description") or shot.get("mood") or "Lived-in story interior with windows and set dressing",
            "lighting_mood": shot.get("mood") or "soft cinematic light",
            "reusable_elements": [],
        }
    return location


def resolve_character(name, manifest):
    wanted = str(name or "Lead").strip().casefold()
    for profile in manifest.get("characters", []):
        if isinstance(profile, dict) and str(profile.get("name", "")).strip().casefold() == wanted:
            return profile
    return {
        "name": str(name or "Lead"),
        "visual_description": "A stylised story character with a distinctive face, natural hair and simple everyday clothing.",
        "skin_tone": "medium brown",
        "hairstyle": "short natural hair",
    }


def resolve_performance(name, shot):
    wanted = str(name or "").strip().casefold()
    for item in (shot.get("performances") or []):
        if isinstance(item, dict) and str(item.get("character", "")).strip().casefold() == wanted:
            return item
    action = shot.get("character_action") or shot.get("action") or "idle"
    text = str(action).lower()
    if any(word in text for word in ("walk", "enter", "leave", "exit")):
        action_name = "walk"
    elif any(word in text for word in ("sit", "sits", "sitting")):
        action_name = "sit"
    elif any(word in text for word in ("point", "points", "accuse")):
        action_name = "point"
    elif any(word in text for word in ("wave", "waves", "greet")):
        action_name = "wave"
    elif any(word in text for word in ("reach", "pick up", "take", "grab")):
        action_name = "reach"
    elif any(word in text for word in ("shock", "recoil", "flinch", "gasp")):
        action_name = "react"
    elif shot.get("dialogue"):
        action_name = "talk"
    else:
        action_name = "idle"
    return {
        "character": name,
        "action": action_name,
        "facial_expression": shot.get("mood") or "neutral",
        "intensity": 0.65,
    }


def render_one(shot, index, out_dir, ratio, manifest):
    clear_scene()
    scene = bpy.context.scene
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except Exception:
        scene.render.engine = "BLENDER_EEVEE"
    if ratio == "16:9":
        scene.render.resolution_x, scene.render.resolution_y = 768, 432
    elif ratio == "1:1":
        scene.render.resolution_x, scene.render.resolution_y = 512, 512
    else:
        scene.render.resolution_x, scene.render.resolution_y = 432, 768
    scene.render.resolution_percentage = 100
    scene.render.fps = 12
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"

    location = resolve_location(shot, manifest)
    profile = build_environment(location, HELPERS)
    add_environment_lighting(profile)

    seconds = max(1.5, min(float(shot.get("duration_seconds", 3)), 6))
    frames = max(18, int(seconds * scene.render.fps))
    scene.frame_start, scene.frame_end = 1, frames

    actors = []
    names = shot.get("characters") or ["Lead"]
    visible_names = names[:3]
    if len(visible_names) >= 3:
        stages = (-1.20, 0.0, 1.20)
    elif len(visible_names) == 2:
        stages = (-0.82, 0.82)
    else:
        stages = (0.0,)
    for actor_index, name in enumerate(visible_names):
        x = stages[actor_index]
        character_profile = resolve_character(name, manifest)
        character = build_character(character_profile, x, HELPERS)
        performance = resolve_performance(name, shot)
        animate_character(character, performance, frames)
        actors.append(character)

    bpy.ops.object.camera_add(location=(0, -9, 3.4))
    camera = bpy.context.object
    camera.name = "Production camera"
    shot_type = (shot.get("shot_type") or "medium").lower()
    if shot_type in ("close-up", "insert"):
        camera.location = (0, -5.4, 3.0)
        camera.data.lens = 58
    elif shot_type == "wide":
        camera.location = (0, -11.5, 4.1)
        camera.data.lens = 34
    else:
        camera.data.lens = 48
    target = Vector((0, 0, 1.35))
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera

    camera.keyframe_insert(data_path="location", frame=1)
    camera.keyframe_insert(data_path="rotation_euler", frame=1)
    movement = str(shot.get("camera_movement", "static")).lower()
    if movement == "push-in":
        camera.location.y += 0.35
    elif movement in ("pan", "tracking"):
        camera.location.x += 0.35
    camera.keyframe_insert(data_path="location", frame=frames)
    camera.keyframe_insert(data_path="rotation_euler", frame=frames)

    folder = out_dir / ("shot_%03d" % index)
    folder.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(folder / "frame_")
    bpy.ops.render.render(animation=True)
    clip = out_dir / ("clip_%03d.mp4" % index)
    subprocess.run([
        shutil.which("ffmpeg"), "-y", "-framerate", "12", "-i", str(folder / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(clip)
    ], check=True, capture_output=True)


def main():
    args = get_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    episode = manifest["episode"]
    locations = manifest.get("locations", [])
    shots = []
    for scene_item in episode.get("scenes", []):
        location_name = str(scene_item.get("location") or "")
        profile = next((item for item in locations
                        if str(item.get("name", "")).lower() == location_name.lower()), None)
        if not profile:
            profile = {
                "name": location_name or scene_item.get("slugline", "Story location"),
                "description": scene_item.get("action", ""),
                "lighting_mood": scene_item.get("lighting_mood", ""),
                "reusable_elements": [],
            }
        for source_shot in scene_item.get("shots", []):
            shot = dict(source_shot)
            shot["scene_location"] = profile
            shot["characters"] = source_shot.get("characters") or scene_item.get("characters") or ["Lead"]
            shots.append(shot)
    if not shots:
        raise RuntimeError("No storyboard shots found.")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    for index, shot in enumerate(shots, 1):
        render_one(shot, index, output, manifest.get("aspect_ratio", "9:16"), manifest)
    place_count = len({str(x.get("scene_location", {}).get("name", "")) for x in shots})
    print("Rendered", len(shots), "shots across", place_count, "story locations with reusable rigged characters.")


if __name__ == "__main__":
    main()
