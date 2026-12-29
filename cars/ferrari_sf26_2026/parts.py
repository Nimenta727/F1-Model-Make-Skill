"""SF-26 独有的改动，都按奥地利站和赞德福特站的照片：
1. Halo 整根重做：中间一根细立柱接圆管，后端细尖头收在 y≈1.80；顶上加一圈薄导流片。
2. 前悬挂上叉臂内端抬高，接近车身上沿。
3. 进气箱侧面开大圆角孔，里面是黑色风道和 E 标底板。
4. 轮辐、轮心、排气、尾灯外框、灯条、传感器、天线、底板翻边。
细节件用 f1kit.details，这里只给尺寸。"""
import math

import bpy
import numpy as np
from mathutils import Vector


def build(ctx):
    from f1kit.common import own, set_verts, to_local, to_world, verts
    from f1kit.mathx import ease
    O = bpy.data.objects
    halo(O["Halo_Hoop"])
    for n, dz in (("UpperFore_Front", .125), ("UpperAft_Front", .095)):
        for sd in "LR":
            o = O.get("%s_%s" % (n, sd))
            if o is not None:
                A = to_world(o.matrix_world, verts(o.data))
                A[:, 2] += dz * np.clip((.535 - np.abs(A[:, 0])) / .385, 0, 1.1)
                set_verts(own(o), to_local(o.matrix_world, A))
    window()
    e = O["Dorsal_Fin_Edge"]                                # 鳍的上缘跟着两边的颜色走
    e.data.materials.clear()
    from f1kit.make import mat
    for c in ("#F4F4F2", "#C4070C"):
        e.data.materials.append(bpy.data.materials[mat({"name": "Fin", "mat": {"color": c, "finish": "gloss"}})])
    for f in e.data.polygons:
        f.material_index = int((e.matrix_world @ f.center).y > 2.862)
    helmet(O["Dr_Helmet"])
    refresh(ctx)


def halo(o):
    """整根重做：一条等粗圆管从左后尖头绕到右后尖头，中间只有一根细立柱。中心线来自两张照片量的点。"""
    from f1kit.common import own, to_local
    from f1kit.make import skin
    from f1kit.mathx import pchip
    P = np.array([(0, 1.052, .8555), (.075, 1.062, .8545), (.140, 1.092, .8495), (.195, 1.143, .8415), (.238, 1.212, .8300), (.267, 1.285, .8165), (.287, 1.355, .8035), (.299, 1.425, .7900), (.303, 1.50, .7755), (.300, 1.58, .7645), (.293, 1.66, .7570), (.284, 1.73, .7520), (.276, 1.78, .7490), (.272, 1.802, .7480)])
    r = np.array([(.0320, .0300), (.0320, .0300), (.0325, .0305), (.0330, .0310), (.0335, .0310), (.0335, .0310), (.0335, .0305), (.0330, .0300), (.0315, .0290), (.0270, .0255), (.0215, .0205), (.0150, .0145), (.0080, .0078), (.0008, .0008)])
    Q, R = np.vstack([P[:0:-1] * [-1, 1, 1], P]), np.vstack([r[:0:-1], r])
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    t = np.linspace(0, L[-1], 260)
    C = np.stack([[float(pchip(L, Q[:, k])(v)) for v in t] for k in range(3)], 1)
    k = np.exp(-.5 * (np.arange(-6, 7) / 2.5) ** 2)
    D = np.stack([np.convolve(np.pad(C[:, i], 6, mode="reflect", reflect_type="odd"), k / k.sum(), "valid") for i in range(3)], 1)
    W = np.stack([np.interp(t, L, R[:, i]) for i in (0, 1)], 1)
    d = np.gradient(D, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    a = np.linspace(0, 2 * math.pi, 49)[:-1]
    ring = []
    for c, e, (w, h) in zip(D, d, W):
        u = np.cross(e, (0, 0, 1.))
        u /= np.linalg.norm(u)
        v = np.cross(u, e)
        ring.append(np.array([c + u * w * math.cos(q) + v * h * math.sin(q) for q in a]))
    V, F = skin(ring)
    # 立柱：底部前后长、左右窄；到管子前再张开一点，形成小圆角过渡
    S = [((.832, .640), .100, .0370), ((.846, .668), .094, .0340), ((.880, .710), .078, .0290), ((.928, .765), .062, .0250), ((.978, .812), .052, .0240), ((.998, .827), .052, .0255), ((1.013, .8365), .055, .0320), ((1.025, .843), .058, .0450), ((1.036, .849), .058, .0660), ((1.045, .8535), .054, .0920)]
    X = np.array([(y, z, c, w) for (y, z), c, w in S])
    m = np.linspace(0, len(S) - 1, 60)
    X = np.stack([[float(pchip(np.arange(len(S)), X[:, i])(v)) for v in m] for i in range(4)], 1)
    g = np.gradient(X[:, :2], axis=0)
    g /= np.linalg.norm(g, axis=1)[:, None]
    leg = []
    for (y, z, c, w), (gy, gz) in zip(X, g):
        n = np.array([0, -gz, gy])                                   # 前后方向
        leg.append(np.array([np.array([w * math.copysign(abs(math.sin(q)) ** .9, math.sin(q)), y, z]) + n * c / 2 * math.cos(q) for q in a]))
    V2, F2 = skin(leg)
    k = len(V)
    V, F = [tuple(p) for p in V] + [tuple(p) for p in V2], [tuple(f) for f in F] + [tuple(k + i for i in f) for f in F2]
    me = bpy.data.meshes.new("Halo_SF26")
    me.from_pydata([tuple(p) for p in to_local(o.matrix_world, np.array(V, float))], [], F)
    import bmesh
    b = bmesh.new()
    b.from_mesh(me)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    b.to_mesh(me)
    b.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(bpy.data.materials["LV_Carbon_Satin"])
    o.data = me
    for n in ("Halo_Post", "Halo_Ring"):                             # 通用件的旧内芯，比新立柱粗
        if n in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[n])


LOOP = [(1.846, .768), (1.843, .802), (1.842, .866), (1.852, .880), (1.872, .886), (1.893, .884), (1.915, .871), (1.936, .847), (1.953, .816), (1.963, .786), (1.962, .772), (1.950, .766), (1.900, .765)]


def rounded(P, n=3):
    P = np.array(P, float)
    for _ in range(n):
        Q = np.roll(P, -1, 0)
        P = np.stack([P * .75 + Q * .25, P * .25 + Q * .75], 1).reshape(-1, 2)
    return P


def window():
    """进气箱侧面的大圆角孔。真开孔：切穿外壳，孔里有一圈侧壁，后面是黑色风道。"""
    from f1kit.common import add_mesh, bvh
    from f1kit.make import skin
    o = bpy.data.objects["Airbox"]
    B, _, _, _ = bvh(["Airbox"])
    P = rounded(LOOP)
    for sg, sd in ((1, "R"), (-1, "L")):
        V, F = skin([np.array([(sg * x, y, z) for y, z in P]) for x in (.040, .260)])
        c = add_mesh("Airbox_Window_Cutter_" + sd, V, F, "LV_Carbon", "Body", smooth=False)
        import bmesh
        b = bmesh.new()
        b.from_mesh(c.data)
        bmesh.ops.recalc_face_normals(b, faces=b.faces)
        b.to_mesh(c.data)
        b.free()
        c.hide_render = c.hide_viewport = True
        m = o.modifiers.new("Window_" + sd, "BOOLEAN")
        m.object, m.solver = c, "EXACT"
    X = []
    for y, z in P:
        h = B.ray_cast(Vector((.4, y, z)), Vector((-1, 0, 0)))[0]
        X.append(h.x if h is not None else .115)
    X = np.array(X)
    C = P.mean(0)
    k = np.exp(-.5 * (np.arange(-8, 9) / 3.5) ** 2)
    X = np.convolve(np.r_[X[-8:], X, X[:8]], k / k.sum(), "valid")
    # 浅凹面：外圈碳纤维翻边，里面一块和外壳平行、退进去 2.6 厘米的黑板
    R = [np.c_[X + dx, C + (P - C) * g] for dx, g in ((.0016, 1.055), (.0022, 1.030), (.0016, 1.000), (-.003, .975), (-.018, .955), (-.026, .925))]
    V, F = skin(R, caps=False)
    add_mesh("Airbox_Window_Wall", V, F, "LV_Carbon", "Body", mirror=True)
    A = np.c_[P - C, np.ones(len(P))]
    f = np.linalg.lstsq(A, X, rcond=None)[0]
    G = [np.c_[(X - .026) * (1 - w) + (A[:, :2] * g @ f[:2] + f[2] - .030) * w, C + (P - C) * g] for g, w in ((.930, 0), (.80, .5), (.60, .9), (.35, 1), (.05, 1))]
    V, F = skin(G, caps=False)
    add_mesh("Airbox_Window_Plate", V, F, "LV_Black", "Body", mirror=True)


def helmet(o):
    """黄底头盔。真车上的手绘细线是个人作品，不复刻。"""
    m = bpy.data.materials.new("Helmet_HAM_2026")
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for k, v in (("Base Color", (.90, .60, .008, 1)), ("Roughness", .20), ("Coat Weight", 1.), ("Coat Roughness", .02)):
        b.inputs[k].default_value = v
    o.data.materials[0] = m


def refresh(ctx):
    from f1kit import details as D
    from f1kit.common import add_mesh, bvh, grid_faces, to_world, verts
    from f1kit.make import skin, sweep
    O = bpy.data.objects
    paint = D.paint
    # ── 前轮：10 组双筋细辐条；后轮：黑色盘面上 8 道窄筋
    D.spokes("Front", 10, lambda r: .920 - .030 * float(np.clip((r - .06) / .095, 0, 1)) ** 1.3, r=(.063, .160), gap=.0082, root=.005, tip=.0045, width=.0080, depth=.026, webs=(.080,), start=-90, m=paint("#0C0C0D", "gloss"))
    D.wipe("WL_Spokes_Rear_")
    D.spokes("Rear", 8, lambda r: .896 - .036 * float(np.clip((r - .06) / .09, 0, 1)) ** 1.2, r=(.058, .152), gap=0, width=.0130, depth=.030, start=-67.5, m=paint("#0A0A0B", "gloss"), name="WL_Spokes_Rear")
    D.wipe("Axle_Nose", "WL_NutPawl", "WL_NutFin", "WL_LockRing", *[n for n in ("WL_Nut_Front_L", "WL_Nut_Front_R", "WL_Nut_Rear_L", "WL_Nut_Rear_R") if n in O])
    for e, x0 in (("Front", .9275), ("Rear", .905)):
        D.ring(e + "_Nut_Face", e, [(x0 - .012, .0500), (x0 - .004, .0495), (x0, .0420), (x0, .0300), (x0 + .006, .0285), (x0 + .012, .0270), (x0 + .012, .0225), (x0 - .004, .0220)], "WL_AluGrey")
        D.ring(e + "_Nut_Red", e, [(x0 + .0055, .0296), (x0 + .0070, .0296), (x0 + .0092, .0290), (x0 + .0100, .0282)], paint("#A8101A"))
        D.ring(e + "_Nut_Cap", e, [(x0 + .006, .0190), (x0 + .020, .0180), (x0 + .030, .0150), (x0 + .036, .0095), (x0 + .037, .0002)], "WL_Steel")
        D.ticks(e + "_Nut_Neon", e, x0 + .0008, (.0315, .0385), 3, .55, paint("#D7F000"), start=.4)
        D.ticks(e + "_Hub_Ticks", e, x0 + (.0049 if e == "Front" else .0034), (.0565, .0630) if e == "Front" else (.0525, .0582), 36, .050, paint("#15140A"))
    # ── 排气：粗银管，从红色车身后端中间伸出
    D.exhaust([(3.32, .592, .062), (3.42, .592, .062), (3.52, .578, .061), (3.66, .548, .059), (3.80, .520, .057), (3.90, .506, .056)], cut=.026, tint=((.55, .52, .48), (.60, .57, .54), (.70, .68, .66), (.72, .70, .68), (.55, .50, .46)), rough=.28, welds=(3.50, 3.70))
    # ── 尾灯外框黑色；端板灯条；后视镜侧灯
    D.tail_light(frame="#0B0B0C")
    D.endplate_leds(x=.5625, y=4.173, z0=.745, z1=.868)
    D.mirror_lamp(yc=1.030, zc=.732, edge=.70, tint=(.78, .78, .76))
    sensors(D, add_mesh)
    halo_bits(D, add_mesh, bvh, skin, sweep, to_world, verts)
    floor_edges(add_mesh, bvh, grid_faces, sweep, D)
    o = O.get("Airbox_Throat")                               # 这台车发动机盖上半截很薄，进气道内壁要收短，免得从盖子里戳出来
    if o is not None:
        A = to_world(o.matrix_world, verts(o.data))
        A[:, 1] = np.where(A[:, 1] > 2.0, 2.0 + np.minimum((A[:, 1] - 2.0) * .35, .075), A[:, 1])
        from f1kit.common import own, set_verts, to_local
        set_verts(own(o), to_local(o.matrix_world, A))
    gloss(D, add_mesh)
    D.wipe("Nose_Slot", "Safety_Pull_R_193", "Safety_Pull_R_199")
    add_mesh("Nose_Slot", [(x, -1.2168, z) for x, z in rounded([(-.020, .213), (.020, .213), (.020, .222), (-.020, .222)], 3)], [tuple(range(32))], "Void", "Body", smooth=False, solid=.0016)
    D.arms()
    bpy.context.view_layer.update()


def gloss(D, add_mesh):
    """前翼亮面碳纤维（清漆厚、能照出影子）；T 形架两端的荧光黄端面。"""
    m = bpy.data.materials.get("Carbon_Mirror")
    if m is None:
        m = bpy.data.materials["LV_Carbon"].copy()
        m.name = "Carbon_Mirror"
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for l in [l for l in m.node_tree.links if l.to_node == b and l.to_socket.name in ("Roughness", "Coat Weight", "Coat Roughness")]:
            m.node_tree.links.remove(l)
        for k, v in (("Roughness", .16), ("Coat Weight", 1.), ("Coat Roughness", .015), ("Coat IOR", 1.8)):
            b.inputs[k].default_value = v
    for o in bpy.data.objects:
        if o.name.startswith(("FW_Main", "FW_Flap", "FWN_Pylon", "FWN_Endplate", "FWN_Footplate", "FWN_Diveplane")) and o.type == "MESH" and len(o.data.materials):
            for i in range(len(o.data.materials)):
                o.data.materials[i] = m
    D.wipe("Cam_Face")
    a = np.linspace(0, 2 * math.pi, 49)[:-1]
    add_mesh("Cam_Face", [(.1245, 1.930 + .040 * math.copysign(abs(math.cos(t)) ** .6, math.cos(t)), 1.1115 + .0125 * math.copysign(abs(math.sin(t)) ** .6, math.sin(t))) for t in a], [tuple(range(48))], D.paint("#D3EE00"), "Body", mirror=True, smooth=False, solid=.0014)


def sensors(D, add_mesh):
    """鼻锥上的倒 L 形传感器、座舱前的细长天线和两个小圆座。"""
    O = bpy.data.objects
    D.wipe("Pitot_", "Sensor_", "Nose_Dome")
    top = D.top_of()
    y, h = -.112, top(0, -.112)
    for i, sg in enumerate((-1, 1)):
        D.rod("Sensor_Leg_%d" % i, [(sg * .021, y, top(.021, y) - .003), (sg * .019, y, h + .055), (sg * .010, y, h + .088), (0, y, h + .098)], .0019, "Fst_Black")
        D.rod("Sensor_Foot_%d" % i, [(sg * .021, y, top(.021, y) - .002), (sg * .021, y, top(.021, y) + .004)], .0046, "Ck_Rubber")
    D.rod("Sensor_Mast", [(0, y, h + .094), (0, y + .001, h + .170), (0, y + .002, .826)], .0023, "Fst_Black")
    for i, z in enumerate((.826, .776)):
        D.rod("Sensor_Arm_%d" % i, [(0, y + .002, z), (.008, y - .030, z + .001), (.017, y - .066, z - .003)], .0021, "Fst_Black")
        D.rod("Sensor_Bore_%d" % i, [(.0170, y - .0660, z - .003), (.0172, y - .0668, z - .0031)], .0013, "Void")
    if "Antenna_Whip" in O and not O["Antenna_Whip"].get("moved"):
        yn, zn = .400, top(0, .400) - .001
        for o in [o for o in O if o.name.startswith("Antenna_")]:
            f = 1.16 if o.name in ("Antenna_Whip", "Antenna_Tip") else 1.
            M = np.array([o.matrix_world @ v.co for v in o.data.vertices])
            M = np.c_[M[:, 0], yn + (M[:, 1] - .150) * (.35 if f > 1 else 1), zn + (M[:, 2] - .636) * f]
            i = o.matrix_world.inverted()
            for v, q in zip(o.data.vertices, M):
                v.co = i @ Vector(q)
            o.data.update()
        O["Antenna_Whip"]["moved"] = 1
    for n, x, y, r in (("Nose_Dome_A", -.030, .520, .0145), ("Nose_Dome_B", .035, .600, .0065)):
        z = top(x, y)
        D.rod(n, [(x, y, z - .002), (x, y, z + .004), (x, y, z + .008), (x, y, z + .0105)], [r, r, r * .72, r * .2], "Fst_Black")
    D.rod("Nose_Dome_Whip", [(.035, .600, top(.035, .600)), (.035, .600, top(.035, .600) + .050)], .0011, "Fst_Black")


def halo_bits(D, add_mesh, bvh, skin, sweep, to_world, verts):
    """Halo 顶上的薄导流片、立柱底座翻边。"""
    D.wipe("Halo_Winglet", "Halo_Foot", "Halo_Seam")
    o = bpy.data.objects["Halo_Hoop"]
    H = to_world(o.matrix_world, verts(o.data))
    R = []
    for x in np.linspace(-.262, .262, 61):
        q = H[(np.abs(H[:, 0] - x) < .008) & (H[:, 1] < 1.32) & (H[:, 1] > .98)]
        p = q[np.argmax(q[:, 2])]
        u = abs(x) / .262
        lift, w = .015 * (1 - u ** 3) + .0015, .050 - .020 * u ** 2
        c = np.array([x, p[1] - .012, p[2] + lift])
        d = np.array([-.35 * x / .262, .94, .10])                       # 前缘略低，后缘翘起
        d /= np.linalg.norm(d)
        R.append(np.array([c, c + d * w * .3 + (0, 0, .0030), c + d * w * .7 + (0, 0, .0034), c + d * w, c + d * w * .7 - (0, 0, .0006), c + d * w * .3 - (0, 0, .0012)]))
    R = [np.mean([R[max(0, min(60, i + k))] for k in range(-3, 4)], 0) for i in range(61)]
    V, F = skin(R)
    add_mesh("Halo_Winglet", V, F, "LV_Carbon", "Cockpit")
    top = D.top_of("Body_Skin")
    zt = .735
    q = H[(np.abs(H[:, 2] - zt) < .005) & (H[:, 1] < 1.0) & (np.abs(H[:, 0]) < .08)]
    f1, r1, w1 = q[:, 1].min() - .0020, q[:, 1].max() + .0020, np.abs(q[:, 0]).max() + .0020
    f0, r0, w0, N, R = .752, .932, .036, 72, []
    for u, fl in [(0., .010), (.04, .006), (.10, .003), (.20, .001), (.35, 0), (.55, 0), (.80, 0), (1., 0), (1., -.0014)]:
        k = u ** .8
        f, r, w = f0 + (f1 - f0) * k - fl, r0 + (r1 - r0) * u + fl, w0 + (w1 - w0) * u + fl
        L = []
        for i in range(N):
            a = 2 * math.pi * i / N
            c, d = math.cos(a), math.sin(a)
            y, x = (f + r) / 2 - (r - f) / 2 * c, w * math.copysign(abs(d) ** .8, d)
            z0 = top(x, min(y, .965)) - .0006
            L.append((x, y, z0 + (zt - z0) * u))
        R.append(np.array(L))
    V, F = skin(R, caps=False)
    add_mesh("Halo_Foot", V, F, "LV_Carbon", "Body")


def floor_edges(add_mesh, bvh, grid_faces, sweep, D):
    """底板上表面：前段从侧箱根部很高的地方铺下来，往后逐渐放平；外缘一圈薄边。"""
    D.wipe("Floor_Flare", "Floor_Rim")
    B, _, _, _ = bvh(["Body_Skin"])
    Y = np.linspace(1.215, 2.60, 80)
    zh = np.interp(Y, [1.21, 1.27, 1.36, 1.45, 1.60, 1.80, 2.05, 2.30, 2.60], [.225, .235, .215, .185, .158, .150, .148, .142, .110])
    k = np.exp(-.5 * (np.arange(-6, 7) / 2.4) ** 2)
    zh = np.convolve(np.r_[[zh[0]] * 6, zh, [zh[-1]] * 6], k / k.sum(), "valid")
    V, n = [], 24
    for y, z1 in zip(Y, zh):
        h = B.ray_cast(Vector((1.2, y, z1)), Vector((-1, 0, 0)))[0]
        xb = (h.x if h is not None else .60) - .006
        xe = float(np.interp(y, [1.215, 1.36, 2.3, 2.6], [.712, .776, .778, .774]))
        P0, P1, P2 = np.array([xb, z1 + .004]), np.array([xb + .40 * (xe - xb), .1010]), np.array([xe, .0935])
        for i in range(n + 1):
            t = i / n
            V.append(tuple(np.insert((1 - t) ** 2 * P0 + 2 * t * (1 - t) * P1 + t * t * P2, 1, y)))
    add_mesh("Floor_Flare", V, grid_faces(len(Y) - 1, n), "LV_Carbon_Satin", "Aero", mirror=True)
    y = np.r_[np.linspace(1.24, 1.36, 8), np.linspace(1.42, 2.54, 24)]
    e = np.interp(y, [1.24, 1.36, 2.3], [.724, .7765, .7775])
    V, F = sweep(np.stack([e, y, np.full_like(y, .0915)], 1), .0034, m=10)
    add_mesh("Floor_Rim", V, F, "LV_Carbon", "Aero", mirror=True)
