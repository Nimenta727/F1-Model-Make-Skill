"""RB22 独有的两处改动：
1. Halo 后腿：红牛的后腿在 y≈1.5 就埋进车身隆起（贴 ROKT 的那块），通用件的腿太长，这里收短并压进车身。
2. 前悬挂上叉臂：内端比通用件高约 13 cm（接近车身上沿），外端不动，转向联动照常。
3. 头盔：维斯塔潘 2026 赛季款的配色（白底、红蓝条纹）。条纹走向是估算，狮子图案是他个人的作品，不复刻。
4. 按原图重做的沿用件：前轮辐条和轮心、排气尾管和隔热板、鼻锥传感器框架和天线、3 号后面的进气缝。写在 refresh 里，重复运行结果一样。"""
import bpy
import numpy as np


BODY = {"color": "#062270", "finish": "metal", "pearl": {"flake": .5, "edge": .22, "rough": .31, "metal": .90},
        "pattern": {"kind": "diamonds", "color": "#030A28", "size": .024, "density": .35, "tilt": 4}}      # 和 livery.json 的底漆一致


def build(ctx):
    from f1kit.common import own, set_verts, to_local, to_world, verts
    from f1kit.mathx import ease
    O = bpy.data.objects
    o = O["Halo_Hoop"]
    A = to_world(o.matrix_world, verts(o.data))
    # 立柱：照片里比通用件靠前约 9 厘米，往上逐渐回到原位
    m = (A[:, 1] < 1.13) & (np.abs(A[:, 0]) < .13)
    A[:, 1] -= .09 * (1 - ease(np.clip((A[:, 2] - .775) / .095, 0, 1))) * m
    t = np.clip(A[:, 1] - 1.545, 0, None)
    A[:, 1] = np.where(t > 0, 1.545 + t * .36, A[:, 1])
    k = ease(t / .10)
    A[:, 0] = np.sign(A[:, 0]) * (np.abs(A[:, 0]) * (1 - k) + np.clip(np.abs(A[:, 0]), .255, .312) * k)
    A[:, 2] -= .055 * ease(t / .22)
    set_verts(own(o), to_local(o.matrix_world, A))
    for n, dz in (("UpperFore_Front", .135), ("UpperAft_Front", .100)):
        for sd in "LR":
            o = O.get("%s_%s" % (n, sd))
            if o is None:
                continue
            A = to_world(o.matrix_world, verts(o.data))
            A[:, 2] += dz * np.clip((.535 - np.abs(A[:, 0])) / .385, 0, 1.1)
            set_verts(own(o), to_local(o.matrix_world, A))
    # 碰撞结构末端收窄，和竖椭圆尾灯的外框对齐
    for o in [o for o in O if o.name.startswith("Crash_") and o.type == "MESH"]:
        A = to_world(o.matrix_world, verts(o.data))
        A[:, 0] *= 1 - .27 * ease(np.clip((A[:, 1] - 3.70) / .32, 0, 1))
        set_verts(own(o), to_local(o.matrix_world, A))
    helmet(O["Dr_Helmet"])
    refresh(ctx)


def helmet(o):
    m = bpy.data.materials.new("Helmet_VER_2026")
    m.use_nodes = True
    t = m.node_tree
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    for k, v in (("Roughness", .22), ("Coat Weight", 1.), ("Coat Roughness", .02)):
        b.inputs[k].default_value = v
    g, x = t.nodes.new("ShaderNodeNewGeometry"), t.nodes.new("ShaderNodeSeparateXYZ")
    t.links.new(g.outputs["Position"], x.inputs[0])

    def op(kind, a, c=0., d=None):
        n = t.nodes.new("ShaderNodeMath")
        n.operation = kind
        for i, v in enumerate((a, c) if d is None else (a, c, d)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                t.links.new(v, n.inputs[i])
        return n.outputs[0]

    def band(v, lo, hi):
        return op("MULTIPLY", op("GREATER_THAN", v, lo), op("LESS_THAN", v, hi))
    X, Y, Z = op("ABSOLUTE", x.outputs[0]), x.outputs[1], x.outputs[2]
    side = op("SUBTRACT", Z, op("MULTIPLY_ADD", Y, .30, .742 - .30 * 1.42))       # 侧面条纹：从面罩后沿斜着升到后脑
    top = op("MULTIPLY", op("GREATER_THAN", Z, .795), op("GREATER_THAN", Y, 1.395))
    col = (.90, .91, .93, 1)
    last = None
    for v, lo, hi, on, c in ((side, -.020, -.008, None, (.012, .045, .32, 1)), (side, -.004, .006, None, (.70, .010, .022, 1)), (X, .0135, .021, top, (.70, .010, .022, 1)), (X, .025, .036, top, (.012, .045, .32, 1))):
        n = t.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        A, B = [i for i in n.inputs if i.type == "RGBA"]
        if last is None:
            A.default_value = col
        else:
            t.links.new(last, A)
        B.default_value = c
        f = band(v, lo, hi)
        t.links.new(op("MULTIPLY", f, on) if on is not None else f, n.inputs[0])
        last = next(i for i in n.outputs if i.type == "RGBA")
    t.links.new(last, b.inputs["Base Color"])
    o.data.materials[0] = m


def refresh(ctx):
    import math
    from f1kit.common import add_mesh, bvh, grid_faces
    from f1kit.make import mat, skin, sweep
    from mathutils import Vector
    O = bpy.data.objects

    def paint(c, f="satin"):
        return mat({"name": "RB22", "mat": {"color": c, "finish": f}})

    BLUE = mat({"name": "RB22", "mat": BODY})

    def under(obs, name):
        q = O[name]
        for o in obs:
            o.parent, o.matrix_parent_inverse = q, q.matrix_world.inverted()

    def bar(P, w, d):
        """沿 P 走的矩形筋：P 每行 (x, 半径, 切向偏移)，w 切向宽，d 往里的厚度。"""
        R = [[(x, r, t - w / 2), (x, r, t + w / 2), (x - d, r, t + w / 2), (x - d, r, t - w / 2)] for x, r, t in P]
        return skin([np.array(k) for k in R])
    # ── 前轮：7 根双筋辐条，根部花瓣形散开
    face = lambda r: .916 - .026 * float(np.clip((r - .06) / .105, 0, 1)) ** 1.2
    V, F, G, H = [], [], [], []
    rr = np.linspace(.056, .170, 22)
    for i in range(7):
        a = math.radians(-87 + i * 360 / 7)
        parts = []
        for sg in (1, -1):
            parts.append((bar([(face(r), r, sg * (.0112 + .0165 * math.exp(-(r - .056) / .013) + .0075 * math.exp(-(.170 - r) / .011))) for r in rr], .0088, .024), V, F))
        for r0 in (.088, .112, .138):                                        # 两条筋之间的横隔
            parts.append((bar([(face(r) - .0025, r, 0) for r in (r0, r0 + .008)], .0160, .016), V, F))
        parts.append((bar([(face(r) - .0105, r, 0) for r in np.linspace(.060, .166, 8)], .0200, .003), G, H))   # 凹槽底
        for (v, f), A, B in parts:
            k = len(A)
            A += [(x, r * math.cos(a) - t * math.sin(a), .352 + r * math.sin(a) + t * math.cos(a)) for x, r, t in v]
            B += [tuple(k + j for j in q) for q in f]
    for sg, sd in ((1, "R"), (-1, "L")):
        n = "WL_Spokes_Front_" + sd
        if n in O:
            bpy.data.objects.remove(O[n])
        obs = [add_mesh(n, [(sg * x, y, z) for x, y, z in V], F, paint("#0A0B0D", "gloss"), "Wheels", bevel=.0016),
               add_mesh("Front_Spoke_Pocket_" + sd, [(sg * x, y, z) for x, y, z in G], H, paint("#050506"), "Wheels")]
        # 轮心：银灰锁圈、红色标记、荧光月牙、金色轴头
        T = np.linspace(0, 2 * math.pi, 65)[:-1]

        def ring(name, prof, m, sg=sg, sd=sd, cy=0., cz=.352, w="Front"):
            P = [(sg * x, cy + r * math.cos(t), cz + r * math.sin(t)) for x, r in prof for t in T]
            return add_mesh("%s_%s" % (name, sd), P, grid_faces(len(prof) - 1, 64, wrap=True), m, "Wheels")
        for w, cy, cz, x0 in (("Front", 0., .352, .9275), ("Rear", 3.4, .355, .905)):
            q = [ring(w + "_Nut_Face", [(x0 - .010, .0440), (x0 - .001, .0435), (x0, .0420), (x0, .0270), (x0 - .002, .0255), (x0 - .010, .0250)], "WL_AluGrey", cy=cy, cz=cz),
                 ring(w + "_Nut_Neon", [(x0 + .0005, .0245), (x0 + .0015, .0235), (x0 + .0015, .0185), (x0 - .004, .0180)], paint("#B9D400"), cy=cy, cz=cz),
                 ring(w + "_Nut_Cap", [(x0 - .004, .0180), (x0 + .010, .0165), (x0 + .020, .0130), (x0 + .024, .0085), (x0 + .025, .0002)], "WL_Gold", cy=cy, cz=cz)]
            M, N = [], []
            for i in range(8):
                for d in (-.13, .13):
                    a, k = math.pi / 4 * i + d, len(M)
                    M += [(sg * (x0 + .0006), cy + r * math.cos(a + e), cz + r * math.sin(a + e)) for r, e in ((.0305, -.08), (.0305, .08), (.0385, .065), (.0385, -.065))]
                    N.append((k, k + 1, k + 2, k + 3))
            q.append(add_mesh("%s_Nut_Marks_%s" % (w, sd), M, N, paint("#C4121C"), "Wheels", smooth=False, solid=.0008))
            under(q, "Spin_%s_%s" % (w, sd))
        # 轮辋外圈的小铜片
        B, _, _, _ = bvh(["WL_RimDisc_Front_" + sd])
        M, N = [], []
        for i in range(8):
            a = math.pi / 4 * i + .2
            h = B.ray_cast(Vector((sg * 1.1, .208 * math.cos(a), .352 + .208 * math.sin(a))), Vector((-sg, 0, 0)))
            if h[0] is None:
                continue
            k = len(M)
            M += [(h[0].x + sg * .0012, r * math.cos(a + e), .352 + r * math.sin(a + e)) for r, e in ((.203, -.030), (.203, .030), (.212, .030), (.212, -.030))]
            N.append((k, k + 1, k + 2, k + 3))
        obs.append(add_mesh("Front_Rim_Tabs_" + sd, M, N, "WL_Gold", "Wheels", smooth=False, solid=.0014))
        under(obs, "Spin_Front_" + sd)
    for o in [o for o in O if o.name.startswith(("Axle_Nose", "WL_Nut", "WL_LockRing", "WL_NutPawl", "WL_NutFin")) and not o.name.startswith("WL_NutCone")]:
        bpy.data.objects.remove(o)
    # ── 排气：一根亮银粗管，尾端斜切；支柱内侧银色隔热板
    for o in [o for o in O if o.name.startswith("Exhaust_")]:
        bpy.data.objects.remove(o)
    m = bpy.data.materials.get("RB22_Exhaust") or bpy.data.materials.new("RB22_Exhaust")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    b, o, g, x, r, c, w = [t.nodes.new(k) for k in ("ShaderNodeBsdfPrincipled", "ShaderNodeOutputMaterial", "ShaderNodeNewGeometry", "ShaderNodeSeparateXYZ", "ShaderNodeMapRange", "ShaderNodeValToRGB", "ShaderNodeTexNoise")]
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 3.48, 3.96
    e = c.color_ramp.elements
    e[0].color, e[1].color = (.30, .23, .19, 1), (.58, .53, .48, 1)
    for p, k in ((.35, (.52, .43, .36, 1)), (.60, (.74, .71, .67, 1)), (.88, (.78, .75, .71, 1))):
        e.new(p).color = k
    w.inputs["Scale"].default_value = 60
    for a, z in ((g.outputs["Position"], x.inputs[0]), (x.outputs[1], r.inputs["Value"]), (r.outputs[0], c.inputs[0]), (c.outputs[0], b.inputs["Base Color"]), (b.outputs[0], o.inputs[0]), (g.outputs["Position"], w.inputs["Vector"])):
        t.links.new(a, z)
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = 1., .33
    P = [(3.47, .492, .064), (3.56, .500, .064), (3.68, .503, .0605), (3.80, .500, .0575), (3.88, .495, .0555), (3.948, .489, .0545)]
    yy = np.linspace(3.47, 3.948, 40)
    zz, rd = [np.interp(yy, [k[0] for k in P], [k[i] for k in P]) for i in (1, 2)]
    A = np.linspace(0, 2 * math.pi, 73)[:-1]
    cut = lambda y, a: y - .030 * float(np.clip((y - 3.88) / .068, 0, 1)) * (1 - math.sin(a)) / 2      # 下沿比上沿短一点
    R = [[(r0 * math.cos(a), cut(y, a), z + r0 * math.sin(a)) for a in A] for y, z, r0 in zip(yy, zz, rd)]
    I = [[(r0 * math.cos(a), cut(y, a), z + r0 * math.sin(a)) for a in A] for y, z, r0 in list(zip(yy, zz, rd - .0022))[::-1]]
    V, F = skin([np.array(k) for k in R + I], caps=False)
    add_mesh("Exhaust_Pipe", V, F, m, "Internals")
    add_mesh("Exhaust_Bore", [(.0605 * math.cos(a), 3.70, .503 + .0605 * math.sin(a)) for a in A], [tuple(range(72))], "Void", "Internals", smooth=False)
    for y in (3.60, 3.775):                                                   # 两道细焊缝
        z, r0 = np.interp(y, yy, zz), np.interp(y, yy, rd)
        V, F = sweep(np.array([(r0 * math.cos(a), y, z + r0 * math.sin(a)) for a in A]), .0012, closed=True, m=8)
        add_mesh("Exhaust_Weld_%d" % (y > 3.7), V, F, m, "Internals")
    q = [(3.605, .565), (3.735, .565), (3.745, .640), (3.722, .660), (3.612, .660), (3.598, .620)]
    add_mesh("Heat_Shield_Pylon", [(.0615, y, z) for y, z in q], [tuple(range(6))], "WL_Alu", "Aero", mirror=True, smooth=False, solid=.0012)
    # ── 鼻锥：细钢杆框架 + 黑色细支柱 + 探头
    for o in [o for o in O if o.name.startswith(("Pitot_", "Sensor_Frame", "Sensor_Head", "Number_Duct", "Nose_Dome"))]:
        bpy.data.objects.remove(o)
    B, _, _, _ = bvh(["Body_Skin", "Nose_Cone"])

    def top(x, y):
        return B.ray_cast(Vector((x, y, 1.2)), Vector((0, 0, -1)))[0].z

    def rod(n, P, r, mt, flat=1.):
        V, F = sweep(np.array(P, float), r, m=12, flat=flat)
        return add_mesh(n, V, F, mt, "Aero")
    y0 = -.105
    h = top(0, y0)
    k = [math.pi * i / 16 for i in range(9)]
    rod("Sensor_Frame_A", [(-.023, y0, top(-.023, y0) - .004), (-.019, y0, h + .06), (-.012, y0 - .001, h + .128), (-.008, y0 - .002, h + .138)], .0016, "Fst_Steel")
    rod("Sensor_Frame_B", [(.024, y0 + .004, top(.024, y0) - .004), (.0225, y0 + .003, h + .06), (.020, y0 + .002, h + .112)] + [(.004 + .016 * math.cos(a), y0 + .001, h + .112 + .024 * math.sin(a)) for a in k[1:]], .0016, "Fst_Steel")
    rod("Sensor_Frame_C", [(-.004, y0 + .002, h - .004), (-.003, y0 + .001, h + .07), (-.001, y0, h + .134)], .0021, "Fst_Black")
    rod("Sensor_Head", [(-.014, y0 - .030, h + .134), (-.004, y0 - .004, h + .1385), (.007, y0 + .022, h + .142)], .0033, "WL_AluGrey")
    rod("Sensor_Head_Bore", [(-.0142, y0 - .0304, h + .1339), (-.0138, y0 - .0296, h + .1341)], .0022, "Void")
    for i, (x, y) in enumerate(((-.023, y0), (.024, y0 + .004), (-.004, y0 + .002))):
        z = top(x, y)
        rod("Sensor_Frame_Foot_%d" % i, [(x, y, z - .002), (x, y, z + .004)], .0042, "Ck_Rubber")
    # 天线：移到座舱前，约 30 厘米高
    if "Antenna_Whip" in O and not O["Antenna_Whip"].get("rb22"):
        yo, zo = .150, .626
        yn, xn = .565, .014
        zn = top(xn, yn) - .001
        for o in [o for o in O if o.name.startswith("Antenna_")]:
            f = 1.55 if o.name in ("Antenna_Whip", "Antenna_Tip") else 1.
            M = np.array([o.matrix_world @ v.co for v in o.data.vertices])
            M = np.c_[M[:, 0] + xn, yn + (M[:, 1] - yo) * (.35 if f > 1 else 1), zn + (M[:, 2] - zo) * f]
            i = o.matrix_world.inverted()
            for v, q in zip(o.data.vertices, M):
                v.co = i @ Vector(q)
            o.data.update()
        O["Antenna_Whip"]["rb22"] = 1
    # ── 3 号后面的进气缝：前低后高的扁罩，口朝前
    V, W = [], []
    nx, ny, w0 = 40, 10, .079
    for j in range(ny + 1):
        for i in range(nx + 1):
            u = i / nx * 2 - 1
            x = u * w0
            y = .136 + .012 * u * u + .052 * j / ny * (1 - .25 * u * u)
            V.append((x, y, top(x, y) + .0004 + .0150 * math.sqrt(max(0, 1 - abs(u) ** 5)) * (1 - math.sin(j / ny * math.pi / 2)) ** 1.0))
    add_mesh("Number_Duct_Hood", V, grid_faces(ny, nx), BLUE, "Body", solid=.0014)
    for i in range(nx + 1):
        x, y, z = V[i]
        W += [(x, y + .001, z - .0006), (x, y + .001, top(x, y) + .0002)]
    add_mesh("Number_Duct_Mouth", W, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(nx)], "Void", "Body", smooth=False)
    # 小玻璃罩
    x1, y1 = .030, .245
    z1 = top(x1, y1)
    V = [(x1 + rr0 * math.cos(a), y1 + rr0 * math.sin(a), z1 + hh) for rr0, hh in ((.0150, -.001), (.0148, .003), (.0125, .0075), (.0080, .0105), (.0002, .0115)) for a in A]
    add_mesh("Nose_Dome", V, grid_faces(4, 72, wrap=True), "Ck_Screen_Glass", "Body")
    V, F = sweep(np.array([(x1 + .0158 * math.cos(a), y1 + .0158 * math.sin(a), top(x1 + .0158 * math.cos(a), y1 + .0158 * math.sin(a)) + .0008) for a in A]), .0016, closed=True, m=8)
    add_mesh("Nose_Dome_Rim", V, F, "WL_AluGrey", "Body")
    bpy.context.view_layer.update()
    halo_joints(BLUE)
    floor_edges()
    lights(paint)
    arms(paint)
    for n in ("Dr_Glove_Strap_A", "Dr_Glove_Strap_B", "Dr_Glove_Tab_A", "Dr_Glove_Tab_B"):
        if n in O:
            O[n].data.materials[0] = bpy.data.materials[paint("#E8621A")]
    bpy.context.view_layer.update()


def wipe(*pre):
    for o in [o for o in bpy.data.objects if o.name.startswith(pre)]:
        bpy.data.objects.remove(o)


def halo_joints(blue):
    """Halo 和车身的两处过渡：立柱底座整流罩；后腿接缝以后的蓝色整流罩。"""
    import math
    from f1kit.common import add_mesh, bvh, grid_faces, to_world, verts
    from f1kit.make import skin, sweep
    from mathutils import Vector
    wipe("Halo_Foot", "Halo_Rear", "Halo_Seam")
    o = bpy.data.objects["Halo_Hoop"]
    H = to_world(o.matrix_world, verts(o.data))
    B, _, _, _ = bvh(["Body_Skin"])

    def top(x, y):
        h = B.ray_cast(Vector((x, y, 1.2)), Vector((0, 0, -1)))[0]
        return -9. if h is None else h.z
    # ── 立柱底座：上口贴着立柱，往下变长变宽，最后一小段外翻贴到甲板
    zt = .752
    q = H[(np.abs(H[:, 2] - zt) < .004) & (H[:, 1] < 1.0) & (np.abs(H[:, 0]) < .08)]
    f1, r1, w1 = q[:, 1].min() - .0022, q[:, 1].max() + .0022, np.abs(q[:, 0]).max() + .0022
    f0, r0, w0 = .728, .938, .033
    N, R = 72, []
    prof = [(0., .012), (.03, .0075), (.07, .0040), (.13, .0015), (.22, 0.), (.40, 0.), (.60, 0.), (.80, 0.), (.94, 0.), (1., 0.), (1., -.0016)]
    for u, fl in prof:
        k = u ** .80
        f, r = f0 + (f1 - f0) * k - fl, r0 + (r1 - r0) * u + fl * .8
        w = w0 + (w1 - w0) * u + fl
        ring = []
        for i in range(N):
            t = 2 * math.pi * i / N
            c, d = math.cos(t), math.sin(t)
            y = (f + r) / 2 - (r - f) / 2 * c
            x = w * math.copysign(abs(d) ** .82, d) * (1 + .20 * c)
            z0 = top(x, min(y, .944)) - .0006
            ring.append((x, y, z0 + (zt - z0) * u))
        R.append(np.array(ring))
    V, F = skin(R, caps=False)
    add_mesh("Halo_Foot", V, F, blue, "Body")
    V, F = sweep(R[-2] + np.array([0, 0, .0003]), .0007, closed=True, m=6)
    add_mesh("Halo_Seam_Foot", V, F, "Void", "Body")
    # ── 后腿整流罩：管子接着往后走，慢慢沉进车身隆起里
    ya = 1.538
    q = H[(np.abs(H[:, 1] - ya) < .006) & (H[:, 0] > .2)]
    c0, half = (q.max(0) + q.min(0)) / 2, (q.max(0) - q.min(0)) / 2 + .0020
    half[2] = min(half[2], half[0] * 1.05)
    top0 = q[:, 2].max() + .0020
    yy = np.linspace(ya, 1.86, 40)
    v = (yy - ya) / .32
    xc = c0[0] - .050 * v ** 1.25
    tz = top0 - .030 * v - .055 * np.clip((v - .10) / .90, 0, 1) ** 1.25     # 上沿先平后沉，约 y=1.75 没入车身
    R = [np.array([(x + half[0] * math.cos(a), y, z - half[2] + half[2] * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 65)[:-1]]) for x, y, z in zip(xc, yy, tz)]
    V, F = skin(R)
    add_mesh("Halo_Rear_Fairing", V, F, blue, "Body", mirror=True)
    V, F = sweep(R[0] + np.array([0, .0004, 0]), .0007, closed=True, m=6)
    add_mesh("Halo_Seam_Rear", V, F, "Void", "Body", mirror=True)


def floor_edges():
    """底板边缘：前段从侧箱根部顺势翻起的弧面；中后段圆头的凸条；最外侧一条薄边。"""
    import math
    from f1kit.common import add_mesh, bvh, grid_faces
    from f1kit.make import skin, sweep
    from mathutils import Vector
    wipe("Floor_Flare", "Floor_Rim", "Floor_Edge_Bump", "Floor_Edge_Fin")
    B, _, _, _ = bvh(["Body_Skin"])
    Y = np.linspace(1.24, 2.62, 70)
    zh = np.interp(Y, [1.24, 1.32, 1.42, 1.55, 1.72, 1.95, 2.2, 2.62], [.128, .160, .168, .152, .126, .108, .100, .097])
    k = np.exp(-.5 * (np.arange(-5, 6) / 2.) ** 2)
    zh = np.convolve(np.r_[[zh[0]] * 5, zh, [zh[-1]] * 5], k / k.sum(), "valid")
    V, n = [], 22
    for y, z1 in zip(Y, zh):
        h = B.ray_cast(Vector((1.2, y, z1)), Vector((-1, 0, 0)))[0]
        xb = (h.x if h is not None else .60) - .006
        xe = float(np.interp(y, [1.24, 1.36, 2.2, 2.62], [.708, .754, .754, .745]))
        P0, P1, P2 = np.array([xb, z1 + .006]), np.array([xb + .30 * (xe - xb), .0965]), np.array([xe, .0925])
        for i in range(n + 1):
            t = i / n
            x, z = (1 - t) ** 2 * P0 + 2 * t * (1 - t) * P1 + t * t * P2
            V.append((x, y, z))
    add_mesh("Floor_Flare", V, grid_faces(len(Y) - 1, n), "LV_Carbon", "Aero", mirror=True)
    y = np.r_[np.linspace(1.26, 1.36, 8), np.linspace(1.42, 2.14, 20)]
    e = np.interp(y, [1.26, 1.36, 2.2], [.716, .7545, .7545])
    V, F = sweep(np.stack([e, y, np.full_like(y, .0915)], 1), .0032, m=10)
    add_mesh("Floor_Rim", V, F, "LV_Carbon", "Aero", mirror=True)
    # 圆头凸条：从 y=2.16 起，圆头朝前，往后等宽，末端收平
    R = []
    for y, w, h in [(2.158, .003, .002), (2.160, .011, .010), (2.166, .018, .0165), (2.178, .0225, .0215), (2.20, .025, .0245), (2.26, .026, .0255), (2.40, .026, .025), (2.55, .025, .023), (2.64, .022, .015), (2.70, .016, .004)]:
        R.append(np.array([(.728 + w * math.copysign(abs(math.cos(a)) ** .62, math.cos(a)), y, .0905 + h * math.copysign(abs(math.sin(a)) ** .62, math.sin(a)) * (1 if math.sin(a) > 0 else .3)) for a in np.linspace(0, 2 * math.pi, 49)[:-1]]))
    V, F = skin(R)
    add_mesh("Floor_Edge_Bump", V, F, "LV_Carbon", "Aero", mirror=True)
    q = [(2.30, .094), (2.345, .122), (2.52, .126), (2.60, .120), (2.62, .094)]          # 凸条内侧的小立片
    add_mesh("Floor_Edge_Fin", [(.692, y, z) for y, z in q], [tuple(range(5))], "LV_Carbon_Satin", "Aero", mirror=True, smooth=False, solid=.003)


def glassy(name, c, rough=.12):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for k, v in (("Base Color", (*c, 1)), ("Roughness", rough), ("Coat Weight", 1.), ("Coat Roughness", .02), ("Coat IOR", 1.7), ("Metallic", .35)):
            b.inputs[k].default_value = v
    return name


def lights(paint):
    """尾灯、尾翼端板灯条、后视镜侧灯。都是不亮的状态：透明棱面灯罩，底下能看到暗红灯珠。"""
    import math
    from f1kit.common import add_mesh, bvh, grid_faces
    from f1kit.make import skin, sweep
    from mathutils import Vector
    wipe("Rain_L", "EPL_", "Mirror_Lamp", "RW_Endplate_Light", "RW_Endplate_Serration")
    rng = np.random.default_rng(22)
    clear, red, tan = glassy("RB22_Lens_Clear", (.80, .74, .74)), glassy("RB22_LED_Red", (.22, .006, .010), .25), paint("#6E675F")
    neon = paint("#D7F000")
    y0, zc = 4.0275, .2915
    T = np.linspace(0, 2 * math.pi, 97)[:-1]

    def oval(a, b, y, n=2.):
        return np.array([(a * math.copysign(abs(math.cos(t)) ** (2 / n), math.cos(t)), y, zc + b * math.copysign(abs(math.sin(t)) ** (2 / n), math.sin(t))) for t in T])
    # 荧光黄外框：圆角竖长方形，中间开椭圆孔，边缘有小倒角
    fo = lambda g, y: oval(.0555 + g, .0715 + g, y, 6.5)
    R = [oval(.0418, .0590, y0 - .002), oval(.0418, .0590, y0 + .0052), oval(.0428, .0600, y0 + .0062), fo(-.0016, y0 + .0062), fo(0, y0 + .0046), fo(.0, y0 - .004)]
    V, F = skin(R, caps=False)
    add_mesh("Rain_Light_Frame", V, F, neon, "Aero")
    # 黑色底座 + 一圈台阶
    R = [oval(.0425, .0598, y0 + .0012), oval(.0385, .0555, y0 + .0012), oval(.0378, .0547, y0 + .0036), oval(.0368, .0537, y0 + .0036), oval(.0366, .0535, y0 + .0005), oval(.001, .001, y0 + .0005)]
    V, F = skin(R, caps=False)
    add_mesh("Rain_Light_Base", V, F, "LV_Black", "Aero")
    # 透明灯环：四圈棱面，高低随机，平面着色，侧光一照会闪
    n, V, F = 72, [], []
    lev = np.linspace(0, 1, 6)
    for j, l in enumerate(lev):
        for i in range(n):
            t = 2 * math.pi * (i + .5 * (j % 2)) / n
            a, b = .0180 + (.0362 - .0180) * l, .0290 + (.0529 - .0290) * l
            y = y0 + .0042 + (.0034 * math.sin(math.pi * l) + rng.uniform(-.0009, .0009) if 0 < j < 5 else 0)
            V.append((a * math.cos(t), y, zc + b * math.sin(t)))
    for j in range(5):
        for i in range(n):
            a, b, c, d = j * n + i, j * n + (i + 1) % n, (j + 1) * n + i, (j + 1) * n + (i + 1) % n
            F += [(a, b, d), (a, d, c)] if j % 2 else [(a, b, c), (b, d, c)]
    V += [(x, y0 + .0008, z) for x, _, z in V[:n]] + [(x, y0 + .0008, z) for x, _, z in V[5 * n:6 * n]]
    for i in range(n):
        F += [(i, (i + 1) % n, 6 * n + (i + 1) % n, 6 * n + i), (5 * n + i, 5 * n + (i + 1) % n, 7 * n + (i + 1) % n, 7 * n + i)]
    add_mesh("Rain_Lens_Ring", V, F, clear, "Aero", smooth=False)

    def beads(name, P, r, h, m, nrm=(0, 1, 0)):
        """小棱锥：中心凸起的六边形。"""
        N = np.array(nrm, float)
        u = np.cross(N, (0, 0, 1.) if abs(N[2]) < .9 else (1., 0, 0))
        u /= np.linalg.norm(u)
        w = np.cross(N, u)
        V, F = [], []
        for p in P:
            k = len(V)
            V += [tuple(np.array(p) + r * (math.cos(a) * u + math.sin(a) * w)) for a in np.arange(6) * math.pi / 3] + [tuple(np.array(p) + N * h)]
            F += [(k + i, k + (i + 1) % 6, k + 6) for i in range(6)]
        return add_mesh(name, V, F, m, "Aero", smooth=False)
    P = [(a * math.cos(t), y0 + .0073, zc + b * math.sin(t)) for a, b, c, o in ((.0232, .0358, 16, 0), (.0310, .0460, 22, .5)) for t in (np.arange(c) + o) * 2 * math.pi / c]
    beads("Rain_Light_LED", P, .00135, .0009, red)
    # 中间盖板：灰褐色，下方是低位摄像头小窗，上方定位缺口，两颗螺钉
    R = [oval(.0185, .0295, y0 + .001), oval(.0182, .0292, y0 + .0062), oval(.0172, .0282, y0 + .0070), oval(.0001, .0001, y0 + .0074)]
    V, F = skin(R, caps=False)
    add_mesh("Rain_Light_Cover", V, F, tan, "Aero")
    disc = lambda name, x, z, r, y, m, h=.0006: add_mesh(name, [(x + q * math.cos(t), y + e, z + q * math.sin(t)) for q, e in ((r, 0), (r * .85, h), (.0001, h * 1.3)) for t in T], grid_faces(2, 96, wrap=True), m, "Aero")
    disc("Rain_Light_Cam_Ring", 0, zc - .0165, .0058, y0 + .0071, "Ck_Rubber", .0014)
    disc("Rain_Light_Cam_Glass", 0, zc - .0165, .0037, y0 + .0086, "Ck_Screen_Glass", .0010)
    disc("Rain_Light_Notch", 0, zc + .0255, .0020, y0 + .0066, "Void")
    for i, (x, z) in enumerate(((-.0112, zc + .004), (.0112, zc + .004))):
        disc("Rain_Light_Cover_Screw_%d" % i, x, z, .0019, y0 + .0072, "WL_AluGrey")
    for i, x in enumerate((-.0435, .0435)):                                # 外框上角两颗沉头螺栓
        disc("Rain_Light_Bolt_%d" % i, x, zc + .0585, .0042, y0 + .0063, "Fst_Black")
        disc("Rain_Light_Bolt_Pit_%d" % i, x, zc + .0585, .0020, y0 + .0071, "Void", .0002)
    # ── 尾翼端板灯条：黑色长盒，朝后一列棱面透明灯珠
    B, _, _, _ = bvh(["RW_Endplate"])
    zz = np.linspace(.735, .868, 60)
    ye = []
    for z in zz:                                                          # 后缘位置跟着端板走
        h = B.ray_cast(Vector((.5735, 4.6, z)), Vector((0, -1, 0)))[0]
        if h is None:
            h = B.ray_cast(Vector((.5700, 4.6, z)), Vector((0, -1, 0)))[0]
        ye.append(4.218 if h is None else h.y)
    ye = np.array(ye)
    xm = .5725
    sec = [(-.0062, -.016), (.0062, -.016), (.0068, -.012), (.0068, .0030), (-.0068, .0030), (-.0068, -.012)]
    R = [np.array([(xm + a, y + b, z) for a, b in sec]) for y, z in zip(ye, zz)]
    V, F = skin(R)
    add_mesh("EPL_Housing", V, F, "LV_Black", "Aero", mirror=True, smooth=False)
    m = 27
    P = [(xm, np.interp(z, zz, ye) + .0034, z) for z in np.linspace(.7390, .8640, m)]
    V, F, L = [], [], []
    for x, y, z in P:                                                     # 每颗灯珠是一个四棱台，竖着排成锯齿
        k = len(V)
        V += [(x + a, y + b, z + c) for a, b, c in ((-.0056, 0, -.0022), (.0056, 0, -.0022), (.0056, 0, .0022), (-.0056, 0, .0022), (-.0028, .0036, 0), (.0028, .0036, 0))]
        F += [(k, k + 1, k + 5, k + 4), (k + 1, k + 2, k + 5), (k + 2, k + 3, k + 4, k + 5), (k + 3, k, k + 4)]
        L += [(x, y + .0034, z)]
    add_mesh("EPL_Lens", V, F, clear, "Aero", mirror=True, smooth=False)
    o = beads("EPL_LED", [(s * x, y, z) for x, y, z in L for s in (1, -1)], .0010, .0008, red)
    for i, z in enumerate((zz[1] + .001, zz[-2] - .001)):
        V, F = sweep(np.array([(xm + .0066, np.interp(z, zz, ye) - .006, z), (xm + .0080, np.interp(z, zz, ye) - .006, z)]), .0024, m=12)
        add_mesh("EPL_Screw_%d" % i, V, F, "Fst_Steel", "Aero", mirror=True)
    # ── 后视镜外端的侧灯
    B, _, _, _ = bvh(["Mirror_Shell"])
    yc, zc2 = 1.000, .724

    def on(y, z, off):
        h = B.ray_cast(Vector((.80, y, z)), Vector((-1, 0, 0)))[0]
        return ((h.x if h is not None else .705) + off, y, z)

    def rr(a, b, off, n=5.):
        return np.array([on(yc + a * math.copysign(abs(math.cos(t)) ** (2 / n), math.cos(t)), zc2 + b * math.copysign(abs(math.sin(t)) ** (2 / n), math.sin(t)), off) for t in T])
    V, F = skin([rr(.0245, .0160, -.001), rr(.0240, .0155, .0016), rr(.0205, .0122, .0016), rr(.0200, .0118, .0002)], caps=False)
    add_mesh("Mirror_Lamp_Frame", V, F, "LV_Carbon_Satin", "Body", mirror=True)
    V, F = [], []
    for i in range(14):                                                   # 竖条纹灯罩
        k, a = len(V), -.0195 + i * .0028
        V += [on(yc + a + d, zc2 + e, h) for d, h in ((0, .0003), (.0014, .0014), (.0028, .0003)) for e in (-.0112, .0112)]
        F += [(k, k + 1, k + 3, k + 2), (k + 2, k + 3, k + 5, k + 4)]
    add_mesh("Mirror_Lamp_Lens", V, F, glassy("RB22_Lens_Amber", (.62, .55, .42)), "Body", mirror=True, smooth=False)


def arms(paint):
    """悬挂连接杆：两端套筒、胶套、卡箍、固定螺钉和沿杆走的线。套筒从杆自身的截面长出来，所以一定贴合。"""
    import math
    import bmesh
    from f1kit.common import add_mesh
    from f1kit.make import skin, sweep
    from mathutils import Vector
    wipe("Arm_")
    O = bpy.data.objects
    names = [a + "_%s_R" % e for e in ("Front", "Aero") for a in ("UpperFore", "UpperAft", "LowerFore", "LowerAft", "Pushrod")] + ["Trackrod_Front_R", "Toelink_Rear_R"]

    def cut(o, c, d):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.transform(o.matrix_world)
        r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=c, plane_no=d)
        P = np.array([v.co[:] for v in r["geom_cut"] if isinstance(v, bmesh.types.BMVert)])
        bm.free()
        return P

    def ring(P, d, grow, n=48):
        """截面点 → 按角度排好的闭合环，再往外放 grow。"""
        c = P.mean(0)
        u = np.cross(d, (0, 0, 1.))
        u /= np.linalg.norm(u)
        w = np.cross(d, u)
        q = np.stack([(P - c) @ u, (P - c) @ w], 1)
        s = q.max(0) - q.min(0)
        a = np.arctan2(q[:, 1] / s[1], q[:, 0] / s[0])
        i = np.argsort(a)
        a, q = a[i], q[i]
        t = np.linspace(-math.pi, math.pi, n + 1)[:-1]
        q = np.stack([np.interp(t, a, q[:, k], period=2 * math.pi) for k in (0, 1)], 1)
        g = np.roll(q, -1, 0) - np.roll(q, 1, 0)
        m = np.stack([g[:, 1], -g[:, 0]], 1)
        m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
        q = q + m * grow
        return c + q[:, :1] * u + q[:, 1:] * w
    alu, seal, dark = "WL_AluGrey", "Ck_Rubber", paint("#101114")
    for nm in names:
        o = O.get(nm)
        if o is None:
            continue
        A = np.array([o.matrix_world @ v.co for v in o.data.vertices])
        lo, hi = A[:, 0].min(), A[:, 0].max()
        e0, e1 = A[A[:, 0] < lo + .012].mean(0), A[A[:, 0] > hi - .012].mean(0)
        L = np.linalg.norm(e1 - e0)
        d = (e1 - e0) / L
        at = lambda m: e0 + d * m
        par = o.parent
        out = []

        def sleeve(tag, m0, m1, grow, mt, bev=.0010):
            R = []
            for m, g in ((m0, .0002), (m0 + bev * .2, grow - bev * .6), (m0 + bev, grow), (m1 - bev, grow), (m1 - bev * .2, grow - bev * .6), (m1, .0002)):
                P = cut(o, at(m), d)
                if len(P) < 8:
                    return None
                R.append(ring(P, d, g))
            V, F = skin(R, caps=False)
            out.append(add_mesh("Arm_%s_%s" % (tag, nm), V, F, mt, "Suspension"))
            return R
        sleeve("Boot", .030, .044, .0030, seal, .0022)                    # 出车身处的胶套
        sleeve("Ring_In", .0445, .0475, .0018, alu)
        R = sleeve("Collar", L - .062, L - .022, .0015, dark, .0014)      # 外端粘接套
        sleeve("Ring_Out", L - .0650, L - .0625, .0019, alu)
        if R is not None:                                                 # 套筒上下各两颗沉头螺钉
            for j, (m, sg) in enumerate(((L - .050, 1), (L - .034, 1), (L - .050, -1), (L - .034, -1))):
                Q = ring(cut(o, at(m), d), d, .0015)
                p = Q[np.argmax(Q[:, 2] * sg)]
                c = Q.mean(0)
                p = np.array([c[0], c[1], p[2]])
                V, F = sweep(np.array([p - (0, 0, sg * .001), p + (0, 0, sg * .0009)]), .0031, m=16)
                out.append(add_mesh("Arm_Screw_%d_%s" % (j, nm), V, F, "Fst_Steel", "Suspension"))
                V, F = sweep(np.array([p + (0, 0, sg * .0008), p + (0, 0, sg * .0011)]), .0014, m=6)
                out.append(add_mesh("Arm_Hex_%d_%s" % (j, nm), V, F, "Void", "Suspension", smooth=False))
        if nm in ("UpperAft_Front_R", "Pushrod_Front_R", "LowerFore_Front_R", "UpperAft_Rear_R", "Pushrod_Rear_R"):   # 沿后缘走的传感器线
            P = []
            for m in np.linspace(.052, L - .070, 26):
                Q = ring(cut(o, at(m), d), d, .0012)
                P.append(Q[np.argmax(Q[:, 1])])
            V, F = sweep(np.array(P), .0015, m=10)
            out.append(add_mesh("Arm_Wire_%s" % nm, V, F, seal, "Suspension"))
            for j, f in enumerate((.22, .42, .62, .82)):
                sleeve("Clip%d" % j, L * f - .0022, L * f + .0022, .0029, dark, .0008)
        for q in out:
            if par:
                q.parent, q.matrix_parent_inverse = par, par.matrix_world.inverted()
            M = q.data.copy()                                             # 左边：镜像一份
            for v in M.vertices:
                v.co.x *= -1
            M.flip_normals()
            z = bpy.data.objects.new(q.name[:-1] + "L", M)
            q.users_collection[0].objects.link(z)
            pl = O.get(par.name[:-1] + "L") if par else None
            if pl:
                z.parent, z.matrix_parent_inverse = pl, pl.matrix_world.inverted()
