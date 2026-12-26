"""Inside the isolated Blender process. Freeze evaluated geometry, inspect, pack and render."""

import json
from pathlib import Path
import shutil
import sys

import bpy
from mathutils import Vector
import numpy as np

SRC = Path("/input")
OUT = Path("/output")
sys.path.insert(0, str(SRC))


def freeze():
    # No artist-written scene settings, handlers, constraints, drivers or staging survive.
    if bpy.data.libraries or bpy.data.texts or len(bpy.data.scenes) != 1:
        raise ValueError("Return one local scene with no scripts or linked libraries")
    source = bpy.context.scene
    source.frame_set(1)
    graph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.data.scenes.new("Asset")
    collection = bpy.data.collections.new("Subject")
    scene.collection.children.link(collection)
    total = 0
    names = []
    for item in graph.object_instances:
        obj = item.object
        if obj.type not in {"MESH", "CURVE", "SURFACE", "FONT", "CURVES", "META"} or obj.hide_render:
            continue
        if obj.type == "CURVES":
            data = obj.data.copy()
        else:
            data = bpy.data.meshes.new_from_object(obj, preserve_all_data_layers=True, depsgraph=graph)
            if not data.polygons:
                bpy.data.meshes.remove(data)
                continue
            total += len(data.polygons)
            if total > 5000000:
                raise ValueError("Reduce evaluated meshes to 5 million faces combined")
            data.validate()
            for j, slot in enumerate(obj.material_slots):
                if j < len(data.materials) and slot.material:
                    data.materials[j] = slot.material.original
        data.animation_data_clear()
        target = bpy.data.objects.new(obj.name, data)
        names.append((target, obj.name))
        target.matrix_world = item.matrix_world.copy()
        collection.objects.link(target)
        if len(collection.objects) > 2500:
            raise ValueError("Join related meshes into fewer than 2500 objects")
    if not collection.objects:
        raise ValueError("Scene contains no renderable geometry")
    bpy.context.window.scene = scene
    bpy.data.scenes.remove(source)
    for group in (bpy.data.objects, bpy.data.collections, bpy.data.materials, bpy.data.node_groups,
                  bpy.data.meshes, bpy.data.images, bpy.data.worlds):
        for block in group:
            block.use_fake_user = False
    bpy.data.orphans_purge(do_recursive=True)
    for obj, name in names:
        obj.name = name
    if bpy.data.libraries or bpy.data.texts or len(bpy.data.collections) != 1:
        raise ValueError("Export must be a single local collection")
    for mat in bpy.data.materials:
        mat.animation_data_clear()
    for tree in [*bpy.data.node_groups, *(m.node_tree for m in bpy.data.materials if m.node_tree)]:
        tree.animation_data_clear()
        for node in tree.nodes:
            if node.type in {"SCRIPT", "TEX_IES", "TEX_POINTDENSITY"}:
                raise ValueError("Only self-contained static native shader nodes are supported")
    for image in bpy.data.images:
        if image.source == "VIEWER":
            continue
        if image.source == "GENERATED":
            image.pack()
        if image.source not in {"FILE", "GENERATED"} or not image.packed_files:
            raise ValueError("Pack every texture inside the file with image.pack()")
    if bpy.data.actions or bpy.data.cache_files:
        raise ValueError("Remove animation and external caches")
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"
    scene.frame_set(1)
    collection.asset_mark()
    return collection


def bounds(collection):
    bpy.context.view_layer.update()
    points = np.array([o.matrix_world @ Vector(p) for o in collection.objects for p in o.bound_box])
    lo, hi = points.min(0), points.max(0)
    size = hi - lo
    if not np.isfinite(points).all() or not .00001 < size.max() < 10:
        raise ValueError(f"Implausible dimensions {size}. Use metres.")
    return (hi + lo) / 2, size


def render(center, extent, mode):
    scene = bpy.context.scene
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.cycles.device = "CPU"
    scene.cycles.samples = 3
    scene.cycles.max_bounces = 6
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.world = bpy.data.worlds.new("Diffuse")
    scene.world.color = (.3, .3, .3)
    scene.view_settings.view_transform = "AgX"
    span = float(max(extent))
    center = Vector(center)

    def insert(data, vector):
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        obj.location = center + Vector(vector) * span
        obj.rotation_euler = (center - obj.location).to_track_quat("-Z", "Y").to_euler()
        return obj

    for v, width, power in (((2,-3,4),2,330), ((-2,1,-2),.65,120), ((1,2,1),.3,85)):
        light = bpy.data.lights.new("Strip", "AREA")
        light.shape = "RECTANGLE"
        light.size, light.size_y = width * span, 2 * span
        light.energy = power * span**2
        insert(light, v if mode != "final" else (-v[1], v[0], v[2]))
    camera = bpy.data.cameras.new("Inspection")
    camera.dof.use_dof = False
    camera.type = "ORTHO"
    camera.clip_start, camera.clip_end = span * .001, span * 12
    scene.camera = insert(camera, (0,-3,0))
    frames = []
    for i, v in enumerate(((.6,-1,.65),(-1,.7,.65),(-.6,-1,-.85),(1,.8,-.6),
                            (.4,-1,.5),(-1,.5,-.6))):
        if mode in {"final", "polished"} and i < 4 or mode == "guide" and i >= 4:
            continue
        n = 608 if mode == "guide" else 384
        scene.render.resolution_x = scene.render.resolution_y = n
        z = Vector(v).normalized()
        rot = (-z).to_track_quat("-Z", "Y")
        scene.camera.rotation_euler = rot.to_euler()
        axes = np.array(rot.to_matrix()).T
        camera.ortho_scale = max(np.abs(axes[:2]) @ extent) * 1.03
        focus = center
        if i >= 4:
            graph = bpy.context.evaluated_depsgraph_get()
            camera.ortho_scale = span * .16
            best = -1
            for x in range(-6, 7):
                for y in range(-6, 7):
                    origin = center + rot @ Vector((x, y, 48)) * (span / 16)
                    hit, point, normal, _, _, _ = scene.ray_cast(graph, origin, -z)
                    score = abs(normal.dot(z)) - .006 * (x*x+y*y)
                    if hit and score > best:
                        best, focus = score, point
        scene.camera.location = focus + z * span * 3
        frames.append(dict(axes=axes.tolist(), center=list(focus), width=camera.ortho_scale))
        scene.render.filepath = "/tmp/frame.png"
        bpy.ops.render.render(write_still=True)
        shutil.copyfile("/tmp/frame.png", OUT / f"{i}.png")
    return frames


def finish():
    bpy.ops.wm.open_mainfile(filepath="/input/raw.blend", load_ui=False, use_scripts=False)
    job = json.loads((SRC / "info.json").read_text())
    finish_asset(job)


def finish_asset(job):
    mode = job["mode"]
    if mode == "final":
        from transfer import project
        collection, = bpy.data.collections
        stats = project(collection, job["frames"])
    else:
        collection = freeze()
        stats = {}
    center, size = bounds(collection)
    # Revisions use functions from the initial program in its original frame.
    # Move the assembled object only after registering all surface observations.
    if mode in {"final", "polished", "submit"}:
        delta = Vector((-center[0], -center[1], size[2]/2-center[2]))
        for obj in collection.objects:
            obj.location += delta
        center, size = bounds(collection)
    collection["prompt"] = job["prompt"]
    collection["seed"] = str(job["seed"])
    meshes = [o for o in collection.objects if o.type == "MESH"]
    stats.update(center_m=center.tolist(), dimensions_m=size.tolist(), vertices=sum(len(o.data.vertices) for o in meshes),
                 polygons=sum(len(o.data.polygons) for o in meshes), materials=len(bpy.data.materials),
                 strands=sum(len(o.data.curves) for o in collection.objects if o.type == "CURVES"),
                 objects=len(collection.objects), names=[o.name for o in collection.objects][:80],
                 finishes=[m.name for m in bpy.data.materials][:60])
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.clip_start = float(size.max()) * .001
                space.region_3d.view_distance = float(size.max()) * 1.65
                space.region_3d.view_location = center
                space.shading.color_type = "MATERIAL"
    bpy.ops.wm.save_as_mainfile(filepath="/tmp/clean.blend", compress=True, check_existing=False)
    if mode != "submit":
        shutil.copyfile("/tmp/clean.blend", OUT / "clean.blend")
    if mode in {"final", "polished", "submit"}:
        # Read back the exact export before release.
        bpy.ops.wm.open_mainfile(filepath="/tmp/clean.blend", load_ui=False, use_scripts=False)
        if len(bpy.data.collections) != 1 or bpy.data.texts or bpy.data.libraries:
            raise ValueError("Unexpected dependencies in the final asset")
        if any(not im.packed_files for im in bpy.data.images if im.source != "VIEWER"):
            raise ValueError("Texture packing failed")
    if mode == "submit":
        shutil.copyfile("/tmp/clean.blend", "/out/source.blend")
        return stats
    stats["frames"] = render(center, size, mode)
    (OUT / "inventory.json").write_text(json.dumps(stats, allow_nan=False))


if __name__ == "__main__":
    finish()
