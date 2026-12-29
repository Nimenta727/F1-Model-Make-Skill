"""细节件：尺寸和颜色都由参数给，形状要照原图填。车的 parts.py 里 from f1kit import details 后调用。

都写成“重复运行结果一样”，可以放进 refresh(ctx)。照片上没有的就不要调用。
paint(颜色, 光泽)         一种漆
spokes(...)               前后轮辐条（单筋或双筋）、轮心锁圈
exhaust(...)              排气尾管：沿给定的中心线和半径，尾端可斜切
tail_light(...)           椭圆尾灯（2026 统一件），外框颜色和形状可改
endplate_leds(...)        尾翼端板后缘灯条
mirror_lamp(...)          后视镜外端侧灯
arms(...)                 悬挂连接杆：胶套、套筒、卡箍、螺钉
rod / disc / top_of       细杆、小圆盘、车身表面高度
"""
import math

import bpy
import numpy as np
from mathutils import Vector

from .common import add_mesh, bvh, grid_faces
from .make import mat, skin, sweep

T = np.linspace(0, 2 * math.pi, 97)[:-1]


def paint(c, f="satin", **k):
    return mat({"name": "Detail", "mat": dict({"color": c, "finish": f}, **k)})


def wipe(*pre):
    for o in [o for o in bpy.data.objects if o.name.startswith(pre)]:
        bpy.data.objects.remove(o)


def glassy(name, c, rough=.12):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for k, v in (("Base Color", (*c, 1)), ("Roughness", rough), ("Coat Weight", 1.), ("Coat Roughness", .02), ("Coat IOR", 1.7), ("Metallic", .35)):
            b.inputs[k].default_value = v
    return name


def under(obs, name):
    q = bpy.data.objects[name]
    for o in obs:
        o.parent, o.matrix_parent_inverse = q, q.matrix_world.inverted()


def rod(name, P, r, m, col="Aero", flat=1., **k):
    V, F = sweep(np.array(P, float), r, m=12, flat=flat)
    return add_mesh(name, V, F, m, col, **k)


def top_of(*names):
    """返回函数 (x, y) → 车身上表面高度。"""
    B, _, _, _ = bvh(list(names) or ["Body_Skin", "Nose_Cone"])

    def f(x, y):
        h = B.ray_cast(Vector((x, y, 1.6)), Vector((0, 0, -1)))[0]
        return -9. if h is None else h.z
    return f


def bar(P, w, d):
    """沿 P 走的矩形筋：P 每行 (x, 半径, 切向偏移)，w 切向宽，d 往里的厚度。"""
    return skin([np.array([(x, r, t - w / 2), (x, r, t + w / 2), (x - d, r, t + w / 2), (x - d, r, t - w / 2)]) for x, r, t in P])


def spokes(end, count, face, r=(.056, .170), gap=.0112, root=.0165, tip=.0075, width=.0088, depth=.024, webs=(), start=-90., m=None, name=None):
    """end："Front" / "Rear"；count 根数；face(r) → 辐条正面的 x；gap 双筋半间距，0 为单筋；root / tip 两端散开多少；webs 横隔所在半径。"""
    cy, cz = (0., .352) if end == "Front" else (3.4, .355)
    V, F = [], []
    rr = np.linspace(r[0], r[1], 22)
    for i in range(count):
        a, parts = math.radians(start + i * 360 / count), []
        for sg in ((1, -1) if gap else (0,)):
            parts.append(bar([(face(q), q, sg * (gap + root * math.exp(-(q - r[0]) / .013) + tip * math.exp(-(r[1] - q) / .011))) for q in rr], width, depth))
        for r0 in webs:
            parts.append(bar([(face(q) - .0025, q, 0) for q in (r0, r0 + .008)], 2 * gap, depth * .7))
        for v, f in parts:
            k = len(V)
            V += [(x, cy + q * math.cos(a) - t * math.sin(a), cz + q * math.sin(a) + t * math.cos(a)) for x, q, t in v]
            F += [tuple(k + j for j in z) for z in f]
    for sg, sd in ((1, "R"), (-1, "L")):
        n = "%s_%s" % (name or "WL_Spokes_" + end, sd)
        if n in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[n])
        o = add_mesh(n, [(sg * x, y, z) for x, y, z in V], F, m or paint("#0A0B0D", "gloss"), "Wheels", bevel=min(.0016, width * .18))
        under([o], "Spin_%s_%s" % (end, sd))


def ring(name, end, prof, m, n=96):
    """绕轮轴的回转件：prof 每行 (x, 半径)。左右各一个，跟着轮子转。"""
    cy, cz = (0., .352) if end == "Front" else (3.4, .355)
    t = np.linspace(0, 2 * math.pi, n + 1)[:-1]
    for sg, sd in ((1, "R"), (-1, "L")):
        k = "%s_%s" % (name, sd)
        if k in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[k])
        o = add_mesh(k, [(sg * x, cy + r * math.cos(a), cz + r * math.sin(a)) for x, r in prof for a in t], grid_faces(len(prof) - 1, n, wrap=True), m, "Wheels")
        under([o], "Spin_%s_%s" % (end, sd))


def ticks(name, end, x, r, count, width, m, start=0.):
    """一圈小刻度：贴在轮心圈或轮辋上。r = (内, 外)，width 为弧度。"""
    cy, cz = (0., .352) if end == "Front" else (3.4, .355)
    for sg, sd in ((1, "R"), (-1, "L")):
        k = "%s_%s" % (name, sd)
        if k in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[k])
        V = [(sg * x, cy + q * math.cos(a + e), cz + q * math.sin(a + e)) for a in start + np.arange(count) * 2 * math.pi / count for q, e in ((r[0], -width / 2), (r[0], width / 2), (r[1], width / 2), (r[1], -width / 2))]
        o = add_mesh(k, V, [tuple(range(4 * i, 4 * i + 4)) for i in range(count)], m, "Wheels", smooth=False, solid=.0008)
        under([o], "Spin_%s_%s" % (end, sd))


def exhaust(P, cut=.030, tint=((.30, .23, .19), (.52, .43, .36), (.74, .71, .67), (.78, .75, .71), (.58, .53, .48)), rough=.33, welds=()):
    """P 每行 (y, z, 半径)。cut 下沿比上沿短多少；tint 从前到后的金属回火色。"""
    wipe("Exhaust_")
    m = bpy.data.materials.get("Exhaust_Metal") or bpy.data.materials.new("Exhaust_Metal")
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    b, o, g, x, r, c = [t.nodes.new(k) for k in ("ShaderNodeBsdfPrincipled", "ShaderNodeOutputMaterial", "ShaderNodeNewGeometry", "ShaderNodeSeparateXYZ", "ShaderNodeMapRange", "ShaderNodeValToRGB")]
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = P[0][0], P[-1][0]
    e = c.color_ramp.elements
    e[0].color, e[1].color = (*tint[0], 1), (*tint[-1], 1)
    for i, k in enumerate(tint[1:-1]):
        e.new((i + 1) / (len(tint) - 1)).color = (*k, 1)
    for a, z in ((g.outputs["Position"], x.inputs[0]), (x.outputs[1], r.inputs["Value"]), (r.outputs[0], c.inputs[0]), (c.outputs[0], b.inputs["Base Color"]), (b.outputs[0], o.inputs[0])):
        t.links.new(a, z)
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = 1., rough
    yy = np.linspace(P[0][0], P[-1][0], 40)
    zz, rd = [np.interp(yy, [k[0] for k in P], [k[i] for k in P]) for i in (1, 2)]
    A = np.linspace(0, 2 * math.pi, 73)[:-1]
    ye = P[-1][0]
    f = lambda y, a: y - cut * float(np.clip((y - ye + .07) / .07, 0, 1)) * (1 - math.sin(a)) / 2
    tube = lambda y, z, q: np.array([(q * math.cos(a), f(y, a), z + q * math.sin(a)) for a in A])
    R = [tube(y, z, q) for y, z, q in zip(yy, zz, rd)] + [tube(y, z, q) for y, z, q in list(zip(yy, zz, rd - .0022))[::-1]]
    V, F = skin(R, caps=False)
    add_mesh("Exhaust_Pipe", V, F, m, "Internals")
    yb = ye - .25
    zb, rb = np.interp(yb, yy, zz), np.interp(yb, yy, rd)
    add_mesh("Exhaust_Bore", [(rb * math.cos(a), yb, zb + rb * math.sin(a)) for a in A], [tuple(range(72))], "Void", "Internals", smooth=False)
    for i, y in enumerate(welds):
        z, q = np.interp(y, yy, zz), np.interp(y, yy, rd)
        V, F = sweep(np.array([(q * math.cos(a), y, z + q * math.sin(a)) for a in A]), .0012, closed=True, m=8)
        add_mesh("Exhaust_Weld_%d" % i, V, F, m, "Internals")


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


def tail_light(y0=4.0275, zc=.2915, frame="#D7F000", half=(.0555, .0715), square=6.5):
    """不亮的椭圆尾灯：外框、黑底座、棱面透明灯环、灯珠、中间盖板和小摄像头。"""
    wipe("Rain_L")
    neon = paint(frame) if frame.startswith("#") else frame
    rng = np.random.default_rng(22)
    clear, red, tan = glassy("Detail_Lens_Clear", (.80, .74, .74)), glassy("Detail_LED_Red", (.22, .006, .010), .25), paint("#6E675F")

    def oval(a, b, y, n=2.):
        return np.array([(a * math.copysign(abs(math.cos(t)) ** (2 / n), math.cos(t)), y, zc + b * math.copysign(abs(math.sin(t)) ** (2 / n), math.sin(t))) for t in T])
    # 荧光黄外框：圆角竖长方形，中间开椭圆孔，边缘有小倒角
    fo = lambda g, y: oval(half[0] + g, half[1] + g, y, square)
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


def endplate_leds(x=.5725, y=4.218, z0=.735, z1=.868, m=27):
    """尾翼端板后缘灯条：黑色长盒，朝后一列棱面灯珠。x、y 是端板后缘位置，z0–z1 是灯条高度。"""
    wipe("EPL_", "RW_Endplate_Light", "RW_Endplate_Serration")
    clear, red = glassy("Detail_Lens_Clear", (.80, .74, .74)), glassy("Detail_LED_Red", (.22, .006, .010), .25)
    B, _, _, _ = bvh(["RW_Endplate"])
    zz = np.linspace(z0, z1, 60)
    ye = []
    for z in zz:                                                          # 后缘位置跟着端板走
        h = B.ray_cast(Vector(((x + .001), 4.6, z)), Vector((0, -1, 0)))[0]
        if h is None:
            h = B.ray_cast(Vector(((x - .0025), 4.6, z)), Vector((0, -1, 0)))[0]
        ye.append(y if h is None else h.y)
    ye = np.array(ye)
    xm = x
    sec = [(-.0062, -.016), (.0062, -.016), (.0068, -.012), (.0068, .0030), (-.0068, .0030), (-.0068, -.012)]
    R = [np.array([(xm + a, y + b, z) for a, b in sec]) for y, z in zip(ye, zz)]
    V, F = skin(R)
    add_mesh("EPL_Housing", V, F, "LV_Black", "Aero", mirror=True, smooth=False)
    P = [(xm, np.interp(z, zz, ye) + .0034, z) for z in np.linspace(z0 + .004, z1 - .004, m)]
    V, F, L = [], [], []
    for px, py, pz in P:  # 每颗灯珠是一个四棱台，竖着排成锯齿
        k = len(V)
        V += [(px + a, py + b, pz + c) for a, b, c in ((-.0056, 0, -.0022), (.0056, 0, -.0022), (.0056, 0, .0022), (-.0056, 0, .0022), (-.0028, .0036, 0), (.0028, .0036, 0))]
        F += [(k, k + 1, k + 5, k + 4), (k + 1, k + 2, k + 5), (k + 2, k + 3, k + 4, k + 5), (k + 3, k, k + 4)]
        L += [(px, py + .0034, pz)]
    add_mesh("EPL_Lens", V, F, clear, "Aero", mirror=True, smooth=False)
    o = beads("EPL_LED", [(s * x, y, z) for x, y, z in L for s in (1, -1)], .0010, .0008, red)
    for i, z in enumerate((zz[1] + .001, zz[-2] - .001)):
        V, F = sweep(np.array([(xm + .0066, np.interp(z, zz, ye) - .006, z), (xm + .0080, np.interp(z, zz, ye) - .006, z)]), .0024, m=12)
        add_mesh("EPL_Screw_%d" % i, V, F, "Fst_Steel", "Aero", mirror=True)


def mirror_lamp(yc=1.0, zc=.724, edge=.705, tint=(.62, .55, .42)):
    """后视镜外端的竖条纹侧灯。"""
    wipe("Mirror_Lamp")
    B, _, _, _ = bvh(["Mirror_Shell"])

    def on(y, z, off):
        h = B.ray_cast(Vector((1.2, y, z)), Vector((-1, 0, 0)))[0]
        return ((h.x if h is not None else edge) + off, y, z)

    def rr(a, b, off, n=5.):
        return np.array([on(yc + a * math.copysign(abs(math.cos(t)) ** (2 / n), math.cos(t)), zc + b * math.copysign(abs(math.sin(t)) ** (2 / n), math.sin(t)), off) for t in T])
    V, F = skin([rr(.0245, .0160, -.001), rr(.0240, .0155, .0016), rr(.0205, .0122, .0016), rr(.0200, .0118, .0002)], caps=False)
    add_mesh("Mirror_Lamp_Frame", V, F, "LV_Carbon_Satin", "Body", mirror=True)
    V, F = [], []
    for i in range(14):                                                   # 竖条纹灯罩
        k, a = len(V), -.0195 + i * .0028
        V += [on(yc + a + d, zc + e, h) for d, h in ((0, .0003), (.0014, .0014), (.0028, .0003)) for e in (-.0112, .0112)]
        F += [(k, k + 1, k + 3, k + 2), (k + 2, k + 3, k + 5, k + 4)]
    add_mesh("Mirror_Lamp_Lens", V, F, glassy("Detail_Lens_Side", tint), "Body", mirror=True, smooth=False)


def arms(names=None):
    """悬挂连接杆：两端套筒、胶套、卡箍、固定螺钉和沿杆走的线。套筒从杆自身的截面长出来，所以一定贴合。"""
    import bmesh
    wipe("Arm_")
    O = bpy.data.objects
    names = names or [a + "_%s_R" % e for e in ("Front", "Aero") for a in ("UpperFore", "UpperAft", "LowerFore", "LowerAft", "Pushrod")] + ["Trackrod_Front_R", "Toelink_Rear_R"]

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
