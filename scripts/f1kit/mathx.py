"""numpy 版的插值、平滑、多边形距离、最小二乘。这样不需要 scipy / OpenCV。"""
import numpy as np


def pchip(x, y):
    """保形三次插值，两端外推为常数。y 可以是 (n,) 或 (n, k)。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    flat = y.ndim == 1
    y = y.reshape(len(x), -1)
    if len(x) == 1:
        return lambda q: (np.repeat(y, np.size(q), 0).reshape(np.shape(q) + (() if flat else (y.shape[1],))))
    if np.any(np.diff(x) <= 0):
        raise ValueError("插值点必须按从小到大排列，且不能重复：%s" % x.tolist())
    h = np.diff(x)[:, None]
    d = np.diff(y, axis=0) / h
    m = np.zeros_like(y)
    if len(x) == 2:
        m[:] = d[0]
    else:
        w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
        same = d[:-1] * d[1:] > 0
        with np.errstate(divide="ignore", invalid="ignore"):
            m[1:-1] = np.where(same, (w1 + w2) / (w1 / d[:-1] + w2 / d[1:]), 0)

        def end(h0, h1, d0, d1):
            e = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
            e = np.where(e * d0 <= 0, 0, e)
            return np.where((d0 * d1 <= 0) & (np.abs(e) > 3 * np.abs(d0)), 3 * d0, e)
        m[0], m[-1] = end(h[0], h[1], d[0], d[1]), end(h[-1], h[-2], d[-1], d[-2])

    def f(q):
        q = np.asarray(q, float)
        s = np.clip(q.ravel(), x[0], x[-1])
        i = np.clip(np.searchsorted(x, s, "right") - 1, 0, len(x) - 2)
        t = ((s - x[i]) / h[i, 0])[:, None]
        r = ((2 * t**3 - 3 * t**2 + 1) * y[i] + (t**3 - 2 * t**2 + t) * h[i] * m[i]
             + (-2 * t**3 + 3 * t**2) * y[i + 1] + (t**3 - t**2) * h[i] * m[i + 1])
        return r[:, 0].reshape(q.shape) if flat else r.reshape(q.shape + (y.shape[1],))
    return f


def smooth(a, sigma, axis=0):
    """高斯平滑，边界取最近值。"""
    if sigma <= 0:
        return np.array(a, float)
    r = int(4 * sigma + .5)
    k = np.exp(-.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    a = np.moveaxis(np.asarray(a, float), axis, 0)
    p = np.concatenate([np.repeat(a[:1], r, 0), a, np.repeat(a[-1:], r, 0)])
    out = np.zeros_like(a)
    for i, w in enumerate(k):
        out += w * p[i:i + len(a)]
    return np.moveaxis(out, 0, axis)


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def axis_map(pairs):
    """[[旧, 新], ...] → 单调映射；两端之外平移，不缩放。"""
    if not pairs:
        return None
    p = np.array(sorted(pairs), float)
    if np.any(np.diff(p[:, 1]) <= 0) and len(p) > 1:
        raise ValueError("坐标映射必须单调递增：%s" % p.tolist())
    f = pchip(p[:, 0], p[:, 1]) if len(p) > 1 else (lambda q: np.asarray(q, float) + p[0, 1] - p[0, 0])

    def g(q):
        q = np.asarray(q, float)
        return np.where(q < p[0, 0], q + p[0, 1] - p[0, 0], np.where(q > p[-1, 0], q + p[-1, 1] - p[-1, 0], f(q)))
    return g


def poly_sdf(px, py, poly):
    """点到多边形边界的有符号距离，里面为正。"""
    poly = np.asarray(poly, float)
    a, b = poly, np.roll(poly, -1, 0)
    best = np.full(px.shape, np.inf)
    inside = np.zeros(px.shape, bool)
    for (ax, ay), (bx, by) in zip(a, b):
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        if L < 1e-18:
            continue
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / L, 0, 1)
        best = np.minimum(best, (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2)
        if dy:
            c = (ay > py) != (by > py)
            inside ^= c & (px < dx * (py - ay) / dy + ax)
    d = np.sqrt(best)
    return np.where(inside, d, -d)


def round_poly(poly, n=6):
    """Chaikin 切角，把折线控制点变成圆滑轮廓。"""
    p = np.asarray(poly, float)
    for _ in range(max(0, int(n))):
        q = np.roll(p, -1, 0)
        p = np.stack([p * .75 + q * .25, p * .25 + q * .75], 1).reshape(-1, 2)
        if len(p) > 400:
            break
    return p


def lm(fun, x0, scale, it=200):
    """带数值导数的 Levenberg–Marquardt。"""
    x, scale = np.array(x0, float), np.array(scale, float)
    lam = 1e-2
    r = fun(x)
    for _ in range(it):
        J = np.stack([(fun(x + np.eye(len(x))[i] * scale[i] * 1e-5) - r) / 1e-5 for i in range(len(x))], 1)
        A, g = J.T @ J, J.T @ r
        ok = False
        for _ in range(12):
            s = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), -g)
            r2 = fun(x + s * scale)
            if r2 @ r2 < r @ r:
                ok = True
                break
            lam *= 4
        if not ok:
            break
        gain = r @ r - r2 @ r2
        x, r, lam = x + s * scale, r2, lam / 5
        if gain < 1e-9 * max(1., r @ r):
            break
    return x, r
