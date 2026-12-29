#!/usr/bin/env python3
"""F1 建模工具入口。Windows / macOS / Linux 通用。

python f1.py doctor                       检查环境
python f1.py new <车>                     新建一台车的参数文件夹
python f1.py refs <车>                    检查照片
python f1.py logos <车>                   检查标志
python f1.py measure <车> [y=1.5,1.8]     看参考车身的截面数据
python f1.py solve <车>                   由照片反推相机
python f1.py build <车>                   生成 .blend，并自动检查
python f1.py refresh <车> [file=旧文件] [parts=零件名,…]   只换标志、轮胎、颜色和小零件，不重建车身
python f1.py overlay <车> [photo=side]    同机位和照片叠加对比
python f1.py locate <车> photo=side px=820,410;900,415   照片像素换算成车身坐标
python f1.py preview <车> [views=quick|clay|all|hero,pod] [samples=24] [width=900]
python f1.py check <车>                   重新检查最新一版
python f1.py deliver <车> to=<文件夹>     复制成品，不覆盖旧文件，并校验

<车> 是 cars 下的文件夹名，或任意含 car.json 的文件夹路径。
找不到 Blender 时，设置环境变量 F1_BLENDER 指向 blender 可执行文件。
"""
import glob
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for s in (sys.stdout, sys.stderr):                               # Windows 控制台也能正常显示中文
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from f1kit.common import CARS, Car, F1Error, library, md5, write_json   # noqa: E402

MIN = (5, 2)
IN_BLENDER = {"build", "refresh", "check", "preview", "solve", "locate", "overlay", "measure"}


def candidates():
    if os.environ.get("F1_BLENDER"):
        yield os.environ["F1_BLENDER"]
    w = shutil.which("blender")
    if w:
        yield w
    pats = []
    if os.name == "nt":
        for r in {os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA")} - {None}:
            pats += [r + r"\Blender Foundation\Blender*\blender.exe", r + r"\Programs\Blender Foundation\Blender*\blender.exe", r + r"\Steam\steamapps\common\Blender\blender.exe"]
        for d in "CDEFG":
            pats += [d + r":\Blender*\blender.exe", d + r":\Program Files\Blender Foundation\Blender*\blender.exe", d + r":\SteamLibrary\steamapps\common\Blender\blender.exe", d + r":\Steam\steamapps\common\Blender\blender.exe"]
    elif sys.platform == "darwin":
        pats = ["/Applications/Blender*.app/Contents/MacOS/Blender", os.path.expanduser("~/Applications/Blender*.app/Contents/MacOS/Blender")]
    else:
        pats = ["/usr/bin/blender*", "/opt/blender*/blender", os.path.expanduser("~/blender*/blender"), "/snap/bin/blender", "/var/lib/flatpak/exports/bin/org.blender.Blender", os.path.expanduser("~/.local/share/flatpak/exports/bin/org.blender.Blender")]
    for p in pats:
        yield from sorted(glob.glob(p), reverse=True)


def version(exe):
    try:
        t = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace").stdout
    except Exception:
        return None
    m = re.search(r"Blender (\d+)\.(\d+)", t)
    return tuple(map(int, m.groups())) if m else None


def runner():
    """返回 (命令前缀, 说明)。没有 Blender 程序时，也可以用 pip 装的 bpy 模块。"""
    old = []
    for e in candidates():
        v = version(e) if os.path.isfile(e) else None
        if v and v >= MIN:
            return [e, "--background", "--factory-startup", "--python-exit-code", "1", "--python"], "Blender %d.%d（%s）" % (*v, e), True
        if v:
            old.append("%d.%d（%s）" % (*v, e))
    r = subprocess.run([sys.executable, "-c", "import bpy;print('%d.%d' % bpy.app.version[:2])"], capture_output=True, text=True)
    t = r.stdout.strip().splitlines()
    if r.returncode == 0 and t and tuple(map(int, t[-1].split("."))) >= MIN:
        return [sys.executable], "bpy 模块 " + t[-1], False
    raise F1Error("没找到 Blender %d.%d 或更新的版本。%s装好后再试，或设置环境变量 F1_BLENDER。" % (*MIN, "只找到旧版 " + "、".join(old) + "。" if old else ""))


NOISE = re.compile(r"^(\d\d:\d\d\.\d+ |Blender \d|Read blend|Info: |Saved: |Fra:|\s*$|Time: )|DeprecationWarning|use_nodes")


def blender(cmd, car, args):
    pre, _, exe = runner()
    c = pre + [os.path.join(HERE, "f1kit", "worker.py")] + (["--"] if exe else []) + [cmd, car.dir] + args
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    p = subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
    for l in p.stdout:
        if not NOISE.search(l):
            print(l.rstrip(), flush=True)
    return p.wait()


def doctor():
    _, t, _ = runner()
    print("可用：" + t)
    p = library()
    print("部件库：%.0f MB，校验通过" % (os.path.getsize(p) / 1e6))
    print("已有车型：" + "、".join(sorted(d for d in os.listdir(CARS) if os.path.isfile(os.path.join(CARS, d, "car.json")) and not d.startswith("_"))))


def main(a):
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, a = a[0], a[1:]
    if cmd == "doctor":
        doctor()
        return 0
    if cmd not in IN_BLENDER | {"new", "refs", "logos", "deliver"}:
        raise F1Error("没有这个命令：%s。运行 python f1.py help 查看用法" % cmd)
    if not a:
        raise F1Error("要写明是哪台车")
    if cmd == "new":
        if not re.fullmatch(r"[a-z0-9_]+", a[0]):
            raise F1Error("文件夹名只用小写字母、数字、下划线，例如 redbull_rb22_2026")
        d = os.path.join(CARS, a[0])
        if os.path.exists(d):
            raise F1Error("已经有了：%s" % d)
        shutil.copytree(os.path.join(CARS, "_template"), d)
        c = Car(d)
        c.cfg["id"] = a[0]
        write_json(os.path.join(d, "car.json"), c.cfg)
        print("已新建：" + d)
        return 0
    car, rest = Car(a[0]), a[1:]
    for x in rest:
        if "=" not in x:
            raise F1Error("参数要写成 名称=值：%s" % x)
    if cmd in IN_BLENDER:
        return blender(cmd, car, rest)
    from f1kit import assets
    if cmd == "refs":
        bad, note = assets.refs(car)
        for x in bad:
            print("[不通过] " + x)
        for x in note:
            print("[注意] " + x)
        print("照片可以用" if not bad else "照片还不够，先补齐再建模")
        return 2 if bad else 0
    if cmd == "logos":
        r = assets.logos(car)
        for k, s, m in r:
            print("[%s] %s%s" % (s, k, "：" + m if m else ""))
        print("放到：" + "  或  ".join(car.logo_dirs()))
        return 0
    if cmd == "deliver":
        o = dict(x.split("=", 1) for x in rest)
        src = car.latest()
        if not src or "to" not in o:
            raise F1Error("需要先 build，并写明 to=目标文件夹")
        os.makedirs(o["to"], exist_ok=True)
        dst = os.path.join(o["to"], os.path.basename(src))
        if os.path.exists(dst):
            raise F1Error("目标已有同名文件，不覆盖：%s" % dst)
        shutil.copy2(src, dst + ".part")
        if md5(dst + ".part") != md5(src):
            raise F1Error("复制后校验不一致，请重试")
        os.replace(dst + ".part", dst)
        for e in ("_report.txt", "_preview.jpg", "_clay.jpg"):
            f = os.path.splitext(src)[0] + e
            if os.path.isfile(f):
                shutil.copy2(f, o["to"])
        print("已交付：%s（校验一致）" % dst)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except F1Error as e:
        print("出错：%s" % e)
        sys.exit(2)
