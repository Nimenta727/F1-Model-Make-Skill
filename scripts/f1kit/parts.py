"""部件：整组移动/缩放、进气口、散热叶片、删减、换色、轮胎。"""
import math

import numpy as np

from .common import F1Error, add_mesh, color, grid_faces, match, own, set_verts, to_local, to_world, verts
from .mathx import axis_map, ease, pchip


def remap(groups, spec):
    """按组改尺寸。spec = {组名: {"x": [[旧,新],...], "y": ..., "z": ...}}；x 按到中线的距离算，左右对称。"""
    import bpy
    for name, sp in (spec or {}).items():
        pats = groups["parts"].get(name) or sp.get("match")
        if not pats:
            raise F1Error("没有这个部件组：%s（可用：%s）" % (name, ", ".join(groups["parts"])))
        f = [axis_map(sp.get(k)) for k in "xyz"]

        def g(p):
            q = np.array(p, float)
            if f[0]:
                q[:, 0] = np.sign(p[:, 0]) * np.where(np.abs(p[:, 0]) < 1e-6, 0, f[0](np.abs(p[:, 0])))
            for a in (1, 2):
                if f[a]:
                    q[:, a] = f[a](p[:, a])
            return q
        obs = [o for o in bpy.data.objects if match(o.name, pats)]
        if not obs:
            raise F1Error("部件组 %s 里没有找到零件" % name)
        depth = lambda o: 0 if o.parent is None else 1 + depth(o.parent)
        bpy.context.view_layer.update()
        W = {o: (o.matrix_world.copy(), to_world(o.matrix_world, verts(o.data)) if o.type == "MESH" else None) for o in obs}
        for o in sorted(obs, key=depth):
            M, v = W[o]
            N = M.copy()
            t = np.array(M.translation)[None]
            if o.type != "MESH" or np.abs(t).max() > 1e-6:       # 有自己的转轴，转轴一起移
                N.translation = g(t)[0]
                o.matrix_world = N
                bpy.context.view_layer.update()
            if v is not None:
                set_verts(own(o), to_local(N, g(v)))
        print("部件组 %s：%d 个零件" % (name, len(obs)))


def wheelbase(new, groups, base=3.4, cut=2.75):
    """改轴距：后轴总成整体平移。返回要交给车身的 y 映射。"""
    import bpy
    d = float(new) - base
    if abs(d) < 5e-4:
        return []
    if abs(d) > .25:
        raise F1Error("轴距 %.3f m 和参考车差得太多，请核对" % new)
    bpy.context.view_layer.update()
    n = 0
    for o in bpy.data.objects:
        if o.parent or match(o.name, groups["follow_body"]) or o.name in ("Body_Skin", "Engine_Cover") or match(o.name, groups["studio"]):
            continue
        c = to_world(o.matrix_world, verts(o.data))[:, 1].mean() if o.type == "MESH" and len(o.data.vertices) else o.matrix_world.translation.y
        if c > cut:
            o.location.y += d
            n += 1
    print("轴距 %+.0f mm：%d 个后部零件平移" % (d * 1000, n))
    return [[2.30, 2.30], [base, base + d]]


def airbox(sp, surf):
    """进气口：给出新的口部尺寸，往后渐变到（可能已改形的）发动机盖前口。口内支柱、T 形架、挂环一起走。"""
    import bpy
    O = bpy.data.objects
    names = [o for o in O if o.type == "MESH" and match(o.name, ["Airbox*", "Cam_*", "Safety_Pull*", "Roll_Hoop*"])]
    c0, c1 = surf.C0[0], surf.C1[0]
    old = dict(half_width=.1245, z_bottom=.795, z_top=.985, y=1.80)
    new = dict(old, **(sp or {}))
    rear0 = (np.interp(.87, c0[::-1, 2], c0[::-1, 0]), c0[0, 2])
    rear1 = (np.interp(.87 + (c1[0, 2] - c0[0, 2]) / 2, c1[::-1, 2], c1[::-1, 0]), c1[0, 2])
    if new == old and np.allclose(rear0, rear1):
        return
    zb0 = .795

    def g(p):
        k = ease((p[:, 1] - 1.83) / .20)
        sx = (new["half_width"] / old["half_width"]) * (1 - k) + rear1[0] / rear0[0] * k
        zt = (new["z_top"] - old["z_top"]) * (1 - k) + (rear1[1] - rear0[1]) * k
        zb = (new["z_bottom"] - old["z_bottom"]) * (1 - k)
        t = np.clip((p[:, 2] - zb0) / (old["z_top"] - zb0), 0, 1)
        low = ease((p[:, 2] - .705) / (zb0 - .705))                # 支柱落在车身上的一端不动
        q = p.copy()
        q[:, 0] *= 1 + (sx - 1) * low
        q[:, 2] += (zb * (1 - t) + zt * t) * low
        q[:, 1] += (new["y"] - old["y"]) * (1 - k) * low
        return q
    for o in names:
        set_verts(own(o), to_local(o.matrix_world, g(to_world(o.matrix_world, verts(o.data)))))
    print("进气口：", new)


def fin(sp, surf):
    """背鳍：上缘按给定的点，根部始终贴着（改形后的）发动机盖脊线。sp：top [[y,z],...]，rear_bottom_y。"""
    import bpy
    if not sp and "Dorsal_Fin_New" not in bpy.data.objects:       # 这台车没有背鳍
        return
    if not sp and not surf.changed:
        return
    sp = sp or {}
    top = sp.get("top") or [[2.20, .988], [2.32, .964], [2.45, .934], [2.65, .890], [2.85, .853], [3.00, .835], [3.035, .831]]
    t = pchip([a[0] for a in top], [a[1] for a in top])
    y0, y1 = sp.get("start", top[0][0] + .015), top[-1][0]
    yb = sp.get("rear_bottom_y", y1 + .052)
    root = lambda y: float(np.interp(y, surf.C1[:, 0, 1], surf.C1[:, 0, 2])) - .004

    def f(u, v):
        y = y0 + (y1 + (yb - y1) * (1 - v) ** 1.15 - y0) * u
        a = root(y)
        b = max(float(t(min(y, y1))), a + .0005)
        g = .0052 * (1 - .55 * v) * min(1, .25 + 8 * min(u, 1 - u)) + .0135 * max(0, 1 - v / .15) ** 2.6 * min(1, 5 * u) * (1 - .35 * u)
        return np.array([g, y, a + (b - a) * v])
    mats = ["LV_Black", "LV_Black"]
    n = 480 if len(top) > 8 else 120                              # 上缘有台阶（锯齿）时加密，台阶才立得起来
    add_mesh("Dorsal_Fin_New", [f(i / n, j / 40) for i in range(n + 1) for j in range(41)], grid_faces(n, 40), mats[0], mirror=True)
    E = [f(i / n, 1) for i in range(3, n + 1)] + [f(1, 1 - i / 40) for i in range(1, 41)]
    V = []
    for i, e in enumerate(E):                                     # 边缘细圆条
        d = E[min(i + 1, len(E) - 1)] - E[max(i - 1, 0)]
        d[0] = 0
        d = d / np.linalg.norm(d)
        n = np.array([0, -d[2], d[1]])
        V += [np.array([.004 * math.cos(a), e[1], e[2]]) + n * .003 * math.sin(a) for a in np.linspace(0, 2 * math.pi, 13)[:-1]]
    F = grid_faces(len(E) - 1, 12, wrap=True) + [tuple(range(12)), tuple(range(len(V) - 12, len(V)))]
    add_mesh("Dorsal_Fin_Edge", V, F, mats[1])


def join_cutters(o, keep=("Cavity_Cutter",)):
    """进气口、百叶、出气口的刀具并成一个，只切一次。一刀接一刀切，前一刀留下的碎边会让后一刀失败。"""
    import bpy
    from .common import add_mesh
    M = [m for m in o.modifiers if m.type == "BOOLEAN" and m.object and m.name not in keep]
    if len(M) < 2:
        return
    V, F = [], []
    for m in M:
        c, k = m.object, len(V)
        V += [tuple(c.matrix_world @ v.co) for v in c.data.vertices]
        F += [tuple(k + i for i in f.vertices) for f in c.data.polygons]
        o.modifiers.remove(m)
        bpy.data.objects.remove(c)
    c = add_mesh("Openings_Cutter", V, F, "LV_Carbon", smooth=False)
    c.hide_render = c.hide_viewport = True
    m = o.modifiers.new("Openings", "BOOLEAN")
    m.object, m.solver = c, "EXACT"


def solid(o):
    """布尔开孔有时会把整块车身算没。逐个检查，坏了就换算法；都不行就报错，不让坏结果存下来。"""
    import bpy

    def good():
        o.update_tag()
        bpy.context.view_layer.update()
        a, b = verts(o.data), verts(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data)
        return len(b) > .7 * len(a) and np.isfinite(b).all() and (np.abs(np.ptp(b, axis=0)[[0, 2]] - np.ptp(a, axis=0)[[0, 2]]) < .03).all()
    B = [m for m in o.modifiers if m.type == "BOOLEAN"]
    if good():
        return
    for m in B:
        m.show_viewport = False
    for m in B:
        m.show_viewport = True
        m.solver = "EXACT"
        for dy, dz in ((0, 0), (.0004, .0003), (-.0007, .0005), (.0011, -.0006), (-.0015, -.0009), (.0019, .0013), (.0006, -.0017)):   # 先把刀具挪一两毫米再试；不开“自相交”，会占光内存
            m.object.location.y, m.object.location.z = dy, dz
            if good():
                break
        else:
            raise F1Error("在 %s 上开孔失败：%s。检查叶片位置有没有超出车身，或曲面有没有折叠" % (o.name, m.name))


def shingle(body, surf, T, B, n, H, bulge):
    """把车身面板一片片抬成瓦片：从前一道缝到这一道缝，高度由 0 慢慢升到 H，过缝就落回去。"""
    A = verts(body.data)
    lo, hi = min(T[:, 1].min(), B[:, 1].min()), max(T[:, 1].max(), B[:, 1].max())
    pitch = (T[1, 0] - T[0, 0]) / (n - 1)
    s = np.abs(A[:, 0]) > .06
    s &= (A[:, 1] > T[0, 0] - 1.6 * pitch) & (A[:, 1] < max(T[1, 0], B[1, 0]) + .1) & (A[:, 2] > lo - .05) & (A[:, 2] < hi + .05)
    D = np.zeros_like(A)
    for i in np.nonzero(s)[0]:
        x, y, z = A[i]
        p, q = surf.at(y, z)
        if abs(p[0] - abs(x)) > .02:                             # 只动外表面
            continue
        k = []
        for j in range(n):                                       # 这个高度上每道缝的 y
            t = j / (n - 1)
            a, b = T[0] * (1 - t) + T[1] * t, B[0] * (1 - t) + B[1] * t
            u = float(np.clip((z - a[1]) / (b[1] - a[1]), 0, 1))
            k.append(a[0] * (1 - u) + b[0] * u + bulge * float(ease(u / .3) * (1 - ease((u - .3) / .62))))
        k = np.array([k[0] - pitch] + k)
        j = int(np.searchsorted(k, y))
        if j == 0 or j > n:
            continue
        r = (y - k[j - 1]) / (k[j] - k[j - 1])
        t = (j - 1) / max(n - 1, 1)
        za, zb = T[0, 1] * (1 - t) + T[1, 1] * t, B[0, 1] * (1 - t) + B[1, 1] * t
        u = (za - z) / (za - zb)
        e = float(ease(np.clip(u / .16, 0, 1)) * ease(np.clip((1 - u) / .30, 0, 1)))
        D[i] = q * [np.sign(x), 1, 1] * H * e * r ** 1.4
    set_verts(own(body), A + D)


def louvres(sp, surf, tag="Rear"):
    """在侧箱上重做一组散热叶片：先开真槽，再立叶片。

    sp：count 片数；top / bottom：首末两片上端、下端的 [y, z]；height 叶高；bulge 中段往后鼓多少；
    lean 叶片外缘往后倒多少；slot 开槽占叶片长度的 [起, 止]；style: "blade" 立式 | "shingle" 瓦片式 | "none" 只删除不重做。
    瓦片式：每片是一整块车身面板，后缘翘起 height，后面一道窄缝（gap 宽）；车漆和标志跟着面板走，不另做叶片。
    """
    import bpy
    O = bpy.data.objects
    body = O["Body_Skin"]
    for o in [o for o in O if match(o.name, ["Gill_*"] if tag == "Rear" else ["Vent_%s_*" % tag]) and not (tag == "Rear" and "Cutter_Front" in o.name)]:
        O.remove(o)
    for sd in "RL":
        m = body.modifiers.get("Vent_%s_%s" % (tag, sd))
        if m:
            body.modifiers.remove(m)
    if sp.get("style") == "none":
        return
    n = int(sp["count"])
    if n < 2:
        raise F1Error("散热叶片至少 2 片")
    T, B = np.array(sp["top"], float), np.array(sp["bottom"], float)
    H, bulge, lean = sp.get("height", .036), sp.get("bulge", .03), sp.get("lean", .03)
    s0, s1 = sp.get("slot", [.08, .68])
    pitch = abs(T[1, 0] - T[0, 0]) / (n - 1)
    w = max(.006, pitch - .0195)
    if sp.get("style") == "shingle":
        w = sp.get("gap", .014)
        shingle(body, surf, T, B, n, H, bulge)

    def path(i, u):
        t = i / (n - 1)
        a, b = T[0] * (1 - t) + T[1] * t, B[0] * (1 - t) + B[1] * t
        return a[0] * (1 - u) + b[0] * u + bulge * float(ease(u / .3) * (1 - ease((u - .3) / .62))), a[1] * (1 - u) + b[1] * u
    nu, nv = 60, 10
    cut_v, cut_f = [], []
    for i in range(n):
        V = []
        if sp.get("style") == "shingle":
            nu = 0
        for a in range(nu + 1 if nu else 0):
            u = a / nu
            y, z = path(i, u)
            p, nn = surf.at(y, min(z, surf.seam_z(y) - .004))
            h = H * min(1, float(ease(u * 5 + .06))) * (1 - .975 * float(ease((u - .55) / .45)))
            for b in range(nv + 1):
                v = b / nv
                V.append(p + nn * (h * math.sin(v * math.pi / 2) ** 1.1 - .0022) + np.array([0, lean * min(1, u * 5 + .3) * (1 - math.cos(v * math.pi / 2)) + .004 * v, 0]))
        if V:
            add_mesh("Gill_%s_Blade_%d" % (tag, i), V, grid_faces(nu, nv), "LV_Black", mirror=True, solid=.003, bevel=.0009)
        G = []
        for a in range(41):
            u = a / 40
            e = max(.06, math.sqrt(max(0, 1 - max(0, (.12 - u) / .12, (u - .8) / .2) ** 2))) if sp.get("style") != "shingle" else min(1, .15 + u / .05, .15 + (1 - u) / .05)
            y, z = path(i, s0 + (s1 - s0) * u)
            for b in range(5):
                yy = y + .0055 + w / 2 + (b / 4 - .5) * w * e
                G.append(surf.at(yy, min(z, surf.seam_z(yy) - .004)))
        k = len(cut_v)
        cut_v += [p + q * .012 for p, q in G] + [p - q * .014 for p, q in G]
        F = grid_faces(40, 4)
        m = len(G)
        rim = [a * 5 for a in range(40)] + [200 + b for b in range(4)] + [a * 5 + 4 for a in range(40, 0, -1)] + list(range(4, 0, -1))
        cut_f += [tuple(k + j for j in f) for f in F] + [tuple(k + m + j for j in f[::-1]) for f in F]
        cut_f += [(k + rim[a], k + m + rim[a], k + m + rim[(a + 1) % len(rim)], k + rim[(a + 1) % len(rim)]) for a in range(len(rim))]
    import bmesh
    for sg, sd in ((1, "R"), (-1, "L")):
        o = add_mesh("Gill_Cutter_%s_%s" % (tag, sd), [(sg * p[0], p[1], p[2]) for p in cut_v], cut_f, "LV_Carbon", smooth=False)
        b = bmesh.new()
        b.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(b, faces=b.faces)
        b.to_mesh(o.data)
        b.free()
        o.hide_render = o.hide_viewport = True
        m = body.modifiers.new("Vent_%s_%s" % (tag, sd), "BOOLEAN")
        m.object, m.solver = o, "EXACT"
    V = []                                                       # 槽后面的暗腔
    for a in range(31):
        for b in range(41):
            u, v = a / 30, b / 40
            y0, z0 = path(0, s0 + (s1 + .06 - s0) * u)
            y1, z1 = path(n - 1, s0 + (s1 + .06 - s0) * u)
            y, z = (y0 - .006) * (1 - v) + (y1 + pitch + .006) * v, z0 * (1 - v) + z1 * v
            p, q = surf.at(y, min(z, surf.seam_z(y) - .006))
            V.append(p - q * (.005 + .036 * float(ease(min(1, min(u, 1 - u) / .1, min(v, 1 - v) / .05)))))
    add_mesh("Gill_%s_Cavity" % tag, V, grid_faces(30, 40), "Gill_Dark", "Internals", mirror=True)
    solid(body)
    print("散热叶片 %s：%d 片，间距 %.0f mm" % (tag, n, pitch * 1000))


def remove(pats):
    import bpy
    pats = pats or []
    for p in pats:
        hit = [o for o in bpy.data.objects if match(o.name, [p])]
        if not hit:
            print("提示：没有零件匹配 %s" % p)
        for o in hit:
            bpy.data.objects.remove(o)


# 部件库里的“主色 / 辅色”在哪些材质的哪个节点上
PAL = {"primary": [("LV_Body", "Mix.003", "B"), ("LV_Nose", "Mix.003", "B"), ("LV_Flap", "Mix", "B"), ("LV_Halo", "Mix", "B"), ("LV_Mirror", "Mix", "B"), ("LV_Teal", "Principled BSDF", "Base Color")],
       "helmet": [("Dr_Helmet", "Mix.002", "A"), ("Dr_Helmet", "Mix.002", "B")],
       "suit": [("Dr_Suit", "Mix.001", "A"), ("Dr_Suit", "Mix.001", "B")],
       "boots": [("Dr_Boot", "Mix.001", "B")],
       "gloves": [("Dr_Glove", "Mix", "A"), ("Dr_Glove", "Mix", "B"), ("Dr_Glove", "Mix.001", "A"), ("Dr_Glove", "Mix.001", "B")],
       "tyre_band": [(m, "Mix.001", k) for m in ("WL_Sidewall", "WL_Sidewall_L") for k in "AB"]}


def palette(sp):
    """换色。primary 车身主色，helmet / suit / boots / gloves 车手装备，tyre_band 轮胎配方色。"""
    import bpy
    for key, c in (sp or {}).items():
        if key == "materials":
            for mat, cc in c.items():
                m = bpy.data.materials.get(mat)
                if m is None:
                    raise F1Error("没有这个材质：%s" % mat)
                b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
                i = b.inputs["Base Color"]
                for l in list(i.links):
                    m.node_tree.links.remove(l)
                i.default_value = (*color(cc), 1)
            continue
        if key not in PAL:
            raise F1Error("palette 里不认识 %s（可用：%s, materials）" % (key, ", ".join(PAL)))
        rgb = color(c)
        for j, (mat, node, sock) in enumerate(PAL[key]):
            n = bpy.data.materials[mat].node_tree.nodes[node]
            s = [i for i in n.inputs if i.name == sock and i.type == "RGBA"][0]
            k = 1.15 if (key in ("helmet", "suit", "gloves", "tyre_band") and sock == "B") else 1.
            s.default_value = (*[min(1, v * k) for v in rgb], 1)


def look(sp):
    """显示方式。默认 Khronos PBR Neutral：红、黄、蓝不会被冲淡，和真车照片更接近；旧版 Blender 没有时退回 Filmic。"""
    import bpy
    sp = sp or {}
    v = bpy.context.scene.view_settings
    for t, e in ((sp.get("transform", "Khronos PBR Neutral"), sp.get("exposure", -.8)), ("Filmic", -.2)):
        try:
            v.view_transform = t
        except TypeError:
            continue
        v.exposure = e
        try:
            v.look = sp.get("look", "None") if t == sp.get("transform") else "None"
        except TypeError:
            pass
        return


def tyres(sp, car):
    """把用户自备的轮胎字标画进侧壁贴图。marks：[{image, angle, r0, r1, span}]，角度 0 为正上方。"""
    import bpy
    sp = sp or {}
    if sp.get("texture"):                                         # 直接给一张完整贴图
        im = bpy.data.images.load(car.logo(sp["texture"], ext=False))
        im.colorspace_settings.name = "Non-Color"
        im.pack()
        for n in bpy.data.materials["WL_Sidewall"].node_tree.nodes:
            if n.type == "TEX_IMAGE":
                n.image = im
        return []
    miss = []
    marks = sp.get("marks") or []
    im = next((i for i in bpy.data.images if i.name.startswith("tyre_sidewall")), None)
    if not marks or im is None:
        return miss
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)
    for m in marks:
        f = car.logo(m["image"])
        if not f:
            miss.append(m["image"])
            continue
        g = alpha(f)
        r0, r1 = (m["r0"] - .235) / .11 * h, (m["r1"] - .235) / .11 * h
        for ang in np.atleast_1d(m["angle"]):
            x0 = (.5 + ang / 360 - m["span"] / 720) * w
            nx, ny = int(m["span"] / 360 * w), int(r1 - r0)
            iy = ((np.arange(ny) + .5) / ny * g.shape[0]).astype(int)
            ix = ((np.arange(nx) + .5) / nx * g.shape[1]).astype(int)
            cols = (int(x0) + np.arange(nx)) % w
            rows = int(r0) + np.arange(ny)
            t = g[np.ix_(iy, ix)]
            cur = a[np.ix_(rows, cols)]
            cur[..., 0] = np.maximum(cur[..., 0], t)
            cur[..., 1] = np.clip(cur[..., 1] + .28 * t, 0, 1)
            a[np.ix_(rows, cols)] = cur
    new = bpy.data.images.new("tyre_sidewall_car", w, h, alpha=False)
    new.colorspace_settings.name = im.colorspace_settings.name
    new.pixels.foreach_set(a.ravel())
    new.pack()
    for mt in bpy.data.materials:
        for n in (mt.node_tree.nodes if mt.node_tree else []):
            if n.type == "TEX_IMAGE" and n.image == im:
                n.image = new
    return miss


def rubber():
    """轮胎橡胶。胎面：细密的周向磨纹、暖灰色、肩部更光；侧壁：深灰带一点光泽、同心细棱、字标略旧，不是一片死黑加纯色贴纸。"""
    import bpy

    def kit(t):
        def op(kind, *a):
            n = t.nodes.new("ShaderNodeMath")
            n.operation = kind
            for i, v in enumerate(a):
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    t.links.new(v, n.inputs[i])
            return n.outputs[0]

        def mix(f, a, b, rgb=True):
            n = t.nodes.new("ShaderNodeMix")
            n.data_type = "RGBA" if rgb else "FLOAT"
            k = "RGBA" if rgb else "VALUE"
            S = [i for i in n.inputs if i.type == k and i.enabled]
            S = S if rgb else S[-2:]
            for i, v in zip(S, (a, b)):
                if isinstance(v, (tuple, float, int)):
                    i.default_value = (*v, 1) if rgb else v
                else:
                    t.links.new(v, i)
            if isinstance(f, (int, float)):
                n.inputs[0].default_value = f
            else:
                t.links.new(f, n.inputs[0])
            return next(o for o in n.outputs if o.type == k and o.enabled)

        def step(v, lo, hi):
            n = t.nodes.new("ShaderNodeMapRange")
            n.interpolation_type = "SMOOTHSTEP"
            t.links.new(v, n.inputs["Value"])
            n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = lo, hi
            return n.outputs[0]

        def noise(x, y, z, scale=1., detail=2.):
            c, n = t.nodes.new("ShaderNodeCombineXYZ"), t.nodes.new("ShaderNodeTexNoise")
            for i, v in enumerate((x, y, z)):
                t.links.new(v, c.inputs[i])
            t.links.new(c.outputs[0], n.inputs["Vector"])
            n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, detail
            return next(o for o in n.outputs if o.type == "VALUE")
        c, s = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeSeparateXYZ")
        t.links.new(c.outputs["Object"], s.inputs[0])
        x, y, z = s.outputs
        r = op("SQRT", op("ADD", op("MULTIPLY", y, y), op("MULTIPLY", z, z)))
        return op, mix, step, noise, x, y, z, r, op("DIVIDE", y, r), op("DIVIDE", z, r)

    def out(t, col, rough, h, dist):
        b, o, k = t.nodes.new("ShaderNodeBsdfPrincipled"), t.nodes.new("ShaderNodeOutputMaterial"), t.nodes.new("ShaderNodeBump")
        k.inputs["Strength"].default_value, k.inputs["Distance"].default_value = .6, dist
        b.inputs["Sheen Weight"].default_value, b.inputs["Sheen Roughness"].default_value = .10, .45
        for a, i in ((col, b.inputs["Base Color"]), (rough, b.inputs["Roughness"]), (h, k.inputs["Height"]), (k.outputs[0], b.inputs["Normal"]), (b.outputs[0], o.inputs[0])):
            t.links.new(a, i)
    m = bpy.data.materials["WL_Tread"]
    t = m.node_tree
    t.nodes.clear()
    op, mix, step, noise, x, y, z, r, cy, cz = kit(t)
    fine = noise(op("MULTIPLY", x, 1500), op("MULTIPLY", cy, 2.2), op("MULTIPLY", cz, 2.2), 1, 3)      # 周向细磨纹
    band = noise(op("MULTIPLY", x, 95), op("MULTIPLY", cy, .7), op("MULTIPLY", cz, .7), 1, 2)          # 宽一点的磨损带
    grit = noise(x, y, z, 1600, 2)
    worn = step(r, .3455, .3520)                                  # 0 肩部，1 胎面
    k = op("MULTIPLY", worn, op("ADD", op("MULTIPLY", fine, .62), op("MULTIPLY", band, .38)))
    out(t, mix(k, (.0145, .0140, .0138), (.078, .073, .070)), op("ADD", mix(worn, .40, .50, False), op("MULTIPLY", op("SUBTRACT", fine, .5), .22)),
        op("ADD", op("MULTIPLY", op("MULTIPLY", fine, worn), .7), op("MULTIPLY", grit, .3)), .00035)
    for nm in ("WL_Sidewall", "WL_Sidewall_L"):
        m = bpy.data.materials.get(nm)
        if m is None:
            continue
        t = m.node_tree
        im = next(n.image for n in t.nodes if n.type == "TEX_IMAGE")
        old = None if "f1_band" in m else t.nodes.get("Mix.001")  # 重复运行时用存下来的配方色
        col = tuple(old.inputs[i].default_value[:3] for i in range(len(old.inputs)) if old.inputs[i].type == "RGBA")[0] if old else tuple(m.get("f1_band", (.6, .02, .03)))
        m["f1_band"] = col
        t.nodes.clear()
        op, mix, step, noise, x, y, z, r, cy, cz = kit(t)
        c, g, q = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeTexImage"), t.nodes.new("ShaderNodeSeparateColor")
        g.image = im
        t.links.new(c.outputs["UV"], g.inputs[0])
        t.links.new(g.outputs[0], q.inputs[0])
        mark, relief = q.outputs[0], q.outputs[1]
        big, fleck, grit = noise(x, y, z, 26, 4), noise(x, y, z, 420, 3), noise(x, y, z, 1500, 2)
        ribs = op("MULTIPLY", op("ADD", op("MULTIPLY", op("SINE", op("MULTIPLY", r, 2 * math.pi / .0021)), .5), .5),
                  op("ADD", op("MULTIPLY", step(r, .3290, .3300), op("SUBTRACT", 1, step(r, .3420, .3430))), op("MULTIPLY", step(r, .2500, .2508), op("SUBTRACT", 1, step(r, .2575, .2583)))))
        ribs = op("MULTIPLY", ribs, op("SUBTRACT", 1, mark))
        dust = op("MULTIPLY", step(r, .300, .350), step(big, .40, .75))
        base = mix(op("MULTIPLY", dust, .8), mix(big, (.0125, .0122, .0124), (.0230, .0222, .0216)), (.062, .057, .053))
        ink = mix(op("ADD", op("MULTIPLY", step(fleck, .52, .74), .32), op("MULTIPLY", dust, .18)), tuple(.86 * v for v in col), tuple(.42 * v + .012 for v in col))
        out(t, mix(mark, base, ink), op("ADD", mix(mark, .39, .50, False), op("MULTIPLY", op("SUBTRACT", big, .5), .22)),
            op("ADD", op("ADD", op("MULTIPLY", relief, .8), op("MULTIPLY", ribs, .16)), op("MULTIPLY", grit, .035)), .0011)


def alpha(path):
    """读 PNG 的透明通道（下到上）。"""
    import bpy
    i = bpy.data.images.load(path, check_existing=False)
    w, h = i.size
    a = np.empty(w * h * 4, np.float32)
    i.pixels.foreach_get(a)
    bpy.data.images.remove(i)
    a = a.reshape(h, w, 4)
    return a[..., 3] if a[..., 3].min() < .99 else 1 - a[..., :3].mean(2)
