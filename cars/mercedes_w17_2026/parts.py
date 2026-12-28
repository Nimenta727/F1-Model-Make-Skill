"""W17 独有的形状。build 时自动调用；新车需要特殊零件时照这个写法。"""
import numpy as np

from f1kit.common import match, own, set_verts, to_local, to_world, verts


def build(ctx):
    """尾翼端板后缘下半段往前收（发布会正侧照片；规则 RV-RWEP-BODY 也要求这样切）。"""
    import bpy
    y0, y1 = 3.55, 4.11
    n = 0
    for o in bpy.data.objects:
        if o.type != "MESH" or not match(o.name, ["RW_Endplate_*", "RWN_*", "RW_Serration*"]):
            continue
        a = to_world(o.matrix_world, verts(o.data))
        side = np.abs(a[:, 0]) > .32
        if not side.any():
            continue
        rear = np.interp(a[:, 2], [.35, .455, .67], [3.90, 3.955, y1])
        b = a.copy()
        b[side, 1] = y0 + (a[side, 1] - y0) * (rear[side] - y0) / (y1 - y0)
        set_verts(own(o), to_local(o.matrix_world, b))
        n += 1
    print("尾翼端板后缘：%d 个零件" % n)
