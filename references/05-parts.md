# 做零件

写在 `parts.json`，一项一个零件，按顺序建造。坐标单位米，写左半边（x ≥ 0）；`mirror` 默认自动出右边。例子看 `cars/demo_scratch/parts.json`。

| type | 用来做 | 必填 | 常用选填 |
|---|---|---|---|
| `cockpit` | 座舱口 | `outline` 俯视半边 `[[y,x],…]`，前中线 → 后中线 | `trim` 包边半径 |
| `inlet` | 侧箱进气口 | `name`、`loop` 开口轮廓 | `view` front/side/top、`start`、`lip`、`depth`、`path`、`shrink`、`lip_mat`、`core` |
| `airbox` | 进气箱 | `mouth` {y, lean, pts} | `mid` 中间截面、`chin_z`、`lip_mat` |
| `strut` | 防滚架支柱、尾翼支架、前翼吊架、后视镜支架、叉臂 | `name`、`path`、`chord`、`thick` | `root` 两端加厚、`along` 弦方向、`flat_ends` |
| `wing` | 前后翼各片 | `name`、`stations` [{x, le:[y,z], chord, aoa, camber, thick}] | `active` {pivot, deg, ctrl} 做可动翼 |
| `plate` | 端板、导流板、底板、扩散器 | `name`、`outline` | `plane` side/top、`offset`（数，或 base+u+v 曲线做弧度）、`thick`、`round` |
| `loft` | 后视镜壳、整流罩、碰撞结构 | `name`、`sections` [{at, w, h, p}] | |
| `tube` | 管线、天线、卷边 | `name`、`path`、`r` | |
| `seam` / `bolts` | 分缝 / 快拆螺钉 | `name`、`path` [[y,z],…] | `width` / `spacing`、`size` |

散热叶片写在 `car.json` 的 `louvres`：`count`、`top`、`bottom`（首末两片上下端的 [y,z]）、`height`、`bulge`、`lean`。程序会在车壳上真开槽。没有叶片的车不写，改用 `inlet` 的 side 视图开孔。背鳍写在 `car.json` 的 `fin`。

材质 `mat`：材质名（`LV_Carbon` 碳布、`LV_Black` 亮黑、`Hoop_Carbon` 哑光碳、`CF_Floor`、`Fst_Ti` 钛）或直接 `"#RRGGBB"`。

工具不够用时，在车的文件夹里写 `parts.py`，提供 `build(ctx)`，程序会自动调用。

## 细节零件
| type | 用来做 | 必填 | 常用选填 |
|---|---|---|---|
| `vents` | 一排散热百叶 | `name`、`quad` 开口四角 [前下,前上,后上,后下]、`count` | `depth`、`gap` |
| `exitduct` | 嵌进车身的出气口 | `name`、`outline` | `depth`、`power` 斜坡弯度 |
| `patch` | 贴着车身的盖板、补片、圆形检修盖 | `name`、`outline` 或 `circle` | `lift`、`edge`、`fill` |
| `lathe` | 轮盖、轮圈色环、轮心圈 | `name`、`center`、`profile` | `slots`、`parent` |
| `studs` | 指定位置的螺钉头 | `name`、`at` | `axis`、`size` |

`mat` 可以写成 `{"color","finish","pattern","fade"}`：finish 有 gloss / metal / satin / matte；`pattern` 是方块暗纹；`fade` 做上下两色，`inner` 是朝内那面的颜色。

**出气口必须是真的凹进去的开口**，不能在表面贴细条冒充。先放大照片看清：开口外形、几片、叶片是凸出还是齐平、哪一边深哪一边浅。

**小零件清单**（只是提醒你去哪里找，**原图上有才做，没有就不加**）：检修盖和分缝、成排螺钉、导流板金属支架、尾翼支柱底座和连杆、翼片间小支架、端板尾灯、轮盖（前后常常不一样）、轮圈色环、轮心圈、进气箱侧面小进气口、拉索、安全标记（E、高压三角、断电开关）。

## 命名
检查靠名字认零件，要用这些开头：`FW_`（前翼片，襟翼含 Flap）、`FWN_Endplate`、`FWN_Pylon`、`RW_Main`、`RW_Flap`、`RW_Endplate`、`RW_Pylon`、`Inlet_`、`Roll_Hoop_Leg`、`Mirror_Shell`、`Mirror_Stay`、`Floor_`、`BB_`（导流板）、`Diffuser_`、`Seam_`、`Body_Fastener`。

## 各部件要点
- **进气口**：按识别表的 8 个答案描 `loop`，不要用现成形状。`start` 设在前轮之后、侧箱之前（约 0.45），免得投到鼻锥上。侧箱前唇的截面要先跟上开口形状，光开孔不够。
- **防滚架支柱是一体的**：从进气箱内顶部连续到车身，中间不能断开，也不能分成粗细不同的两段。
- **翼片**：2026 年前后翼都有可动片。`active.deg` 是直道模式转过的角度，转起来后不能碰到主片和端板。尾翼动作方式各家不同，按这台车的资料写。
- **悬挂**：通用库里是推杆布置。照片显示是拉杆或叉臂角度明显不同，用 `remove` 去掉旧杆件，再用 `strut` 重做，并注明转向时这部分不会联动。
- **支架两端**要插进零件 3–5 mm，不能悬空，也不能只贴边。
- **螺钉**沿分缝排，间距 0.10–0.15 m，全车统一，不要随手点。
- 天线、皮托管、摄像架、Halo 会自动贴到这台车上；位置要改时写 `car.json` 的 `place`（`antenna`、`pitot`、`cam`: [x, y]）。
