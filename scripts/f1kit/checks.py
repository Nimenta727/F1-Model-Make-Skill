"""自动检查。每条都有编号，和 references/checklists.md 对应。自动查不到的，清单里写明要人看。"""
import math
import os

import numpy as np

from .common import LIB, bvh, match, read_json, to_world, verts

OK, WARN, BAD = "通过", "注意", "不通过"


def _live():
    import bpy
    return [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]


def run(car, surf, groups, report=None):
    import bpy
    O, out = bpy.data.objects, []
    add = lambda n, name, st, msg="": out.append(dict(id=n, name=name, status=st, detail=msg))
    dg = bpy.context.evaluated_depsgraph_get()
    live = _live()

    # A1 必备零件：改了别处，零件被误删，这里能抓到
    gone = car.get("removed_ok", default=[])
    lost = [k for k, p in groups["required"].items() if k not in gone and not any(match(o.name, p) for o in live)]
    add("A1", "必备零件齐全", BAD if lost else OK, "缺：" + "、".join(lost) if lost else "%d 类" % len(groups["required"]))

    # A2 网格坏点
    bad = [o.name for o in live if len(o.data.vertices) and not np.isfinite(verts(o.data)).all()]
    ev = []
    for o in live:
        if any(m.type in ("BOOLEAN", "BEVEL") for m in o.modifiers):
            e = o.evaluated_get(dg)
            a = verts(e.data)
            if len(a) == 0 or not np.isfinite(a).all():
                ev.append(o.name)
    add("A2", "没有坏网格", BAD if bad or ev else OK, "、".join((bad + ev)[:8]))

    # A3 材质与贴图
    nom = [o.name for o in live if len(o.data.polygons) and (not o.data.materials or any(m is None for m in o.data.materials))]
    un = [i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file]
    ref = [i.name for i in bpy.data.images if match(i.name.lower(), ["launch_*", "late_*", "*.webp"])]
    add("A3", "材质和贴图齐全", BAD if nom or un else WARN if ref else OK, "；".join(filter(None, [nom and "没材质：" + "、".join(nom[:6]), un and "没打包：" + "、".join(un[:6]), ref and "混进了参考照片：" + "、".join(ref)])))

    # A4 尖刺：修改器算出来的形状，不应该比原网格大出一截
    spike = []
    for o in live:
        if not o.modifiers or not len(o.data.vertices) or any(m.type in ("ARRAY", "LATTICE") for m in o.modifiers):
            continue
        a, b = verts(o.data), verts(o.evaluated_get(dg).data)
        if not len(b):
            continue
        x = np.abs(a[:, 0]).max()
        lo, hi = np.r_[-x, a[:, 1:].min(0)] - .10, np.r_[x, a[:, 1:].max(0)] + .10
        if (b < lo).any() or (b > hi).any():
            spike.append(o.name)
    add("A4", "没有飞出去的尖刺", BAD if spike else OK, "、".join(spike[:8]))

    # B1 左右对称（车身）
    a = verts(O["Body_Skin"].data)
    from mathutils.kdtree import KDTree
    T = KDTree(len(a))
    for i, p in enumerate(a):
        T.insert(p, i)
    T.balance()
    d = max(T.find((-p[0], p[1], p[2]))[2] for p in a[:: max(1, len(a) // 4000)]) * 1000
    add("B1", "车身左右对称", OK if d < .1 else BAD, "最大差 %.3f mm" % d)

    # B2 曲面连续：参考曲面本身是顺的，所以只看改形量沿车长有没有突跳
    yu = np.arange(surf.rows[0], surf.rows[-1], .02)
    base = surf.D if hasattr(surf, "edit") else surf.H1            # 从零建的车直接看曲面本身
    W = np.stack([np.stack([np.interp(yu, surf.rows, base[:, j, c]) for j in range(0, surf.D.shape[1], 3)], 1) for c in (0, 1)], 2)
    r1 = np.linalg.norm(W[2:] - 2 * W[1:-1] + W[:-2], axis=2) * 1000
    lim = 4.
    if base is surf.H1:                                           # 侧箱前唇本来就急转；发动机盖起点是真实的台阶，两处放开
        r1[:, 45:] = 0
        k = np.abs(yu[1:-1] - surf.cover_y) < .06
        r1[k] = 0
        lim = np.where((yu[1:-1] > .85) & (yu[1:-1] < 1.35), 80., 7.)[:, None]
    w = sorted({round(float(yu[i + 1]), 1) for i in np.nonzero((r1 > lim).any(1))[0]})
    add("B2", "车身沿车长顺滑", OK if not w else BAD, "每 2 cm 最大弯折 %.1f mm" % r1.max() + ("，位置 y=" + "、".join("%.1f" % v for v in w[:6]) if w else ""))

    # B3 每一站截面顺滑：沿截面每走 12 mm 转了多少度，和参考曲面比
    def bend(H):
        o = np.zeros(len(H))
        for i in range(len(H)):
            q = H[i, :surf.iseam[i] + 1]
            L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
            t = np.arange(0, L[-1], .012)
            p = np.stack([np.interp(t, L, q[:, c]) for c in (0, 1)], 1)
            e = np.diff(p, axis=0)
            d = np.degrees(np.abs(np.diff(np.unwrap(np.arctan2(e[:, 1], e[:, 0])))))
            d[p[1:-1, 1] < .2] = 0
            o[i] = d.max() if len(d) else 0
        return o
    t1, t0 = bend(surf.H1), bend(surf.H0)
    rows = np.nonzero((t1 > (np.maximum(t0 * 1.6, 25) if hasattr(surf, "edit") else np.where((surf.r1 > .95) & (surf.r1 < 1.35), 75, 55))) & (surf.r1 > .9) & (surf.r1 < 3.5))[0]
    add("B3", "截面没有新折角", OK if len(rows) < 3 else BAD, "最大 %.0f°/12 mm" % t1.max() if len(rows) < 3 else "y=%.2f–%.2f，最大 %.0f°/12 mm" % (surf.r1[rows[0]], surf.r1[rows[-1]], t1[rows].max()))

    # B4 看不出套用：新车的截面不能和仓库里别的车几乎一样
    if not hasattr(surf, "edit"):
        from .common import CARS
        same = []
        for n in os.listdir(CARS):
            f = os.path.join(CARS, n, "own_surface.npz")
            if os.path.isfile(f) and os.path.abspath(os.path.dirname(f)) != car.dir:
                Z = np.load(f)
                S, r = Z["body"], Z["body_y"]
                e = []
                for y in np.arange(1.1, 3.1, .1):
                    A, B = S[int(np.argmin(np.abs(r - y)))][:, [0, 2]], surf.S1[int(np.argmin(np.abs(surf.r1 - y)))][:, [0, 2]]
                    A, B = A[A[:, 0] > .25], B[B[:, 0] > .25]
                    if len(A) and len(B):
                        e.append(np.sqrt(((B[:, None] - A[None]) ** 2).sum(2)).min(1).mean())
                if e and np.mean(e) < .008:
                    same.append("%s（平均只差 %.0f mm）" % (n, np.mean(e) * 1000))
        add("B4", "车身是单独设计的", BAD if same else OK, "和这台太像：" + "、".join(same) if same else "")

    # C1 该连着的地方要连着
    msg = []
    from mathutils import Vector as V
    for a_, b_, tol in groups["must_touch"]:
        A = [o for o in live if match(o.name, [a_])]
        B = [o.name for o in live if match(o.name, [b_])]
        if not A or not B:
            continue
        T = bvh(B, dg)[0]
        for o in A:
            p = to_world(o.matrix_world, verts(o.evaluated_get(dg).data))
            g = min((T.find_nearest(V(q))[3] for q in p[:: max(1, len(p) // 1500)]), default=9)
            if g * 1000 > tol:
                msg.append("%s 离 %s %.0f mm" % (o.name, b_, g * 1000))
    add("C1", "零件没有悬空", BAD if msg else OK, "；".join(msg[:8]))

    # C2 前轮转向时不碰车身
    c = O.get("CTRL_Wheels")
    hit = []
    if c and "Steer_deg" in c:
        old = c["Steer_deg"]
        tyres = [o.name for o in live if match(o.name, ["WL_Tyre_Front*"])]
        still = [o.name for o in live if match(o.name, groups["wheel_clear"])]
        for s in (-15., 0., 15.):
            c["Steer_deg"] = s
            c.update_tag()
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            T1, _, _, _ = bvh(tyres, dg)
            T2, who, _, _ = bvh(still, dg)
            k = {who[j] for _, j in T1.overlap(T2)}
            hit += ["%+.0f° 碰到 %s" % (s, n) for n in sorted(k)]
        c["Steer_deg"] = old
        c.update_tag()
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
    add("C2", "转向不碰车身", BAD if hit else OK, "；".join(hit[:6]))

    # C3 车手的手、头盔不穿模
    pairs = []
    for a_, b_, lim in groups["no_clip"]:
        A = [o.name for o in live if match(o.name, a_)]
        B = [o.name for o in live if match(o.name, b_)]
        if A and B:
            T1, w1, _, _ = bvh(A, dg)
            T2, w2, _, _ = bvh(B, dg)
            r = T1.overlap(T2)
            if len(r) > lim:
                pairs.append("%s ↔ %s（%d 处）" % (w1[r[0][0]], w2[r[0][1]], len(r)))
    add("C3", "车手不穿模", BAD if pairs else OK, "；".join(pairs[:6]))
    shut = []
    for o in live:                                                # 进气口必须真的打通：从口外沿风道往里看，中途不能撞到东西
        if "f1_axis" not in o:
            continue
        a = np.array(o["f1_axis"][:])
        a, b = V(a[:3]), V(a[3:])
        ln = (b - a).length
        hit, pos, _, _, ob, _ = bpy.context.scene.ray_cast(dg, a, (b - a).normalized(), distance=ln * .75)
        if hit:
            shut.append("%s 在 %.0f mm 处被 %s 挡住" % (o.name, (pos - a).length * 1000, ob.name))
    add("C4", "进气口是通的", BAD if shut else OK, "；".join(shut))

    # D 标志
    miss = sorted({r["image"] for r in (report or []) if r["status"] == "缺图"})
    part = [r["name"] for r in (report or []) if r["status"] not in ("缺图", "好")]
    add("D1", "标志文件齐全", WARN if miss else OK, "缺：" + "、".join(miss) if miss else "")
    add("D2", "标志完整贴合", BAD if part else OK, "、".join(part[:10]))
    logos = [o for o in live if o.name.startswith("Logo_")]
    cen = {o.name: to_world(o.matrix_world, verts(o.data)) for o in logos}
    lap = []
    for i, p in enumerate(logos):
        for q in logos[i + 1:]:
            a, b = cen[p.name], cen[q.name]
            if (a.min(0) > b.max(0) + .001).any() or (b.min(0) > a.max(0) + .001).any():
                continue
            s = a[:: max(1, len(a) // 400)]
            t = b[:: max(1, len(b) // 400)]
            f = (np.sqrt(((s[:, None] - t[None]) ** 2).sum(2)).min(1) < .003).mean()
            if f > .06:
                lap.append("%s / %s" % (p.name, q.name))
    add("D3", "标志不重叠", WARN if lap else OK, "；".join(lap[:8]))
    if logos:
        T, who, _, _ = bvh([o.name for o in live if not o.name.startswith("Logo_") and not match(o.name, groups["see_through"])], dg)
        cov = []
        for o in logos:
            p = cen[o.name]
            nn = np.array([o.matrix_world.to_3x3() @ c_.vector for c_ in o.data.corner_normals])
            li = np.empty(len(o.data.loops), np.int32)
            o.data.loops.foreach_get("vertex_index", li)
            N = np.zeros_like(p)
            N[li] = nn
            k = np.arange(0, len(p), max(1, len(p) // 60))
            h = sum(T.ray_cast(V(p[j] + N[j] * .004), V(N[j]), .10)[0] is not None for j in k)
            if h / len(k) > .15:
                cov.append("%s（%.0f%%）" % (o.name, 100 * h / len(k)))
        add("D4", "标志没被挡住", WARN if cov else OK, "正前方 10 cm 内有遮挡：" + "、".join(cov[:8]) if cov else "")

    # E 规则：只比外包尺寸。规则给的是范围，不是图纸
    R = read_json(os.path.join(LIB, "rules_2026.json"))
    z0 = car.get("dimensions", "z_ref", default=R["z_ref"])
    bad = []
    for r in R["limits"]:
        P = [to_world(o.matrix_world, verts(o.evaluated_get(dg).data)) for o in live if match(o.name, r["match"])]
        if not P:
            continue
        P = np.concatenate(P)
        for ax, k in (("half_width", 0), ("y", 1), ("z", 2)):
            if ax not in r:
                continue
            v = np.abs(P[:, 0]) if k == 0 else P[:, k] - (z0 if k == 2 else 0)
            if k == 1 and r.get("from") == "rear":
                v = v - car.get("dimensions", "wheelbase", default=3.4)
            lo, hi = r[ax]
            a, b = float(v.min()) * 1000, float(v.max()) * 1000
            if a < lo - r.get("tol", 15) or b > hi + r.get("tol", 15):
                bad.append("%s %s：%.0f–%.0f，规则 %.0f–%.0f（%s）" % (r["name"], ax, a, b, lo, hi, r["article"]))
    add("E1", "外包尺寸在规则范围内", WARN if bad else OK, "；".join(bad))
    from .brief import pending
    p = pending(car)
    add("F1", "沿用件都和原图对过", WARN if p else OK, "、".join(p))
    return out


def text(res):
    n = {k: sum(r["status"] == k for r in res) for k in (OK, WARN, BAD)}
    L = ["通过 %d，注意 %d，不通过 %d" % (n[OK], n[WARN], n[BAD]), ""]
    return "\n".join(L + ["[%s] %s %s%s" % (r["status"], r["id"], r["name"], "：" + r["detail"] if r["detail"] else "") for r in res])
