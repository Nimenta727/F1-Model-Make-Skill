"""涂装：在侧视图 / 俯视图里画色块，程序把它落到车身曲面上。

色块写法（car.json → livery.zones，后面的盖住前面的）：
  {"name": "侧箱主色", "color": "#1B2A6B", "finish": "gloss|metal|matte|carbon", "view": "side|top",
   "polygon": [[y, z], ...] 或 [[y, x], ...], "round": 圆角次数, "on": ["body","cover","airbox","fin"],
   "limit": {"x": [最小, 最大], "y": .., "z": .., "nz": ..}}
"pearl": 写在 livery.json 最外层，{"flake": 闪粉强弱, "edge": 斜看时变暗到几成, "rough": 粗糙度}，让 metal 色块变成珠光底漆 + 清漆两层。
"pattern": {"kind": "squares"（正方块）或 "diamonds"（尖角朝上的菱形，大小渐变、半透明，可加 "alpha"、"spread"）, "size": 边长米, "density": 0–1, "seed": 1, "tilt": 度} 只在色块范围内撒方块暗纹。
不写 polygon 表示整块（再用 limit 收窄）。左右自动对称。
"""
import numpy as np

from .common import F1Error, color, match, verts
from .mathx import poly_sdf, round_poly

W, H = 4096, 2048
FIN = {"gloss": (0, 0), "matte": (0, 0), "metal": (1, 0), "carbon": (0, 1)}


def _grid(P, w=W, h=H):
    """位置网格（沿车长, 沿截面, 3）插值到贴图大小，返回 位置、法线 z 分量。"""
    n, k = P.shape[:2]
    y = P[:, k // 2, 1]
    u = (np.arange(w) + .5) / w
    v = (np.arange(h) + .5) / h * (k - 1)
    a = np.interp(y[0] + (y[-1] - y[0]) * u, y, np.arange(n))
    i = np.clip(a.astype(int), 0, n - 2)
    t = (a - i)[:, None, None].astype(np.float32)
    j = np.clip(v.astype(int), 0, k - 2)
    s = (v - j)[None, :, None].astype(np.float32)
    P = P.astype(np.float32)
    R = P[i] * (1 - t) + P[i + 1] * t
    A = R[:, j] * (1 - s) + R[:, j + 1] * s
    e1, e2 = np.gradient(P, axis=0), np.gradient(P, axis=1)
    N = np.cross(e1, e2)
    N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-12)
    nz = np.abs(N[..., 2])
    nz = nz[i][:, j]
    return A.transpose(1, 0, 2), nz.T                               # 行 = 截面方向，列 = 车长


def _squares(a, b, sp):
    """按网格随机撒小方块：每格一块，位置、大小、转角都略有变化。越靠低频噪声的谷底越稀，像织锦那样成片出现。"""
    kind = sp.get("kind", "squares")
    if kind not in ("squares", "diamonds"):
        raise F1Error("涂装花纹只支持 squares 和 diamonds")
    s, t = float(sp.get("size", .02)), np.radians(sp.get("tilt", 12.) + (45 if kind == "diamonds" else 0))
    u, v = (a * np.cos(t) + b * np.sin(t)) / (s * 1.35), (b * np.cos(t) - a * np.sin(t)) / (s * 1.35)
    i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)

    def rnd(k):
        h = (i * 73856093) ^ (j * 19349663) ^ (k * 83492791 + int(sp.get("seed", 1)) * 2654435761)
        h = (h ^ (h >> 13)) * 1274126177 & 0x7fffffff
        return (h % 100003) / 100003.
    if kind == "diamonds":                                        # 成片出现：片中间大而密，往外变小变稀；深浅也不一样
        f = float(sp.get("spread", .30))
        q = a / f + .9 * np.sin(b / f * 1.7 + int(sp.get("seed", 1)))
        w = np.clip(.5 + .5 * np.sin(q * 2.1) * np.cos(b / f * 2.6 + .7 * np.sin(a / f)) + .15, 0, 1)
        on = rnd(1) < float(sp.get("density", .5)) * (.15 + 1.2 * w)
        hs = (.13 + .27 * rnd(2)) * (.45 + .65 * w)
        d = np.maximum(np.abs(u - i - .5 - (rnd(3) - .5) * .12), np.abs(v - j - .5 - (rnd(4) - .5) * .12))
        return (np.clip((hs - d) * s * 1.35 / .0008 + .5, 0, 1) * on * float(sp.get("alpha", .8)) * (.55 + .45 * rnd(5))).astype(np.float32)
    w = .5 + .25 * np.sin(i * .37 + 1.3 * np.sin(j * .23)) + .25 * np.sin(j * .41 + .9 * np.sin(i * .19))
    on = rnd(1) < float(sp.get("density", .5)) * (.35 + 1.1 * w)
    hs = .24 + .24 * rnd(2)
    d = np.maximum(np.abs(u - i - .5 - (rnd(3) - .5) * .2), np.abs(v - j - .5 - (rnd(4) - .5) * .2))
    return (np.clip((hs - d) * s * 1.35 / .0008 + .5, 0, 1) * on).astype(np.float32)


def paint(P, zones, base, tag):
    A, nz = _grid(P)
    x, y, z = np.abs(A[..., 0]), A[..., 1], A[..., 2]
    C = np.empty(x.shape + (3,), np.float32)
    C[:] = color(base)
    met, car = np.zeros(x.shape, np.float32), np.zeros(x.shape, np.float32)
    ch = {"x": x, "y": y, "z": z, "nz": nz}
    for q in zones:
        if q.get("on") and tag not in q["on"]:
            continue
        cov = np.ones(x.shape, np.float32)
        if q.get("polygon"):
            a, b = {"side": (y, z), "top": (y, x)}.get(q.get("view", "side")) or (None, None)
            if a is None:
                raise F1Error("涂装色块 %s：view 只能是 side 或 top" % q.get("name"))
            p = round_poly(q["polygon"], q.get("round", 0))
            m = (a > p[:, 0].min() - .01) & (a < p[:, 0].max() + .01) & (b > p[:, 1].min() - .01) & (b < p[:, 1].max() + .01)
            cov[:] = 0
            if m.any():
                cov[m] = np.clip(poly_sdf(a[m], b[m], p) / .0009 + .5, 0, 1)
        for k, (lo, hi) in (q.get("limit") or {}).items():
            w = .0009 if k != "nz" else .03
            cov *= np.clip((ch[k] - lo) / w + .5, 0, 1) * np.clip((hi - ch[k]) / w + .5, 0, 1)
        if q.get("pattern"):
            for r in range(0, len(cov), 128):                     # 分块算，省内存
                k = slice(r, r + 128)
                cov[k] *= _squares(y[k], np.where(nz[k] > .75, x[k], z[k]), q["pattern"])
        f = FIN.get(q.get("finish", "gloss"))
        if f is None:
            raise F1Error("涂装色块 %s：finish 只能是 %s" % (q.get("name"), "/".join(FIN)))
        if cov.max() < .5:
            print("提示：色块 %s 没有落在 %s 上" % (q.get("name"), tag))
        c = cov[..., None]
        C = C * (1 - c) + np.array(color(q["color"]), np.float32) * c if f[1] == 0 else C * (1 - c) + C * c
        met, car = met * (1 - cov) + f[0] * cov, car * (1 - cov) + f[1] * cov
    return C, met, car


def image(name, rgb, data):
    import bpy
    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])
    h, w = rgb.shape[:2]
    i = bpy.data.images.new(name, w, h, alpha=False)
    i.colorspace_settings.name = "Non-Color" if data else "sRGB"
    a = np.ones((h, w, 4), np.float32)
    a[..., :3] = rgb if data else np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.maximum(rgb, 1e-9) ** (1 / 2.4) - .055)
    i.pixels.foreach_set(a.ravel())
    i.pack()
    return i


def pearl(t, b, sp, mask=None):
    """珠光底漆：把颜色接口里的颜色乘上闪粉明暗，斜看变暗，再调成高金属度。mask 是“金属漆”通道，没有就整件都是。"""
    new, link = t.nodes.new, t.links.new

    def math(op, a, c):
        n = new("ShaderNodeMath")
        n.operation = op
        for k, v in enumerate((a, c)):
            if isinstance(v, (int, float)):
                n.inputs[k].default_value = v
            else:
                link(v, n.inputs[k])
        return n.outputs[0]

    def mix(kind, fac, A, B, to):
        n = new("ShaderNodeMix")
        n.data_type = kind
        q = [i for i in n.inputs if i.type == {"FLOAT": "VALUE", "RGBA": "RGBA"}[kind]][-2:]
        for i, v in zip(q, (A, B)):
            if hasattr(v, "links"):
                link(v, i)
            else:
                i.default_value = v
        if fac is None:
            n.inputs[0].default_value = 1.
        else:
            link(fac, n.inputs[0])
        link(next(o for o in n.outputs if o.type == {"FLOAT": "VALUE", "RGBA": "RGBA"}[kind]), to)
    c = b.inputs["Base Color"]
    src = c.links[0].from_socket if c.links else tuple(c.default_value)
    g, v, lw, sx = new("ShaderNodeTexCoord"), new("ShaderNodeTexVoronoi"), new("ShaderNodeLayerWeight"), new("ShaderNodeSeparateColor")
    v.inputs["Scale"].default_value = float(sp.get("scale", 1900))
    link(g.outputs["Object"], v.inputs["Vector"])
    link(v.outputs["Color"], sx.inputs[0])
    lw.inputs["Blend"].default_value = .5
    k = float(sp.get("flake", .5))
    e = math("MULTIPLY", math("ADD", math("MULTIPLY", math("POWER", sx.outputs[0], 3.), 2.2 * k), 1 - k * .55),
             math("SUBTRACT", 1., math("MULTIPLY", math("POWER", lw.outputs["Facing"], 1.4), 1 - float(sp.get("edge", .35)))))
    m = new("ShaderNodeVectorMath")
    m.operation = "SCALE"
    if isinstance(src, tuple):
        m.inputs[0].default_value = src[:3]
    else:
        link(src, m.inputs[0])
    link(e, m.inputs["Scale"])
    mix("RGBA", mask, src, m.outputs[0], c)
    for n, val in (("Metallic", float(sp.get("metal", .88))), ("Roughness", float(sp.get("rough", .33)))):
        i = b.inputs[n]
        mix("FLOAT", mask, i.links[0].from_socket if i.links else i.default_value, val, i)


def material(tag, col, mask, sp=None):
    """沿用部件库的车漆 + 碳布材质，只把主色换成贴图。"""
    import bpy
    nm = "Paint_" + tag
    if nm in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[nm])
    m = bpy.data.materials["LV_Body"].copy()
    m.name = nm
    t = m.node_tree
    im = next(n for n in t.nodes if n.type == "TEX_IMAGE" and n.name == "Image Texture")
    im.image = mask
    uv = t.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "F1UV"
    c = t.nodes.new("ShaderNodeTexImage")
    c.image = col
    for n in (im, c):
        n.extension, n.interpolation = "EXTEND", "Cubic"
        t.links.new(uv.outputs[0], n.inputs[0])
    s = [i for i in t.nodes["Mix.003"].inputs if i.name == "B" and i.type == "RGBA"][0]
    t.links.new(c.outputs[0], s)
    # 辅色通道改作“金属漆”：颜色仍取贴图
    s = [i for i in t.nodes["Mix.004"].inputs if i.name == "B" and i.type == "RGBA"][0]
    t.links.new(c.outputs[0], s)
    if sp:
        t.nodes["Vector Math.001"].inputs["Scale"].default_value = .05      # 闪粉法线别太乱，否则强反光里会出黑点
        pearl(t, next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED"), sp, t.nodes["Separate Color"].outputs[1])
    return m


def uvs(o, y0, y1, vfun):
    me = o.data
    a = verts(me)
    u = (a[:, 1] - y0) / (y1 - y0)
    v = vfun(a)
    l = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", l)
    L = me.uv_layers.get("F1UV") or me.uv_layers.new(name="F1UV")
    L.data.foreach_set("uv", np.stack([u[l], v[l]], 1).astype(np.float32).ravel())


def apply(sp, surf, car):
    """sp.mode = "zones"（新车用）或 "mask"（沿用现成分区图：R 主色 G 辅色 B 碳纤维）。"""
    import bpy
    O = bpy.data.objects
    if not sp:
        return
    if sp.get("mode") == "mask":
        im = bpy.data.images.load(car.file(sp["image"]))
        im.colorspace_settings.name = "Non-Color"
        im.pack()
        t = bpy.data.materials["LV_Body"].node_tree
        next(n for n in t.nodes if n.type == "TEX_IMAGE" and n.name == "Image Texture").image = im
        return
    zones, base = sp.get("zones") or [], sp.get("base", "#0A0B0D")
    nb, nc = surf.nb, surf.nc
    jobs = []
    # 车身 + 鼻锥共用一张
    idx = np.repeat(np.arange(len(surf.rows))[:, None], nb, 1)
    n = len(surf.rows) * nb
    vb = np.empty(n + len(surf.rows) * (nb - 2))
    vb[:n] = (np.zeros_like(idx) + np.arange(nb)).ravel() / (nb - 1)
    vb[n:] = np.tile(np.arange(1, nb - 1), len(surf.rows)) / (nb - 1)

    def nose(a):
        i = np.clip(np.searchsorted(surf.r1, a[:, 1]), 0, len(surf.r1) - 1)
        out = np.empty(len(a))
        for s in range(0, len(a), 20000):
            q = surf.S1[i[s:s + 20000]][:, :, [0, 2]]
            out[s:s + 20000] = ((q - np.stack([np.abs(a[s:s + 20000, 0]), a[s:s + 20000, 2]], 1)[:, None]) ** 2).sum(2).argmin(1)
        return out / (nb - 1)
    jobs.append(("body", surf.S1, [("Body_Skin", (lambda a: vb if len(a) == len(vb) else nose(a))), ("Nose_Cone", nose)]))
    m = surf.C1.shape[0]
    vc = np.r_[np.tile(np.arange(nc), m), np.tile(np.arange(1, nc), m)] / (nc - 1)

    def cov(a):
        if len(a) == len(vc):
            return vc
        i = np.clip(np.searchsorted(surf.C1[:, 0, 1], a[:, 1] - 1e-6), 0, m - 1)
        q = surf.C1[i][:, :, [0, 2]]
        return ((q - np.stack([np.abs(a[:, 0]), a[:, 2]], 1)[:, None]) ** 2).sum(2).argmin(1) / (nc - 1)
    jobs.append(("cover", surf.C1, [("Engine_Cover", cov)]))
    ab = verts(O["Airbox"].data) if "Airbox" in O else np.zeros((0, 3))   # 试搭阶段可以还没有进气箱
    k = len(ab) // 96
    if k:
      G = np.concatenate([ab[:k * 96].reshape(k, 96, 3)[7:], ab[:k * 96].reshape(k, 96, 3)[7:, :1]], 1)
      G = G[np.argsort(G[:, :, 1].mean(1), kind="stable")]
      va = np.r_[np.tile(np.arange(96), k), np.zeros(len(ab) - k * 96)] / 96
      jobs.append(("airbox", G, [("Airbox", lambda a: va)]))
    fin = O.get("Dorsal_Fin_New")
    f = verts(fin.data) if fin else np.array([[0, 2.2, .6], [0, 3., .9]])
    zl, zh = f[:, 2].min(), f[:, 2].max()
    yy, zz = np.meshgrid(np.linspace(f[:, 1].min(), f[:, 1].max(), 40), np.linspace(zl, zh, 40), indexing="ij")
    jobs.append(("fin", np.stack([np.full_like(yy, .003), yy, zz], 2), [("Dorsal_Fin_New", lambda a: (a[:, 2] - zl) / (zh - zl))]))
    for tag, P, obs in jobs:
        if not any(n in O for n, _ in obs):
            continue
        C, met, cb = paint(P, zones, base, tag)
        paintd = (1 - cb) * (1 - met)
        M = material(tag, image("paint_%s" % tag, C, False), image("paint_%s_mask" % tag, np.stack([paintd, met, cb], 2), True), sp.get("pearl"))
        y0, y1 = float(P[0, P.shape[1] // 2, 1]), float(P[-1, P.shape[1] // 2, 1])
        for nme, vf in obs:
            o = O.get(nme)
            if o is None:
                continue
            uvs(o, y0, y1, vf)
            o.data.materials[0] = M
    part_colors(sp)
    print("涂装：%d 个色块" % len(zones))


def part_colors(sp):
    """整件换色：livery.json 的 parts。"""
    import bpy
    O = bpy.data.objects
    for pat, c in (sp.get("parts") or {}).items():                  # 其他整件换色：{"FW_Main": "#...", ...}
        m = bpy.data.materials["LV_Black"].copy()
        m.name = "Paint_Part_" + pat.strip("*")
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        for l in list(b.inputs["Base Color"].links):
            m.node_tree.links.remove(l)
        if isinstance(c, dict):                                      # {"color","finish"}：satin 半哑、matte 哑光
            for k, v in {"satin": (("Roughness", .40), ("Coat Weight", .12), ("Coat Roughness", .35)), "matte": (("Roughness", .55), ("Coat Weight", 0.))}.get(c.get("finish"), ()):
                for l in list(b.inputs[k].links):
                    m.node_tree.links.remove(l)
                b.inputs[k].default_value = v
            c = c["color"]
        b.inputs["Base Color"].default_value = (*color(c), 1)
        hit = [o for o in O if o.type == "MESH" and match(o.name, [pat])]
        if not hit:
            print("提示：livery.parts 没有匹配到 %s" % pat)
        for o in hit:
            if o.data.users > 1:
                o.data = o.data.copy()
            o.data.materials[0] = m
