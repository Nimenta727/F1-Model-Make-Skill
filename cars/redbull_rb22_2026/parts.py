"""RB22 独有的两处改动：
1. Halo 后腿：红牛的后腿在 y≈1.5 就埋进车身隆起（贴 ROKT 的那块），通用件的腿太长，这里收短并压进车身。
2. 前悬挂上叉臂：内端比通用件高约 13 cm（接近车身上沿），外端不动，转向联动照常。
3. 头盔：维斯塔潘 2026 赛季款的配色（白底、红蓝条纹）。条纹走向是估算，狮子图案是他个人的作品，不复刻。"""
import bpy
import numpy as np


def build(ctx):
    from f1kit.common import own, set_verts, to_local, to_world, verts
    from f1kit.mathx import ease
    O = bpy.data.objects
    o = O["Halo_Hoop"]
    A = to_world(o.matrix_world, verts(o.data))
    t = np.clip(A[:, 1] - 1.47, 0, None)
    A[:, 1] = np.where(t > 0, 1.47 + t * .36, A[:, 1])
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
    helmet(O["Dr_Helmet"])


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
