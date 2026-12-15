"""Cycles worker for review.py. Run only through Blender's bundled Python."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "bokehforge/src/bokehforge/data"))
from _cycles_asset import add, pose, respond, studio, subject
from _render_stacks import render_depth


def backdrop(scene):
    # A transmission reference visible to camera and refracted rays only.
    mesh = bpy.data.meshes.new("Chart")
    mesh.from_pydata([(-1,-1,0), (1,-1,0), (1,1,0), (-1,1,0)], [], [(0,1,2,3)])
    obj = add(scene, mesh)
    obj.visible_diffuse = obj.visible_glossy = obj.visible_shadow = obj.visible_volume_scatter = False
    mat = bpy.data.materials.new("Checker")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    checker = nodes.new("ShaderNodeTexChecker")
    checker.inputs["Scale"].default_value = 128
    checker.inputs["Color1"].default_value = (.04, .04, .04, 1)
    checker.inputs["Color2"].default_value = (.9, .9, .9, 1)
    emission = nodes.new("ShaderNodeEmission")
    links.new(checker.outputs[0], emission.inputs[0])
    links.new(emission.outputs[0], nodes.get("Material Output").inputs["Surface"])
    mesh.materials.append(mat)
    return obj


def main():
    source, scratch = map(Path, sys.argv[sys.argv.index("--")+1:])
    scene, center, radius, bounds, units = subject(source)
    backend, lights = studio(scene, radius)
    respond(center=list(center), radius=radius, bounds=bounds, unit_m=units,
            blender=bpy.app.version_string, backend=backend)
    cam = scene.camera
    chart = None
    path = scratch / "image.png"
    for line in sys.stdin:
        job = json.loads(line)
        frame, mode = job["frame"], job["mode"]
        q, tangent = pose(scene, frame, center, lights, relit=mode == "relit")
        if mode.startswith("chart"):
            if chart is None:
                chart = backdrop(scene)
            distance = (cam.location - center).length + 1.5 * radius
            size = 2 * distance * tangent
            shift = size / 16 if mode == "chart2" else 0
            chart.location = cam.location + q @ Vector((shift, 0, -distance))
            chart.rotation_euler = q.to_euler()
            chart.scale = (8 * size,) * 3  # Cover oblique rays well beyond the frame.
        if chart:
            chart.hide_render = not mode.startswith("chart")
        scene.cycles.samples = job["samples"]
        scene.cycles.use_denoising = mode != "raw"
        if mode in ("depth", "scout"):
            depth = render_depth(scene, path)
            np.save(scratch / "depth.npy", depth if mode == "scout" else depth[2::4, 2::4])
        else:
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
        respond(done=True)


main()
