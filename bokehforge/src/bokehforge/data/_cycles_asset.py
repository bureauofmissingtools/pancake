"""Shared Cycles asset studio and interactive Stackroom worker. Runs inside Blender."""

import json
from math import radians, tan
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _render_stacks import configure_device


def respond(**data):
    print("\nREVIEW " + json.dumps(data, allow_nan=False), flush=True)


def subject(source):
    # Append the subject into a clean scene. Never use its camera, world, lights,
    # color management, compositor, sequencer, render settings or saved UI.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    with bpy.data.libraries.load(str(source), link=False) as (library, load):
        if len(library.scenes) != 1:
            raise ValueError("Supply one scene containing the isolated subject")
        load.scenes = library.scenes
    original, = load.scenes
    for child in original.collection.children:
        scene.collection.children.link(child)
    for obj in original.collection.objects:
        scene.collection.objects.link(obj)
    for obj in bpy.data.objects:
        if obj.type in {"CAMERA", "LIGHT"}:
            obj.hide_render = True
    if len(bpy.data.libraries) > 1 or any(img.source in {"FILE", "TILED", "MOVIE", "SEQUENCE"}
                                 and not img.packed_files for img in bpy.data.images):
        raise ValueError("Pack all textures and localize linked libraries before review")
    units = original.unit_settings
    scale = units.scale_length if units.system != "NONE" else None
    # Match render visibility when evaluating bounds, including collection instances.
    for collection in bpy.data.collections:
        collection.hide_viewport = collection.hide_render
    for obj in bpy.data.objects:
        obj.hide_viewport = obj.hide_render
    graph = bpy.context.evaluated_depsgraph_get()
    corners = []
    for instance in graph.object_instances:
        obj = instance.object
        if obj.type in {"EMPTY", "LIGHT", "CAMERA", "SPEAKER", "ARMATURE", "LIGHT_PROBE"}:
            continue
        if obj.hide_render or not instance.show_self:
            continue
        corners.extend(instance.matrix_world @ Vector(v) for v in obj.bound_box)
    if not corners:
        raise ValueError("No visible subject geometry")
    low, high = np.min(corners, axis=0), np.max(corners, axis=0)
    center = (low + high) / 2
    # Tighten the enclosing sphere for round subjects. Keep conservative
    # bounding boxes for strands, volumes and non-mesh geometry.
    radius = 0
    for instance in graph.object_instances:
        obj = instance.object
        if obj.hide_render or not instance.show_self:
            continue
        if obj.type == "MESH" and obj.data.vertices:
            xyz = np.empty(len(obj.data.vertices) * 3, np.float32)
            obj.data.vertices.foreach_get("co", xyz)
            matrix = np.asarray(instance.matrix_world)
            local = xyz.reshape(-1, 3) @ matrix[:3, :3].T + (matrix[:3, 3] - center)
        elif obj.type in {"CURVES", "CURVE", "META", "FONT", "VOLUME", "SURFACE", "POINTCLOUD"}:
            local = np.asarray([instance.matrix_world @ Vector(v) for v in obj.bound_box]) - center
        else:
            continue
        radius = max(radius, float(np.linalg.norm(local, axis=1).max()))
    if not np.isfinite(radius) or radius <= 0:
        raise ValueError("Invalid subject bounds")
    return scene, Vector(center), radius, (high - low).tolist(), scale


def add(scene, data):
    obj = bpy.data.objects.new("Review " + data.name, data)
    scene.collection.objects.link(obj)
    return obj


def studio(scene, radius):
    scene.render.engine = "CYCLES"
    backend = configure_device(scene, "auto")
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 5
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.render.dither_intensity = 0
    scene.cycles.seed = 42
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .015
    if backend == "OPTIX":
        scene.cycles.denoiser = "OPTIX"
    scene.cycles.max_bounces = 12
    scene.cycles.transmission_bounces = 8
    scene.cycles.glossy_bounces = 6
    scene.world = bpy.data.worlds.new("Review ambient")
    scene.world.color = (.28,) * 3
    scene.camera = add(scene, bpy.data.cameras.new("Camera"))
    scene.camera.data.sensor_fit = "VERTICAL"
    scene.camera.data.dof.use_dof = False
    lights = []
    for offset, w, h, power in [
        ((-3, -4, 4), 3, 2, 940), ((4, 1, 2), .6, 3, 520), ((-1, 3, -4), 3, 3, 660)
    ]:
        light = bpy.data.lights.new("Softbox", "AREA")
        light.shape = "RECTANGLE"
        light.size, light.size_y = w * radius, h * radius
        light.energy = power * radius**2
        lights.append((add(scene, light), Vector(offset) * radius))
    return backend, lights


def pose(scene, frame, center, lights, *, relit=False):
    """Use the viewer's vertical field of view and OpenGL camera-to-world rotation."""
    cam = scene.camera
    scene.render.resolution_x, scene.render.resolution_y = frame["size"]
    cam.location = frame["position"]
    x, y, z, w = frame["quaternion"]
    cam.rotation_mode = "QUATERNION"
    q = cam.rotation_quaternion = Quaternion((w, x, y, z))
    cam.data.clip_start, cam.data.clip_end = frame["clip"]
    tangent = tan(radians(frame["fov"]) / 2)
    cam.data.lens = cam.data.sensor_height / (2 * tangent)
    turn = Quaternion(q @ Vector((0, 1, 0)), radians(110 if relit else 0))
    for lamp, offset in lights:
        lamp.location = center + turn @ offset
        lamp.rotation_euler = (-lamp.location + center).to_track_quat("-Z", "Y").to_euler()
    return q, tangent


def main():
    source, scratch = map(Path, sys.argv[sys.argv.index("--") + 1:])
    scene, center, radius, bounds, _ = subject(source)
    backend, lights = studio(scene, radius)
    half = Vector(bounds) / 2
    respond(bounds=[list(center - half), list(center + half)], radius=radius, backend=backend)
    scene.render.filepath = str(scratch / "image.png")
    scene.render.image_settings.compression = 0
    for line in sys.stdin:
        frame = json.loads(line)
        pose(scene, frame, center, lights)
        moving = frame["kind"] == "preview"
        scene.cycles.samples = 2 if moving else 32
        scene.cycles.use_denoising = not moving or backend == "OPTIX"
        bpy.ops.render.render(write_still=True)
        respond(done=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        respond(error=str(exc))
        raise
