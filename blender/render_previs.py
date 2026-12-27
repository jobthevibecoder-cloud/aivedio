import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from mathutils import Vector
import bpy

def get_args():
    rest = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args(rest)

def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

def mat(name, color, roughness=0.72):
    value = bpy.data.materials.new(name)
    value.diffuse_color = (*color, 1)
    value.use_nodes = True
    shader = value.node_tree.nodes.get("Principled BSDF") if value.node_tree else None
    if shader:
        shader.inputs["Base Color"].default_value = (*color, 1)
        shader.inputs["Roughness"].default_value = roughness
    return value

def cube(name, loc, dims, material, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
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
    obj.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return obj

def cylinder_between(name, start, end, radius, material):
    direction = Vector(end) - Vector(start)
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=radius, depth=direction.length, location=(Vector(start)+Vector(end))/2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    obj.data.materials.append(material)
    return obj

def palette(name):
    colors = [(0.18,0.39,0.68),(0.72,0.27,0.19),(0.16,0.52,0.39),(0.52,0.34,0.67),(0.76,0.56,0.18)]
    return colors[sum(ord(c) for c in name) % len(colors)]

def actor(name, x, body, skin, gesture):
    torso = cube(name+"_torso", (x,0,1.42), (0.58,0.38,0.92), body, 0.12)
    head = sphere(name+"_head", (x,0,2.15), (0.29,0.28,0.32), skin)
    arm_a = cylinder_between(name+"_arm_a", (x-.28,0,1.72), (x-.52,0,1.1+gesture), .105, body)
    arm_b = cylinder_between(name+"_arm_b", (x+.28,0,1.72), (x+.52,0,1.1-gesture), .105, body)
    cylinder_between(name+"_leg_a", (x-.16,0,1.0), (x-.18,0,.12), .13, body)
    cylinder_between(name+"_leg_b", (x+.16,0,1.0), (x+.18,0,.12), .13, body)
    return [torso,head,arm_a,arm_b]

def render_one(shot, index, out_dir, ratio):
    clear_scene()
    scene = bpy.context.scene
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except Exception:
        scene.render.engine = "BLENDER_EEVEE"
    if ratio == "16:9": scene.render.resolution_x, scene.render.resolution_y = 768, 432
    elif ratio == "1:1": scene.render.resolution_x, scene.render.resolution_y = 512, 512
    else: scene.render.resolution_x, scene.render.resolution_y = 432, 768
    scene.render.resolution_percentage = 100
    scene.render.fps = 12
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    floor = mat("Dark studio floor", (.045,.055,.075))
    wall = mat("Background", (.09,.12,.18))
    skin = mat("Skin tone", (.48,.29,.19))
    prop = mat("Set detail", (.22,.27,.34))
    cube("Stage", (0,1,-.12), (12,12,.2), floor)
    cube("Cyclorama", (0,3.7,3), (12,.25,6), wall)
    actors = []
    names = shot.get("characters") or ["Lead"]
    for i, name in enumerate(names[:3]):
        x = [-1.15,1.15,0][i]
        body = mat("Wardrobe "+str(name), palette(str(name)))
        actors += actor(str(name), x, body, skin, .2 if i == 0 else -.05)
    for i in range(3):
        cube("Set panel "+str(i), (-3+i*3,2.9,1.5), (.06,.1,3), prop)
    bpy.ops.object.light_add(type="AREA", location=(-3.5,-4.5,7))
    key = bpy.context.object
    key.data.energy = 950
    key.data.shape = "DISK"
    key.data.size = 5
    bpy.ops.object.light_add(type="AREA", location=(4,1.5,4))
    rim = bpy.context.object
    rim.data.energy = 500
    rim.data.size = 3
    bpy.ops.object.camera_add(location=(0,-9,3.4))
    camera = bpy.context.object
    shot_type = (shot.get("shot_type") or "medium").lower()
    if shot_type in ("close-up","insert"):
        camera.location = (0,-5.4,3.0); camera.data.lens = 58
    elif shot_type == "wide":
        camera.location = (0,-11.5,4.1); camera.data.lens = 34
    else: camera.data.lens = 48
    camera.rotation_euler = (Vector((0,0,1.35))-camera.location).to_track_quat("-Z","Y").to_euler()
    scene.camera = camera
    seconds = max(1.5,min(float(shot.get("duration_seconds",3)),6))
    frames = max(18,int(seconds*scene.render.fps))
    scene.frame_start, scene.frame_end = 1, frames
    for obj in actors:
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location.x += .10
        obj.keyframe_insert(data_path="location", frame=frames)
    camera.keyframe_insert(data_path="location", frame=1)
    if shot.get("camera_movement") == "push-in": camera.location.y += .35
    elif shot.get("camera_movement") == "pan": camera.location.x += .35
    camera.keyframe_insert(data_path="location", frame=frames)
    folder = out_dir / ("shot_%03d" % index)
    folder.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(folder / "frame_")
    bpy.ops.render.render(animation=True)
    clip = out_dir / ("clip_%03d.mp4" % index)
    subprocess.run([shutil.which("ffmpeg"),"-y","-framerate","12","-i",str(folder/"frame_%04d.png"),
                    "-c:v","libx264","-pix_fmt","yuv420p","-movflags","+faststart",str(clip)],
                   check=True,capture_output=True)

def main():
    args = get_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    episode = manifest["episode"]
    shots = [shot for scene in episode.get("scenes",[]) for shot in scene.get("shots",[])]
    if not shots: raise RuntimeError("No storyboard shots found.")
    output = Path(args.output)
    output.mkdir(parents=True,exist_ok=True)
    for index, shot in enumerate(shots,1):
        render_one(shot,index,output,manifest.get("aspect_ratio","9:16"))
    print("Rendered",len(shots),"low-poly previs shots to",output)

if __name__ == "__main__":
    main()
