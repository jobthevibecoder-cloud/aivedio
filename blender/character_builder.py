from __future__ import annotations

import hashlib
import math
from typing import Any


COLOR_WORDS = {
    "black": (0.025, 0.025, 0.03),
    "charcoal": (0.075, 0.085, 0.10),
    "white": (0.88, 0.88, 0.84),
    "cream": (0.82, 0.75, 0.60),
    "ivory": (0.88, 0.83, 0.70),
    "red": (0.62, 0.075, 0.08),
    "maroon": (0.30, 0.045, 0.09),
    "blue": (0.08, 0.24, 0.58),
    "navy": (0.035, 0.075, 0.20),
    "sky blue": (0.20, 0.52, 0.78),
    "green": (0.08, 0.36, 0.20),
    "olive": (0.30, 0.32, 0.12),
    "yellow": (0.88, 0.62, 0.10),
    "gold": (0.72, 0.43, 0.08),
    "orange": (0.84, 0.29, 0.07),
    "purple": (0.35, 0.16, 0.48),
    "pink": (0.78, 0.30, 0.43),
    "brown": (0.24, 0.105, 0.045),
    "tan": (0.57, 0.37, 0.21),
    "grey": (0.35, 0.37, 0.39),
    "gray": (0.35, 0.37, 0.39),
    "teal": (0.04, 0.39, 0.38),
}


WARDROBE_PALETTES = [
    {"top": (0.10, 0.30, 0.62), "bottom": (0.12, 0.14, 0.19), "shoes": (0.055, 0.06, 0.07), "accent": (0.82, 0.57, 0.18)},
    {"top": (0.58, 0.12, 0.10), "bottom": (0.19, 0.12, 0.10), "shoes": (0.08, 0.07, 0.06), "accent": (0.90, 0.72, 0.42)},
    {"top": (0.08, 0.40, 0.28), "bottom": (0.12, 0.20, 0.17), "shoes": (0.08, 0.08, 0.07), "accent": (0.78, 0.78, 0.69)},
    {"top": (0.36, 0.18, 0.50), "bottom": (0.16, 0.13, 0.20), "shoes": (0.06, 0.055, 0.07), "accent": (0.83, 0.64, 0.22)},
    {"top": (0.76, 0.49, 0.10), "bottom": (0.19, 0.18, 0.13), "shoes": (0.08, 0.07, 0.055), "accent": (0.16, 0.30, 0.44)},
]


SKIN_TONES = {
    "deep": (0.19, 0.085, 0.045),
    "dark": (0.27, 0.13, 0.075),
    "brown": (0.38, 0.21, 0.13),
    "medium": (0.52, 0.32, 0.21),
    "light": (0.70, 0.48, 0.34),
    "fair": (0.82, 0.63, 0.49),
}


def _stable_index(value: str, count: int) -> int:
    digest = hashlib.sha256(str(value or "Lead").encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % max(1, count)


def _color(value: Any, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(max(0.0, min(1.0, float(x))) for x in value[:3])
        except (TypeError, ValueError):
            return fallback
    text = str(value or "").strip().lower()
    if len(text) in (7, 9) and text.startswith("#"):
        try:
            return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))
        except ValueError:
            return fallback
    for word, rgb in COLOR_WORDS.items():
        if word in text:
            return rgb
    return fallback


def resolve_appearance(profile: dict[str, Any]) -> dict[str, Any]:
    """Turn a character bible entry into a stable, renderer-friendly appearance."""
    name = str(profile.get("name") or "Lead")
    palette = WARDROBE_PALETTES[_stable_index(name + "|wardrobe", len(WARDROBE_PALETTES))]
    wardrobe = profile.get("wardrobe") if isinstance(profile.get("wardrobe"), dict) else {}
    skin_text = str(profile.get("skin_tone") or profile.get("complexion") or "").lower()
    skin_key = next((key for key in ("deep", "dark", "brown", "medium", "light", "fair") if key in skin_text), "medium")
    hair_description = str(profile.get("hairstyle") or profile.get("hair_style") or "").lower()
    hair_color = _color(profile.get("hair_color"), (0.035, 0.025, 0.02))
    return {
        "name": name,
        "skin": _color(profile.get("skin_color"), SKIN_TONES[skin_key]),
        "hair": hair_color,
        "hair_style": hair_description or "short natural hair",
        "top": _color(wardrobe.get("top_color") or wardrobe.get("top"), palette["top"]),
        "bottom": _color(wardrobe.get("bottom_color") or wardrobe.get("bottom"), palette["bottom"]),
        "shoes": _color(wardrobe.get("shoes_color") or wardrobe.get("shoes"), palette["shoes"]),
        "accent": _color(wardrobe.get("accent_color") or wardrobe.get("accent"), palette["accent"]),
        "accessory": str(profile.get("signature_accessory") or profile.get("accessories") or "").lower(),
        "facial_features": str(profile.get("facial_features") or profile.get("face") or "").lower(),
        "visual_description": str(profile.get("visual_description") or ""),
        "body_type": str(profile.get("body_type") or "average build").lower(),
    }


def _bone_parent(obj, rig, bone_name: str) -> None:
    world = obj.matrix_world.copy()
    obj.parent = rig
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_world = world


def _armature(name: str, x: float):
    import bpy

    data = bpy.data.armatures.new(name + " · skeleton")
    rig = bpy.data.objects.new(name + " · rig", data)
    bpy.context.collection.objects.link(rig)
    rig.location = (x, 0, 0)
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")

    bones = {
        "root": ((0, 0, 0.02), (0, 0, 0.92), None),
        "pelvis": ((0, 0, 0.82), (0, 0, 1.10), "root"),
        "spine": ((0, 0, 1.02), (0, 0, 1.48), "pelvis"),
        "chest": ((0, 0, 1.40), (0, 0, 1.75), "spine"),
        "neck": ((0, 0, 1.70), (0, 0, 1.91), "chest"),
        "head": ((0, 0, 1.87), (0, 0, 2.34), "neck"),
        "upper_arm.L": ((-0.28, 0, 1.66), (-0.43, 0, 1.28), "chest"),
        "forearm.L": ((-0.43, 0, 1.28), (-0.48, 0, 0.98), "upper_arm.L"),
        "hand.L": ((-0.48, 0, 1.00), (-0.48, 0, 0.88), "forearm.L"),
        "upper_arm.R": ((0.28, 0, 1.66), (0.43, 0, 1.28), "chest"),
        "forearm.R": ((0.43, 0, 1.28), (0.48, 0, 0.98), "upper_arm.R"),
        "hand.R": ((0.48, 0, 1.00), (0.48, 0, 0.88), "forearm.R"),
        "thigh.L": ((-0.15, 0, 0.98), (-0.16, 0, 0.54), "pelvis"),
        "shin.L": ((-0.16, 0, 0.54), (-0.16, 0, 0.16), "thigh.L"),
        "foot.L": ((-0.16, 0, 0.16), (-0.16, -0.27, 0.10), "shin.L"),
        "thigh.R": ((0.15, 0, 0.98), (0.16, 0, 0.54), "pelvis"),
        "shin.R": ((0.16, 0, 0.54), (0.16, 0, 0.16), "thigh.R"),
        "foot.R": ((0.16, 0, 0.16), (0.16, -0.27, 0.10), "shin.R"),
    }
    edit_bones = {}
    for bone_name, (head, tail, parent) in bones.items():
        bone = data.edit_bones.new(bone_name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = edit_bones[parent]
            bone.use_connect = False
        edit_bones[bone_name] = bone

    bpy.ops.object.mode_set(mode="OBJECT")
    for pose_bone in rig.pose.bones:
        pose_bone.rotation_mode = "XYZ"
    rig.show_in_front = True
    return rig


def build_character(profile: dict[str, Any], x: float, helpers: dict[str, Any]) -> dict[str, Any]:
    """Build a consistent low-poly character and a rigid-part humanoid armature.

    The mesh pieces are attached to named bones. This keeps previs light enough
    for Kaggle CPU/GPU sessions while allowing repeatable body and facial poses.
    """
    import bpy

    appearance = resolve_appearance(profile)
    name = appearance["name"]
    safe_name = name[:40]
    mat = helpers["mat"]
    cube = helpers["cube"]
    sphere = helpers["sphere"]
    cylinder = helpers["cylinder"]
    rig = _armature(safe_name, x)
    parts = []
    body_type = appearance["body_type"]
    width_scale = 1.12 if any(word in body_type for word in ("broad", "stocky", "heavy")) else (0.91 if any(word in body_type for word in ("slim", "lean", "narrow")) else 1.0)

    skin = mat(safe_name + " · skin", appearance["skin"], 0.86)
    hair = mat(safe_name + " · hair", appearance["hair"], 0.9)
    top = mat(safe_name + " · wardrobe", appearance["top"], 0.84)
    bottom = mat(safe_name + " · trousers", appearance["bottom"], 0.86)
    shoes = mat(safe_name + " · footwear", appearance["shoes"], 0.88)
    accent = mat(safe_name + " · clothing detail", appearance["accent"], 0.72)
    dark = mat(safe_name + " · face detail", (0.035, 0.025, 0.022), 0.8)
    white = mat(safe_name + " · eye whites", (0.88, 0.88, 0.82), 0.55)

    def attach(obj, bone: str):
        _bone_parent(obj, rig, bone)
        parts.append(obj)
        return obj

    # Core body: overlapping shapes hide the joints at this stylised scale.
    attach(cube(safe_name + " · shirt torso", (x, 0, 1.39), (0.58 * width_scale, 0.34, 0.72), top, 0.12), "chest")
    attach(cube(safe_name + " · pelvis", (x, 0, 0.98), (0.43 * width_scale, 0.31, 0.25), bottom, 0.07), "pelvis")
    attach(cylinder(safe_name + " · neck", (x, 0, 1.70), (x, 0, 1.91), 0.10, skin), "neck")

    # Separate upper/lower legs give the rig visible knee movement.
    for side, sign in (("L", -1), ("R", 1)):
        hip = (x + sign * 0.15, 0, 0.91)
        knee = (x + sign * 0.16, 0, 0.53)
        ankle = (x + sign * 0.16, 0, 0.16)
        attach(cylinder(safe_name + " · " + side + " thigh", hip, knee, 0.135, bottom), "thigh." + side)
        attach(cylinder(safe_name + " · " + side + " shin", knee, ankle, 0.105, bottom), "shin." + side)
        attach(cube(safe_name + " · " + side + " shoe", (x + sign * 0.16, -0.09, 0.105), (0.19, 0.35, 0.16), shoes, 0.045), "foot." + side)

        shoulder = (x + sign * 0.29, 0, 1.65)
        elbow = (x + sign * 0.43, 0, 1.28)
        wrist = (x + sign * 0.48, 0, 0.99)
        attach(cylinder(safe_name + " · " + side + " sleeve", shoulder, elbow, 0.12, top), "upper_arm." + side)
        attach(cylinder(safe_name + " · " + side + " forearm", elbow, wrist, 0.082, skin), "forearm." + side)
        attach(sphere(safe_name + " · " + side + " hand", wrist, (0.09, 0.075, 0.10), skin), "hand." + side)

        # A small clothing cuff gives the wrist a readable silhouette.
        cuff = cylinder(safe_name + " · " + side + " cuff", (x + sign * 0.465, 0, 1.075), (x + sign * 0.475, 0, 1.025), 0.086, accent)
        attach(cuff, "forearm." + side)

    # Collar and a short centre seam keep the torso from reading as one cube.
    attach(cube(safe_name + " · collar", (x, -0.176, 1.71), (0.19, 0.035, 0.075), accent, 0.02), "chest")
    attach(cube(safe_name + " · shirt detail", (x, -0.177, 1.40), (0.018, 0.018, 0.30), accent, 0.006), "chest")

    # Head and readable face, all following the head bone.
    attach(sphere(safe_name + " · head", (x, 0, 2.08), (0.255 * width_scale, 0.245, 0.30), skin), "head")
    attach(sphere(safe_name + " · nose", (x, -0.237, 2.035), (0.040, 0.055, 0.055), skin), "head")
    eyes = []
    brows = []
    for side, sign in (("L", -1), ("R", 1)):
        eye = sphere(safe_name + " · eye " + side, (x + sign * 0.085, -0.216, 2.105), (0.047, 0.024, 0.035), white)
        attach(eye, "head")
        pupil = sphere(safe_name + " · pupil " + side, (x + sign * 0.085, -0.239, 2.105), (0.018, 0.012, 0.021), dark)
        attach(pupil, "head")
        eyes.append((eye, pupil))
        brow = cylinder(safe_name + " · brow " + side,
                        (x + sign * 0.15, -0.224, 2.165),
                        (x + sign * 0.035, -0.224, 2.17), 0.016, hair)
        attach(brow, "head")
        brows.append(brow)

    mouth = attach(sphere(safe_name + " · mouth", (x, -0.236, 1.965), (0.065, 0.018, 0.014), dark), "head")
    face_text = appearance["facial_features"]
    if any(word in face_text for word in ("beard", "bearded", "goatee")):
        attach(sphere(safe_name + " · facial hair", (x, -0.145, 1.925), (0.17, 0.115, 0.105), hair), "head")
    if any(word in face_text for word in ("moustache", "mustache")):
        for sign in (-1, 1):
            attach(sphere(safe_name + " · moustache", (x + sign * 0.045, -0.245, 1.985), (0.045, 0.025, 0.022), hair), "head")
    if "freckle" in face_text:
        for sign in (-1, 1):
            for offset in (-0.035, 0.0, 0.035):
                attach(sphere(safe_name + " · freckle", (x + sign * 0.12 + offset, -0.239, 2.045), (0.008, 0.006, 0.008), dark), "head")

    # Stable hair silhouettes. The same bible entry creates the same hairstyle
    # every time the character is rebuilt for another shot.
    style = appearance["hair_style"]
    if not any(word in style for word in ("bald", "shaved", "none")):
        if any(word in style for word in ("afro", "coily", "curly")):
            attach(sphere(safe_name + " · hair crown", (x, 0.015, 2.285), (0.31, 0.285, 0.20), hair), "head")
            for offset in (-0.19, -0.08, 0.08, 0.19):
                attach(sphere(safe_name + " · curl", (x + offset, -0.12, 2.29), (0.10, 0.13, 0.11), hair), "head")
        else:
            attach(sphere(safe_name + " · hair cap", (x, 0.015, 2.285), (0.27, 0.26, 0.13), hair), "head")
            if any(word in style for word in ("long", "braid", "loc", "ponytail")):
                attach(sphere(safe_name + " · hair back", (x, 0.16, 2.12), (0.25, 0.14, 0.29), hair), "head")
            if any(word in style for word in ("bun", "ponytail")):
                attach(sphere(safe_name + " · hair bun", (x, 0.16, 2.42), (0.12, 0.12, 0.13), hair), "head")
            if any(word in style for word in ("braid", "loc")):
                for sign in (-1, 1):
                    attach(cylinder(safe_name + " · braid", (x + sign * 0.21, 0.01, 2.20),
                                    (x + sign * 0.23, -0.015, 1.91), 0.045, hair), "head")

    accessory = appearance["accessory"]
    if "glass" in accessory or "spectacle" in accessory:
        for sign in (-1, 1):
            bpy.ops.mesh.primitive_torus_add(major_radius=0.045, minor_radius=0.008,
                                             location=(x + sign * 0.085, -0.246, 2.105),
                                             major_segments=16, minor_segments=6)
            attach(bpy.context.object, "head")
            bpy.context.object.name = safe_name + " · glasses"
        attach(cube(safe_name + " · glasses bridge", (x, -0.246, 2.105), (0.055, 0.018, 0.012), dark), "head")
    if "earring" in accessory or "earrings" in accessory:
        for sign in (-1, 1):
            attach(sphere(safe_name + " · earring", (x + sign * 0.26, -0.02, 2.00), (0.025, 0.025, 0.035), accent), "head")
    if "watch" in accessory:
        attach(cylinder(safe_name + " · watch", (x + 0.48, -0.01, 1.055), (x + 0.48, -0.01, 1.02), 0.095, accent), "forearm.R")

    return {
        "name": name,
        "rig": rig,
        "parts": parts,
        "mouth": mouth,
        "brows": brows,
        "eyes": eyes,
        "appearance": appearance,
    }


def _action_name(value: Any) -> str:
    text = str(value or "idle").lower().replace("_", " ").strip()
    aliases = {
        "walks": "walk", "walking": "walk", "enter": "walk", "exits": "walk",
        "talking": "talk", "speaks": "talk", "speaking": "talk",
        "waves": "wave", "waving": "wave", "points": "point", "pointing": "point",
        "sits": "sit", "sitting": "sit", "stands": "idle", "listens": "listen",
        "recoils": "react", "flinches": "react", "reacts": "react",
        "reaches": "reach", "reaching": "reach",
        "picks up": "pick up", "pick-up": "pick up", "picking up": "pick up",
        "puts down": "put down", "put-down": "put down", "putting down": "put down",
        "carrying": "carry", "turns": "turn", "turning": "turn",
        "kneels": "kneel", "kneeling": "kneel", "uses phone": "phone", "calling": "phone",
    }
    return aliases.get(text, text)


def animate_character(character: dict[str, Any], performance: dict[str, Any] | None, frames: int) -> None:
    """Keyframe a small library of repeatable body actions and facial intent."""
    import bpy

    rig = character["rig"]
    performance = performance or {}
    action = _action_name(performance.get("action") or performance.get("body_action") or "idle")
    expression = str(performance.get("facial_expression") or performance.get("expression") or "neutral").lower()
    intensity = max(0.0, min(1.0, float(performance.get("intensity", 0.7) or 0.7)))
    mid = max(2, frames // 2)

    for pose_bone in rig.pose.bones:
        pose_bone.rotation_mode = "XYZ"
        pose_bone.rotation_euler = (0, 0, 0)
        pose_bone.location = (0, 0, 0)
    rig.keyframe_insert(data_path="location", frame=1)

    def pose(frame: int, values: dict[str, tuple[float, float, float]], root_z: float = 0.0):
        for bone_name, rotation in values.items():
            bone = rig.pose.bones.get(bone_name)
            if bone:
                bone.rotation_euler = rotation
                bone.keyframe_insert(data_path="rotation_euler", frame=frame)
        root = rig.pose.bones.get("root")
        if root:
            root.location.z = root_z
            root.keyframe_insert(data_path="location", frame=frame)

    neutral = {}
    expressive = {}
    if action == "walk":
        pose(1, {"thigh.L": (0.30, 0, 0), "thigh.R": (-0.30, 0, 0),
                 "upper_arm.L": (-0.18, 0, 0), "upper_arm.R": (0.18, 0, 0)}, 0.025)
        pose(mid, {"thigh.L": (-0.30, 0, 0), "thigh.R": (0.30, 0, 0),
                   "upper_arm.L": (0.18, 0, 0), "upper_arm.R": (-0.18, 0, 0)}, 0.0)
        pose(frames, {"thigh.L": (0.30, 0, 0), "thigh.R": (-0.30, 0, 0),
                      "upper_arm.L": (-0.18, 0, 0), "upper_arm.R": (0.18, 0, 0)}, 0.025)
        rig.location.x += 0.12
        rig.keyframe_insert(data_path="location", frame=frames)
    elif action in ("talk", "listen"):
        expressive = {"chest": (0.0, 0.0, 0.045 * intensity),
                      "upper_arm.R": (0.0, -0.28 * intensity, 0.0),
                      "forearm.R": (0.0, -0.30 * intensity, 0.0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, neutral)
    elif action == "wave":
        expressive = {"upper_arm.R": (0.0, -1.0 * intensity, 0.0),
                      "forearm.R": (0.0, -0.85 * intensity, 0.0),
                      "hand.R": (0.0, 0.25 * intensity, 0.0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "point":
        expressive = {"upper_arm.R": (0.0, -0.78 * intensity, 0.0),
                      "forearm.R": (0.0, -0.32 * intensity, 0.0),
                      "hand.R": (0.0, 0.10, 0.0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "sit":
        expressive = {"thigh.L": (0.90, 0, 0), "thigh.R": (0.90, 0, 0),
                      "shin.L": (-1.05, 0, 0), "shin.R": (-1.05, 0, 0),
                      "chest": (-0.08, 0, 0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "reach":
        expressive = {"upper_arm.R": (0.0, -0.48 * intensity, 0.0),
                      "forearm.R": (0.0, -0.10, 0.0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "react":
        expressive = {"spine": (-0.15 * intensity, 0, 0),
                      "upper_arm.L": (0.0, 0.25 * intensity, 0),
                      "upper_arm.R": (0.0, -0.25 * intensity, 0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, neutral)
    elif action in ("pick up", "put down", "reach"):
        expressive = {"spine": (0.16 * intensity, 0, 0),
                      "chest": (0.06 * intensity, 0, 0),
                      "upper_arm.R": (0.0, -0.55 * intensity, 0),
                      "forearm.R": (0.0, -0.18 * intensity, 0),
                      "hand.R": (0.0, 0.08 * intensity, 0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, neutral if action == "put down" else expressive)
    elif action == "carry":
        expressive = {"chest": (-0.035 * intensity, 0, 0),
                      "upper_arm.R": (0.0, -0.45 * intensity, 0),
                      "forearm.R": (0.0, -0.55 * intensity, 0),
                      "upper_arm.L": (0.0, 0.32 * intensity, 0),
                      "forearm.L": (0.0, 0.34 * intensity, 0)}
        pose(1, expressive)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "phone":
        expressive = {"upper_arm.R": (-0.15 * intensity, -0.7 * intensity, 0),
                      "forearm.R": (0.0, -1.05 * intensity, 0),
                      "hand.R": (0.0, 0.18 * intensity, 0),
                      "head": (0.08 * intensity, 0, 0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    elif action == "turn":
        expressive = {"chest": (0, 0, 0.35 * intensity),
                      "head": (0, 0, 0.25 * intensity)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, neutral)
    elif action == "kneel":
        expressive = {"thigh.L": (0.72, 0, 0), "thigh.R": (0.20, 0, 0),
                      "shin.L": (-1.05, 0, 0), "chest": (0.10, 0, 0)}
        pose(1, neutral)
        pose(mid, expressive)
        pose(frames, expressive)
    else:
        pose(1, neutral)
        pose(mid, {"chest": (0, 0.025 * intensity, 0),
                   "head": (0.015 * intensity, 0, 0)})
        pose(frames, neutral)

    # A small set of reusable expression poses, keyed on the mouth and brows.
    mouth = character.get("mouth")
    if mouth:
        open_amount = 0.055 if any(word in expression for word in ("surpris", "shock", "fear", "talk", "open")) else 0.014
        if any(word in expression for word in ("smile", "happy", "joy", "laugh")):
            mouth.rotation_euler.y = 0.18
        elif any(word in expression for word in ("sad", "frown", "angry", "worry")):
            mouth.rotation_euler.y = -0.16
        mouth.scale.z = open_amount
        mouth.keyframe_insert(data_path="scale", frame=1)
        mouth.keyframe_insert(data_path="rotation_euler", frame=1)
        mouth.keyframe_insert(data_path="scale", frame=frames)
        mouth.keyframe_insert(data_path="rotation_euler", frame=frames)

    gaze = str(performance.get("gaze") or "camera").lower()
    gaze_x = -0.012 if "left" in gaze else (0.012 if "right" in gaze else 0.0)
    gaze_z = 0.010 if "up" in gaze else (-0.010 if "down" in gaze else 0.0)
    for eye, pupil in character.get("eyes", []):
        pupil.location.x += gaze_x
        pupil.location.z += gaze_z
        pupil.keyframe_insert(data_path="location", frame=1)
        pupil.keyframe_insert(data_path="location", frame=frames)

    for brow in character.get("brows", []):
        if any(word in expression for word in ("angry", "determined", "focus")):
            brow.rotation_euler.y = 0.12
        elif any(word in expression for word in ("sad", "worry", "afraid")):
            brow.rotation_euler.y = -0.10
        brow.keyframe_insert(data_path="rotation_euler", frame=1)
        brow.keyframe_insert(data_path="rotation_euler", frame=frames)

    # Blender's default Bezier interpolation keeps these block poses smooth.
