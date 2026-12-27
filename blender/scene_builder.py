from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import bpy
from mathutils import Euler, Vector

from environment_builder import build_environment


def _material(name: str, spec: dict):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*spec["color"], 1)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    if shader:
        shader.inputs["Base Color"].default_value = (*spec["color"], 1)
        shader.inputs["Roughness"].default_value = spec["roughness"]
        shader.inputs["Metallic"].default_value = spec["metallic"]
        if "Emission Color" in shader.inputs:
            shader.inputs["Emission Color"].default_value = (*spec["color"], 1)
        if "Emission Strength" in shader.inputs:
            shader.inputs["Emission Strength"].default_value = spec["emission"]
    return material


def _assign_collection(obj, collection):
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)


def _create_component(asset, component, asset_collection, asset_rotation):
    primitive = component["primitive"]
    name = f'{asset["name"]} · {component["name"]}'
    material = _material(name + " material", component["material"])
    local = Vector(component["position"])
    location = Vector(asset["position"]) + asset_rotation @ local
    rotation = tuple(
        math.radians(asset["rotation"][index] + component["rotation"][index])
        for index in range(3)
    )
    scale = component["scale"]

    if primitive == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1, location=location)
        obj = bpy.context.object
        dimensions = component["dimensions"]
        obj.dimensions = tuple(dimensions[i] * scale[i] for i in range(3))
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    elif primitive == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.5, location=location)
        obj = bpy.context.object
        obj.scale = tuple(scale)
    elif primitive in {"cylinder", "cone"}:
        if primitive == "cylinder":
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=24, radius=component["radius"], depth=component["depth"], location=location
            )
        else:
            bpy.ops.mesh.primitive_cone_add(
                vertices=24, radius1=component["radius"], radius2=0,
                depth=component["depth"], location=location
            )
        obj = bpy.context.object
        obj.scale = tuple(scale)
    elif primitive == "torus":
        bpy.ops.mesh.primitive_torus_add(
            major_radius=component["radius"], minor_radius=component["minor_radius"],
            major_segments=32, minor_segments=10, location=location
        )
        obj = bpy.context.object
        obj.scale = tuple(scale)
    elif primitive == "plane":
        bpy.ops.mesh.primitive_plane_add(size=1, location=location)
        obj = bpy.context.object
        dims = component["dimensions"]
        obj.scale = (dims[0] * scale[0], dims[1] * scale[1], 1)
    elif primitive == "text":
        bpy.ops.object.text_add(location=location)
        obj = bpy.context.object
        obj.data.body = component["body"]
        obj.data.size = component["font_size"]
        obj.data.align_x = "CENTER"
        obj.data.align_y = "CENTER"
        obj.data.extrude = 0.003
    elif primitive == "mesh":
        mesh = bpy.data.meshes.new(name + " mesh")
        mesh.from_pydata(component["vertices"], [], component["faces"])
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        asset_collection.objects.link(obj)
        obj.location = location
        obj.scale = tuple(scale)
    else:
        raise ValueError("Unsupported scene primitive reached the Blender builder.")

    obj.name = name
    obj.rotation_euler = rotation
    if primitive != "mesh":
        _assign_collection(obj, asset_collection)
    obj.data.materials.append(material)
    if component.get("bevel", 0) > 0 and primitive == "cube":
        bevel = obj.modifiers.new("Generated soft edges", "BEVEL")
        bevel.width = component["bevel"]
        bevel.segments = 3
    if primitive in {"sphere", "torus"}:
        bpy.ops.object.shade_smooth()
    return obj


def _default_helpers():
    def mat(name, color, roughness=0.72, metallic=0.0):
        return _material(name, {
            "color": list(color), "roughness": roughness,
            "metallic": metallic, "emission": 0.0
        })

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
            modifier = obj.modifiers.new("Soft edge", "BEVEL")
            modifier.width = bevel
            modifier.segments = 3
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

    def cylinder(name, start, end, radius, material):
        direction = Vector(end) - Vector(start)
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=12, radius=radius, depth=direction.length,
            location=(Vector(start) + Vector(end)) / 2
        )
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
        obj.name = "Environment signage · " + str(body)[:36]
        obj.data.body = str(body)[:36]
        obj.data.align_x = "CENTER"
        obj.data.size = size
        if isinstance(material, tuple):
            material = mat("Environment sign material", material)
        obj.data.materials.append(material)
        return obj

    return {"mat": mat, "cube": cube, "sphere": sphere, "cylinder": cylinder, "text": add_text}


def _add_lighting(profile):
    lighting = profile.get("lighting", {})
    world = bpy.data.worlds.new("Scene Studio world")
    bpy.context.scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background:
        background.inputs["Color"].default_value = (*lighting.get("world", (0.06, 0.08, 0.12)), 1)
        background.inputs["Strength"].default_value = 0.42
    for name, location, energy, color, size in (
        ("Key softbox", (-5, -7, 9), float(lighting.get("energy", 1000)), lighting.get("key", (0.82, 0.88, 1)), 6),
        ("Fill softbox", (6, -3, 5), 520, lighting.get("fill", (0.65, 0.75, 1)), 5),
        ("Warm rim", (0, 5, 7), 680, (1, 0.78, 0.56), 4),
    ):
        bpy.ops.object.light_add(type="AREA", location=location)
        light = bpy.context.object
        light.name = name
        light.data.energy = energy
        light.data.color = color
        light.data.shape = "DISK"
        light.data.size = size


def build_scene_spec(spec: dict, output: Path) -> dict:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for collection in (bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                       bpy.data.cameras, bpy.data.lights, bpy.data.armatures,
                       bpy.data.actions, bpy.data.collections):
        for block in list(collection):
            if block.users == 0 and block.name != "Collection":
                try:
                    collection.remove(block)
                except RuntimeError:
                    pass

    scene = bpy.context.scene
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 85
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.render.film_transparent = False

    helpers = _default_helpers()
    environment_profile = build_environment(spec["environment"], helpers)
    _add_lighting(environment_profile)

    asset_names = []
    for asset in spec["assets"]:
        collection = bpy.data.collections.new("Asset · " + asset["name"][:70])
        scene.collection.children.link(collection)
        rotation = Euler(tuple(math.radians(value) for value in asset["rotation"]), "XYZ").to_matrix()
        for component in asset["components"]:
            _create_component(asset, component, collection, rotation)
        asset_names.append(asset["name"])

    camera_spec = spec["camera"]
    bpy.ops.object.camera_add(location=camera_spec["position"])
    camera = bpy.context.object
    camera.name = "Scene Studio camera"
    camera.data.lens = camera_spec["lens"]
    target = Vector(camera_spec["target"])
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera

    output.mkdir(parents=True, exist_ok=True)
    preview = output / "preview.png"
    scene.render.filepath = str(preview)
    bpy.ops.render.render(write_still=True)
    blend_file = output / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_file))

    return {
        "title": spec["title"],
        "asset_count": len(asset_names),
        "component_count": sum(len(asset["components"]) for asset in spec["assets"]),
        "object_count": len(scene.objects),
        "asset_names": asset_names,
        "preview_file": preview.name,
        "blend_file": blend_file.name,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    spec = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    report = build_scene_spec(spec, Path(args.output))
    Path(args.output, "scene_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("SCENE_STUDIO_REPORT=" + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
