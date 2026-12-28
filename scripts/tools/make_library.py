"""把一台完成的整车 .blend 拆成两份（只在更新部件库时用）。

用法：blender -b --python make_library.py -- 整车.blend 输出目录
输出：f1_2026_parts.blend（各队通用件，另有分卷和 manifest.json）、own_parts.blend（这台车独有的件，放回它自己的文件夹）。
哪些算独有，看 library/groups.json 的 own。会去掉标志贴花、参考照片、轮胎上的品牌字样。
"""
import hashlib
import os
import sys

import bpy
import numpy as np

src, out = sys.argv[-2:]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from f1kit.common import NAMES, match, md5, read_json, write_json   # noqa: E402
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=src, use_scripts=False)
D = bpy.data

for o in list(D.objects):
    if o.name.startswith("Logo_"):
        D.objects.remove(o)
    elif o.type == "EMPTY" and o.data is not None:          # 参考照片
        D.objects.remove(o)
for c in D.cameras:
    c.show_background_images = False
    c.background_images.clear()
for m in list(D.materials):
    if m.name.startswith("Logo_"):
        D.materials.remove(m)

# 轮胎侧壁：R 通道是印刷油墨。字标所在的两段清零，只留棋盘格和弧线
img = next(i for i in D.images if i.name.startswith("tyre_sidewall"))
w, h = img.size
a = np.empty(w * h * 4, np.float32)
img.pixels.foreach_get(a)
a = a.reshape(h, w, 4)
deg = (np.arange(w) / w - .5) * 360
brand = (np.abs(deg) < 24) | (np.abs(deg) > 143)
blank = a[:, np.abs(np.abs(deg) - 30) < 5]                   # 同一张图里没有字的一段，用来补
a[:, brand] = np.resize(blank, (h, 1, 4)) * 0 + np.tile(blank, (1, int(np.ceil(brand.sum() / blank.shape[1])), 1))[:, :brand.sum()]
new = D.images.new("tyre_sidewall_blank", w, h, alpha=False)
new.colorspace_settings.name = img.colorspace_settings.name
new.pixels.foreach_set(a.ravel())
new.file_format = "JPEG"
new.filepath_raw = os.path.join(out, "tyre_sidewall_blank.jpg")
new.save(quality=90)
new.source = "FILE"
new.pack()
for m in D.materials:
    for n in (m.node_tree.nodes if m.node_tree else []):
        if n.type == "TEX_IMAGE" and n.image == img:
            n.image = new
os.remove(new.filepath_raw)

# 车型专用的涂装分区图不进库，换成一张空白图
for m in D.materials:
    for n in (m.node_tree.nodes if m.node_tree else []):
        if n.type == "TEX_IMAGE" and n.image and n.image.name.startswith("livery_mask"):
            cs = n.image.colorspace_settings.name
            n.image = D.images.get("livery_mask_blank") or D.images.new("livery_mask_blank", 8, 8)
            n.image.colorspace_settings.name = cs
            n.image.pack()


def key(me):
    """网格指纹：顶点（0.01 mm）、面、材质、UV 都一样才算同一个。"""
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    l = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", l)
    uv = b""
    if me.uv_layers:
        q = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].data.foreach_get("uv", q)
        uv = np.round(q, 4).tobytes()
    return hashlib.md5(np.round(v * 1e5).astype(np.int32).tobytes() + l.tobytes() + uv + repr([m and m.name for m in me.materials]).encode()).digest()


seen, saved = {}, 0
for o in D.objects:
    if o.type == "MESH":
        k = key(o.data)
        if k in seen and seen[k] != o.data:
            saved += len(o.data.polygons)
            o.data = seen[k]
        else:
            seen[k] = o.data
print("dedupe faces", saved)

for me in D.meshes:                                              # 编辑状态之类的附加数据
    for n in [a.name for a in me.attributes if a.name.startswith((".select", ".uv_select")) or a.name == "rest"]:
        me.attributes.remove(me.attributes[n])
for i in list(D.images):
    if i.name.startswith(("late_", "launch_")):
        D.images.remove(i)
for m in D.materials:
    m.use_fake_user = True                                        # 通用库要带齐全部材质
own = read_json(NAMES)["own"]
full = os.path.join(out, "_full.blend")
bpy.ops.wm.save_as_mainfile(filepath=full, compress=False, copy=True)
for keep_own, name in ((False, "f1_2026_parts.blend"), (True, "own_parts.blend")):
    bpy.ops.wm.open_mainfile(filepath=full, use_scripts=False)
    for o in list(bpy.data.objects):
        if match(o.name, own) != keep_own:
            bpy.data.objects.remove(o)
    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, name), compress=True, copy=True)
os.remove(full)
lib = os.path.join(out, "f1_2026_parts.blend")
parts = []
with open(lib, "rb") as f:                                        # GitHub 单文件上限 100 MB，切成 30 MB 一卷
    for k, b in enumerate(iter(lambda: f.read(30 << 20), b""), 1):
        parts.append("f1_2026_parts.part%d" % k)
        with open(os.path.join(out, parts[-1]), "wb") as g:
            g.write(b)
write_json(os.path.join(out, "manifest.json"), {"file": "f1_2026_parts.blend", "md5": md5(lib), "parts": parts, "blender": "5.2 或更新"})
