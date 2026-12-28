"""路径、配置、网格读写等公共函数。"""
import fnmatch
import hashlib
import json
import math
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "library")
CARS = os.path.join(ROOT, "cars")
NAMES = os.path.join(LIB, "groups.json")


class F1Error(Exception):
    """能直接念给用户听的错误。"""


def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise F1Error("找不到文件：%s" % p)
    except json.JSONDecodeError as e:
        raise F1Error("%s 第 %d 行格式不对：%s" % (p, e.lineno, e.msg))


def write_json(p, d):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def library():
    """返回部件库路径。仓库里是分卷存放的，第一次用时自动拼起来并校验。"""
    out = os.path.join(LIB, "f1_2026_parts.blend")
    man = read_json(os.path.join(LIB, "manifest.json"))
    if os.path.exists(out) and md5(out) == man["md5"]:
        return out
    with open(out + ".tmp", "wb") as f:
        for n in man["parts"]:
            p = os.path.join(LIB, n)
            if not os.path.exists(p):
                raise F1Error("部件库缺少分卷 %s，请重新拉取仓库。" % n)
            with open(p, "rb") as g:
                f.write(g.read())
    if md5(out + ".tmp") != man["md5"]:
        raise F1Error("部件库校验不通过，可能下载不完整，请重新拉取仓库。")
    os.replace(out + ".tmp", out)
    return out


class Car:
    """一台车的参数。path 可以是 cars 下的文件夹名，也可以是任意路径。"""

    def __init__(self, path):
        d = path if os.path.isdir(path) else os.path.join(CARS, path)
        if not os.path.isfile(os.path.join(d, "car.json")):
            raise F1Error("没有这台车：%s（需要 car.json）" % d)
        self.dir = os.path.abspath(d)
        self.cfg = read_json(os.path.join(d, "car.json"))
        self.id = self.cfg.get("id") or os.path.basename(self.dir)

    def get(self, *keys, default=None):
        c = self.cfg
        for k in keys:
            if not isinstance(c, dict) or c.get(k) is None:
                return default
            c = c[k]
        return c

    def file(self, rel):
        return rel if os.path.isabs(rel) else os.path.join(self.dir, *rel.replace("\\", "/").split("/"))

    def sub(self, key):
        """值可以直接写在 car.json 里，也可以写成 "xxx.json" 指向旁边的文件。"""
        v = self.get(key)
        return read_json(self.file(v)) if isinstance(v, str) and v.endswith(".json") else v

    def logo_dirs(self):
        d = [self.file("logos")]
        if self.get("logos_dir"):
            d.insert(0, self.file(self.get("logos_dir")))
        if os.environ.get("F1_LOGOS"):
            d.insert(0, os.environ["F1_LOGOS"])
        return d

    def logo(self, name, ext=True):
        """标志文件不进仓库，只在本机的 logos 文件夹里找。找不到返回 None。"""
        for d in self.logo_dirs():
            p = os.path.join(d, name + (".png" if ext else ""))
            if os.path.isfile(p):
                return p
        return None

    def build_dir(self):
        d = os.path.join(self.dir, "build")
        os.makedirs(d, exist_ok=True)
        return d

    def latest(self):
        """最新一版 .blend。"""
        import re
        v = [(int(m.group(1)), f) for f in os.listdir(self.build_dir()) if (m := re.fullmatch(re.escape(self.id) + r"_v(\d+)\.blend", f))]
        return os.path.join(self.build_dir(), max(v)[1]) if v else None

    def next_out(self):
        import re
        v = [int(m.group(1)) for f in os.listdir(self.build_dir()) if (m := re.fullmatch(re.escape(self.id) + r"_v(\d+)\.blend", f))]
        return os.path.join(self.build_dir(), "%s_v%02d.blend" % (self.id, max(v, default=0) + 1))


def match(name, pats):
    return any(fnmatch.fnmatchcase(name, p) for p in pats)


# ───────── 以下函数需要在 Blender 里运行 ─────────
def verts(me):
    a = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def set_verts(me, a):
    me.vertices.foreach_set("co", np.asarray(a, np.float32).ravel())
    me.update()


def to_world(M, a):
    M = np.array(M)
    return a @ M[:3, :3].T + M[:3, 3]


def to_local(M, a):
    M = np.linalg.inv(np.array(M))
    return a @ M[:3, :3].T + M[:3, 3]


def own(o):
    """要改形状时，先和其他物体断开网格共用。"""
    if o.data.users > 1:
        o.data = o.data.copy()
    return o.data


def color(c):
    """"#RRGGBB"（sRGB）或 [r,g,b]（线性 0–1）→ 线性 RGB。"""
    if isinstance(c, str):
        h = c.lstrip("#")
        if len(h) != 6:
            raise F1Error("颜色要写成 #RRGGBB：%s" % c)
        s = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
        return tuple(np.where(s <= .04045, s / 12.92, ((s + .055) / 1.055) ** 2.4).tolist())
    return tuple(float(x) for x in c[:3])


def add_mesh(name, vs, fs, material, col="Body", mirror=False, solid=0., smooth=True, bevel=0.):
    """新建零件；同名的旧零件先删。"""
    import bpy
    D = bpy.data
    if name in D.objects:
        D.objects.remove(D.objects[name])
    me = D.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in vs], [], [tuple(int(i) for i in f) for f in fs])
    me.validate()
    if material:
        me.materials.append(D.materials[material] if isinstance(material, str) else material)
    if smooth:
        me.shade_smooth()
    o = D.objects.new(name, me)
    (D.collections.get(col) or bpy.context.scene.collection).objects.link(o)
    if mirror:
        m = o.modifiers.new("Mirror", "MIRROR")
        m.use_clip = False
    if solid:
        m = o.modifiers.new("Solid", "SOLIDIFY")
        m.thickness, m.offset = solid, 0
    if bevel:
        m = o.modifiers.new("Bevel", "BEVEL")
        m.width, m.segments, m.limit_method = bevel, 2, "ANGLE"
    return o


def grid_faces(nu, nv, wrap=False):
    w = nv if wrap else nv + 1
    return [(i * w + j, i * w + (j + 1) % w, (i + 1) * w + (j + 1) % w, (i + 1) * w + j) for i in range(nu) for j in range(nv)]


def bvh(names, dg=None):
    """求值后的网格合成一棵树，返回 (树, 每个三角形属于谁, 顶点, 角法线)。"""
    import bpy
    from mathutils.bvhtree import BVHTree
    dg = dg or bpy.context.evaluated_depsgraph_get()
    P, T, W, N = [], [], [], []
    for n in names:
        o = bpy.data.objects.get(n)
        if o is None or o.type != "MESH":
            continue
        e = o.evaluated_get(dg)
        m = e.to_mesh()
        m.calc_loop_triangles()
        M = e.matrix_world
        R = M.to_3x3().inverted_safe().transposed()
        cn = [(R @ c.vector).normalized() for c in m.corner_normals]
        for t in m.loop_triangles:
            k = len(P)
            P += [M @ m.vertices[i].co for i in t.vertices]
            N += [cn[i] for i in t.loops]
            T.append((k, k + 1, k + 2))
            W.append(n)
        e.to_mesh_clear()
    if not T:
        raise F1Error("这些零件都不存在：%s" % ", ".join(names))
    return BVHTree.FromPolygons(P, T), W, P, N


def norm(v):
    return v / max(1e-12, math.sqrt(float(np.dot(v, v))))
