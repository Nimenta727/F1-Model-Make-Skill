"""标志贴花：把 PNG 沿指定方向投影到曲面上，贴合成一层薄皮。缺图就跳过并记下来，不会用别的东西顶替。

decals 每一项：
  {"name", "image": 不带扩展名, "center": [x,y,z], "text": 文字方向, "dir": 投影方向（朝车身里）, "width": 米,
   "on": [零件名], "both": 左右都贴, "color": 可选，单色覆盖, "split": 图案故意分在两个零件上时写 true, "back","depth","jump": 可选, "parent": 可选,
   "along": [[x,y],...] 文字顺着这条线弯曲倾斜（如翼片中线），"finish": "foil" 反光膜}
"""
import math

import numpy as np

from .common import F1Error, bvh, color, match
from .mathx import pchip
from .parts import alpha


def material(img, path, tint, finish=None):
    import bpy
    nm = "Logo_" + img + ("" if tint is None else "_" + "%02X%02X%02X" % tuple(int(255 * v) for v in color(tint))) + ("" if not finish else "_" + finish)
    if nm in bpy.data.materials:
        return bpy.data.materials[nm]
    m = bpy.data.materials.new(nm)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    b, o, i = [t.nodes.new(k) for k in ("ShaderNodeBsdfPrincipled", "ShaderNodeOutputMaterial", "ShaderNodeTexImage")]
    i.image = bpy.data.images.load(path, check_existing=True)
    i.image.pack()
    i.extension, i.interpolation = "CLIP", "Cubic"
    if tint is None:
        t.links.new(i.outputs[0], b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (*color(tint), 1)
    t.links.new(i.outputs[1], b.inputs["Alpha"])
    t.links.new(b.outputs[0], o.inputs[0])
    for k, v in (("Roughness", .30), ("Coat Weight", 1.), ("Coat Roughness", .03), ("Coat IOR", 1.55)):
        b.inputs[k].default_value = v
    if finish == "foil":                                          # 反光膜：带金属反射，亮处会跟着环境变
        for k, v in (("Metallic", .72), ("Roughness", .13), ("Coat Roughness", .015)):
            b.inputs[k].default_value = v
    elif finish:
        raise F1Error("贴花 finish 只能是 foil")
    return m


class Projector:
    def __init__(self):
        self.cache = {}

    def tree(self, pats):
        import bpy
        names = tuple(sorted(o.name for o in bpy.data.objects if o.type == "MESH" and match(o.name, pats) and not o.name.startswith("Logo_") and not o.hide_render))
        if names not in self.cache:
            while len(self.cache) > 2:                              # 只留最近几棵树，省内存
                self.cache.pop(next(iter(self.cache)))
            self.cache[names] = bvh(names) if names else None
        if self.cache[names] is None:
            raise F1Error("贴花的目标零件不存在：%s" % pats)
        return self.cache[names]

    def patch(self, asp, c, u, d, w, on, back=.12, depth=.12, off=.0004, jump=.02, dens=.004, roll=0., ink=None, along=None, **_):
        from mathutils import Matrix, Vector as V
        from mathutils.geometry import barycentric_transform as BT
        T, _, P, N = self.tree(on)
        h = w * asp
        c, d, u = V(c), V(d).normalized(), V(u)
        u = (u - u.dot(d) * d).normalized()
        v = (-d).cross(u).normalized()
        if roll:
            R = Matrix.Rotation(math.radians(roll), 3, -d)
            u, v = R @ u, R @ v
        row = None
        if along:                                                 # 文字顺着一条线走（如翼片中线），每个字跟着当地方向倾斜
            A = np.array([list(p) + [c.z] * (3 - len(p)) for p in along], float)
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=1))]
            m = s[-1] / 2

            def row(a):
                t = m + (a - .5) * w
                f = [pchip(s, A[:, k]) for k in range(3)] if row.f is None else row.f
                row.f = f
                e = 1e-3
                q, g = V([float(k(t)) for k in f]), V([float(k(min(t + e, s[-1])) - k(max(t - e, 0))) for k in f])
                g = (g - g.dot(d) * d).normalized()
                return q, (-d).cross(g).normalized()
            row.f = None
            if w > s[-1] + 1e-6:
                raise F1Error("贴花 along 的线（%.3f 米）比图案宽度（%.3f 米）短" % (s[-1], w))
        nu, nv = max(6, int(w / dens)), max(4, int(h / dens))
        G, vs, ns, uv, miss = {}, [], [], [], 0
        R0 = [row(i / nu) for i in range(nu + 1)] if row else None
        for j in range(nv + 1):
            for i in range(nu + 1):
                a, b = i / nu, j / nv
                o = R0[i][0] + R0[i][1] * (b - .5) * h if row else c + u * (a - .5) * w + v * (b - .5) * h
                q, n, f, t = T.ray_cast(o - d * back, d, back + depth)
                if q is None:
                    miss += 1
                    continue
                k = 3 * f
                n = BT(q, P[k], P[k + 1], P[k + 2], N[k], N[k + 1], N[k + 2]).normalized()
                n = n if n.dot(d) < 0 else -n
                G[i, j] = len(vs)
                vs.append(q + n * off)
                ns.append(n)
                uv.append((a, b, t))
        F, hit, tot = [], 0, 0
        for j in range(nv):
            for i in range(nu):
                on_ink = True
                if ink is not None:                               # 只统计真正有图案的格子，透明边不算
                    y0, y1 = int(j / nv * ink.shape[0]), max(int(j / nv * ink.shape[0]) + 1, int((j + 1) / nv * ink.shape[0]))
                    x0, x1 = int(i / nu * ink.shape[1]), max(int(i / nu * ink.shape[1]) + 1, int((i + 1) / nu * ink.shape[1]))
                    on_ink = ink[y0:y1, x0:x1].max() > .3
                tot += on_ink
                q = [G.get(k) for k in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
                if None in q:
                    continue
                t = [uv[k][2] for k in q]
                if max(t) - min(t) < jump:
                    F.append(q)
                    hit += on_ink
        return vs, F, uv, ns, hit / max(1, tot)


def sides(p):
    """both=true 时给出左右两份；右侧文字方向自动翻过来，两边都能正读。"""
    c, t, d = [np.array(p[k], float) for k in ("center", "text", "dir")]
    if not p.get("both"):
        return [("", c, t, d)]
    m = np.array([-1, 1, 1])
    t2 = t * m if abs(t[0]) > .8 * np.linalg.norm(t) and p.get("both") == "same" else -t * m
    return [("_L", c, t, d), ("_R", c * m, t2, d * m)]


def apply(items, car):
    """返回报告：[{name, image, cover, status}]。"""
    import bpy
    pr, rep = Projector(), []
    col = bpy.data.collections.get("Logos") or bpy.data.collections.new("Logos")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    for it in items or []:
        path = car.logo(it["image"])
        if not path:
            rep.append(dict(name=it["name"], image=it["image"], cover=0, status="缺图"))
            continue
        M = material(it["image"], path, it.get("color"), it.get("finish"))
        im = next(n for n in M.node_tree.nodes if n.type == "TEX_IMAGE").image
        many = it.get("patches") or [it]
        ink = alpha(path)
        ink = ink[:: max(1, ink.shape[0] // 400), :: max(1, ink.shape[1] // 800)]
        for k in range(2 if it.get("both") else 1):
            vs, fs, uv, ns, cov, tag = [], [], [], [], [], ""
            for p in many:
                q = dict(it, **p)
                tag, c, t, d = sides(q)[k]
                r = pr.patch(im.size[1] / im.size[0], c, t, d, q["width"], q["on"], ink=ink, **{a: q[a] for a in ("back", "depth", "off", "jump", "dens", "roll", "along") if a in q})
                b = len(vs)
                vs += r[0]
                fs += [tuple(b + i for i in f) for f in r[1]]
                uv += r[2]
                ns += r[3]
                cov.append(r[4])
            nm = "Logo_" + it["name"] + tag
            if not fs:
                rep.append(dict(name=nm, image=it["image"], cover=0, status="没有打到零件，检查 center 和 dir"))
                continue
            me = bpy.data.meshes.new(nm)
            me.from_pydata(vs, [], fs)
            L = me.uv_layers.new(name="UVMap").data
            for l in me.loops:
                L[l.index].uv = uv[l.vertex_index][:2]
            me.shade_smooth()
            me.normals_split_custom_set_from_vertices(ns)
            me.materials.append(M)
            o = bpy.data.objects.new(nm, me)
            col.objects.link(o)
            o.visible_shadow = False
            o["f1_image"], o["f1_on"] = it["image"], ",".join(it.get("on") or many[0]["on"])
            o.hide_render = o.hide_viewport = bool(it.get("hidden"))
            pa = it.get("parent")
            if pa:
                pa = bpy.data.objects.get(pa.replace("{side}", tag.strip("_")))
                if pa is None:
                    raise F1Error("贴花 %s 的 parent 不存在" % nm)
                o.parent = pa
                o.matrix_parent_inverse = pa.matrix_world.inverted()
            rep.append(dict(name=nm, image=it["image"], cover=round(min(cov), 3), status="好" if min(cov) > (.10 if it.get("split") else .93) else "覆盖不全"))
    return rep
