"""由照片反推相机。给出若干“模型上的点 ↔ 照片像素”，解出相机位置、朝向、焦距。

refs/cameras.json：
{"photos": [{"name": "side", "file": "side.jpg", "size": [宽, 高], "side": "left|right|top|front|rear",
             "points": [{"xyz": [x, y, z], "px": [u, v], "note": "前轴中心"}, ...]}]}
xyz 也可以写 "hull": [y, z]，表示车身外侧表面上高度 z 的点。像素原点在左上角。
"""
import math

import numpy as np

from .common import F1Error
from .mathx import lm

# 相机朝向的初值：每行依次是照片里的“右、上、朝向观察者”在模型坐标中的方向
BASE = {"left": [[0, 1, 0], [0, 0, 1], [1, 0, 0]], "right": [[0, -1, 0], [0, 0, 1], [-1, 0, 0]],
        "front": [[1, 0, 0], [0, 0, 1], [0, -1, 0]], "rear": [[-1, 0, 0], [0, 0, 1], [0, 1, 0]],
        "top": [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]}


def rot(r):
    a = float(np.linalg.norm(r))
    if a < 1e-12:
        return np.eye(3)
    k = np.asarray(r) / a
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


def project(p, B, X, size):
    """p = 位置(3) + 旋转(3) + 焦距像素/1000。"""
    d = (np.asarray(X, float) - p[:3]) @ (rot(p[3:6]) @ B).T
    f = p[6] * 1000
    z = np.where(np.abs(d[:, 2]) < 1e-6, -1e-6, d[:, 2])
    return np.stack([size[0] / 2 + f * d[:, 0] / -z, size[1] / 2 - f * d[:, 1] / -z], 1)


def solve(ph, surf=None):
    size = ph["size"]
    X, q = [], []
    for a in ph["points"]:
        if "hull" in a:
            pt = surf.at(*a["hull"])[0]
            if ph["side"] == "right":
                pt = pt * [-1, 1, 1]
            X.append(pt)
        else:
            X.append(a["xyz"])
        q.append(a["px"])
    X, q = np.array(X, float), np.array(q, float)
    n = len(X)
    if n < 5:
        raise F1Error("照片 %s 只有 %d 个对应点，至少 5 个，建议 8 个以上" % (ph["name"], n))
    if ph["side"] not in BASE:
        raise F1Error("照片 %s 的 side 只能是 %s" % (ph["name"], "/".join(BASE)))
    B0, best = np.array(BASE[ph["side"]], float), None
    yaws = (-45, -25, 0, 25, 45) if ph["side"] != "top" else (0,)
    for yaw in yaws:                                             # 斜前、斜后的照片也能收敛
        a = math.radians(yaw)
        Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        B = B0 @ Rz.T
        for D in (5., 9., 16.):
            u = (X - X.mean(0)) @ B.T
            f = np.ptp(q, axis=0).max() / max(np.ptp(u[:, :2], axis=0).max(), .1) * D / 1000
            p0 = np.r_[X.mean(0) + B[2] * D, 0, 0, 0, f]
            w = np.ones(n)
            for _ in range(8):                                   # 迭代降低错点的权重
                fun = lambda p: np.r_[((project(p, B, X, size) - q) * w[:, None]).ravel(), 3 * math.log(max(1e-3, np.linalg.norm(p[:3] - X.mean(0))) / 9), p[5] * 20]
                p, r = lm(fun, p0, [1, 1, 1, .1, .1, .1, 1])
                e = np.linalg.norm(project(p, B, X, size) - q, axis=1)
                s = max(1.5, 1.5 * float(np.median(e)))
                w, p0 = 1 / (1 + (e / s) ** 2), p
            front = ((X - p[:3]) @ (rot(p[3:6]) @ B).T)[:, 2].max() < 0
            c = float(np.sort(e)[:max(4, int(n * .8))].mean()) + .5 * abs(math.log(max(1e-3, np.linalg.norm(p[:3] - X.mean(0))) / 9)) + (0 if front else 1e6)   # 点太集中时，距离和焦距分不开，偏向合理距离
            if best is None or c < best[0]:
                best = (c, p, B, e)
    c, p, B, e = best
    mm = e * np.linalg.norm(X - p[:3], axis=1) / (p[6] * 1000) * 1000      # 每个点折算成毫米
    return {"name": ph["name"], "file": ph["file"], "size": list(size), "p": [float(v) for v in p], "B": B.tolist(),
            "median_px": round(float(np.median(e)), 2), "median_mm": round(float(np.median(mm)), 1),
            "errors": [{"note": a.get("note", str(i)), "px": round(float(v), 1), "mm": round(float(m), 1)} for i, (a, v, m) in enumerate(zip(ph["points"], e, mm))]}


def ray(cam, u, v):
    """像素 → 射线（起点, 方向）。用来把照片上的标志位置投回曲面。"""
    p, B, s = np.array(cam["p"]), np.array(cam["B"]), cam["size"]
    f = p[6] * 1000
    d = (rot(p[3:6]) @ B).T @ np.array([(u - s[0] / 2) / f, -(v - s[1] / 2) / f, -1.])
    return p[:3], d / np.linalg.norm(d)


def blender_camera(cam):
    import bpy
    from mathutils import Matrix, Vector as V
    p, B, s = np.array(cam["p"]), np.array(cam["B"]), cam["size"]
    c = bpy.data.cameras.new("F1_photo_" + cam["name"])
    c.sensor_width, c.sensor_fit, c.clip_start = 36, "HORIZONTAL", .05
    c.lens = 36 * p[6] * 1000 / s[0]
    o = bpy.data.objects.new(c.name, c)
    bpy.context.scene.collection.objects.link(o)
    m = Matrix((rot(p[3:6]) @ B).T.tolist()).to_4x4()
    m.translation = V(p[:3])
    o.matrix_world = m
    return o
