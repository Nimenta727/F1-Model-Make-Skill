"""在 Blender 里执行的命令。由 f1.py 调用，不用直接运行。"""
import json
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bpy                                                       # noqa: E402

from f1kit import brief, camera, checks, decals, livery, make, parts, render   # noqa: E402
from f1kit.common import NAMES, Car, F1Error, library, match, md5, read_json, write_json   # noqa: E402
from f1kit.shell import Shell                                    # noqa: E402
from f1kit.surface import Surface, apply as apply_surface         # noqa: E402


def surface(car):
    """own_surface：这台车以前建好的曲面，小改时用；shape：从零建。不允许拿别的车的曲面。"""
    if car.get("own_surface"):
        s = Surface(car.file(car.get("own_surface")))
        s.edit(car.sub("body_stations") or [], sigma=car.get("body", "sigma", default=.04))
        s.set_ymap(car.get("body", "y_map", default=[]))
        return s.finalize()
    sp = car.sub("shape")
    if not sp or not sp.get("body"):
        raise F1Error("还没有这台车自己的截面（shape.json）。先看照片量截面，不能借用别的车")
    return Shell(sp)


def append_own(car, G):
    """把这台车自己的零件文件并进来，材质合并到通用库的同名材质。"""
    from f1kit.common import match
    f = car.file(car.get("own_parts"))
    if not os.path.isfile(f):
        raise F1Error("找不到 %s" % f)
    with bpy.data.libraries.load(f) as (src, dst):
        dst.objects = list(src.objects)
    n = 0
    for o in dst.objects:
        if o is None:
            continue
        c = "Body" if match(o.name, ["Body_*", "Nose_*", "Engine_Cover", "Gill_*", "Vent_*", "Inlet_*", "Airbox*"]) else "Aero"
        (bpy.data.collections.get(c) or bpy.context.scene.collection).objects.link(o)
        n += 1
    for m in list(bpy.data.materials):
        b = re.sub(r"\.\d{3}$", "", m.name)
        if b != m.name and b in bpy.data.materials:
            m.user_remap(bpy.data.materials[b])
            bpy.data.materials.remove(m)
    bpy.context.view_layer.update()
    print("本车已有零件：%d 个" % n)


def open_car(car, path=None):
    p = path or car.latest()
    if not p or not os.path.isfile(p):
        raise F1Error("还没有生成过这台车，请先运行 build")
    bpy.ops.wm.open_mainfile(filepath=p, use_scripts=False)
    return p


def hook(car):
    """车型独有的零件写在车文件夹的 parts.py：build(ctx) 生成时跑一次；refresh(ctx) 可选，要写成重复运行结果一样，refresh 命令也会跑它。"""
    f = os.path.join(car.dir, "parts.py")
    if not os.path.isfile(f):
        return {}
    ns = {"__file__": f, "__name__": "car_parts"}
    with open(f, encoding="utf-8") as h:
        exec(compile(h.read(), f, "exec"), ns)
    return ns


def build(car, args):
    G = read_json(NAMES)
    bpy.ops.wm.open_mainfile(filepath=library(), use_scripts=False)
    for o in bpy.data.objects:                                    # 关掉旧的调试相机背景
        if o.type == "CAMERA":
            o.data.show_background_images = False
    if args.get("draft") != "1":
        brief.check(car)                                          # 设计识别表没填完，不许建模
    s = surface(car)
    ctx = {"car": car, "surface": s, "groups": G, "parts": parts, "make": make}
    parts.wheelbase(car.get("dimensions", "wheelbase", default=3.4), G)
    if car.get("own_parts"):
        append_own(car, G)
        apply_surface(s, G)
        parts.airbox(car.get("airbox"), s)
    else:
        s.build()
    parts.fin(car.get("fin"), s)
    parts.remap(G, car.get("groups"))
    make.run(car.sub("parts"), ctx)
    if not car.get("own_parts"):
        make.seat(ctx)
    for tag, sp in (car.get("louvres") or {}).items():
        parts.louvres(sp, s, tag)
    if not car.get("own_parts"):
        parts.join_cutters(bpy.data.objects["Body_Skin"])
    parts.solid(bpy.data.objects["Body_Skin"])
    parts.remove(car.get("remove"))
    ns = hook(car)
    if ns:
        ns["build"](ctx)
        print("车型专用零件：parts.py")
    parts.palette(car.get("palette"))
    parts.look(car.get("view"))
    livery.apply(car.sub("livery"), s, car)
    bpy.context.view_layer.update()
    miss = parts.tyres(car.get("tyres"), car)
    parts.rubber()
    rep = decals.apply(car.sub("decals") or [], car)
    rep += [dict(name="轮胎字标", image=m, cover=0, status="缺图") for m in miss]
    for t in ("CTRL_Wheels", "CTRL_FrontWing", "CTRL_RearWing"):
        o = bpy.data.objects.get(t)
        for k in [k for k in (o.keys() if o else []) if k in ("W17_stage", "basis")]:
            del o[k]
    bpy.context.scene["f1kit_car"] = car.id
    out = args.get("out") or car.next_out()
    if os.path.exists(out):
        raise F1Error("不覆盖旧文件：%s" % out)
    res = checks.run(car, s, G, rep)
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    base = os.path.splitext(out)[0]
    write_json(base + "_report.json", {"car": car.id, "file": os.path.basename(out), "md5": md5(out), "checks": res, "decals": rep, "estimates": car.get("estimates", default=[])})
    with open(base + "_report.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write(checks.text(res) + "\n")
    print(checks.text(res))
    print("已保存：" + out)


def refresh(car, args):
    """只换标志、轮胎材质、整件颜色和点名的小零件，不重建车身。改涂装时又快又省内存，配置低的电脑也能跑。

    file=旧文件；parts=零件名,… 重做 parts.json 里的这些零件（不能是要在车身上开口的）；
    decals=标志名,… 只重贴这些标志，不写就全部重贴；check=0 跳过全车检查（内存不到 8 GB 时用，之后要在别处补查）；out=新文件。"""
    p = open_car(car, args.get("file"))
    s, G = surface(car), read_json(NAMES)
    want = [k for k in args.get("parts", "").split(",") if k]
    P = [q for q in car.sub("parts") or [] if match(q.get("name", ""), want)] if want else []
    bad = [q["name"] for q in P if q["type"] in ("inlet", "vents", "exitduct", "cockpit", "airbox")]
    if bad:
        raise F1Error("这些零件要在车身上开口，得用 build：" + "、".join(bad))
    make.run(P, {"car": car, "surface": s, "groups": G, "parts": parts, "make": make})
    ns = hook(car)
    if "refresh" in ns:
        ns["refresh"]({"car": car, "surface": s, "groups": G, "parts": parts, "make": make})
        print("车型专用零件：parts.py 的 refresh")
    livery.part_colors(car.sub("livery") or {})
    parts.rubber()
    D, only = car.sub("decals") or [], [k for k in args.get("decals", "").split(",") if k]
    if only:
        D = [q for q in D if match(q["name"], only)]
        if not D:
            raise F1Error("decals.json 里没有这些标志：" + "、".join(only))
    for o in [o for o in bpy.data.objects if o.name.startswith("Logo_") and (not only or (match(o.name[5:], only) or match(o.name[5:].split(".")[0].removesuffix("_L").removesuffix("_R"), only)))]:
        bpy.data.objects.remove(o)
    bpy.ops.outliner.orphans_purge(do_recursive=True)             # 清掉旧图，换过的标志图才会重新读
    bpy.context.view_layer.update()
    rep = decals.apply(D, car)
    bad = [q["name"] for q in rep if q["status"] != "好"]
    if bad:
        print("标志没贴好：" + "、".join(bad))
    out = args.get("out") or car.next_out()
    if os.path.exists(out):
        raise F1Error("不覆盖旧文件：%s" % out)
    res = [] if args.get("check") == "0" else checks.run(car, s, G, rep)
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    base = os.path.splitext(out)[0]
    write_json(base + "_report.json", {"car": car.id, "file": os.path.basename(out), "from": os.path.basename(p), "md5": md5(out), "checks": res, "decals": rep, "estimates": car.get("estimates", default=[])})
    with open(base + "_report.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write((checks.text(res) if res else "这一版跳过了全车检查，要补跑 check") + "\n")
    print(checks.text(res) if res else "跳过了全车检查")
    print("已保存：" + out)


def check(car, args):
    p = open_car(car, args.get("file"))
    rj = os.path.splitext(p)[0] + "_report.json"
    old = read_json(rj) if os.path.isfile(rj) else {}
    print(checks.text(checks.run(car, surface(car), read_json(NAMES), old.get("decals"))))


def preview(car, args):
    p = open_car(car, args.get("file"))
    k = args.get("views", "quick")
    names = render.SETS.get(k) or k.split(",")
    clay = k == "clay" or args.get("clay") == "1"
    render.setup(int(args.get("samples", 12 if clay else 24)), clay)
    d = os.path.splitext(p)[0] + ("_clay" if clay else "_preview")
    os.makedirs(d, exist_ok=True)
    f = [render.view(n, d, int(args.get("width", 900))) for n in names]
    print("预览：" + render.sheet(f, d + ".jpg"))


def solve(car, args):
    d = read_json(car.file("refs/cameras.json"))
    s = surface(car) if any("hull" in a for p in d["photos"] for a in p["points"]) else None   # 只用已知尺寸的点时，不需要先有车身
    r = [camera.solve(p, s) for p in d["photos"]]
    r, P = camera.joint(r, d)
    write_json(car.file("refs/solved.json"), {"photos": r, "points": P})
    for q in P:                                                     # 联合解出来的空间坐标，直接拿来定标志和车身
        print("  %s：x=%.3f y=%.3f z=%.3f" % (q["note"], *q["xyz"]))
    for c in r:
        if "joint_px" in c:
            print("%s：多照片联合后中位误差 %.1f 像素" % (c["name"], c["joint_px"]))
    for c in r:
        print("%s：中位误差 %.1f 像素，约 %.0f mm" % (c["name"], c["median_px"], c["median_mm"]))
        for e in c["errors"]:
            if e["px"] > max(6, 3 * c["median_px"]):
                print("   可能点错了：%s（差 %.0f 像素）" % (e["note"], e["px"]))


def _cams(car):
    return {c["name"]: c for c in read_json(car.file("refs/solved.json"))["photos"]}


def locate(car, args):
    """照片像素 → 车身上的坐标，用来定标志、叶片、色块的位置。"""
    import numpy as np
    from mathutils import Vector as V
    from f1kit.common import bvh
    c = _cams(car).get(args.get("photo"))
    if c is None:
        raise F1Error("没有解过这张照片：%s" % args.get("photo"))
    px = [[float(x) for x in t.split(",")] for t in args["px"].split(";")]
    if args.get("plane"):                                         # plane=x:0.0  和一个平面求交，没有模型也能量
        a, val = args["plane"].split(":")
        k = "xyz".index(a)
        for u, v in px:
            o, d = camera.ray(c, u, v)
            print("%g,%g → %s" % (u, v, np.round(o + d * (float(val) - o[k]) / d[k], 3).tolist()))
        return
    if args.get("with"):                                          # with=另一张照片 px2=同名点  两张照片交会出三维坐标
        c2 = _cams(car).get(args["with"])
        if c2 is None:
            raise F1Error("没有解过这张照片：%s" % args["with"])
        for (u, v), (u2, v2) in zip(px, [[float(x) for x in t.split(",")] for t in args["px2"].split(";")]):
            (o, d), (p, e) = camera.ray(c, u, v), camera.ray(c2, u2, v2)
            t = np.linalg.lstsq(np.stack([d, -e], 1), p - o, rcond=None)[0]
            a, b = o + d * t[0], p + e * t[1]
            print("%g,%g + %g,%g → %s，两条视线相差 %.0f mm" % (u, v, u2, v2, np.round((a + b) / 2, 3).tolist(), np.linalg.norm(a - b) * 1000))
        return
    open_car(car, args.get("file"))
    names = [o.name for o in bpy.data.objects if o.type == "MESH" and not o.hide_render and not o.name.startswith(("Logo_", "Studio_", "ST_"))]
    T, who, _, _ = bvh(names)
    for t in args["px"].split(";"):
        u, v = [float(x) for x in t.split(",")]
        o, d = camera.ray(c, u, v)
        q, n, f, _ = T.ray_cast(V(o), V(d))
        print("%s → %s" % (t, "没打到" if q is None else json.dumps({"on": who[f], "xyz": np.round(q, 4).tolist(), "normal": np.round(n, 3).tolist()}, ensure_ascii=False)))


def overlay(car, args):
    """照片 | 同机位渲染 | 轮廓叠在照片上。"""
    import numpy as np
    p = open_car(car, args.get("file"))
    want = args.get("photo")
    render.setup(int(args.get("samples", 12)))
    sc = bpy.context.scene
    sc.render.film_transparent = True
    for o in bpy.data.objects:
        if o.name.startswith("Studio_Floor"):
            o.hide_render = True
    d = os.path.splitext(p)[0] + "_overlay"
    os.makedirs(d, exist_ok=True)
    for n, c in _cams(car).items():
        if want and n != want:
            continue
        ph = car.file("refs/" + c["file"])
        if not os.path.isfile(ph):
            print("跳过 %s：照片不在 refs 里" % n)
            continue
        A = render.load(ph)[..., :3]
        k = min(1., 1200 / A.shape[1])
        w, h = int(A.shape[1] * k), int(A.shape[0] * k)
        R = render.load(render.shot(os.path.join(d, n + "_render.png"), camera.blender_camera(c), (w, h)))
        iy, ix = (np.arange(h) / k).astype(int).clip(0, A.shape[0] - 1), (np.arange(w) / k).astype(int).clip(0, A.shape[1] - 1)
        P = A[np.ix_(iy, ix)]
        m = R[..., 3] > .5
        e = np.zeros_like(m)
        for dy, dx in ((0, 1), (1, 0), (0, 2), (2, 0)):
            e |= m ^ np.roll(m, (dy, dx), (0, 1))
        X = P * .55 + R[..., :3] * .45
        X[e] = (1, .1, .1)
        print("叠加：" + render.save(os.path.join(d, n + ".jpg"), np.concatenate([P, R[..., :3], X], 1)))


def measure(car, args):
    s = surface(car)
    if not isinstance(s, Surface):
        for y in [float(v) for v in args.get("y", "-1.0,-0.5,0,0.5,1.0,1.5,2.0,2.5,3.0").split(",")]:
            i = int(abs(s.r1 - y).argmin())
            q = s.H1[i]
            print("y=%.2f 最宽 %.3f，高 %.3f–%.3f，分缝高 %.3f" % (s.r1[i], q[:, 0].max(), q[:, 1].min(), q[:, 1].max(), s.seam_z(y)))
        return
    ys = [float(v) for v in args.get("y", "-1.0,-0.5,0,0.5,0.9,1.1,1.3,1.5,1.8,2.1,2.4,2.7,3.0,3.3").split(",")]
    for y in ys:
        print(json.dumps(s.measure(y), ensure_ascii=False))


CMD = {"build": build, "refresh": refresh, "check": check, "preview": preview, "solve": solve, "locate": locate, "overlay": overlay, "measure": measure}


def main(argv):
    cmd, car = argv[0], Car(argv[1])
    CMD[cmd](car, dict(re.split("=", a, maxsplit=1) for a in argv[2:]))


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    try:
        main(a)
        code = 0
    except F1Error as e:
        print("出错：%s" % e)
        code = 2
    except Exception:
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    os._exit(code)
