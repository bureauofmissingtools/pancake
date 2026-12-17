"""Fuse orthographic observations into fixed mesh coordinates and native Cycles graphs."""

import bpy
import numpy as np

PREFIX = "StudioDetail"


def amount(mat):
    if not mat or not mat.node_tree:
        return 0
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None or bsdf.inputs["Transmission Weight"].default_value > .2:
        return 0
    default = .003 if bsdf.inputs["Roughness"].default_value >= .25 else 0.
    return min(.25, max(0., float(mat.get("relief_mm", default)))) * .001


def material(mat, image, dense):
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    pos = bsdf.location

    def node(kind, x, y):
        a = nodes.new("ShaderNode" + kind)
        a.location = pos.x + x, pos.y + y
        return a

    def mix(a, b, mode, x, y):
        m = node("MixRGB", x, y)
        m.blend_type = mode
        m.inputs[0].default_value = 1
        for s, value in zip(list(m.inputs)[1:], (a,b)):
            if isinstance(value, bpy.types.NodeSocket):
                links.new(value, s)
            else:
                s.default_value = value
        return m.outputs[0]

    if dense:
        attr = node("Attribute", -1010, -1250)
        attr.attribute_name = PREFIX + "Intrinsic"
        total = attr.outputs["Vector"]
    else:
        total = (.502, .502, .502, 1)
        for i in range(4):
            y = -1000 - 530*i
            coords = node("UVMap", -2000, y)
            coords.uv_map = PREFIX + str(i)
            tex = node("TexImage", -1780, y)
            tex.image = image
            links.new(coords.outputs[0], tex.inputs[0])
            weight = node("Attribute", -1780, y-300)
            weight.attribute_name = PREFIX + "Weight" + str(i)
            residual = mix(tex.outputs[0], (.502,.502,.502,1), "SUBTRACT", -1450, y)
            scaled = mix(residual, weight.outputs["Fac"], "MULTIPLY", -1230, y)
            total = mix(total, scaled, "ADD", -1010, y)
    separate = node("SeparateXYZ", -780, -1250)
    links.new(total, separate.inputs[0])

    def scalar(socket, gain, y):
        a = node("Math", -570, y)
        a.operation = "MULTIPLY_ADD"
        a.inputs[1].default_value = gain
        a.inputs[2].default_value = -.502 * gain
        links.new(socket, a.inputs[0])
        return a.outputs[0]

    color = bsdf.inputs["Base Color"]
    before = color.links[0].from_socket if color.is_linked else tuple(color.default_value)
    factor = scalar(separate.outputs[0], 1.65, -1000)
    factor.node.inputs[2].default_value += 1
    links.new(mix(before, factor, "MULTIPLY", -325, -1000), color)
    rough = bsdf.inputs["Roughness"]
    add = node("Math", -325, -1320)
    add.operation = "ADD"
    add.use_clamp = True
    if rough.is_linked:
        links.new(rough.links[0].from_socket, add.inputs[0])
    else:
        add.inputs[0].default_value = rough.default_value
    links.new(scalar(separate.outputs[2], .65, -1320), add.inputs[1])
    links.new(add.outputs[0], rough)
    bump = node("Bump", -325, -1650)
    bump.inputs["Distance"].default_value = amount(mat)
    normal = bsdf.inputs["Normal"]
    if normal.is_linked:
        links.new(normal.links[0].from_socket, bump.inputs["Normal"])
    links.new(separate.outputs[1], bump.inputs["Height"])
    links.new(bump.outputs[0], normal)


def geometry(obj):
    mesh = obj.data
    matrix = np.array(obj.matrix_world, dtype='f')
    co = np.empty((len(mesh.vertices), 3), 'f')
    mesh.vertices.foreach_get("co", co.ravel())
    return co @ matrix[:3,:3].T + matrix[:3,3]


def project(collection, frames):
    objects = [o for o in collection.objects if o.type == "MESH" and o.data.vertices]
    image = bpy.data.images.load("/input/maps.png")
    image.colorspace_settings.name = "Non-Color"
    dense = sum(len(o.data.loops) for o in objects) > 4000000
    if not dense:
        image.pack()
        image.filepath_raw = "//surface-fields.png"
    pixels = np.empty((2048,2048,4), dtype='f')
    image.pixels.foreach_get(pixels.ravel())
    low = pixels[:,:,1].reshape(512,4,512,4).mean(axis=(1,3)) - .502
    views = [(np.array(f["axes"],'f'), np.array(f["center"],'f'), f["width"]) for f in frames]
    depth = np.full((4,512,512), -1e3, dtype='f')

    def coordinates(points, frame):
        axes, center, width = frame
        q = (points-center) @ axes.T / width
        x,y = np.clip((q[:,:2]+.5)*512,0,511).astype(np.int32).T
        return q, x, y

    # Splat vertices in camera space to downweight occluded observations.
    for o in objects:
        points = geometry(o)
        for i, view in enumerate(views):
            q,x,y = coordinates(points, view)
            np.maximum.at(depth[i], (y,x), q[:,2])
    used = set()
    stats = dict(vertex_fields=dense, projected_meshes=0, displaced_vertices=0, mapped_materials=0)
    for o in objects:
        mesh = o.data
        amp = np.array([amount(m) for m in mesh.materials], dtype='f')
        if not amp.any() or (not dense and len(mesh.uv_layers)>4):
            continue
        points = geometry(o)
        inv = np.linalg.pinv(np.array(o.matrix_world.to_3x3(), dtype='f'))
        normal = np.empty_like(points)
        mesh.vertices.foreach_get("normal", normal.ravel())
        normal = normal @ inv
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-10)
        loops = np.empty(len(mesh.loops), np.int32)
        mesh.loops.foreach_get("vertex_index", loops)
        weights = np.empty((4,len(points)), 'f')
        heights = np.empty_like(weights)
        active = mesh.uv_layers.active_index
        if dense:
            samples = np.zeros_like(points)
        for i, view in enumerate(views):
            q,x,y = coordinates(points, view)
            visibility = np.clip(1 - (depth[i,y,x]-q[:,2])*180, 0, 1)
            weights[i] = np.maximum(normal @ view[0][2], 0)**4 * visibility
            uv = np.clip(q[:,:2] + .5, .002, .998)
            uv = (uv + np.array([i%2, 1-i//2], 'f')) * .5
            heights[i] = low[(uv[:,1]*512).astype(int),(uv[:,0]*512).astype(int)]
            if dense:
                u, v = (uv * 2048).astype(np.int32).T
                samples += (pixels[v,u,:3] - .502) * weights[i,:,None]
            else:
                layer = mesh.uv_layers.new(name=PREFIX+str(i), do_init=False)
                layer.data.foreach_set("uv", uv[loops].ravel())
        norm = np.maximum(.035, weights.sum(0))
        weights /= norm
        if dense:
            attr = mesh.attributes.new(PREFIX + "Intrinsic", "FLOAT_VECTOR", "POINT")
            attr.data.foreach_set("vector", (.502 + samples / norm[:,None]).ravel())
        else:
            mesh.uv_layers.active_index = max(0, active)
            for i, w in enumerate(weights):
                attr = mesh.attributes.new(PREFIX+"Weight"+str(i), "FLOAT", "POINT")
                attr.data.foreach_set("value", w)
        # Do not move open borders or material transitions.
        indices = np.empty(len(mesh.polygons), np.int32)
        counts = np.empty_like(indices)
        mesh.polygons.foreach_get("material_index", indices)
        mesh.polygons.foreach_get("loop_total", counts)
        scale = np.full(len(points), np.inf, dtype='f')
        face_scale = np.repeat(amp[indices], counts)
        np.minimum.at(scale, loops, face_scale)
        scale[loops[scale[loops] != face_scale]] = 0
        scale[~np.isfinite(scale)] = 0
        edges = np.empty((len(mesh.edges),2), np.int32)
        mesh.edges.foreach_get("vertices", edges.ravel())
        edge_ids = np.empty_like(loops)
        mesh.loops.foreach_get("edge_index", edge_ids)
        boundary = np.bincount(edge_ids, minlength=len(edges)) != 2
        scale[edges[boundary].ravel()] = 0
        length = np.linalg.norm(points[edges[:,0]]-points[edges[:,1]],axis=1)
        np.minimum.at(scale, edges.ravel(), np.repeat(length*.3,2))
        delta = scale * (weights * heights).sum(0)
        co = np.empty_like(points)
        mesh.vertices.foreach_get("co", co.ravel())
        co += (normal * delta[:,None]) @ inv.T
        mesh.vertices.foreach_set("co", co.ravel())
        mesh.update()
        stats["displaced_vertices"] += int((abs(delta)>1e-9).sum())
        stats["projected_meshes"] += 1
        used.update(m for m in mesh.materials if amount(m))
    for mat in sorted(used, key=lambda m: m.name):
        material(mat, image, dense)
    if dense or not used:
        bpy.data.images.remove(image)
    stats["mapped_materials"] = len(used)
    return stats
