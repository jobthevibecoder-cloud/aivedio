from __future__ import annotations

import math
import re
from typing import Any


PRIMITIVES = {"cube", "sphere", "cylinder", "cone", "torus", "plane", "text", "mesh"}
ENVIRONMENTS = {"home", "gym", "shop", "school", "office", "medical", "street", "warehouse", "interior"}
MAX_ASSETS = 36
MAX_COMPONENTS = 300


class SceneSpecError(ValueError):
    pass


def _assert_keys(value: dict, allowed: set[str], label: str) -> None:
    unexpected = set(value) - allowed
    if unexpected:
        names = ", ".join(sorted(str(item) for item in unexpected)[:8])
        raise SceneSpecError(f"{label} contains unsupported fields: {names}.")


def _text(value: Any, label: str, maximum: int, default: str = "") -> str:
    result = str(value if value is not None else default).strip()
    if len(result) > maximum:
        raise SceneSpecError(f"{label} must be {maximum} characters or fewer.")
    if not result:
        raise SceneSpecError(f"{label} is required.")
    return result


def _number(value: Any, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool):
        raise SceneSpecError(f"{label} must be a number.")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise SceneSpecError(f"{label} must be a number.") from None
    if not math.isfinite(result) or result < minimum or result > maximum:
        raise SceneSpecError(f"{label} must be between {minimum} and {maximum}.")
    return result


def _vector(value: Any, label: str, default: tuple[float, float, float],
            minimum: float, maximum: float) -> list[float]:
    if value is None:
        value = default
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise SceneSpecError(f"{label} must contain exactly three numbers.")
    return [_number(item, label, minimum, maximum) for item in value]


def _color(value: Any) -> list[float]:
    if value is None:
        return [0.55, 0.58, 0.64]
    if isinstance(value, str):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise SceneSpecError("Material colour strings must be six-digit hex values.")
        return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return _vector(value, "material colour", (0.55, 0.58, 0.64), 0.0, 1.0)


def _material(value: Any) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise SceneSpecError("Each component material must be an object.")
    _assert_keys(value, {"color", "roughness", "metallic", "emission"}, "Material")
    emission = value.get("emission", 0.0)
    return {
        "color": _color(value.get("color")),
        "roughness": _number(value.get("roughness", 0.72), "roughness", 0.0, 1.0),
        "metallic": _number(value.get("metallic", 0.0), "metallic", 0.0, 1.0),
        "emission": _number(emission, "emission", 0.0, 10.0),
    }


def _component(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise SceneSpecError("Every component must be an object.")
    _assert_keys(raw, {"name", "primitive", "position", "rotation", "scale", "material", "bevel", "dimensions", "radius", "depth", "minor_radius", "body", "font_size", "vertices", "faces"}, "Component")
    primitive = str(raw.get("primitive", "cube")).lower().strip()
    if primitive not in PRIMITIVES:
        raise SceneSpecError(f"Unsupported primitive '{primitive}'.")
    result = {
        "name": _text(raw.get("name"), "Component name", 80),
        "primitive": primitive,
        "position": _vector(raw.get("position"), "component position", (0, 0, 0), -40, 40),
        "rotation": _vector(raw.get("rotation"), "component rotation", (0, 0, 0), -360, 360),
        "scale": _vector(raw.get("scale"), "component scale", (1, 1, 1), 0.01, 20),
        "material": _material(raw.get("material")),
        "bevel": _number(raw.get("bevel", 0.0), "bevel", 0.0, 0.35),
    }
    if primitive in {"cube", "plane"}:
        result["dimensions"] = _vector(raw.get("dimensions"), "dimensions", (1, 1, 1), 0.01, 20)
    if primitive in {"cylinder", "cone", "torus"}:
        result["radius"] = _number(raw.get("radius", 0.5), "radius", 0.01, 10)
        result["depth"] = _number(raw.get("depth", 1.0), "depth", 0.01, 20)
    if primitive == "torus":
        result["minor_radius"] = _number(raw.get("minor_radius", 0.12), "minor radius", 0.01, 2)
    if primitive == "text":
        result["body"] = _text(raw.get("body"), "Text body", 180)
        result["font_size"] = _number(raw.get("font_size", 0.35), "font size", 0.05, 3)
    if primitive == "mesh":
        vertices = raw.get("vertices")
        faces = raw.get("faces")
        if not isinstance(vertices, list) or not 4 <= len(vertices) <= 160:
            raise SceneSpecError("Custom meshes must have between 4 and 160 vertices.")
        clean_vertices = [_vector(item, "mesh vertex", (0, 0, 0), -10, 10) for item in vertices]
        if not isinstance(faces, list) or not 1 <= len(faces) <= 160:
            raise SceneSpecError("Custom meshes must have between 1 and 160 faces.")
        clean_faces = []
        for face in faces:
            if not isinstance(face, (list, tuple)) or not 3 <= len(face) <= 8:
                raise SceneSpecError("Mesh faces must contain 3 to 8 vertex indices.")
            indices = []
            for index in face:
                if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= len(clean_vertices):
                    raise SceneSpecError("A mesh face contains an invalid vertex index.")
                indices.append(index)
            clean_faces.append(indices)
        result["vertices"] = clean_vertices
        result["faces"] = clean_faces
    return result


def validate_scene_spec(raw: Any) -> dict[str, Any]:
    """Validate a model-authored scene plan before any Blender process is started.

    This deliberately accepts declarative geometry only. It never accepts Python,
    shell commands, filesystem paths, external scripts, or Blender operators.
    """
    if not isinstance(raw, dict):
        raise SceneSpecError("Scene specification must be a JSON object.")
    _assert_keys(raw, {"title", "creative_brief", "environment", "assets", "camera"}, "Scene specification")
    title = _text(raw.get("title"), "Scene title", 100)
    brief = _text(raw.get("creative_brief"), "Creative brief", 4000)
    environment = raw.get("environment") or {}
    if not isinstance(environment, dict):
        raise SceneSpecError("Environment must be an object.")
    _assert_keys(environment, {"name", "environment_type", "description", "lighting_mood", "reusable_elements"}, "Environment")
    env_type = str(environment.get("environment_type", "interior")).lower().strip()
    if env_type not in ENVIRONMENTS:
        raise SceneSpecError("Environment type must be one of the supported set archetypes.")
    clean_environment = {
        "name": _text(environment.get("name"), "Environment name", 100, title),
        "environment_type": env_type,
        "description": _text(environment.get("description"), "Environment description", 1800, brief),
        "lighting_mood": _text(environment.get("lighting_mood"), "Lighting mood", 240, "soft cinematic daylight"),
        "reusable_elements": [],
    }
    elements = environment.get("reusable_elements", [])
    if not isinstance(elements, list) or len(elements) > 16:
        raise SceneSpecError("Environment reusable_elements must be a list with at most 16 entries.")
    clean_environment["reusable_elements"] = [_text(x, "Reusable environment element", 100) for x in elements]

    assets = raw.get("assets")
    if not isinstance(assets, list) or not 1 <= len(assets) <= MAX_ASSETS:
        raise SceneSpecError(f"A scene must contain between 1 and {MAX_ASSETS} new or reused assets.")
    clean_assets = []
    component_total = 0
    names = set()
    for asset in assets:
        if not isinstance(asset, dict):
            raise SceneSpecError("Every asset must be an object.")
        _assert_keys(asset, {"name", "description", "position", "rotation", "components"}, "Asset")
        name = _text(asset.get("name"), "Asset name", 90)
        identity = name.casefold()
        if identity in names:
            raise SceneSpecError(f"Asset names must be unique within a scene: {name}.")
        names.add(identity)
        components = asset.get("components")
        if not isinstance(components, list) or not 1 <= len(components) <= 40:
            raise SceneSpecError(f"Asset '{name}' must have 1 to 40 components.")
        component_total += len(components)
        clean_assets.append({
            "name": name,
            "description": _text(asset.get("description"), "Asset description", 500, name),
            "position": _vector(asset.get("position"), "asset position", (0, 0, 0), -40, 40),
            "rotation": _vector(asset.get("rotation"), "asset rotation", (0, 0, 0), -360, 360),
            "components": [_component(component) for component in components],
        })
    if component_total > MAX_COMPONENTS:
        raise SceneSpecError(f"A scene may contain at most {MAX_COMPONENTS} components.")

    camera = raw.get("camera") or {}
    if not isinstance(camera, dict):
        raise SceneSpecError("Camera must be an object.")
    _assert_keys(camera, {"position", "target", "lens"}, "Camera")
    clean_camera = {
        "position": _vector(camera.get("position"), "camera position", (10, -13, 9), -80, 80),
        "target": _vector(camera.get("target"), "camera target", (0, 0, 1), -40, 40),
        "lens": _number(camera.get("lens", 48), "camera lens", 18, 120),
    }
    return {
        "title": title,
        "creative_brief": brief,
        "environment": clean_environment,
        "assets": clean_assets,
        "camera": clean_camera,
    }
