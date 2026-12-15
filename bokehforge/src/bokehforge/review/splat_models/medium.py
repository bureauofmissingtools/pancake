"""Pack scalar volume slices into one local texture. Sample trilinearly in Cycles."""

import base64
from math import ceil, sqrt

import bpy
import numpy as np


def density_shader(material, spec, base):
    n = spec["n"]
    tiles = ceil(sqrt(n))
    side = tiles * n
    data = np.frombuffer(base64.b64decode(spec["density"]), dtype=np.uint8).reshape(n, n, n)
    pixels = np.zeros((side, side, 4), dtype="f")
    pixels[:, :, 3] = 1
    for k, plane in enumerate(data):
        y, x = divmod(k, tiles)
        pixels[y*n:(y+1)*n, x*n:(x+1)*n, :3] = (plane[:, :, None] / 255.)**2
    image = bpy.data.images.new(material.name, side, side, float_buffer=True)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.remove(nodes.get("Principled BSDF"))
    coords = nodes.new("ShaderNodeTexCoord")
    coords.location = (-2220, 0)
    axes = nodes.new("ShaderNodeSeparateXYZ")
    axes.location = (-2040, 0)
    links.new(coords.outputs["Generated"], axes.inputs[0])

    def math(operation, a, b, x, y, c=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        node.location = (x, y)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (float, int)):
                node.inputs[i].default_value = v
            else:
                links.new(v, node.inputs[i])
        return node.outputs[0]

    # Integer voxel coordinates map to texel centers, including the last
    # texel in each tile. Bilinear filtering stays inside the z slice.
    u, v = [math("MULTIPLY_ADD", axes.outputs[i], (n-1)/side, -1840, 500-i*200, .5/side)
            for i in (0, 1)]
    z = math("MULTIPLY", axes.outputs[2], n-1, -1840, 0)
    lower = math("FLOOR", z, None, -1660, 0)
    fraction = math("FRACT", z, None, -1660, -260)
    upper = math("ADD", lower, 1, -1480, -400)
    samples = []
    for index, layer in enumerate((lower, upper)):
        y = 400 - index * 700
        column = math("MODULO", layer, tiles, -1460, y)
        row = math("DIVIDE", layer, tiles, -1280, y-240)
        row = math("FLOOR", row, None, -1100, y-240)
        uv = nodes.new("ShaderNodeCombineXYZ")
        uv.location = (-740, y)
        for channel, (tile, local) in enumerate(((column, u), (row, v))):
            value = math("MULTIPLY_ADD", tile, 1/tiles, -920, y-240*channel, local)
            links.new(value, uv.inputs[channel])
        sample = nodes.new("ShaderNodeTexImage")
        sample.location = (-560, y)
        sample.image = image
        sample.extension = "EXTEND"
        links.new(uv.outputs[0], sample.inputs[0])
        samples.append(sample.outputs[0])
    delta = math("SUBTRACT", samples[1], samples[0], -340, 180)
    mix = math("MULTIPLY_ADD", delta, fraction, -150, 180, samples[0])
    extinction = math("MULTIPLY", mix, 1000 * spec["extinction"], -150, -60)
    scatter = nodes.new("ShaderNodeVolumeScatter")
    absorb = nodes.new("ShaderNodeVolumeAbsorption")
    scatter.location = (60, 80)
    absorb.location = (60, -160)
    for node in (scatter, absorb):
        node.inputs["Color"].default_value = base
        links.new(extinction, node.inputs["Density"])
    volume = nodes.new("ShaderNodeAddShader")
    volume.location = (270, 40)
    links.new(scatter.outputs[0], volume.inputs[0])
    links.new(absorb.outputs[0], volume.inputs[1])
    output = nodes.get("Material Output")
    output.location = (480, 40)
    links.new(volume.outputs[0], output.inputs["Volume"])
