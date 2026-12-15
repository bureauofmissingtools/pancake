"""Build local meshes and native strands in Blender, in metres, without scripts or staging."""

from collections import defaultdict
import json
from pathlib import Path
import sys

import bmesh
import bpy
import numpy as np


def rgb(value):
    if isinstance(value, str):
        code = value.lstrip("#")
        if len(code) == 3:
            code = "".join(c * 2 for c in code)
        value = list(bytes.fromhex(code[:6]))
        scale = 255
    else:
        scale = 255 if max(value) > 1 else 1
    c = np.clip(np.asarray(value[:3], float) / scale, 0, 1)
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055)**2.4)


def shader(spec):
    mat = bpy.data.materials.new(str(spec["name"])[:60])
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    base = (*rgb(spec["color"]), 1)
    mat.diffuse_color = bsdf.inputs["Base Color"].default_value = base
    for key, socket in (("roughness", "Roughness"), ("metal", "Metallic"), ("ior", "IOR"),
                        ("transmission", "Transmission Weight"), ("coat", "Coat Weight"),
                        ("sheen", "Sheen Weight"), ("anisotropy", "Anisotropic"),
                        ("film", "Thin Film Thickness"), ("thin", "Thin Wall")):
        if key in spec and socket in bsdf.inputs:
            bsdf.inputs[socket].default_value = bool(spec[key]) if key == "thin" else spec[key]
    if "density" in spec:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from medium import density_shader

        density_shader(mat, spec, base)
        return mat
    if spec.get("emission"):
        bsdf.inputs["Emission Color"].default_value = (*rgb(spec["emission"]), 1)
        bsdf.inputs["Emission Strength"].default_value = min(10000, max(0, spec.get("strength", 1)))
    if spec.get("sss"):
        bsdf.inputs["Subsurface Weight"].default_value = .65
        bsdf.inputs["Subsurface Scale"].default_value = .001 * spec["sss"]
    if spec.get("grain"):
        coords = nodes.new("ShaderNodeTexCoord")
        coords.location = (-1250, 100)
        scale = nodes.new("ShaderNodeVectorMath")
        scale.operation = "MULTIPLY"
        scale.location = (-1050, 100)
        scale.inputs[1].default_value = 1000 / np.maximum(.0005, np.broadcast_to(spec["grain"], (3,)))
        links.new(coords.outputs["Object"], scale.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.location = (-850, 100)
        noise.inputs["Scale"].default_value = 1
        noise.inputs["Detail"].default_value = 3
        links.new(scale.outputs[0], noise.inputs["Vector"])
        if spec.get("tint"):
            mix = nodes.new("ShaderNodeMixRGB")
            mix.location = (-460, 360)
            mix.inputs[1].default_value = base
            mix.inputs[2].default_value = (*rgb(spec["tint"]), 1)
            links.new(noise.outputs[0], mix.inputs[0])
            links.new(mix.outputs[0], bsdf.inputs["Base Color"])
        if amount := spec.get("polish"):
            change = nodes.new("ShaderNodeMath")
            change.operation = "MULTIPLY_ADD"
            change.location = (-460, 120)
            change.inputs[1].default_value = amount
            change.inputs[2].default_value = spec["roughness"] - .5 * amount
            links.new(noise.outputs[0], change.inputs[0])
            links.new(change.outputs[0], bsdf.inputs["Roughness"])
        if height := spec.get("bump"):
            bump = nodes.new("ShaderNodeBump")
            bump.location = (-460, -120)
            bump.inputs["Distance"].default_value = abs(height) * .001
            bump.invert = height < 0
            links.new(noise.outputs[0], bump.inputs["Height"])
            links.new(bump.outputs[0], bsdf.inputs["Normal"])
    volume = None
    if spec.get("absorb"):
        coeff = -1000 * np.log(rgb(spec["absorb"]).clip(.0001, 1))
        volume = nodes.new("ShaderNodeVolumeAbsorption")
        volume.location = (-550, -450)
        volume.inputs["Density"].default_value = coeff.max()
        volume.inputs["Color"].default_value = (*np.clip(1 - coeff / max(.01, coeff.max()), 0, 1), 1)
    if spec.get("scatter"):
        scatter = nodes.new("ShaderNodeVolumeScatter")
        scatter.location = (-550, -680)
        scatter.inputs["Density"].default_value = spec["scatter"] * 1000
        if volume:
            combine = nodes.new("ShaderNodeAddShader")
            combine.location = (-300, -520)
            links.new(volume.outputs[0], combine.inputs[0])
            links.new(scatter.outputs[0], combine.inputs[1])
            volume = combine
        else:
            volume = scatter
    if volume:
        links.new(volume.outputs[0], nodes.get("Material Output").inputs["Volume"])
    return mat


def surface_mesh(name, parts, origin):
    points, faces, smooth = [], [], []
    for _, p, f, use_smooth in parts:
        offset = len(points)
        points.extend(p)
        faces.extend([i + offset for i in face] for face in f)
        smooth.extend([bool(use_smooth) and len(face) <= 4 for face in f])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((np.asarray(points) - origin) * .001, [], faces)
    mesh.polygons.foreach_set("use_smooth", np.asarray(smooth, bool))
    mesh.validate()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def filaments(name, parts, origin):
    curves = bpy.data.hair_curves.new(name)
    curves.add_curves([len(p) for _, p, _ in parts])
    xyz = np.concatenate([p for _, p, _ in parts])
    radius = np.concatenate([r for _, _, r in parts])
    positions = ((xyz - origin) * .001).astype("f")
    curves.attributes["position"].data.foreach_set("vector", positions.ravel())
    attr = curves.attributes.new("radius", "FLOAT", "POINT")
    attr.data.foreach_set("value", np.maximum(radius * .001, 1e-8).astype("f"))
    curves.update_tag()
    return curves


def build(folder):
    preview = "--proof" in sys.argv
    if preview:
        recipe = {"label": "Geometry", **json.loads((folder / "request.json").read_text())["job"]}
    else:
        recipe = json.loads((folder / "generation.json").read_text())
    geometry = json.loads((folder / "parts.json").read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"
    scene.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    collection = bpy.data.collections.new(recipe["label"])
    scene.collection.children.link(collection)
    collection.asset_mark()
    collection.asset_data.description = recipe["label"]
    collection["prompt"] = recipe["prompt"]
    collection["seed"] = str(recipe["seed"])
    groups = defaultdict(list)
    low, high = np.full(3, np.inf), np.full(3, -np.inf)
    for kind in ("parts", "hairs"):
        for piece in geometry[kind]:
            groups[kind, piece[0]].append(piece)
            points = np.asarray(piece[1])
            low = np.minimum(low, points.min(0))
            high = np.maximum(high, points.max(0))
    origin = (low + high) / 2
    origin[2] = low[2]
    extent = (high - low) * .001
    materials = {}
    vertices = faces = 0
    for (kind, index), parts in groups.items():
        if index not in materials:
            materials[index] = shader(geometry["materials"][index])
        mat = materials[index]
        if kind == "parts":
            data = surface_mesh(mat.name, parts, origin)
            vertices += len(data.vertices)
            faces += len(data.polygons)
        else:
            data = filaments(mat.name, parts, origin)
        data.materials.append(mat)
        obj = bpy.data.objects.new(mat.name, data)
        collection.objects.link(obj)
    bpy.context.view_layer.update()
    if preview:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from proof import proof

        proof(folder, extent)
        return
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.clip_start = extent.max() * .001
                space.region_3d.view_distance = extent.max() * 1.65
                space.region_3d.view_location = (0, 0, extent[2] / 2)
                space.shading.color_type = "MATERIAL"
    inventory = dict(dimensions_m=extent.tolist(), vertices=vertices, polygons=faces,
                     strands=len(geometry["hairs"]), materials=len(materials))
    (folder / "inventory.json").write_text(json.dumps(inventory))
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(folder / "source.blend"), compress=True):
        raise RuntimeError("Blender could not save the collection")


if __name__ == "__main__":
    build(Path(sys.argv[sys.argv.index("--") + 1]))
