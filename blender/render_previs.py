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
    parser.add_argument("--progress-file", default="")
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




def _safe_position(value, fallback):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return tuple(fallback)
    try:
        return tuple(max(-8.0, min(8.0, float(item))) for item in value)
    except (TypeError, ValueError):
        return tuple(fallback)


def _prop_material(name, value):
    palette = {
        "paper": (0.88, 0.86, 0.77), "white": (0.88, 0.86, 0.78),
        "black": (0.025, 0.035, 0.05), "phone": (0.025, 0.035, 0.05),
        "wood": (0.30, 0.14, 0.06), "brown": (0.28, 0.13, 0.06),
        "red": (0.58, 0.07, 0.06), "blue": (0.06, 0.18, 0.42),
        "green": (0.06, 0.30, 0.16), "metal": (0.30, 0.34, 0.39),
    }
    if isinstance(value, (list, tuple)) and len(value) == 3:
        color = tuple(max(0.0, min(1.0, float(x))) for x in value)
    else:
        text = str(value or "").lower()
        color = next((rgb for word, rgb in palette.items() if word in text), (0.34, 0.22, 0.12))
    return HELPERS["mat"](name + " · material", color, 0.82)


def spawn_story_props(raw_props, actors, shot):
    """Build a capped library of safe, lightweight story props for shot blocking."""
    import bpy

    props = {}
    if not isinstance(raw_props, list):
        return props
    actor_names = list(actors)
    base_x = actors[actor_names[0]]["rig"].location.x if actor_names else 0.0
    for index, raw in enumerate(raw_props[:12], 1):
        if isinstance(raw, str):
            spec = {"name": raw}
        elif isinstance(raw, dict):
            spec = raw
        else:
            continue
        name = str(spec.get("name") or f"Prop {index}")[:70]
        kind = str(spec.get("type") or spec.get("kind") or name).lower()
        position = _safe_position(spec.get("position"), (base_x + 1.1, -0.15, 0.78))
        material = _prop_material(name, spec.get("color") or kind)
        cube_fn, sphere_fn, cylinder_fn = HELPERS["cube"], HELPERS["sphere"], HELPERS["cylinder"]
        if any(word in kind for word in ("paper", "bill", "letter", "document", "book", "file")):
            obj = cube_fn(name, position, (0.40, 0.025, 0.58), material, 0.008)
            obj["producer_prop_type"] = "paper"
        elif any(word in kind for word in ("phone", "mobile", "remote")):
            obj = cube_fn(name, position, (0.19, 0.065, 0.35), material, 0.025)
            screen = cube_fn(name + " · screen", (position[0], position[1] - 0.036, position[2] + 0.015),
                             (0.15, 0.008, 0.28), HELPERS["mat"](name + " · glass", (0.08, 0.12, 0.17), 0.18), 0.008)
            screen.parent = obj
            screen.location = (0.0, -0.56, 0.04)
            obj["producer_prop_type"] = "phone"
        elif any(word in kind for word in ("cup", "mug", "bottle", "glass")):
            obj = cylinder_fn(name, (position[0], position[1], position[2] - 0.16),
                              (position[0], position[1], position[2] + 0.16), 0.10, material)
            obj["producer_prop_type"] = "container"
        elif any(word in kind for word in ("bag", "backpack", "suitcase")):
            obj = cube_fn(name, position, (0.42, 0.25, 0.48), material, 0.06)
            strap = cube_fn(name + " · strap", (position[0], position[1] + 0.13, position[2]),
                            (0.30, 0.035, 0.40), HELPERS["mat"](name + " · strap material", (0.08, 0.07, 0.06)), 0.02)
            strap.parent = obj
            strap.location = (0.0, 0.56, 0.0)
            obj["producer_prop_type"] = "bag"
        elif any(word in kind for word in ("ball", "football", "orange")):
            obj = sphere_fn(name, position, (0.18, 0.18, 0.18), material)
            obj["producer_prop_type"] = "ball"
        else:
            scale = spec.get("scale")
            if isinstance(scale, (list, tuple)) and len(scale) == 3:
                dims = tuple(max(0.04, min(2.5, float(v))) for v in scale)
            else:
                dims = (0.28, 0.20, 0.28)
            obj = cube_fn(name, position, dims, material, min(0.035, min(dims) / 8))
            obj["producer_prop_type"] = "generic"
        obj["producer_prop_name"] = name
        props[name.casefold()] = obj
    return props


def _hand_world_position(character, side, frame):
    import bpy

    bpy.context.scene.frame_set(frame)
    bpy.context.view_layer.update()
    rig = character["rig"]
    bone = rig.pose.bones.get("hand." + ("L" if str(side).upper().startswith("L") else "R"))
    if bone is None:
        return rig.matrix_world.translation.copy()
    return (rig.matrix_world @ bone.matrix).translation + Vector((0.0, -0.10, 0.0))


def apply_shot_interactions(shot, actors, props, frames):
    """Animate supported pick-up, carry, handoff, reading and door-like prop beats."""
    import bpy

    interactions = shot.get("interactions") or []
    if not isinstance(interactions, list):
        return
    scene = bpy.context.scene
    for item in interactions[:20]:
        if not isinstance(item, dict):
            continue
        prop_name = str(item.get("prop") or "").casefold()
        prop = props.get(prop_name)
        if prop is None:
            prop = next((obj for key, obj in props.items() if prop_name and (prop_name in key or key in prop_name)), None)
        if prop is None:
            continue
        actor_name = str(item.get("character") or next(iter(actors), "")).casefold()
        actor = actors.get(actor_name)
        if actor is None:
            actor = next((value for key, value in actors.items() if actor_name in key or key in actor_name), None)
        if actor is None:
            continue
        action = str(item.get("action") or "pick_up").lower().replace("-", "_").replace(" ", "_")
        side = "L" if str(item.get("hand") or "R").upper().startswith("L") else "R"
        try:
            start = max(1, min(frames - 1, int(item.get("start_frame", max(2, frames // 3)))))
            end = max(start + 1, min(frames, int(item.get("end_frame", max(start + 1, frames * 2 // 3)))))
        except (TypeError, ValueError):
            continue
        rest = _safe_position(item.get("rest_position"), tuple(prop.location))
        prop.location = rest
        prop.keyframe_insert(data_path="location", frame=1)
        if action in ("open", "close", "turn"):
            prop.rotation_euler.z = 0.0 if action == "open" else math.radians(75)
            prop.keyframe_insert(data_path="rotation_euler", frame=1)
            prop.rotation_euler.z = math.radians(75) if action == "open" else 0.0
            prop.keyframe_insert(data_path="rotation_euler", frame=end)
            continue
        if action in ("pick_up", "pickup", "hold", "read", "use", "use_phone", "hand_over", "put_down", "carry"):
            hand_point = _hand_world_position(actor, side, start)
            prop.location = hand_point
            prop.keyframe_insert(data_path="location", frame=start)
            # On a handoff, keep the prop in the giver's hand until transfer_frame,
            # then sample the receiver's hand for the remainder of the shot.
            receiver_name = str(item.get("to_character") or "").casefold()
            receiver = actors.get(receiver_name)
            if receiver is None and receiver_name:
                receiver = next((value for key, value in actors.items()
                                 if receiver_name in key or key in receiver_name), None)
            try:
                requested_transfer = int(item.get("transfer_frame", (start + end) // 2))
            except (TypeError, ValueError):
                requested_transfer = (start + end) // 2
            transfer_frame = max(start + 1, min(end, requested_transfer))
            sample_frames = sorted(set(list(range(start + 1, end + 1, max(1, (end - start) // 6))) + [end, transfer_frame]))
            for frame in sample_frames:
                current_actor = receiver if action == "hand_over" and receiver is not None and frame >= transfer_frame else actor
                current_side = str(item.get("to_hand") or side) if current_actor is receiver else side
                prop.location = _hand_world_position(current_actor, current_side, frame)
                prop.keyframe_insert(data_path="location", frame=frame)
            if action == "put_down":
                scene.frame_set(end)
                prop.location = _safe_position(item.get("end_position"), rest)
                prop.keyframe_insert(data_path="location", frame=end)
        elif action == "throw":
            hand_point = _hand_world_position(actor, side, start)
            prop.location = hand_point
            prop.keyframe_insert(data_path="location", frame=start)
            target = _safe_position(item.get("end_position"), (hand_point.x + 1.6, hand_point.y, max(0.2, hand_point.z)))
            prop.location = target
            prop.keyframe_insert(data_path="location", frame=frames)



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

    seconds = max(1.5, min(float(shot.get("duration_seconds", 4)), 14))
    frames = max(18, int(seconds * scene.render.fps))
    scene.frame_start, scene.frame_end = 1, frames

    actors = {}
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
        blocking = next((b for b in (shot.get("blocking") or [])
                         if isinstance(b, dict) and str(b.get("character", "")).casefold() == str(name).casefold()), None)
        if blocking and isinstance(blocking.get("position"), (list, tuple)) and len(blocking["position"]) == 3:
            character["rig"].location = _safe_position(blocking["position"], (x, 0, 0))
        if blocking and blocking.get("rotation") is not None:
            try:
                character["rig"].rotation_euler.z = math.radians(max(-180, min(180, float(blocking["rotation"]))))
            except (TypeError, ValueError):
                pass
        performance = resolve_performance(name, shot)
        animate_character(character, performance, frames)
        actors[str(name).casefold()] = character

    props = spawn_story_props(shot.get("props") or [], actors, shot)
    apply_shot_interactions(shot, actors, props, frames)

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

    camera_path = shot.get("camera_path") if isinstance(shot.get("camera_path"), list) else []
    if camera_path:
        for point in camera_path[:8]:
            if not isinstance(point, dict):
                continue
            frame = max(1, min(frames, int(point.get("frame", 1))))
            if point.get("position") is not None:
                camera.location = _safe_position(point.get("position"), tuple(camera.location))
            if point.get("target") is not None:
                target = Vector(_safe_position(point.get("target"), (0, 0, 1.35)))
                camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
            camera.keyframe_insert(data_path="location", frame=frame)
            camera.keyframe_insert(data_path="rotation_euler", frame=frame)
    else:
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
    return frames / scene.render.fps


def write_progress(path, payload):
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)


def main():
    args = get_args()
    progress_path = args.progress_file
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
    requested_durations = manifest.get("audio_timing", {}).get("shot_durations", [])
    timeline = []
    offset = 0.0
    for index, shot in enumerate(shots, 1):
        location_name = str(shot.get("scene_location", {}).get("name", "Story location"))
        write_progress(progress_path, {
            "status": "rendering", "total_shots": len(shots),
            "completed_shots": index - 1, "current_shot": index,
            "location": location_name,
            "description": str(shot.get("visual_description") or shot.get("mood") or "Building the scene, animating characters and rendering frames.")[:220],
        })
        if index <= len(requested_durations):
            shot["duration_seconds"] = max(float(shot.get("duration_seconds", 4)), float(requested_durations[index - 1]))
        duration = render_one(shot, index, output, manifest.get("aspect_ratio", "9:16"), manifest)
        timeline.append({"index": index, "offset": round(offset, 3), "duration": round(duration, 3),
                         "location": location_name})
        offset += duration
        write_progress(progress_path, {
            "status": "rendering", "total_shots": len(shots),
            "completed_shots": index, "current_shot": min(index + 1, len(shots)),
            "location": location_name, "description": f"Shot {index} rendered and encoded successfully.",
        })
    (output / "render_timeline.json").write_text(json.dumps({"shots": timeline, "duration_seconds": round(offset, 3)}, indent=2), encoding="utf-8")
    place_count = len({str(x.get("scene_location", {}).get("name", "")) for x in shots})
    write_progress(progress_path, {
        "status": "completed", "total_shots": len(shots),
        "completed_shots": len(shots), "current_shot": len(shots),
        "location": "All story locations", "description": "All Blender shots rendered and encoded.",
    })
    print("Rendered", len(shots), "shots across", place_count, "story locations with rigged characters, props and timed interactions.", flush=True)


if __name__ == "__main__":
    main()
