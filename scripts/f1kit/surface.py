"""同一台车的小改：以这台车自己已经建好的曲面为底，按新照片的测量值改形，贴在车身上的零件一起跟着走。

只能用在同一台车的升级件上（例如从雪邦版改到阿布扎比版）。新车请用 shell.py 从截面建起。

坐标：米。鼻尖朝 -Y，前轴 y=0，Z 向上，X 正方向是车的左侧。半截面从底部中线走到顶部中线。
"""
import os

import numpy as np

from .common import F1Error, match, own, set_verts, to_local, to_world, verts
from .mathx import axis_map, ease, pchip, smooth

KEYS = ("bottom_z", "bottom_corner", "side", "top_corner", "seam", "cover_side", "top_z")


class Surface:
    def __init__(self, path):
        if not os.path.isfile(path):
            raise F1Error("找不到 %s" % path)
        Z = np.load(path)
        self.S0, self.rows = Z["body"].astype(float), Z["body_y"].astype(float)
        self.C0, self.cy = Z["cover"].astype(float), Z["cover_y"].astype(float)
        self.nb, self.nc = self.S0.shape[1], self.C0.shape[1]
        n = len(self.rows)
        H = np.zeros((n, self.nb + self.nc, 2))
        self.iseam = np.full(n, self.nb - 1)
        for i, y in enumerate(self.rows):
            q = self.S0[i][:, [0, 2]]
            H[i, :self.nb] = q
            H[i, self.nb:] = q[-1]
            if y >= self.cy[0]:
                c = self.cover_at(self.C0, y)[::-1]
                k = self.nb // 2 + int(np.argmin(np.hypot(*(q[self.nb // 2:] - c[0]).T)))
                self.iseam[i] = k
                H[i, k:self.nb] = c[0]
                H[i, self.nb:] = c
        self.H0, self.D, self.ymap = H, np.zeros_like(H), None
        self.changed = False

    def cover_at(self, C, y):
        j = np.clip(np.searchsorted(self.cy, y), 1, len(self.cy) - 1)
        t = np.clip((y - self.cy[j - 1]) / (self.cy[j] - self.cy[j - 1]), 0, 1)
        return (C[j - 1] * (1 - t) + C[j] * t)[:, [0, 2]]

    # ── 特征点 ──
    def marks(self):
        """每一站的特征点下标：底角、最宽处、肩部、分缝、发动机盖半高处、顶。"""
        out = []
        for i, y in enumerate(self.rows):
            q, k = self.H0[i], self.iseam[i]
            b = q[:k + 1]
            z = b[:, 1]
            lo = int(np.argmax(b[:, 0] * .77 - z * .64))
            sd = lo + int(np.argmax(np.where(z[lo:] > z.min() + .22 * np.ptp(z), b[lo:, 0], -1)))      # 不把外撇的底脚当成最宽处
            tp = sd + int(np.argmax(b[sd:, 0] * .6 + z[sd:] * .8))
            if y >= self.cy[0]:
                c = q[self.nb:, 1]
                cs = self.nb + int(np.argmax(c > (c[0] + c[-1]) / 2))
            else:
                cs = k
            out.append((0, lo, sd, tp, k, cs, len(q) - 1))
        m = np.array(out, float)
        return np.maximum.accumulate(np.round(smooth(m, 5)).astype(int), axis=1)

    def measure(self, y):
        """参考曲面在某一站的特征点坐标。填 car.json 前先看它。"""
        i = int(np.argmin(np.abs(self.rows - y)))
        m = self.marks()[i]
        q = self.H0[i] + self.D[i]
        r = {"y": round(float(self.rows[i]), 3)}
        for k, j in zip(KEYS, m):
            r[k] = round(float(q[j, 1]), 4) if k in ("bottom_z", "top_z") else [round(float(v), 4) for v in q[j]]
        if y < self.cy[0]:
            r.pop("seam"), r.pop("cover_side")
        return r

    # ── 改形 ──
    def edit(self, stations, sigma=.04, taper=.25):
        """stations：[{y, side:[x,z], top_corner:[x,z], ...}]，只写测到的项；没写的沿车长插值，都没写就保持原样。"""
        if not stations:
            return self
        M = self.marks()
        st = sorted(stations, key=lambda s: s["y"])
        if len({s["y"] for s in st}) != len(st):
            raise F1Error("body.stations 里有重复的 y")
        yu = np.arange(self.rows[0], self.rows[-1] + .002, .004)

        def along(a):                                             # 沿车长平滑（按米，不按站数）
            f = a.reshape(len(self.rows), -1)
            i = np.clip(np.searchsorted(self.rows, yu), 1, len(self.rows) - 1)
            t = ((yu - self.rows[i - 1]) / (self.rows[i] - self.rows[i - 1]))[:, None]
            g = smooth(f[i - 1] * (1 - t) + f[i] * t, sigma / .004)
            q = np.clip((self.rows - yu[0]) / .004, 0, len(yu) - 1.001)
            k = q.astype(int)
            r = (q - k)[:, None]
            return (g[k] * (1 - r) + g[k + 1] * r).reshape(a.shape)
        T = []                                                    # (站, 特征点序号, 目标位移)
        for a, key in enumerate(KEYS):
            for s in st:
                if s.get(key) is None:
                    continue
                if key in ("seam", "cover_side") and s["y"] < self.cy[0]:
                    raise F1Error("y=%.2f 还没到发动机盖（从 %.2f 开始），不能写 %s" % (s["y"], self.cy[0], key))
                i = int(np.argmin(np.abs(self.rows - s["y"])))
                p = self.H0[i, M[i, a]]
                t = [p[0], s[key]] if key in ("bottom_z", "top_z") else s[key]
                T.append((a, float(s["y"]), i, np.array([t[0] - p[0], t[1] - p[1]], float)))
        want = [t[3].copy() for t in T]
        A = np.concatenate([np.zeros((len(self.rows), 1)), np.cumsum(np.linalg.norm(np.diff(self.H0, axis=1), axis=2), 1)], 1)
        D = np.zeros_like(self.H0)
        for _ in range(8):                                        # 平滑会削掉一点峰值，迭代补回来，保证测量值落实
            dm = np.zeros((len(self.rows), len(KEYS), 2))
            for a in range(len(KEYS)):
                q = [(t[1], w) for t, w in zip(T, want) if t[0] == a]
                if q:
                    ys = [q[0][0] - taper] + [v[0] for v in q] + [q[-1][0] + taper]
                    dm[:, a] = pchip(ys, [[0, 0]] + [v[1] for v in q] + [[0, 0]])(self.rows)
            for i in range(len(self.rows)):
                a = A[i]                                          # 按弧长分配，不按点数：肩部点很密，按点数会挤出折痕
                j, k = np.unique(np.round(a[M[i]], 5), return_index=True)
                if len(j) < 2:
                    continue
                u = np.arange(0, a[-1] + .005, .005)
                g = smooth(pchip(j, dm[i, k])(u), 4)
                D[i] = np.stack([np.interp(a, u, g[:, c]) for c in (0, 1)], 1)
            E = along(D)
            err = [t[3] - E[t[2], M[t[2], t[0]]] for t in T]
            if max(np.abs(e).max() for e in err) < 5e-4:
                break
            want = [w + .8 * e for w, e in zip(want, err)]
        E[:, [0, -1], 0] = 0
        self.residual = [(KEYS[t[0]], t[1], float(np.abs(e).max() * 1000)) for t, e in zip(T, err)]
        for k, y, e in self.residual:
            if e > 5:
                print("提示：y=%.2f 的 %s 差 %.0f mm 没到位，相邻测量值可能互相矛盾" % (y, k, e))
        self.D = self.D + E
        self.changed = True
        return self

    def set_ymap(self, pairs):
        self.ymap = axis_map(pairs)
        self.changed = self.changed or self.ymap is not None
        return self

    def Y(self, y):
        return self.ymap(y) if self.ymap else np.asarray(y, float)

    # ── 结果 ──
    def body(self):
        S = self.S0.copy()
        for i in range(len(S)):
            k = self.iseam[i]
            d = self.D[i, :self.nb].copy()
            if k < self.nb - 1:                                  # 藏在盖下的部分跟着分缝走，向中线收拢
                xs = max(self.H0[i, k, 0], 1e-6)
                d[k:] = self.D[i, k]
                d[k:, 0] *= np.clip(self.S0[i, k:, 0] / xs, 0, 1)
            S[i, :, 0] += d[:, 0]
            S[i, :, 2] += d[:, 1]
            S[i, :, 0] = np.maximum(S[i, :, 0], 0)
        S[:, :, 1] = self.Y(S[:, :, 1])
        return S

    def cover(self):
        C = self.C0.copy()
        Dc = self.D[:, self.nb:][:, ::-1]
        for a, k in ((0, 0), (2, 1)):
            for j in range(self.nc):
                C[:, j, a] += np.interp(self.cy, self.rows, Dc[:, j, k])
        C[:, :, 0] = np.maximum(C[:, :, 0], 0)
        C[:, :, 1] = self.Y(C[:, :, 1])
        return C

    def warp(self, p, near=.05, far=.22):
        """把世界坐标里的点跟着车身一起移动。离表面 near 以内完全跟随，far 以外不动。"""
        if not self.changed or not len(p):
            return p
        out = np.array(p, float)
        x, sg = np.abs(p[:, 0]), np.where(p[:, 0] < 0, -1., 1.)
        y = np.clip(p[:, 1], self.rows[0], self.rows[-1])
        i = np.clip(np.searchsorted(self.rows, y), 1, len(self.rows) - 1)
        t = ((y - self.rows[i - 1]) / (self.rows[i] - self.rows[i - 1]))[:, None, None]
        if np.any(self.D):
            for a in range(0, len(p), 8000):
                s = slice(a, a + 8000)
                H = self.H0[i[s] - 1] * (1 - t[s]) + self.H0[i[s]] * t[s]
                D = self.D[i[s] - 1] * (1 - t[s]) + self.D[i[s]] * t[s]
                q = np.stack([x[s], p[s, 2]], 1)[:, None]
                e = H[:, 1:] - H[:, :-1]
                L = np.maximum((e ** 2).sum(2), 1e-14)
                w = np.clip(((q - H[:, :-1]) * e).sum(2) / L, 0, 1)
                d2 = ((H[:, :-1] + e * w[..., None] - q) ** 2).sum(2)
                k = d2.argmin(1)
                r = np.arange(len(k))
                u = w[r, k][:, None]
                f = 1 - ease((np.sqrt(d2[r, k]) - near) / (far - near))
                d = (D[r, k] * (1 - u) + D[r, k + 1] * u) * f[:, None]
                out[s, 0] = sg[s] * (x[s] + d[:, 0] * np.clip(x[s] / .01, 0, 1))
                out[s, 2] += d[:, 1]
        out[:, 1] = self.Y(p[:, 1])
        return out

    # ── 在曲面上取点 ──
    def finalize(self):
        self.S1, self.C1 = self.body(), self.cover()
        self.r1 = self.S1[:, 0, 1]
        self.H1 = self.H0 + self.D
        return self

    def at(self, y, z):
        """外侧表面上高度 z 的点和外法线；y 是新车坐标。"""
        i = int(np.clip(np.searchsorted(self.r1, y), 1, len(self.r1) - 1))
        t = (y - self.r1[i - 1]) / (self.r1[i] - self.r1[i - 1])
        A, B = self.H1[i - 1], self.H1[i]
        q = A * (1 - t) + B * t
        k = int(self.iseam[i])
        lo = int(np.argmax(q[:k, 0]))
        zz = np.maximum.accumulate(q[lo:k + 1, 1])
        if z < zz[0]:                                             # 最宽处以下（侧箱下方内收、根部外翻）：取这个高度上最靠外的那一层
            c = [(q[m - 1, 0] + (q[m, 0] - q[m - 1, 0]) * (z - q[m - 1, 1]) / (q[m, 1] - q[m - 1, 1]), m) for m in range(1, lo + 1) if (q[m - 1, 1] - z) * (q[m, 1] - z) <= 0 and q[m, 1] != q[m - 1, 1]]
            if c:
                m = max(c)[1]
                zz, lo = np.array([min(q[m - 1, 1], q[m, 1]), max(q[m - 1, 1], q[m, 1])]), m - 1
        z = float(np.clip(z, zz[0], zz[-1]))
        j = lo + int(np.clip(np.searchsorted(zz, z), 1, len(zz) - 1))
        u = np.clip((z - q[j - 1, 1]) / max(1e-9, q[j, 1] - q[j - 1, 1]), 0, 1)
        p = q[j - 1] * (1 - u) + q[j] * u
        a, b = q[max(lo, j - 4)], q[min(k, j + 3)]
        tz = np.array([b[0] - a[0], 0, b[1] - a[1]])
        ty = np.array([B[j, 0] - A[j, 0], self.r1[i] - self.r1[i - 1], B[j, 1] - A[j, 1]])
        n = np.cross(ty, tz)
        n /= max(1e-12, np.linalg.norm(n))
        return np.array([p[0], y, p[1]]), (n if n[0] >= 0 else -n)

    def seam_z(self, y):
        i = int(np.argmin(np.abs(self.r1 - y)))
        return float(self.H1[i, self.iseam[i], 1])


def apply(surf, groups):
    """写回 Blender 里的车身、发动机盖，以及所有贴在车身上的零件。"""
    import bpy
    O = bpy.data.objects
    surf.finalize()
    me = own(O["Body_Skin"])
    S, nb, n = surf.S1, surf.nb, len(surf.rows)
    if surf.changed:
        a = verts(me)
        a[:n * nb] = S.reshape(-1, 3)
        m = S[:, 1:-1].reshape(-1, 3).copy()
        m[:, 0] *= -1
        a[n * nb:n * nb + len(m)] = m
        set_verts(me, a)
        me = own(O["Engine_Cover"])
        a = verts(me)
        C = surf.C1
        a[:C.shape[0] * surf.nc] = C.reshape(-1, 3)
        m = C[:, 1:].reshape(-1, 3).copy()
        m[:, 0] *= -1
        a[C.shape[0] * surf.nc:] = m
        set_verts(me, a)
        moved = 0
        for o in O:
            if o.type != "MESH" or o.name in ("Body_Skin", "Engine_Cover") or not match(o.name, groups["follow_body"]):
                continue
            M = o.matrix_world.copy()
            a = to_world(M, verts(o.data))
            b = surf.warp(a)
            if np.abs(b - a).max() > 1e-6:
                set_verts(own(o), to_local(M, b))
                moved += 1
        print("车身改形：%d 个附着零件一起移动" % moved)
    return surf
