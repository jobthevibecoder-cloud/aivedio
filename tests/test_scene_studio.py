from __future__ import annotations

import pytest

from app.scene_studio import SceneSpecError, validate_scene_spec


def valid_spec():
    return {
        "title": "Small Nairobi apartment scene",
        "creative_brief": "A character enters a modest apartment and places a bag on a wooden table.",
        "environment": {
            "name": "A modest Nairobi apartment",
            "environment_type": "home",
            "description": "A lived-in apartment with cream walls, a wood floor, an entrance door and warm practical lights.",
            "lighting_mood": "warm evening light from a single ceiling practical",
            "reusable_elements": ["wooden table", "fabric sofa", "entrance door"],
        },
        "assets": [
            {
                "name": "Wooden table",
                "description": "A compact handmade table with four legs and a plank top.",
                "position": [0, 0, 0],
                "components": [
                    {"name": "tabletop", "primitive": "cube", "position": [0, 0, 0.78],
                     "dimensions": [1.5, 0.8, 0.12], "bevel": 0.04,
                     "material": {"color": "#80502D", "roughness": 0.76}},
                    *[
                        {"name": f"leg {index}", "primitive": "cube",
                         "position": [x, y, 0.36], "dimensions": [0.10, 0.10, 0.72],
                         "material": {"color": [0.32, 0.16, 0.07]}}
                        for index, (x, y) in enumerate(((-0.62, -0.28), (0.62, -0.28), (-0.62, 0.28), (0.62, 0.28)))
                    ],
                ],
            }
        ],
        "camera": {"position": [7, -10, 6], "target": [0, 0, 1], "lens": 48},
    }


def test_valid_scene_spec_normalises_supported_scene():
    result = validate_scene_spec(valid_spec())
    assert result["environment"]["environment_type"] == "home"
    assert result["assets"][0]["name"] == "Wooden table"
    assert len(result["assets"][0]["components"]) == 5
    assert result["assets"][0]["components"][0]["material"]["color"] == pytest.approx([128/255, 80/255, 45/255])


def test_rejects_unknown_fields_instead_of_accepting_script_payloads():
    spec = valid_spec()
    spec["python"] = "__import__('os').system('whoami')"
    with pytest.raises(SceneSpecError, match="unsupported fields"):
        validate_scene_spec(spec)


def test_rejects_shell_or_blender_script_component_types():
    spec = valid_spec()
    spec["assets"][0]["components"][0]["primitive"] = "python"
    with pytest.raises(SceneSpecError, match="Unsupported primitive"):
        validate_scene_spec(spec)


def test_rejects_unsafe_numeric_ranges():
    spec = valid_spec()
    spec["assets"][0]["position"] = [9999, 0, 0]
    with pytest.raises(SceneSpecError, match="between"):
        validate_scene_spec(spec)


def test_rejects_invalid_custom_mesh_indices():
    spec = valid_spec()
    spec["assets"][0]["components"] = [{
        "name": "unsafe mesh", "primitive": "mesh",
        "vertices": [[0,0,0], [1,0,0], [0,1,0], [0,0,1]],
        "faces": [[0, 1, 9]],
    }]
    with pytest.raises(SceneSpecError, match="invalid vertex index"):
        validate_scene_spec(spec)


def test_rejects_unbounded_asset_or_component_counts():
    spec = valid_spec()
    spec["assets"] = [
        {"name": f"Asset {i}", "components": [{"name": "part", "primitive": "cube"}]}
        for i in range(37)
    ]
    with pytest.raises(SceneSpecError, match="between 1 and 36"):
        validate_scene_spec(spec)


def test_rejects_bad_material_values():
    spec = valid_spec()
    spec["assets"][0]["components"][0]["material"]["roughness"] = 1.5
    with pytest.raises(SceneSpecError, match="roughness"):
        validate_scene_spec(spec)
