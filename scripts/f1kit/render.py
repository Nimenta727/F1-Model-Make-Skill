"""预览图：固定机位、灰模、拼图、照片叠加对比。默认低采样，不会占满电脑。"""
import math
import os

import numpy as np

from .common import F1Error, match

# 名称: (相机位置, 看向, 焦距)
VIEWS = {
    "hero": ((4.3, -2.9, 1.55), (0, 1.35, .42), 38), "rear": ((3.9, 6.9, 1.7), (0, 2.5, .45), 42),
    "side": ((9.5, 1.55, .85), (0, 1.55, .55), 58), "top": ((0, 1.35, 8), (0, 1.35, 0), 52), "front": ((0, -7, 1.35), (0, 0, .45), 95),
    "pod": ((4.3, -1.9, 2.3), (.12, 1.35, .72), 95), "pod_rear": ((3.2, 4.2, 1.5), (.3, 2.3, .55), 62), "cover": ((5.2, 3.6, 1.15), (.1, 2.65, .58), 105),
    "airbox": ((1.2, .2, 1.25), (.05, 1.8, .84), 120), "airbox_front": ((.55, .55, 1.0), (.02, 1.86, .83), 110), "halo_star": ((.25, -.35, 1.75), (0, .85, .88), 110),
    "cockpit": ((.9, .2, 1.6), (0, 1.2, .68), 55), "driver": ((1.55, -.55, 1.02), (0, 1.27, .72), 150), "hands": ((.36, .55, 1.05), (.12, 1.09, .53), 85),
    "front_wing": ((1.7, -2.4, .75), (.25, -.85, .2), 60), "rear_wing": ((2.2, 6.2, 1.7), (0, 4.0, .72), 70), "floor_foot": ((2.1, 1.9, .80), (.5, 2.35, .16), 70),
    "wheel_front": ((2.3, -1.0, .55), (.82, 0, .355), 70), "wheel_rear": ((2.6, 2.55, .62), (.80, 3.4, .355), 62), "nose": ((.95, -1.0, 1.35), (.02, .1, .58), 50),
}
SETS = {"quick": ["hero", "pod", "cover", "rear"], "clay": ["pod", "pod_rear", "cover", "floor_foot", "airbox_front", "side"],
        "all": list(VIEWS)}


def setup(samples=24, clay=False, hide=()):
    import bpy
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.max_bounces, s.cycles.use_denoising = samples, 6, True
    s.render.resolution_percentage = 100
    s.render.image_settings.file_format = "PNG"
    try:
        p = bpy.context.preferences.addons["cycles"].preferences
        s.cycles.device = "CPU"
        for t in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                p.compute_device_type = t
            except TypeError:
                continue
            p.get_devices()
            g = [d for d in p.devices if d.type == t]
            if g:
                for d in p.devices:
                    d.use = d.type == t
                s.cycles.device = "GPU"
                break
        else:
            s.cycles.denoising_use_gpu = False
    except Exception:
        s.cycles.device = "CPU"
        s.cycles.denoising_use_gpu = False
    for o in bpy.data.objects:
        if match(o.name, hide):
            o.hide_render = True
    if clay:
        m = bpy.data.materials.get("F1_Clay") or bpy.data.materials.new("F1_Clay")
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (.35, .35, .35, 1)
        b.inputs["Roughness"].default_value = .35
        s.view_layers[0].material_override = m
        for o in bpy.data.objects:
            if o.name.startswith("Logo_"):
                o.hide_render = True
    from mathutils import Vector as V
    for i, (l, e) in enumerate((((3.5, -2., 2.6), 110), ((-3.5, -2., 2.6), 110), ((3.5, 4, 2.4), 90), ((0, 7.5, 2.2), 70))):
        L = bpy.data.lights.new("F1_Fill%d" % i, "AREA")
        L.energy, L.size = e, 2.5
        o = bpy.data.objects.new(L.name, L)
        s.collection.objects.link(o)
        o.location = l
        o.rotation_euler = (V((0, 1.4, .4)) - V(l)).to_track_quat("-Z", "Y").to_euler()
        o.visible_camera = False


def shot(path, cam, res):
    import bpy
    s = bpy.context.scene
    s.camera = cam
    s.render.resolution_x, s.render.resolution_y = res
    s.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path


def view(name, out, width=900):
    import bpy
    from mathutils import Vector as V
    if name not in VIEWS:
        raise F1Error("没有这个机位：%s（可用：%s）" % (name, ", ".join(VIEWS)))
    a, t, l = VIEWS[name]
    c = bpy.data.cameras.new("F1_" + name)
    c.lens, c.clip_start = l, .02
    o = bpy.data.objects.new(c.name, c)
    bpy.context.scene.collection.objects.link(o)
    o.location = a
    o.rotation_euler = (0, 0, math.pi / 2) if name == "top" else (V(t) - V(a)).to_track_quat("-Z", "Y").to_euler()
    return shot(os.path.join(out, name + ".png"), o, (width, int(width * .6)))


def load(p):
    import bpy
    i = bpy.data.images.load(p, check_existing=False)
    w, h = i.size
    a = np.empty(w * h * 4, np.float32)
    i.pixels.foreach_get(a)
    bpy.data.images.remove(i)
    return a.reshape(h, w, 4)[::-1]


def save(p, a):
    import bpy
    h, w = a.shape[:2]
    b = np.ones((h, w, 4), np.float32)
    b[..., :3] = np.clip(a[..., :3], 0, 1)
    i = bpy.data.images.new("tmp", w, h, alpha=False)
    i.pixels.foreach_set(b[::-1].ravel())
    i.file_format = "JPEG" if p.lower().endswith((".jpg", ".jpeg")) else "PNG"
    i.filepath_raw = p
    i.save()
    bpy.data.images.remove(i)
    return p


def sheet(files, out, cols=2):
    im = [load(f)[..., :3] for f in files]
    h, w = im[0].shape[:2]
    while len(im) % cols:
        im.append(np.full((h, w, 3), .1, np.float32))
    return save(out, np.concatenate([np.concatenate(im[i:i + cols], 1) for i in range(0, len(im), cols)], 0))
