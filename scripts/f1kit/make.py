"""造零件的基本工具：翼片、板件、支柱、放样体、进气口、座舱口、分缝、螺钉、管线。

每台车把自己的零件写在 parts.json 里，一项一个零件：
  {"type": "wing"|"plate"|"strut"|"loft"|"inlet"|"cockpit"|"seam"|"bolts"|"tube"|"patch"|"vents"|"exitduct"|"lathe"|"studs", "name": 零件名, ...}
坐标都是米，写左半边（x ≥ 0），"mirror": true 自动出右边。各类型的参数见 references/parts.md。
"""
import json
import math
import zlib

import numpy as np

from .common import F1Error, add_mesh, bvh, color, grid_faces, own, set_verts, to_local, to_world, verts
from .mathx import ease, pchip, round_poly


def need(p, *ks):
    m = [k for k in ks if k not in p]
    if m:
        raise F1Error("零件 %s（%s）缺参数：%s" % (p.get("name", "?"), p.get("type"), "、".join(m)))


def mat(p, default="LV_Black"):
    """材质名，或 "#RRGGBB" / {"color","finish","pattern"} 直接给颜色。

    finish：gloss 亮漆、metal 金属漆、satin 半哑、matte 哑光。
    pattern：方块暗纹 {"color","size","density","tilt"}，和车身涂装的 pattern 同一个意思，用在端板这类整件上。"""
    import bpy
    m = p.get("mat", default)
    if isinstance(m, str) and not m.startswith("#"):
        if m not in bpy.data.materials:
            raise F1Error("零件 %s：没有材质 %s" % (p.get("name"), m))
        return m
    c, fin = (m, "gloss") if isinstance(m, str) else (m["color"], m.get("finish", "gloss"))
    if fin not in ("gloss", "metal", "satin", "matte"):
        raise F1Error("零件 %s：finish 只能是 gloss / metal / satin / matte" % p.get("name"))
    pt = m.get("pattern") if isinstance(m, dict) else None
    ex = {k: m[k] for k in ("pattern", "fade", "pearl") if m.get(k)} if isinstance(m, dict) else {}
    n = "Paint_%s_%s" % (str(c).strip("#"), fin) + ("_%04x" % (zlib.crc32(json.dumps(ex, sort_keys=True).encode()) & 0xffff) if ex else "")
    if n not in bpy.data.materials:
        q = bpy.data.materials["LV_Black"].copy()
        q.name = n
        b = next(x for x in q.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        for l in list(b.inputs["Base Color"].links):
            q.node_tree.links.remove(l)
        b.inputs["Base Color"].default_value = (*color(c), 1)
        if fin == "metal":
            b.inputs["Metallic"].default_value = .6
        if fin == "satin":
            for k, v in (("Roughness", .42), ("Coat Weight", .15), ("Coat Roughness", .35)):
                for l in list(b.inputs[k].links):
                    q.node_tree.links.remove(l)
                b.inputs[k].default_value = v
        if fin == "matte":
            b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value = .55, 0
        if pt:
            squares(q.node_tree, b, color(c), pt)
        if isinstance(m, dict) and m.get("fade"):
            fade(q.node_tree, b, color(c), m["fade"])
        if isinstance(m, dict) and m.get("pearl"):
            from .livery import pearl
            pearl(q.node_tree, b, m["pearl"])
    return n


def squares(t, b, base, pt):
    """方块暗纹：位置取整成格子，每格随机决定深浅。用节点做，不需要贴图。"""
    new, link = t.nodes.new, t.links.new
    s, tl = float(pt.get("size", .02)), math.radians(pt.get("tilt", 0))
    g = new("ShaderNodeNewGeometry")
    r = new("ShaderNodeVectorRotate")
    r.rotation_type, r.inputs["Angle"].default_value = "X_AXIS", tl
    f = new("ShaderNodeVectorMath")
    f.operation, f.inputs[1].default_value = "MULTIPLY", (0, 1 / s, 1 / s)
    k = new("ShaderNodeVectorMath")
    k.operation = "FLOOR"
    w = new("ShaderNodeTexWhiteNoise")
    c = new("ShaderNodeMath")
    c.operation, c.inputs[1].default_value = "LESS_THAN", float(pt.get("density", .3))
    x = new("ShaderNodeMix")
    x.data_type = "RGBA"
    A, B = [i for i in x.inputs if i.type == "RGBA"]
    A.default_value, B.default_value = (*base, 1), (*color(pt["color"]), 1)
    link(g.outputs["Position"], r.inputs["Vector"])
    link(r.outputs[0], f.inputs[0])
    link(f.outputs[0], k.inputs[0])
    link(k.outputs[0], w.inputs["Vector"])
    link(w.outputs["Value"], c.inputs[0])
    hit = c.outputs[0]
    if pt.get("kind") == "diamonds":                                  # 转 45 度，每格大小随机，不占满
        r.inputs["Angle"].default_value = tl + math.radians(45)
        d, a, e, h, u, z = [new(q) for q in ("ShaderNodeVectorMath", "ShaderNodeVectorMath", "ShaderNodeSeparateXYZ", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeMath")]
        l = new("ShaderNodeMath")
        o = new("ShaderNodeSeparateColor")
        d.operation, a.operation, a.inputs[1].default_value = "FRACTION", "SUBTRACT", (.5, .5, .5)
        link(f.outputs[0], d.inputs[0])
        link(d.outputs[0], a.inputs[0])
        ab = new("ShaderNodeVectorMath")
        ab.operation = "ABSOLUTE"
        link(a.outputs[0], ab.inputs[0])
        link(ab.outputs[0], e.inputs[0])
        h.operation = "MAXIMUM"
        link(e.outputs[1], h.inputs[0])
        link(e.outputs[2], h.inputs[1])
        link(w.outputs["Color"], o.inputs[0])
        u.operation, u.inputs[1].default_value, u.inputs[2].default_value = "MULTIPLY_ADD", .30, .12
        link(o.outputs[1], u.inputs[0])
        l.operation = "LESS_THAN"
        link(h.outputs[0], l.inputs[0])
        link(u.outputs[0], l.inputs[1])
        z.operation = "MULTIPLY"
        link(l.outputs[0], z.inputs[0])
        link(c.outputs[0], z.inputs[1])
        hit = z.outputs[0]
    link(hit, x.inputs[0])
    link(next(o for o in x.outputs if o.type == "RGBA"), b.inputs["Base Color"])


def fade(t, b, base, sp):
    """整件上下两色，如尾翼端板上蓝下黑。sp：{"z": [全变成 color 的高度, 全是主色的高度], "color", "inner": 朝内那面的颜色（可选）}。"""
    new, link, i = t.nodes.new, t.links.new, b.inputs["Base Color"]

    def mix(fac, col):
        x = new("ShaderNodeMix")
        x.data_type = "RGBA"
        A, B = [k for k in x.inputs if k.type == "RGBA"]
        if i.links:
            link(i.links[0].from_socket, A)
        else:
            A.default_value = (*base, 1)
        B.default_value = (*color(col), 1)
        link(fac, x.inputs[0])
        link(next(o for o in x.outputs if o.type == "RGBA"), i)
    g, s = new("ShaderNodeNewGeometry"), new("ShaderNodeSeparateXYZ")
    link(g.outputs["Position"], s.inputs[0])
    r = new("ShaderNodeMapRange")
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = sp["z"][1], sp["z"][0]
    link(s.outputs[2], r.inputs["Value"])
    mix(r.outputs[0], sp["color"])
    if sp.get("inner"):
        n, k, c = new("ShaderNodeSeparateXYZ"), new("ShaderNodeMath"), new("ShaderNodeMath")
        link(g.outputs["Normal"], n.inputs[0])
        k.operation, c.operation, c.inputs[1].default_value = "MULTIPLY", "LESS_THAN", -.01
        link(n.outputs[0], k.inputs[0])
        link(s.outputs[0], k.inputs[1])
        link(k.outputs[0], c.inputs[0])
        mix(c.outputs[0], sp["inner"])


def airfoil(n=28, thick=.10, camber=.08, te=.012):
    """单位弦长的翼型：前缘在 0，后缘在 1。camber > 0 向下拱（产生下压力）。返回闭合轮廓。"""
    t = (1 - np.cos(np.linspace(0, math.pi, n))) / 2
    y = 5 * thick * (.2969 * np.sqrt(t) - .1260 * t - .3516 * t**2 + .2843 * t**3 - .1036 * t**4) + te / 2 * t
    p = .42
    c = -camber * np.where(t < p, (2 * p * t - t * t) / p**2, (1 - 2 * p + 2 * p * t - t * t) / (1 - p)**2)
    up, lo = np.stack([t, c + y], 1), np.stack([t, c - y], 1)
    return np.vstack([up[::-1], lo[1:]])


def skin(rings, closed=True, caps=True):
    n, m = len(rings), len(rings[0])
    F = grid_faces(n - 1, m if closed else m - 1, wrap=closed)
    if caps:
        F += [tuple(range(m))[::-1], tuple(range((n - 1) * m, n * m))]
    return np.vstack(rings), F


def empty(name, loc, prop=None):
    import bpy
    o = bpy.data.objects.get(name)
    if o is None:
        o = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(o)
        o.empty_display_size = .1
        o.location = loc
        if prop:
            o[prop] = 0.
            o.id_properties_ui(prop).update(min=0., max=1., description="0 弯道模式，1 直道模式")
    return o


def wing(p, ctx):
    """翼片。stations：[{x, le:[y,z], chord, aoa(度), camber, thick}]，沿翼展从中间到翼尖。"""
    need(p, "name", "stations")
    st = sorted(p["stations"], key=lambda s: s["x"])
    k = ["chord", "aoa", "camber", "thick"]
    d = {"camber": .08, "thick": .09, "aoa": 0.}
    X = [s["x"] for s in st]
    f = pchip(X, [[s["le"][0], s["le"][1]] + [s.get(a, d.get(a)) for a in k] for s in st])
    n = int(p.get("span_div", 40))
    R = []
    for x in np.linspace(X[0], X[-1], n + 1):
        y, z, ch, a, cm, th = f(x)
        q = airfoil(thick=th, camber=cm) * ch
        a = math.radians(a)
        R.append(np.stack([np.full(len(q), x), y + q[:, 0] * math.cos(a) - q[:, 1] * math.sin(a), z + q[:, 0] * math.sin(a) + q[:, 1] * math.cos(a)], 1))
    V, F = skin(R, caps=True)
    if X[0] < 1e-6 and p.get("mirror", True):                     # 贯穿中线的翼片直接做成整片
        R2 = [r * [-1, 1, 1] for r in R[:0:-1]] + R
        V, F = skin(R2)
        o = add_mesh(p["name"], V, F, mat(p, "LV_Carbon"), p.get("col", "Aero"))
    else:
        o = add_mesh(p["name"], V, F, mat(p, "LV_Carbon"), p.get("col", "Aero"), mirror=p.get("mirror", True))
    import bmesh
    b = bmesh.new()
    b.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    b.to_mesh(o.data)
    b.free()
    o.data.set_sharp_from_angle(angle=.7)
    act = p.get("active")                                         # {"pivot":[y,z], "deg":直道模式转角, "ctrl":"CTRL_RearWing"}
    if act:
        import bpy
        c = empty(act["ctrl"], (0, act["pivot"][0], act["pivot"][1]), "straight_mode")
        off = np.array([0, act["pivot"][0], act["pivot"][1]])
        set_verts(o.data, verts(o.data) - off)
        o.location = off
        bpy.context.view_layer.update()
        dr = o.driver_add("rotation_euler", 0).driver
        dr.type = "SCRIPTED"
        v = dr.variables.new()
        v.name = "m"
        v.targets[0].id, v.targets[0].data_path = c, '["straight_mode"]'
        dr.expression = "m*%.5f" % math.radians(act["deg"])
    return o


def plate(p, ctx):
    """板件：端板、导流板、底板、背板。

    plane "side"：outline 是 [[y,z],...]，厚度方向为 x；plane "top"：outline 是 [[y,x],...]，厚度方向为 z。
    offset：第三个方向的位置。可以是一个数，或 {"u":[[y,值],...], "v":[[z或x,值],...]} 两条曲线相加（做弧度和外翻）。
    """
    import bmesh
    import bpy
    need(p, "name", "outline")
    top = p.get("plane", "side") == "top"
    q = round_poly(p["outline"], p.get("round", 0))
    of = p.get("offset", 0.)
    fs = [pchip(*zip(*of[k])) if isinstance(of, dict) and of.get(k) else (lambda v: np.zeros(np.shape(v))) for k in ("u", "v")]
    base = of if not isinstance(of, dict) else of.get("base", 0.)
    b = bmesh.new()
    b.faces.new([b.verts.new((0, u, v)) for u, v in q])
    if isinstance(of, dict):                                      # 要弯的板先切成网格
        st = p.get("div", .02)
        for ax in (1, 2):
            c = q[:, ax - 1]
            for t in np.arange(c.min() + st, c.max(), st):
                no = [0, 0, 0]
                no[ax] = 1
                co = [0, 0, 0]
                co[ax] = t
                bmesh.ops.bisect_plane(b, geom=b.verts[:] + b.edges[:] + b.faces[:], plane_co=co, plane_no=no)
    for v in b.verts:
        u, w = v.co.y, v.co.z
        h = float(base + fs[0](u) + fs[1](w))
        v.co = (w, u, h) if top else (h, u, w)
    bmesh.ops.triangulate(b, faces=[f for f in b.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    me = bpy.data.meshes.new(p["name"])
    b.to_mesh(me)
    b.free()
    V = [v.co[:] for v in me.vertices]
    F = [f.vertices[:] for f in me.polygons]
    bpy.data.meshes.remove(me)
    t = p.get("thick", .004)
    o = add_mesh(p["name"], V, F, mat(p, "LV_Carbon"), p.get("col", "Aero"), mirror=p.get("mirror", True), solid=t, bevel=p.get("bevel", min(.0015, t * .35)))
    o.data.set_sharp_from_angle(angle=.6)
    return o


def frame(path, i, side):
    a, b = path[max(i - 1, 0)], path[min(i + 1, len(path) - 1)]
    t = (b - a) / max(np.linalg.norm(b - a), 1e-9)
    s = np.asarray(side, float)
    s = s - t * (s @ t)
    s /= max(np.linalg.norm(s), 1e-9)
    return t, s, np.cross(t, s)


def dense(path, n):
    P = np.asarray(path, float)
    if len(P) == 2:
        return P[0] + (P[1] - P[0]) * np.linspace(0, 1, n)[:, None]
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return pchip(L, P)(np.linspace(0, L[-1], n))


def ramp(v, n):
    """一个数，或沿长度均匀分布的一串数。"""
    v = np.atleast_1d(np.asarray(v, float))
    return np.full(n, v[0]) if len(v) == 1 else pchip(np.linspace(0, 1, len(v)), v)(np.linspace(0, 1, n))


def strut(p, ctx):
    """翼形截面的支柱：防滚架支柱、尾翼支架、前翼吊架、后视镜支架、悬挂臂。

    path 从一端到另一端；chord / thick 可沿长度变化；along 是弦的方向（默认车长方向）；root 两端根部加厚。
    """
    need(p, "name", "path", "chord", "thick")
    n = int(p.get("div", 60))
    P = dense(p["path"], n)
    c, t = ramp(p["chord"], n), ramp(p["thick"], n)
    r = p.get("root", [0, 0])
    a = airfoil(thick=1., camber=0., te=.10)
    a[:, 1] /= max(np.abs(a[:, 1]).max(), 1e-9) * 2
    R = []
    for i in range(n):
        u = i / (n - 1)
        e = r[0] * max(0, 1 - u / .12) ** 2.2 + r[1] * max(0, 1 - (1 - u) / .12) ** 2.2
        _, s, m = frame(P, i, p.get("along", [0, 1, 0]))
        if p.get("flat_ends", True):                              # 截面保持水平，两端能平贴在零件上
            s, m = np.array(p.get("along", [0, 1, 0]), float), None
            tt = frame(P, i, s)[0]
            h = np.cross([0, 0, 1.], s)
            m = h / np.linalg.norm(h) if abs(tt[2]) > .5 else np.cross(tt, s)
        R.append(P[i] + s * ((a[:, :1] - .5) * (c[i] + 2 * e)) + m * (a[:, 1:] * (t[i] + 2 * e)))
    V, F = skin(R)
    o = add_mesh(p["name"], V, F, mat(p, "Hoop_Carbon"), p.get("col", "Aero"), mirror=p.get("mirror", True))
    o.data.set_sharp_from_angle(angle=.8)
    return o


def loft(p, ctx):
    """放样体：后视镜壳、尾部碰撞结构、整流罩、摄像头。sections：[{at:[x,y,z], w, h, p}]，截面垂直于车长方向；p 是方圆度（2 圆，越大越方）。"""
    need(p, "name", "sections")
    S = p["sections"]
    n = int(p.get("div", 60))
    u = np.linspace(0, 1, len(S))
    f = pchip(u, [list(s["at"]) + [s["w"], s["h"], s.get("p", 2.4)] for s in S])
    t = np.linspace(0, 2 * math.pi, 49)[:-1]
    R = []
    for q in np.linspace(0, 1, n):
        x, y, z, w, h, e = f(q)
        R.append(np.stack([x + w / 2 * np.sign(np.cos(t)) * np.abs(np.cos(t)) ** (2 / e), np.full(48, y), z + h / 2 * np.sign(np.sin(t)) * np.abs(np.sin(t)) ** (2 / e)], 1))
    V, F = skin(R)
    return add_mesh(p["name"], V, F, mat(p), p.get("col", "Aero"), mirror=p.get("mirror", False))


def sweep(P, r, closed=False, m=12, flat=1.):
    P = np.asarray(P, float)
    n = len(P)
    r = ramp(r, n)
    R, prev = [], None
    for i in range(n):
        a, b = P[(i - 1) % n if closed else max(i - 1, 0)], P[(i + 1) % n if closed else min(i + 1, n - 1)]
        t = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        s = prev if prev is not None else (np.array([0, 0, 1.]) if abs(t[2]) < .9 else np.array([1., 0, 0]))
        s = s - t * (s @ t)
        s /= max(np.linalg.norm(s), 1e-9)
        prev, q = s, np.cross(t, s)
        A = np.linspace(0, 2 * math.pi, m + 1)[:-1]
        R.append(P[i] + r[i] * (np.cos(A)[:, None] * s + np.sin(A)[:, None] * q * flat))
    V = np.vstack(R)
    F = grid_faces(n - 1, m, wrap=True)
    if closed:
        F += [((n - 1) * m + j, (n - 1) * m + (j + 1) % m, (j + 1) % m, j) for j in range(m)]
    else:
        F += [tuple(range(m))[::-1], tuple(range((n - 1) * m, n * m))]
    return V, F


def tube(p, ctx):
    need(p, "name", "path", "r")
    V, F = sweep(dense(p["path"], int(p.get("div", 60))), p["r"])
    return add_mesh(p["name"], V, F, mat(p), p.get("col", "Aero"), mirror=p.get("mirror", True))


def cutter(name, V, F, target, both=True):
    import bmesh
    import bpy
    T = bpy.data.objects[target]
    V = np.asarray(V, float)
    if both:                                                      # 左右合成一个刀具，只做一次布尔，又快又稳
        n = len(V)
        V, F = np.vstack([V, V * [-1, 1, 1]]), list(F) + [tuple(n + i for i in f[::-1]) for f in F]
    o = add_mesh(name, V, F, "LV_Carbon", smooth=False)
    b = bmesh.new()
    b.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    b.to_mesh(o.data)
    b.free()
    o.hide_render = o.hide_viewport = True
    m = T.modifiers.new(name, "BOOLEAN")
    m.object, m.solver = o, "EXACT"


def project(loop, view, names, ctx, start=None):
    """把平面上的轮廓沿看图方向投到零件表面，返回三维点。没打到的点用相邻点补。"""
    from mathutils import Vector as V
    T = bvh(names)[0]
    out = []
    for a, b in loop:
        o, d = {"front": ((a, (start if start is not None else -2.), b), (0, 1, 0)), "side": ((2., a, b), (-1, 0, 0)), "top": ((b, a, 2.), (0, 0, -1))}[view]
        h = T.ray_cast(V(o), V(d))[0]
        out.append(None if h is None else np.array(h))
    ok = [i for i, q in enumerate(out) if q is not None]
    if len(ok) < .7 * len(out):
        raise F1Error("轮廓大部分没落在车身上（%d/%d），检查坐标" % (len(ok), len(out)))
    n = len(out)
    ax = {"front": (0, 2), "side": (1, 2), "top": (1, 0)}[view]
    for i in range(n):
        if out[i] is None:
            j = min(ok, key=lambda k: min(abs(k - i), n - abs(k - i)))
            q = out[j].copy()
            q[ax[0]], q[ax[1]] = loop[i]
            out[i] = q
    return np.array(out)


def inlet(p, ctx):
    """侧箱进气口。每家的形状都不一样，按照片描开口轮廓。

    view：从哪个方向看着描（"front" 用 [x,z]，"side" 用 [y,z]，"top" 用 [y,x]）；start：front 时从哪个 y 往后投，避开前轮和鼻锥。
    loop：开口轮廓；lip：唇边半径；depth：风道深度；path：风道走向（末端相对开口中心的偏移 [x,y,z]）；shrink：末端缩放；core：是否做散热芯。
    """
    need(p, "name", "loop")
    view = p.get("view", "front")
    q = round_poly(p["loop"], p.get("round", 3))
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.vstack([q, q[:1]]), axis=0), axis=1))]
    t = np.linspace(0, L[-1], 97)[:-1]
    q = np.stack([np.interp(t, L, np.r_[q[:, k], q[0, k]]) for k in (0, 1)], 1)
    P = project(q, view, ["Body_Skin"], ctx, p.get("start"))
    # 沿轮廓把投影深度稍微磨顺，唇边不会抖
    ax = {"front": 1, "side": 0, "top": 2}[view]
    d = P[:, ax]
    k = np.exp(-.5 * (np.arange(-6, 7) / 2.2) ** 2)
    P[:, ax] = np.convolve(np.r_[d[-6:], d, d[:6]], k / k.sum(), "valid")
    c = P.mean(0)
    dr = {"front": np.array([0, 1., 0]), "side": np.array([-1., 0, 0]), "top": np.array([0, 0, -1.])}[view]
    dep = p.get("depth", .28)
    end = c + (np.array(p["path"], float) if p.get("path") else dr * dep)
    h = P @ dr                                                    # 刀具前后两端做成平面：端面不平时布尔会失败或漏切
    cut = [P + dr * (h.min() - .03 - h)[:, None], P + dr * (h.max() + p.get("cut", .02) - h)[:, None]]
    V, F = skin(cut)
    cutter(p["name"] + "_Cutter", V, F, "Body_Skin", p.get("mirror", True))
    r = p.get("lip", .006)
    V, F = sweep(P, r, closed=True, m=14)
    add_mesh(p["name"] + "_Lip", V, F, mat({"name": p["name"], "mat": p.get("lip_mat", "LV_Black")}), mirror=p.get("mirror", True))
    sh, R = p.get("shrink", .75), []
    for u in np.linspace(0, 1, 26):
        e = float(ease(u))
        R.append(c + (end - c) * u + (P - c) * (1 - (1 - sh) * e) * np.where(np.abs(dr) > .5, 1 - e, 1) + dr * .001)
    V, F = skin(R, caps=False)
    o = add_mesh(p["name"] + "_Duct", V, F, mat({"name": p["name"], "mat": p.get("duct_mat", "LV_Carbon")}), "Internals", mirror=p.get("mirror", True), solid=.002)
    o["f1_axis"] = [float(v) for v in (*(c - dr * .05), *end)]     # 检查 C4 沿这条线看进气口有没有真的打通
    if p.get("core", True):                                       # 散热芯：竖直翅片 + 横管
        E = R[-1]
        lo, hi = E.min(0), E.max(0)
        V, F = [], []
        n = max(6, int((hi[0] - lo[0]) / .004))
        for i in range(n):
            x = lo[0] + (hi[0] - lo[0]) * (i + .5) / n
            k = len(V)
            V += [(x + a, lo[1] + b - .004, z) for a in (-.0003, .0003) for b in (0, .012) for z in (lo[2], hi[2])]
            F += [(k, k + 1, k + 3, k + 2), (k + 4, k + 6, k + 7, k + 5), (k, k + 4, k + 5, k + 1), (k + 2, k + 3, k + 7, k + 6)]
        add_mesh(p["name"] + "_Core_Fins", V, F, "Ck_Core", "Internals", mirror=p.get("mirror", True), smooth=False)
        k = [tuple(v) for v in (E + dr * .012)]
        add_mesh(p["name"] + "_Core_Back", k, [tuple(range(len(k)))], "Gill_Dark", "Internals", mirror=p.get("mirror", True), smooth=False)
    return o


def cockpit(p, ctx):
    """座舱口。outline：俯视半边轮廓 [[y,x],...]，从前端中线走到后端中线。"""
    need(p, "outline")
    h = np.array(p["outline"], float)
    full = np.vstack([h, (h * [1, -1])[::-1][1:-1]])
    q = round_poly(full, p.get("round", 3))
    z0, z1 = p.get("z", [.36, .95])
    V, F = skin([np.stack([q[:, 1], q[:, 0], np.full(len(q), z)], 1) for z in (z0, z1)])
    P = project(q, "top", ["Body_Skin"], ctx)
    cutter("Cavity_Cutter", V, F, "Body_Skin", both=False)
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.vstack([P, P[:1]]), axis=0), axis=1))]
    t = np.linspace(0, L[-1], 161)[:-1]
    P = np.stack([np.interp(t, L, np.r_[P[:, k], P[0, k]]) for k in range(3)], 1)
    V, F = sweep(P, p.get("trim", .007), closed=True, m=14)
    return add_mesh("Cockpit_Trim", V, F, mat({"mat": p.get("trim_mat", "Ck_Rubber")}), "Cockpit")


def on_hull(ctx, path, step=.006):
    s = ctx["surface"]
    P = dense([[a[0], a[1], 0] for a in path], max(8, int(sum(math.dist(a, b) for a, b in zip(path[:-1], path[1:])) / step)))
    return [s.at(y, z) for y, z, _ in P]


def seam(p, ctx):
    """贴在车身上的分缝。path：[[y,z],...]。"""
    need(p, "name", "path")
    Q = on_hull(ctx, p["path"])
    V, w = [], p.get("width", .0014) / 2
    for i, (q, n) in enumerate(Q):
        t = Q[min(i + 1, len(Q) - 1)][0] - Q[max(i - 1, 0)][0]
        s = np.cross(t, n)
        s /= max(np.linalg.norm(s), 1e-9)
        V += [q + s * w + n * .0004, q - s * w + n * .0004]
    return add_mesh(p["name"], V, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(Q) - 1)], mat(p, "Void"), mirror=p.get("mirror", True))


def bolts(p, ctx):
    """沿一条线均匀排快拆螺钉。path：[[y,z],...]，spacing 间距，size 半径；或者用 at：[[y,z],...] 一颗一颗指定。"""
    need(p, "name")
    s = ctx["surface"]
    P = p.get("path") or [[0, 0], [1, 0]]
    L = sum(math.dist(a, b) for a, b in zip(P[:-1], P[1:]))
    n = max(2, int(p.get("count") or round(L / p.get("spacing", .12)) + 1))
    r = p.get("size", .0045)
    V, F = [], []
    A = np.linspace(0, 2 * math.pi, 25)[:-1]
    hexa = .42 + .10 * np.cos(6 * A)                              # 梅花孔
    for y, z, _ in [[*a, 0] for a in p["at"]] if p.get("at") else dense([[a[0], a[1], 0] for a in P], n):
        q, m = s.at(y, z)
        a = np.cross(m, [0, 0, 1.])
        a /= max(np.linalg.norm(a), 1e-9)
        b = np.cross(m, a)
        k = len(V)
        for rr, h in ((np.full(24, 1.), -.0006), (np.full(24, 1.), .0005), (np.full(24, .9), .0009), (hexa, .0009), (hexa * .9, -.0010)):
            V += [q + (a * np.cos(t) + b * np.sin(t)) * r * w + m * h for t, w in zip(A, rr)]
        F += [tuple(k + i for i in f) for f in grid_faces(4, 24, wrap=True)] + [tuple(range(k + 96, k + 120))]
    return add_mesh(p["name"], V, F, mat(p, "Fst_Ti"), mirror=p.get("mirror", True))


def flat(q, st):
    """把 [[u,v],...] 轮廓切成边长约 st 的网格，返回 (点, 面)，好贴到曲面上。"""
    import bmesh
    b = bmesh.new()
    b.faces.new([b.verts.new((u, v, 0)) for u, v in q])
    for ax in (0, 1):
        for t in np.arange(q[:, ax].min() + st, q[:, ax].max(), st):
            co, no = [0, 0, 0], [0, 0, 0]
            co[ax], no[ax] = t, 1
            bmesh.ops.bisect_plane(b, geom=b.verts[:] + b.edges[:] + b.faces[:], plane_co=co, plane_no=no)
    b.verts.index_update()
    V, F = [v.co[:2] for v in b.verts], [tuple(v.index for v in f.verts) for f in b.faces]
    b.free()
    return V, F


def patch(p, ctx):
    """贴着车身的面片：检修盖、遮板、碳纤维补片、暗槽。outline：[[y,z],...] 或 circle：[y, z, 半径]；lift 高出车身多少；edge：是否描一圈分缝。"""
    need(p, "name")
    if p.get("circle"):
        y, z, r = p["circle"]
        q = np.array([[y + r * math.cos(a), z + r * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 41)[:-1]])
    else:
        need(p, "outline")
        q = round_poly(p["outline"], p.get("round", 0))
    s, h = ctx["surface"], p.get("lift", .0006)
    V, F = flat(np.array(q, float), p.get("div", .008))
    P = [np.add(*[np.array(k) * w for k, w in zip(s.at(y, z), (1, h))]) for y, z in V]
    if p.get("edge"):
        seam({"name": p["name"] + "_Edge", "path": [list(map(float, k)) for k in np.vstack([q, q[:1]])], "width": p.get("edge_width", .0016), "mirror": p.get("mirror", True)}, ctx)
    if p.get("fill", True):
        return add_mesh(p["name"], P, F, mat(p, "LV_Carbon"), mirror=p.get("mirror", True))


def pocket(name, loops, ctx, depth, both=True):
    """在车身上真的切出浅坑：loops 是一组 [[y,z],...] 轮廓，全部并成一个刀具只做一次布尔。返回 [(轮廓上的点, 平均外法线)]。"""
    s, V, F, out = ctx["surface"], [], [], []
    for q in loops:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([q, q[:1]]), axis=0).T))]   # 沿轮廓加密，刀口才贴着曲面走
        t = np.linspace(0, d[-1], max(48, int(d[-1] / .004)) + 1)[:-1]
        q = np.stack([np.interp(t, d, np.r_[q[:, k], q[0, k]]) for k in (0, 1)], 1)
        P, N = [np.array(a) for a in zip(*[s.at(y, z) for y, z in q])]
        n = N.mean(0) / np.linalg.norm(N.mean(0))
        h = (P @ n)[:, None]                                      # 刀具两端做成平面，否则布尔会失败或占光内存
        v, f = skin([P + n * (h.max() + .02 - h), P + n * (h.min() - depth - h)])
        F += [tuple(len(V) + k for k in g) for g in f]
        V += [tuple(k) for k in v]
        out.append((P, n))
    cutter(name + "_Cutter", V, F, "Body_Skin", both)
    W, G = [], []
    for P, n in out:                                              # 坑壁和坑底：深色内衬，比刀口缩进 0.3 毫米
        c = P.mean(0)
        P = c + (P - c) * (1 - .0003 / max(1e-6, np.linalg.norm(P - c, axis=1).min()))
        v, f = skin([P - n * .0004, P - n * (depth - .0006)], caps=False)
        G += [tuple(len(W) + k for k in g) for g in f] + [tuple(len(W) + len(P) + k for k in range(len(P)))]
        W += [tuple(k) for k in v]
    add_mesh(name + "_Pocket", W, G, "Gill_Dark", mirror=both, smooth=False)
    return out


def vents(p, ctx):
    """一排散热百叶：车身上切出真开口，里面一片压一片的宽叶片，每片从前缘的深处升到后缘和车身齐平。

    quad：开口四角 [前下, 前上, 后上, 后下]，每个是 [y,z]；count 片数；depth 坑深；gap 每片后缘露出的缝。"""
    need(p, "name", "quad", "count")
    A, B, C, D = [np.array(k, float) for k in p["quad"]]
    s, n, dp = ctx["surface"], int(p["count"]), p.get("depth", .022)
    (P, m), = pocket(p["name"], [np.array([A, B, C, D])], ctx, dp, p.get("mirror", True))
    V, F, gap = [], [], p.get("gap", .0045) / max(1e-6, np.linalg.norm(D - A))

    def at(u, v):
        return s.at(*((A * (1 - u) + D * u) * (1 - v) + (B * (1 - u) + C * u) * v))[0]
    for i in range(n):
        a, b = (i - .28) / n, (i + 1) / n - (gap if i < n - 1 else .004)
        k = len(V)
        for g in range(13):
            t = g / 12
            u = a + (b - a) * t
            for h in range(13):
                V.append(at(max(u, .004), .012 + .976 * h / 12) - m * (dp * .72 * (1 - float(ease(min(1, t * 1.05)))) - .0002 + (dp * .15 if u < .004 else 0)))
        F += [tuple(k + j for j in q) for q in grid_faces(12, 12)]
    return add_mesh(p["name"] + "_Blade", V, F, mat(p, "LV_Carbon_Satin"), mirror=p.get("mirror", True), solid=.0016, bevel=.0004)


def exitduct(p, ctx):
    """嵌进车身的出气口：前缘是车身边，里面一块斜坡从深处往后升到齐平。outline：[[y,z],...]；depth 前缘处的深度；mat 斜坡材质。"""
    need(p, "name", "outline")
    q, dp = round_poly(p["outline"], p.get("round", 2)), p.get("depth", .03)
    s = ctx["surface"]
    (P, m), = pocket(p["name"], [np.array(q)], ctx, dp, p.get("mirror", True))
    V, F = flat(np.array(q, float), .005)
    y0, y1 = q[:, 0].min(), q[:, 0].max()
    c = q.mean(0)
    X = []
    for y, z in V:
        t = float(np.clip((y - y0) / (y1 - y0), 0, 1))
        yy, zz = c + (np.array([y, z]) - c) * .993
        X.append(np.array(s.at(yy, zz)[0]) - m * (dp * .93 * (1 - math.sin(t * math.pi / 2) ** p.get("power", 1.0)) + .0002))
    return add_mesh(p["name"] + "_Ramp", X, F, mat(p, "LV_Carbon_Satin"), mirror=p.get("mirror", True), solid=.0015)


def lathe(p, ctx):
    """绕横轴转一圈的零件：轮盖、轮圈色环、轮心圈。center：[y, z] 轮心；profile：[[x, 半径],...]；slots：{"count","r":[内,外],"width","skew"} 盖面开槽；
    parent：跟着谁转，写 "Spin_Rear_{side}"（{side} 自动换成 R / L，R 在 x>0 一侧）。"""
    import bpy
    need(p, "name", "center", "profile")
    P, n = np.array(p["profile"], float), p.get("seg", 96)
    cy, cz = p["center"]
    fx = pchip(*zip(*sorted((float(r), float(x)) for x, r in P))) if p.get("slots") else None
    for sg, sd in ((1, "R"), (-1, "L")):
        A = np.linspace(0, 2 * math.pi, n + 1)[:-1]
        V = [(sg * x, cy + r * math.cos(a), cz + r * math.sin(a)) for x, r in P for a in A]
        obs = [add_mesh("%s_%s" % (p["name"], sd), V, grid_faces(len(P) - 1, n, wrap=True), mat(p, "LV_Black"), p.get("col", "Wheels") if p.get("col", "Wheels") in bpy.data.collections else "Aero", solid=p.get("thick"))]
        q = p.get("slots")
        if q:
            V, F = [], []
            for i in range(q["count"]):
                a0 = 2 * math.pi * i / q["count"]
                k = len(V)
                for b in range(9):
                    r = q["r"][0] + (q["r"][1] - q["r"][0]) * b / 8
                    for t in (-1, 1):
                        a = a0 + q.get("skew", 0) * b / 8 + t * q.get("width", .006) / 2 / r
                        V.append((sg * (float(fx(r)) + .0008), cy + r * math.cos(a), cz + r * math.sin(a)))
                F += [tuple(k + j for j in g) for g in grid_faces(8, 1)]
            obs.append(add_mesh("%s_Slots_%s" % (p["name"], sd), V, F, "Void", smooth=False))
        pa = p.get("parent")
        if pa:
            pa = bpy.data.objects.get(pa.replace("{side}", sd))
            if pa is None:
                raise F1Error("零件 %s 的 parent 不存在" % p["name"])
            for o in obs:
                o.parent, o.matrix_parent_inverse = pa, pa.matrix_world.inverted()


def studs(p, ctx):
    """指定位置的螺钉头。at：[[x,y,z],...]；axis：朝向 "x" / "y" / "z" 或向量；size 半径；tall 高度。"""
    need(p, "name", "at")
    ax = {"x": (1, 0, 0), "y": (0, -1, 0), "z": (0, 0, 1)}.get(p.get("axis", "x"), p.get("axis", "x"))
    m = np.array(ax, float) / np.linalg.norm(ax)
    a = np.cross(m, [0, 0, 1.] if abs(m[2]) < .9 else [1., 0, 0])
    a /= np.linalg.norm(a)
    b, r, h = np.cross(m, a), p.get("size", .004), p.get("tall", .0015)
    T = np.linspace(0, 2 * math.pi, 25)[:-1]
    hexa = .45 + .08 * np.cos(6 * T)
    V, F = [], []
    for q in np.array(p["at"], float):
        k = len(V)
        for rr, z in ((T * 0 + 1, -.001), (T * 0 + 1, h * .7), (T * 0 + .88, h), (hexa, h), (hexa * .9, h - .0012)):
            V += [q + (a * np.cos(t) + b * np.sin(t)) * r * w + m * z for t, w in zip(T, rr)]
        F += [tuple(k + i for i in f) for f in grid_faces(4, 24, wrap=True)] + [tuple(range(k + 96, k + 120))]
    return add_mesh(p["name"], V, F, mat(p, "Fst_Ti"), mirror=p.get("mirror", True))


def airbox(p, ctx):
    """进气箱。mouth：{"y": 唇口位置, "lean": 顶部比底部靠后多少, "pts": [[x,z],...]}，半边轮廓从底部中线到顶部中线；
    mid：可选的中间截面 [{"y","pts"}]；chin_z：后端底面高度；lip_mat：唇口颜色。后端自动接到发动机盖前口。"""
    from .shell import curve, resample
    s = ctx["surface"]
    need(p, "mouth")
    m = p["mouth"]
    ye = s.cover_y - .0012
    c = s.C1[0][:, [0, 2]][::-1]                                  # 分缝 → 顶
    chin = p.get("chin_z", float(c[0, 1]) + .004)
    a = c[c[:, 1] > chin]
    rear = np.vstack([[[0, chin], [a[0, 0] * .5, chin]], a])
    N = 49

    def ring(h, y, lean=0., k=1., org=None):
        g = resample(h, N)
        q = np.vstack([g, (g * [-1, 1])[::-1][1:-1]])              # 96 点闭合
        zc = (q[:, 1].min() + q[:, 1].max()) / 2
        q2 = np.stack([q[:, 0] * k, zc + (q[:, 1] - zc) * k], 1)
        t = (q[:, 1] - q[:, 1].min()) / max(np.ptp(q[:, 1]), 1e-9)
        return np.stack([q2[:, 0], y + lean * t, q2[:, 1]], 1)
    h0 = curve(m["pts"], 300, .004)
    S = [(m["y"] + .006, h0, m.get("lean", .02))] + [(g["y"], curve(g["pts"], 300, .004), g.get("lean", 0.)) for g in p.get("mid", [])] + [(ye, rear, 0.)]
    ys = np.array([v[0] for v in S])
    G = pchip(ys, np.array([np.r_[resample(v[1], N).ravel(), v[2]] for v in S]))
    T = [ring(h0, m["y"] + d, m.get("lean", .02), k) for k, d in ((.84, .16), (.90, .07), (.935, .016), (.955, .003), (.975, -.0014), (.993, .0006), (1., .006))]
    for y in np.linspace(ys[0], ye, 50)[1:]:
        g = G(y)
        T.append(ring(g[:-1].reshape(N, 2), y, g[-1]))
    V, F = skin(T, caps=False)
    import bpy
    o = add_mesh("Airbox", V, F, "LV_Black")
    o.data.materials.append(bpy.data.materials[mat({"mat": p.get("lip_mat", "LV_Teal")})])
    o.data.materials.append(bpy.data.materials["Gill_Dark"])
    for f in o.data.polygons:
        f.material_index = 2 if f.index < 96 else 1 if f.index < 96 * 4 else 0
    import bmesh
    b = bmesh.new()
    b.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    b.to_mesh(o.data)
    b.free()
    R = [T[0]] + [np.stack([T[0][:, 0] * k, T[0][:, 1] + d, T[0][:, 2].mean() + (T[0][:, 2] - T[0][:, 2].mean()) * k], 1) for k, d in ((.95, .1), (.9, .25))]
    V, F = skin(R[::-1])
    add_mesh("Airbox_Throat", V, F, "Gill_Dark", "Internals")
    return o


KIND = {f.__name__: f for f in (wing, plate, strut, loft, tube, inlet, cockpit, seam, bolts, airbox, patch, vents, exitduct, lathe, studs)}


def run(items, ctx):
    for p in items or []:
        f = KIND.get(p.get("type"))
        if f is None:
            raise F1Error("parts.json 里不认识的类型：%s（可用：%s）" % (p.get("type"), "、".join(KIND)))
        try:
            f(p, ctx)
        except F1Error:
            raise
        except Exception as e:
            raise F1Error("零件 %s（%s）建不出来：%s" % (p.get("name", ""), p.get("type"), e))
    if items:
        print("专用零件：%d 个" % len(items))


def seat(ctx):
    """把通用件放到这台车上：天线、皮托管贴住鼻锥，摄像架贴住进气箱，Halo 后脚贴住车身。"""
    import bpy
    from mathutils import Vector as V
    O, s = bpy.data.objects, ctx["surface"]
    T = bvh([n for n in ("Nose_Cone", "Body_Skin", "Airbox", "Engine_Cover") if n in O])[0]

    def shift(pre, d):
        for o in O:
            if o.name.startswith(pre) and o.parent is None:
                o.location = o.location + V(d)
    for pre in ("Antenna_", "Pitot_", "Cam_"):
        obs = [o for o in O if o.name.startswith(pre) and o.type == "MESH"]
        if not obs:
            continue
        A = np.vstack([to_world(o.matrix_world, verts(o.data)) for o in obs])
        lo = A[A[:, 2] < A[:, 2].min() + .012]
        x, y = float(lo[:, 0].mean()), float(lo[:, 1].mean())
        at = ctx["car"].get("place", pre.strip("_").lower())       # 可在 car.json 里指定 [x, y]
        dx, dy = (at[0] - x, at[1] - y) if at else (0, 0)
        h = T.ray_cast(V((x + dx, y + dy, 2)), V((0, 0, -1)))[0]
        if h is not None:
            shift(pre, (dx, dy, h.z - float(lo[:, 2].min()) - .003))
    o = O.get("Halo_Hoop")
    if o:
        A = to_world(o.matrix_world, verts(o.data))
        R = ctx["groups"]["fit_ref"]                              # 通用 Halo 原来落在多高的车身上，差多少就移多少

        def deck(x, y):
            i = int(np.argmin(np.abs(s.r1 - y)))
            q = s.H1[i, 60:s.nb]
            return float(np.interp(-x, -q[:, 0], q[:, 1]))
        d = np.array([0, 0, deck(*R["rear"][:2]) - R["rear"][2]])
        dz = deck(*R["front"][:2]) - R["front"][2]
        k = ease((A[:, 1] - 1.25) / .55)[:, None]
        kf = (1 - ease((A[:, 1] - .86) / .22))[:, None]
        set_verts(own(o), to_local(o.matrix_world, A + d * k + np.array([0, 0, dz]) * kf))
        print("Halo 落脚：后脚 %+.0f mm，前柱 %+.0f mm" % (d[2] * 1000, dz * 1000))
    if "Airbox" in O:                                             # 进气箱两侧的红色挂环
        T = bvh(["Airbox"])[0]
        for sg in (1, -1):                                        # 每侧的环、扣、底座作为一组一起移
            grp = []
            for o in O:
                if o.type == "MESH" and o.name.startswith("Safety_Pull") and o.parent is None and len(o.data.vertices):
                    c = to_world(o.matrix_world, verts(o.data)).mean(0)
                    if c[0] * sg > .11 and c[1] > 1.86 and c[2] > .76:
                        grp.append((o, c))
            h = [T.ray_cast(V((sg * .6, c[1], c[2])), V((-sg, 0, 0)))[0] for _, c in grp]
            h = [q.x for q in h if q is not None]
            for o, _ in grp if h else []:
                o.location.x += float(np.mean(h)) - sg * ctx["groups"]["fit_ref"]["pull_x"]
