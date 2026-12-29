"""从零建车身：每台车用自己的截面，不借用别的车。

shape.json：
{
 "nose_split": -0.35,                      鼻锥和车身的分界
 "seam_x": 0.24,                            发动机盖前口处，盖和车身分界的横向位置
 "body": [{"y": -1.15, "pts": [[x,z], ...]}, ...],   鼻尖 → 发动机盖起点
 "rear": [{"y": 2.04, "seam": 0.72, "pts": [[x,z], ...]}, ...],  发动机盖起点 → 车尾，外轮廓含发动机盖
 "smooth": 0.02
}
每站可选 "side": [x,z]（侧面最外处）和 "shoulder": [x,z]（肩或脊线）：有尖脊、水槽、上唇前伸这类形状时一定要写，
否则自动识别会在相邻两站认到不同的地方，曲面会拧。"soft": 磨圆半径，尖脊用 0.003。
pts 是外轮廓上量到的点，从底部中线（x=0）走到顶部中线（x=0），8–20 个，拐弯处多给点。只画左半边。
"""
import numpy as np

from .common import F1Error, add_mesh, grid_faces
from .mathx import pchip, smooth

NB, NC = 218, 72
IDX = (0, 40, 80, 126, 186, NB - 1)                             # 底中、底角、最宽、肩、分缝、顶中


def curve(pts, n=600, soft=.006):
    """过点的向心 Catmull–Rom 曲线，再轻微磨圆。"""
    p = np.asarray(pts, float)[:, :2]
    p = p[np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-5]]
    if len(p) < 4:
        raise F1Error("一个截面至少 4 个点")
    q = np.vstack([p[0] * [-1, 1] + (p[1] - p[0]) * [0, 1] - [p[1, 0], 0], p, p[-1] * [-1, 1] - [p[-2, 0], 0] + (p[-2] - p[-1]) * [0, 1]])
    out = []
    for a, b, c, d in zip(q[:-3], q[1:-2], q[2:-1], q[3:]):
        t0 = 0.
        t1 = t0 + max(np.linalg.norm(b - a), 1e-6) ** .5
        t2 = t1 + max(np.linalg.norm(c - b), 1e-6) ** .5
        t3 = t2 + max(np.linalg.norm(d - c), 1e-6) ** .5
        t = np.linspace(t1, t2, 24, endpoint=False)[:, None]
        A1, A2, A3 = (t1 - t) / (t1 - t0) * a + (t - t0) / (t1 - t0) * b, (t2 - t) / (t2 - t1) * b + (t - t1) / (t2 - t1) * c, (t3 - t) / (t3 - t2) * c + (t - t2) / (t3 - t2) * d
        B1, B2 = (t2 - t) / (t2 - t0) * A1 + (t - t0) / (t2 - t0) * A2, (t3 - t) / (t3 - t1) * A2 + (t - t1) / (t3 - t1) * A3
        out.append((t2 - t) / (t2 - t1) * B1 + (t - t1) / (t2 - t1) * B2)
    c = np.vstack(out + [p[-1:]])
    c = resample(c, n)
    L = np.linalg.norm(np.diff(c, axis=0), axis=1).sum()
    m = np.vstack([c[::-1] * [-1, 1], c[1:-1], c[::-1] * [-1, 1]])     # 左右镜像后再平滑，中线处不会起尖
    m = smooth(m, soft / (L / n))
    c = m[n:n + n - 2]
    c = np.vstack([[0, c[0, 1]], c, [0, c[-1, 1]]])
    c[:, 0] = np.maximum(c[:, 0], 0)
    return c


def resample(c, n):
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    t = np.linspace(0, L[-1], n)
    return np.stack([np.interp(t, L, c[:, k]) for k in range(c.shape[1])], 1)


def marks(c, seam=None, seam_x=None, side=None, shoulder=None):
    z = c[:, 1]
    near = lambda q, a: a + int(np.argmin(((c[a:] - np.asarray(q, float)) ** 2).sum(1)))
    lo = int(np.argmax(c[:, 0] * .77 - z * .64))
    sd = lo + int(np.argmax(np.where(z[lo:] > z.min() + .22 * np.ptp(z), c[lo:, 0], -1)))
    if side is not None:
        sd = near(side, 4)
        lo = min(lo, sd - 4)
    h = near(shoulder, sd + 4) if shoulder is not None else None
    if seam is not None and h is not None:
        k = h + int(np.argmax(z[h:] >= seam))
    elif seam is not None:
        k = sd + int(np.argmax(z[sd:] >= seam))
    else:
        t = sd + int(np.argmax(c[sd:, 0] * .6 + z[sd:] * .8))
        w = seam_x if seam_x is not None and seam_x < .8 * c[t, 0] else .6 * c[t, 0]
        k = t + int(np.argmax(c[t:, 0] <= w))
    if h is not None and k <= h:
        k = min(len(c) - 5, h + int(np.argmax(c[h:, 0] <= .6 * c[h, 0])))
    tp = h if h is not None else sd + int(np.argmax(c[sd:k + 1, 0] * .6 + z[sd:k + 1] * .8))
    m = [0, lo, sd, tp, k, len(c) - 1]
    for i in range(1, 6):                                        # 保证严格递增
        m[i] = max(m[i], m[i - 1] + 4)
    for i in range(4, 0, -1):
        m[i] = min(m[i], m[i + 1] - 4)
    return m


def indexed(c, m):
    out = [resample(c[a:b + 1], j - i + 1)[:-1] for a, b, i, j in zip(m[:-1], m[1:], IDX[:-1], IDX[1:])]
    return np.vstack(out + [c[-1:]])


class Shell:
    """接口和 surface.Surface 一致，后面的叶片、贴标、涂装、检查都能用。"""

    def __init__(self, sp):
        B, R = sorted(sp["body"], key=lambda s: s["y"]), sorted(sp["rear"], key=lambda s: s["y"])
        if len(B) < 6 or len(R) < 4:
            raise F1Error("截面太少：body 至少 6 站（建议 14 站以上），rear 至少 4 站（建议 8 站以上）")
        y0 = R[0]["y"]
        if B[-1]["y"] >= y0:
            raise F1Error("body 的最后一站要在 rear 第一站（y=%.2f）之前" % y0)
        for s in B + R:
            p = np.array([q[:2] for q in s["pts"]], float)
            if abs(p[0, 0]) > 1e-6 or abs(p[-1, 0]) > 1e-6:
                raise F1Error("y=%.2f 的截面要从 x=0 开始、到 x=0 结束" % s["y"])
            if p[0, 1] >= p[-1, 1]:
                raise F1Error("y=%.2f 的截面顺序反了：先底部，后顶部" % s["y"])
        cb = [curve(s["pts"], soft=s.get("soft", .006)) for s in B]
        cr = [curve(s["pts"], soft=s.get("soft", .006)) for s in R]
        for s, c in zip(R, cr):
            if not c[0, 1] < s["seam"] < c[-1, 1]:
                raise F1Error("y=%.2f 的 seam 不在截面高度范围内" % s["y"])
        kb = [indexed(c, marks(c, seam_x=sp.get("seam_x"), side=s.get("side"), shoulder=s.get("shoulder"))) for s, c in zip(B, cb)]
        kr, cov = [], []
        for s, c in zip(R, cr):
            m = marks(c, seam=s["seam"], side=s.get("side"), shoulder=s.get("shoulder"))
            g = indexed(c, m)
            k = IDX[4]
            up = c[m[4]:]
            L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(up, axis=0), axis=1))]
            T = np.gradient(up, axis=0)
            T /= np.maximum(np.linalg.norm(T, axis=1)[:, None], 1e-9)
            nrm = np.stack([T[:, 1], -T[:, 0]], 1)                # 外法线
            t = np.linspace(0, min(.022, L[-1] * .5), 7)
            q = np.stack([np.interp(t, L, up[:, a] - nrm[:, a] * .0040 * np.clip(L / .006, 0, 1)) for a in (0, 1)], 1)
            h = np.linspace(q[-1, 0], 0, NB - k - 7)
            g[k:] = np.vstack([q, np.stack([h, np.full(len(h), q[-1, 1])], 1)])
            kr.append(g)
            a = max(0, m[4] - max(1, int(.004 / (L[1] if L[1] > 0 else 1e-3))))
            cov.append(resample(c[a:][::-1], NC))
        ys = np.array([s["y"] for s in B + R], float)
        K = np.array(kb + kr)
        d = np.diff(ys)
        rows = [ys[0]]
        V = np.linalg.norm(np.diff(K, axis=0), axis=2).max(1)          # 唇口这类地方截面变化快，站要加密，否则涂装细线会成锯齿
        for a, b, w, v in zip(ys[:-1], ys[1:], d, V):
            st = .0035 if w < .045 or (v / w > .9 and w < .085) else .010
            rows += list(np.linspace(a, b, max(2, int(np.ceil(w / st))) + 1)[1:])
        self.rows = np.array(rows)
        S = pchip(ys, K.reshape(len(ys), -1))(self.rows).reshape(-1, NB, 2)
        sg = float(sp.get("smooth", .02))
        S = self._along(S, self.rows, sg, y0)
        self.cy = self.rows[self.rows >= y0 - 1e-9]
        yr = np.array([s["y"] for s in R], float)
        C = pchip(yr, np.array(cov).reshape(len(yr), -1))(self.cy).reshape(-1, NC, 2)
        C = self._along(C, self.cy, sg)
        S[:, [0, -1], 0] = 0
        C[:, 0, 0] = 0
        self.nb, self.nc = NB, NC
        y3 = lambda A, y: np.stack([np.maximum(A[..., 0], 0), np.repeat(y[:, None], A.shape[1], 1), A[..., 1]], 2)
        self.S1, self.C1, self.r1 = y3(S, self.rows), y3(C, self.cy), self.rows
        self.S0, self.C0 = self.S1, self.C1
        n = len(self.rows)
        H = np.zeros((n, NB + NC, 2))
        H[:, :NB] = S
        H[:, NB:] = S[:, -1:]
        self.iseam = np.full(n, NB - 1)
        for i in np.nonzero(self.rows >= y0 - 1e-9)[0]:
            c = C[i - (n - len(self.cy))][::-1]
            self.iseam[i] = IDX[4]
            H[i, IDX[4]:NB] = c[0]
            H[i, NB:] = c
        self.H0 = self.H1 = H
        self.D = np.zeros_like(H)
        self.changed, self.cover_y = True, y0
        self.split = float(sp.get("nose_split", -.35))

    @staticmethod
    def _along(S, y, sg, keep=None):
        """沿车长平滑。发动机盖起点前后分开算，避免把车身顶面和盖下的面混在一起。"""
        f = S.reshape(len(y), -1)

        def run(f, y):
            if len(y) < 4:
                return f
            yu = np.arange(y[0], y[-1] + .002, .004)
            g = np.stack([np.interp(yu, y, c) for c in f.T], 1)
            r = 2 * g[:1] - g[1:81][::-1], 2 * g[-1:] - g[-81:-1][::-1]   # 两端奇对称延拓，不缩短
            e = smooth(np.vstack([r[0], g, r[1]]), sg / .004)[len(r[0]):len(r[0]) + len(g)]
            return np.stack([np.interp(y, yu, c) for c in e.T], 1)
        g = run(f, y)
        if keep is not None:
            a = y < keep - 1e-9
            k = IDX[4] * 2 + 2
            h = f.copy()
            h[a], h[~a] = run(f[a], y[a]), run(f[~a], y[~a])
            g[:, k:] = h[:, k:]
        return g.reshape(S.shape)

    from .surface import Surface as _S
    at, seam_z = _S.at, _S.seam_z
    del _S

    def top(self, y):
        """中线处最高点（含发动机盖）。"""
        i = int(np.argmin(np.abs(self.r1 - y)))
        return float(max(self.H1[i, :, 1].max() if self.r1[i] >= self.cover_y else self.H1[i, NB - 1, 1], 0))

    def build(self):
        """生成 Body_Skin、Nose_Cone、Engine_Cover。"""
        S, C = self.S1, self.C1
        k = int(np.searchsorted(self.rows, self.split))

        def half(P, cap_front=False):
            n, m = P.shape[:2]
            V = P.reshape(-1, 3).tolist()
            idx = np.arange(n * m).reshape(n, m)
            mi = idx.copy()
            for i in range(n):
                for j in range(m):
                    if P[i, j, 0] > 1e-6 and 0 < j:
                        mi[i, j] = len(V)
                        V.append([-P[i, j, 0], P[i, j, 1], P[i, j, 2]])
            F = []
            for i in range(n - 1):
                for j in range(m - 1):
                    a = [idx[i, j], idx[i, j + 1], idx[i + 1, j + 1], idx[i + 1, j]]
                    b = [mi[i + 1, j], mi[i + 1, j + 1], mi[i, j + 1], mi[i, j]]
                    F.append(a)
                    if b != a[::-1] or len(set(b)) == 4:
                        F.append(b)
            if cap_front:
                r = list(idx[0]) + [q for q in mi[0][::-1] if q not in idx[0]]
                F.append(list(dict.fromkeys(r))[::-1])
            return V, [list(dict.fromkeys(f)) for f in F if len(set(f)) > 2]

        def make(name, P, mat, cap=False, thick=.0025):
            import bmesh
            V, F = half(P, cap)
            o = add_mesh(name, V, F, mat)
            b = bmesh.new()
            b.from_mesh(o.data)
            bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-6)
            b.to_mesh(o.data)
            b.free()
            c = np.array([p.center[:] for p in o.data.polygons])      # 朝外统一
            nn = np.array([p.normal[:] for p in o.data.polygons])
            w = np.array([p.area for p in o.data.polygons])
            if (w * (nn[:, 0] * c[:, 0] + nn[:, 2] * (c[:, 2] - c[:, 2].mean()))).sum() < 0:
                o.data.flip_normals()
            m = o.modifiers.new("Shell", "SOLIDIFY")
            m.thickness, m.offset = thick, -1
            return o
        make("Nose_Cone", S[:k + 1], "LV_Body", cap=True)
        g = S[k:].copy()
        make("Body_Skin", g, "LV_Body")
        make("Engine_Cover", C, "LV_Black", thick=.002)
        print("车身：%d 站 × %d 点，发动机盖从 y=%.2f 开始" % (len(self.rows), NB, self.cover_y))
