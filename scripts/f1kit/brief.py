"""设计识别表：建模前先把“这台车长什么样、和别家哪里不同”看清楚写下来。没填完不让建。"""
import os

from .common import F1Error, read_json

ITEMS = {
    "nose": "鼻锥：尖端宽窄高低、和前翼怎么连、下表面形状",
    "front_wing": "前翼：几片、内端怎么收、哪几片可动、端板和脚板形状",
    "front_suspension": "前悬挂：推杆还是拉杆、上下叉臂的高低和前后倾斜",
    "sidepod_inlet": "侧箱进气口：横的还是竖的、上唇下唇谁更靠前、宽高比、离座舱多远、有没有第二个开口",
    "undercut": "侧箱前下方掏空：多深、从哪里开始、往后怎么收",
    "sidepod_body": "侧箱上表面：下洗坡道、平肩还是水槽、收腰位置、尾段粗细",
    "cooling_exits": "散热口：叶片还是开孔、在哪里、几片、朝向",
    "engine_cover": "发动机盖：脊线高低、肩部宽窄、和侧箱怎么过渡",
    "fin": "背鳍：起点、上缘走向、后缘形状；没有就写没有",
    "airbox": "进气箱：口的形状、内部分几格、防滚架支柱几条、怎么落到车身",
    "halo": "Halo 整流：顶面导流片、和车身的过渡",
    "mirrors": "后视镜：外形、支架几根、连到哪里",
    "floor": "底板：边缘卷曲、切口、前部导流板的层数和形状",
    "diffuser": "扩散器和车尾：出口形状、尾灯、碰撞结构",
    "rear_wing": "尾翼：几片、端板轮廓、支架单还是双、直道模式怎么动",
    "rear_suspension": "后悬挂：推杆还是拉杆、叉臂位置",
    "livery": "涂装：底色、色块走向、哪里露碳、哑光还是亮光",
}
SURE = ("清楚", "大概", "看不清")


def status(car):
    f = car.file("design.json")
    if not os.path.isfile(f):
        raise F1Error("缺设计识别表 design.json。先看照片，把这台车和别家不同的地方逐项写下来")
    d = read_json(f)
    out = []
    for k, t in ITEMS.items():
        v = d.get(k) or {}
        e = []
        if len((v.get("see") or "").strip()) < 8:
            e.append("没写看到了什么")
        if v.get("sure") not in SURE:
            e.append("sure 要写 清楚/大概/看不清")
        if not v.get("from"):
            e.append("没写依据哪张照片或文件")
        if v.get("sure") == "看不清" and not (v.get("plan") or "").strip():
            e.append("看不清就要写 plan：怎么补资料，或按什么估")
        out.append((k, t, e, v.get("sure")))
    u = [x for x in d.get("unique", []) if x.strip()]
    if len(u) < 3:
        out.append(("unique", "这台车最容易认出来的特征，至少 3 条", ["只写了 %d 条" % len(u)], None))
    return out


def check(car):
    bad = [(k, t, e) for k, t, e, _ in status(car) if e]
    if bad:
        raise F1Error("设计识别表还没填完，先不能建模：\n" + "\n".join("  %s（%s）：%s" % (k, t, "；".join(e)) for k, t, e in bad) + "\n临时试搭可以加 draft=1，但不能当成品交付")
