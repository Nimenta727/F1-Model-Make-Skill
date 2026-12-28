"""素材检查：照片、标志的格式和尺寸。只读文件头，普通 Python 就能跑。"""
import csv
import os
import re
import struct

from .common import F1Error

NEED = {"side": "正侧", "top": "正上", "front": "正前", "rear": "正后", "front45": "前 45°", "rear45": "后 45°",
        "cockpit": "座舱/Halo", "pod": "侧箱和散热口", "floor": "底板边缘", "wheel": "车轮和刹车"}
FIELDS = ["file", "angle", "session", "date", "kind", "livery", "source", "license", "note"]


def size(p):
    """返回 (格式, 宽, 高, 有没有透明通道)。"""
    with open(p, "rb") as f:
        b = f.read(65536)
        if b[:8] == b"\x89PNG\r\n\x1a\n":
            w, h, _, ct = struct.unpack(">IIBB", b[16:26])
            return "png", w, h, ct in (4, 6) or b"tRNS" in b
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            t = b[12:16]
            if t == b"VP8X":
                return "webp", 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little"), bool(b[20] & 16)
            if t == b"VP8 ":
                w, h = struct.unpack("<HH", b[26:30])
                return "webp", w & 0x3fff, h & 0x3fff, False
            n = int.from_bytes(b[21:25], "little")
            return "webp", (n & 0x3fff) + 1, ((n >> 14) & 0x3fff) + 1, True
        if b[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                m = f.read(2)
                if len(m) < 2 or m[0] != 0xff:
                    raise F1Error("JPEG 文件损坏：%s" % p)
                if 0xC0 <= m[1] <= 0xCF and m[1] not in (0xC4, 0xC8, 0xCC):
                    _, _, h, w = struct.unpack(">HBHH", f.read(7))
                    return "jpg", w, h, False
                f.seek(struct.unpack(">H", f.read(2))[0] - 2, 1)
        if b"<svg" in b[:4096].lower():
            return "svg", 0, 0, True
    raise F1Error("认不出的图片格式：%s" % p)


def refs(car):
    """照片：角度够不够、分辨率够不够、有没有写来源、有没有混站。"""
    d, bad, note = car.file("refs"), [], []
    p = os.path.join(d, "sources.csv")
    if not os.path.isfile(p):
        raise F1Error("缺 refs/sources.csv，表头：%s" % ",".join(FIELDS))
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    have = set()
    for r in rows:
        n = (r.get("file") or "").strip()
        fp = os.path.join(d, n)
        miss = [k for k in ("angle", "session", "date", "kind", "source") if not (r.get(k) or "").strip()]
        if miss:
            bad.append("%s 没填 %s" % (n, "、".join(miss)))
        if not os.path.isfile(fp):
            note.append("%s 不在本机，只有记录" % n)
            continue
        t, w, h, _ = size(fp)
        a = (r.get("angle") or "").strip()
        full = a in ("side", "top", "front", "rear", "front45", "rear45")
        if max(w, h) < (1920 if full else 1200):
            note.append("%s 只有 %d×%d，偏小" % (n, w, h))
        have.add(a)
    for k, v in NEED.items():
        if k not in have:
            (bad if k in ("side", "front45", "rear45") else note).append("缺角度：%s（%s）" % (v, k))
    want = (car.get("spec", "event") or "").strip()
    other = sorted({r["session"] for r in rows if want and want not in (r.get("session") or "")})
    if other:
        note.append("和目标分站 %s 不同的照片只能参考，不能定细节：%s" % (want, "、".join(other)))
    return bad, note


def logos(car):
    """标志：列出需要哪些、有没有、合不合格。"""
    from collections import OrderedDict
    need = OrderedDict()
    for d in car.sub("decals") or []:
        need.setdefault(d["image"], []).append(d["name"])
    for m in car.get("tyres", "marks", default=[]):
        need.setdefault(m["image"], []).append("轮胎")
    out = []
    for k, where in need.items():
        p = car.logo(k)
        if not p:
            out.append((k, "缺", "用在 " + "、".join(where[:4])))
            continue
        t, w, h, a = size(p)
        e = []
        if t != "png":
            e.append("不是 PNG")
        if not a:
            e.append("没有透明底")
        if max(w, h) < 1000:
            e.append("只有 %d×%d，太小" % (w, h))
        elif max(w, h) < 2000:
            e.append("%d×%d，能用，近看会糊" % (w, h))
        out.append((k, "不合格" if any("没有透明" in x or "太小" in x or "不是" in x for x in e) else "可用" if e else "好", "；".join(e)))
    return out
