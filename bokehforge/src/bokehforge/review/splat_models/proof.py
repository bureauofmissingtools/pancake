"""Render a construction proof in memory. No rig or intermediate .blend survives."""

from mathutils import Vector
import bpy
import numpy as np


def proof(folder, extent):

    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "OPTIX"
        prefs.refresh_devices()
        if any(device.type == "OPTIX" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "OPTIX"
            scene.cycles.device = "GPU"
            scene.cycles.denoiser = "OPTIX"
    except (TypeError, ValueError):
        pass
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.cycles.seed = 13
    scene.world = bpy.data.worlds.new("Diffuse light")
    scene.world.color = (.22, .22, .22)
    scene.view_settings.view_transform = "AgX"
    center = Vector((0, 0, extent[2] / 2))
    span = max(extent)

    def insert(data, vector):
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        obj.location = center + Vector(vector) * span
        obj.rotation_euler = (center - obj.location).to_track_quat("-Z", "Y").to_euler()
        return obj

    for vector, width, power in (((2, -3, 4), 2, 340), ((-2, 1, -2), .5, 115), ((1, 2, 1), .22, 85)):
        light = bpy.data.lights.new("Strip", "AREA")
        light.shape = "RECTANGLE"
        light.size = width * span
        light.size_y = 2 * span
        light.energy = power * span**2
        insert(light, vector)

    camera = bpy.data.cameras.new("Construction inspection")
    camera.dof.use_dof = False
    camera.type = "ORTHO"
    camera.clip_start = span * .001
    camera.clip_end = span * 15
    scene.camera = insert(camera, (0, -3, 0))
    for i, offset in enumerate(((.24, -1, .45), (-1, .2, -.35), (.18, .02, 1), (.45, 1, .12))):
        direction = Vector(offset).normalized()
        scene.camera.location = center + direction * span * 3
        rotation = (-direction).to_track_quat("-Z", "Y")
        scene.camera.rotation_euler = rotation.to_euler()
        camera.ortho_scale = max(np.abs(np.array(rotation.to_matrix()).T)[:2] @ extent) * 1.04
        scene.render.filepath = str(folder / f"proof-{i}.png")
        bpy.ops.render.render(write_still=True)
