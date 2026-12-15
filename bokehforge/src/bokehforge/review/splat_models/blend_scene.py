"""Pack a reconstructed surface and native Principled material inside Blender."""

import json
from pathlib import Path
import sys

import bpy
import numpy as np


def shader(recipe):
    profile = recipe["material"]
    material = bpy.data.materials.new("Surface")
    if bpy.app.version < (5, 0, 0):
        material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Metallic"].default_value = profile["metallic"]
    bsdf.inputs["Transmission Weight"].default_value = profile["transmission"]
    bsdf.inputs["Coat Weight"].default_value = profile["coat"]
    bsdf.inputs["Sheen Weight"].default_value = profile["sheen"]
    if profile["film_nm"]:
        bsdf.inputs["Thin Film Thickness"].default_value = profile["film_nm"]
        bsdf.inputs["Thin Film IOR"].default_value = 1.44

    pigment = nodes.new("ShaderNodeVertexColor")
    pigment.layer_name = "Pigment"
    pigment.location = (-590, 400)
    links.new(pigment.outputs["Color"], bsdf.inputs["Base Color"])
    roughness = nodes.new("ShaderNodeAttribute")
    roughness.attribute_name = "Roughness"
    roughness.location = (-590, 180)
    links.new(roughness.outputs["Fac"], bsdf.inputs["Roughness"])

    # Generated coordinates lock fine relief to the object at any viewing angle.
    if not profile["transmission"]:
        grain = nodes.new("ShaderNodeTexNoise")
        grain.location = (-840, -80)
        grain.inputs["Scale"].default_value = 315
        grain.inputs["Detail"].default_value = 2
        bump = nodes.new("ShaderNodeBump")
        bump.location = (-550, -80)
        bump.inputs["Strength"].default_value = .36 * profile["roughness"]
        bump.inputs["Distance"].default_value = recipe["extent_m"] * .0012
        links.new(grain.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def build(folder):
    recipe = json.loads((folder / "generation.json").read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.render.engine = "CYCLES"
    bpy.context.preferences.filepaths.save_version = 0
    mesh = bpy.data.meshes.new("Reconstruction")
    with np.load(folder / "mesh.npz") as data:
        vertices, faces = data["vertices"], data["faces"]
        mesh.vertices.add(len(vertices))
        mesh.vertices.foreach_set("co", vertices.ravel())
        mesh.loops.add(faces.size)
        mesh.loops.foreach_set("vertex_index", faces.ravel())
        mesh.polygons.add(len(faces))
        mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
        mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
        mesh.update(calc_edges=True)
        if mesh.validate():
            raise ValueError("Invalid topology in the reconstructed mesh")
        color = mesh.color_attributes.new("Pigment", "FLOAT_COLOR", "POINT")
        rgba = np.ones((len(vertices), 4), np.float32)
        rgba[:, :3] = data["rgb"]
        color.data.foreach_set("color", rgba.ravel())
        roughness = mesh.attributes.new("Roughness", "FLOAT", "POINT")
        roughness.data.foreach_set("value", data["roughness"].ravel())

    mesh.materials.append(shader(recipe))
    obj = bpy.data.objects.new(recipe["label"], mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    obj.asset_mark()
    obj.asset_data.description = recipe["label"]
    obj["prompt"] = recipe["prompt"]
    obj["seed"] = str(recipe["seed"])
    bpy.context.view_layer.update()
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.clip_start = recipe["extent_m"] * .001
                space.region_3d.view_distance = recipe["extent_m"] * 1.65
                space.region_3d.view_location = (0, 0, obj.dimensions.z / 2)
                space.shading.color_type = "VERTEX"
    target = folder / "source.blend"
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True):
        raise RuntimeError("Blender could not save the object")


if __name__ == "__main__":
    build(Path(sys.argv[sys.argv.index("--") + 1]))
