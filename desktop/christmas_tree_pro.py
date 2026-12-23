#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
光杉 · LUMIÈRE  —— 3D 光绘冷杉（全屏 · 鼠标互动 + 自动巡航）
==========================================================================
没有贴图、没有视频、没有 shader —— 整棵冷杉由三万余个三维"光针"实时点绘而成：

  · 十四层轮生枝：每根主枝先微微上扬再下垂，侧生小枝与下垂绒边织出蓬松的冷杉剪影
  · 光针沿枝干分布，色彩自树心墨绿 → 翡翠 → 雾凇 → 枝梢香槟金，随旋转呈现真实受光面
  · 枝梢挂暖色灯珠（呼吸明灭）、悬真实球面着色的玻璃挂饰、八枚金框相框照片（随 photos/ 增加自动扩展）
  · 树顶一枚八芒冬至星，套着自转星环与十颗环绕卫星
  · 树脚是结冰的湖面：全部光针按镜面投影落进湖里，随涟漪轻晃、越远越淡
  · 远景是覆雪群山与冷杉林线，天幕上有极光帘幕、星野与银河
  · 散开时，三万光针并非炸散，而是沿两条旋臂卷成一整个斜悬的星系，再收拢成杉

纯 pygame + numpy 的 CPU 实时渲染（光针用向量化撒点累积成低分辨率光层——窄画布 1/2、
宽屏 1/3——再平滑放大加色）；
首帧先出画面：摄像头与手势模型在后台线程与界面初始化并行启动（开设备、载模型、
首次推理预热互不阻塞），期间 HUD 显示“手势启动中”，就绪后顶部提示“手势已就绪”
并自动切到手势互动（手放下则继续自动巡航 / 鼠标操作）。

用法：
    python christmas_tree_pro.py                  正常启动（默认全屏，秒开）
    python christmas_tree_pro.py --windowed       窗口模式（1000x750）
    python christmas_tree_pro.py --no-camera      关闭摄像头，仅鼠标 / 键盘
    python christmas_tree_pro.py --make-samples   生成 4 张示例照片后退出
    python christmas_tree_pro.py --selftest       无窗口自测，导出截图到 _frame*.png

鼠标 / 键盘：
    左右移动            → 旋转（无操作 15 秒自动恢复展示慢自转）
    按住左键 / 空格     → 光羽化星河，松开聚拢
    按住右键            → 放大离镜头最近的照片（凝视期间锁定，不随树转动自动换片）
                          · 滚轮 / ← → / A D 或按住时左右滑动：上一张 / 下一张（到头即停，不循环）
    C 切换配色          → 循环 4 套主题（极夜鎏金 / 青瓷极光 / 绛夜玫瑰 / 月白鸢尾）
    B 一键爆发          → 立即铺满成星野（多彩星云 + 极光绸带 + 底部暖光），再按一次收回
    H 纯净截图          → 保存不含界面文字的当前画面到 screens/shot_*.png（后台写盘不卡帧）
    F 隐藏 / 显示界面   → 一键切到纯净录屏，再按恢复（隐藏期间 H 截图照常可用）
    1 / 2 / 3 / 4       → 直接选第 1/2/3/4 套配色
    ESC 退出

手势（摄像头就绪后自动启用）：
    挥手                → 旋转
    张手                → 星野漫屏（多彩星云 + 极光绸带，同 B 键效果），收手聚拢
    捏合                → 放大 / 凝视照片；凝视中手左右滑动 → 上一张 / 下一张（到头即停）
"""

import gc
import math
import os
import random
import subprocess
import sys
import threading
import time
import zlib


# ---------------------------------------------------------------------------
# 线程 / 帧节奏小工具
# ---------------------------------------------------------------------------
def _set_thread_below_normal():
    """Windows：把当前后台线程（手势推理 / 配色烘焙）降到 BELOW_NORMAL，
    降低与主渲染线程抢 CPU 的概率。失败静默忽略。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentThread.restype = wintypes.HANDLE
        k32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
        k32.SetThreadPriority.restype = wintypes.BOOL
        k32.SetThreadPriority(k32.GetCurrentThread(), -1)      # THREAD_PRIORITY_BELOW_NORMAL
    except Exception:
        pass


def _query_display_hz(default=60):
    """主屏当前刷新率（Windows：EnumDisplaySettingsW 读当前显示模式的 dmDisplayFrequency）。
    用于 vsync 未生效时按真实刷新率定帧（59Hz 屏不再用 60Hz 拍频）；失败回退 default。"""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _DEVMODEW(ctypes.Structure):
                _fields_ = [
                    ("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                    ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                    ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                    ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                    ("dmDisplayOrientation", wintypes.DWORD),
                    ("dmDisplayFixedOutput", wintypes.DWORD),
                    ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
                    ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
                    ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
                    ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                    ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
                    ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
                    ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
                    ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
                    ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
                    ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD),
                ]

            dm = _DEVMODEW()
            dm.dmSize = ctypes.sizeof(_DEVMODEW)
            if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
                hz = int(dm.dmDisplayFrequency)
                if 30 <= hz <= 240:
                    return hz
        except Exception:
            pass
    return default


# ---------------------------------------------------------------------------
# 解释器自愈：双击 .py 时若系统默认关联的 Python 未安装 numpy/pygame，
# 自动探测本机已安装依赖的解释器并重启自身。
# ---------------------------------------------------------------------------
def _find_dep_python():
    """返回一个能 import numpy, pygame 的 python 路径，找不到就返回 None。"""
    cands = [
        sys.executable,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "python.exe"),
        os.path.expanduser(r"~\.workbuddy\binaries\python\versions\3.13.12\python.exe"),
        r"C:\Python313\python.exe",
        r"C:\Python312\python.exe",
        r"C:\Python311\python.exe",
        r"C:\Python315\python.exe",
        r"C:\Python310\python.exe",
    ]
    for p in cands:
        if not p or not os.path.isfile(p):
            continue
        try:
            r = subprocess.run([p, "-c", "import numpy, pygame"],
                               capture_output=True, timeout=40)
        except Exception:
            continue
        if r.returncode == 0:
            return p
    return None


if os.environ.get("CT_TREE_RELAUNCHED") != "1":
    try:
        import numpy  # noqa: F401
        import pygame  # noqa: F401
    except ImportError:
        _alt = _find_dep_python()
        if _alt and _alt != sys.executable:
            try:
                print("[launcher] current python (%s) lacks numpy/pygame, relaunching with %s"
                      % (sys.executable, _alt), flush=True)
            except Exception:
                pass
            env = dict(os.environ, CT_TREE_RELAUNCHED="1")
            code = subprocess.call([_alt, os.path.abspath(__file__)] + sys.argv[1:],
                                   env=env)
            if code and sys.stdout.isatty():
                try:
                    input("\n[程序异常退出] 按回车键关闭窗口…")
                except Exception:
                    pass
            sys.exit(code)

import numpy as np
import pygame

TAU = 2.0 * math.pi

# ---------------------------------------------------------------------------
# 画布 / 世界观 / 交互参数
# ---------------------------------------------------------------------------
WIDTH, HEIGHT = 1000, 750
FPS = 60

FOV = 600.0                 # 透视焦距
CAM_DEPTH = 660.0           # 相机到世界原点距离
CAM_PITCH_BASE = 0.200      # 基准俯视倾角（弧度）
CY = 392.0                  # 世界原点 (0,0,0) 投影到的屏幕行
HORIZON_Y = 604.0           # 湖面地平线（树底附近）
FLOOR_Y = 240.0             # 3D 镜面湖面高度

# 冷杉的世界尺寸（y 向下为正）
TREE_TOP_Y = -268.0
TREE_BOT_Y = 248.0
R_BOT = 250.0
TIERS = 14                  # 轮生枝层数
STAR_Y = -282.0             # 主星高度（贴近树尖，拉丝不再压到左上字标）
N_SAT = 10                  # 主星环上的环绕卫星数
REFL_STEP = 4               # 湖面倒影每 N 枚光针取 1 枚（密针时代仍足够绵密）
# 树形态光针层的 ROI 裁剪放大：树体横向实测落在屏幕 ±248 内（60 个时刻 × 8 个转角扫过），
# 取 330 留足风摆、灯带与倒影涟漪的余量；散开进度超过 ROI_MAX_SC 就切回全幅。
ROI_HALF_W = 330.0
ROI_MAX_SC = 0.005
SPLAT_GAIN = 0.54           # 光针亮度总增益（针更密后按总能量回压，保住层次不过曝）
GAL_CX = 38.0               # 化星河时星系核相对树心的横向偏移（避开左上字标）
GAL_CY = -18.0              # 星系核纵向位置（略低于原 -46，光池与星河更居中）

# ---- 星野漫屏（第二阶段 / 张手 · B 键爆发）----
# 原创「浮光星瀑 · 记忆相簿」：张手/按 B 后树化作斜掠夜空的丝绸极光，光针散成三层景深的
# 星尘光斑（近景大虚焦光斑 / 中景柔光球 / 远景微尘）与金色星屑；8 张金框照片带微倾角浮在
# 星野四周，底部一道柔和琥珀地平辉光。配色克制（暖白香槟金为主、主题色点缀），不铺彩纸。
BURST_HOLD_SEC = 1.0        # 鼠标/空格等待不变；张手/B 键照旧跳过等待
BURST_IN_RATE = 0.885       # 约 0.42s 铺开大半、0.78s 饱满
BURST_OUT_RATE = 0.84       # 收回系数（比散开回聚更快）
BURST_GR_REF = 344.0        # 星系落点半径上限（build_fir: 26 + 318）
BURST_POW = 0.58            # 内外圈混合权重指数（越小内圈越"留得住"）
BURST_GAIN = 0.62           # 星系盘自身的外扩倍数（旋臂结构同步舒展）
BURST_CORE_KEEP = 0.18      # 内圈滞后量：0=全体同步外扩，1=只有外圈动；0.18 大幅减轻中心堆积
BURST_RPOW = 0.42           # 圆盘半径分布指数（0.5=按面积均匀；略外推让边缘与四角更饱满）
BURST_CORE_FRAC = 0.055     # 亮核成分占比（少量即可，中心光靠暖金星云托起）
BURST_CORE_R = 0.16         # 亮核半径（占圆盘半径的比例）
BURST_RAYS = 7.0            # 放射束条数（保留常量供吸附公式用，束成分已关到 0）
BURST_RAY_FRAC = 0.0        # 0.24 → 0.0：彻底取消车轮辐条感，回归有机星云
BURST_RAY_JIT = 0.055       # 束内角度抖动（弧度，越大束越柔散）
BURST_RAY_AMP = 0.06        # 束方向上的半径增益（外轮廓仅极轻微起伏）
BURST_CORE_BOOST = 0.42     # 亮核成分的额外提亮（避免中心冲顶发白）
BURST_RAY_BOOST = 0.0       # 放射束成分的额外提亮（已无束成分）
# 星云混色：爆发态 84% 光针随 bs 渐染成暖彩星云（奶白金 / 香槟金 / 主题色，低饱和）
NEB_SHARE = 0.84
# 极光丝绸：爆发态三条细亮丝绸光带（见 _add_aurora）
AURORA_GAIN = 0.46
# 冲击波光环：关闭周期性"新星脉冲"硬白圈，只留起爆瞬间 1 道柔和暖金涟漪
BURST_PULSE_HZ = 0.42       # 脉冲频率（Hz）
BURST_PULSE_AMP = 0.0       # 脉冲亮度（0=关闭周期白圈）
BURST_RING_N = 900          # 光环撒点数
# 圆盘半径按实际画布尺寸在 __init__ 里换算（_burst_r：要盖住屏幕最远一角），
# 略溢出 4%，保证四角也铺满
BURST_THICK = 1.65           # 盘厚放大倍数（拉开前后景深层次）
BURST_BRIGHT = 0.48          # 铺开后粒子变稀的亮度补偿（克制：留出暗部呼吸感）
BURST_DECO_RMIN = 0.34       # 挂饰落点半径下限（占该方向安全半径的比例）
BURST_DECO_RMAX = 0.95       # 挂饰落点半径上限
# 爆发态 8 张照片的「星轨相簿」轨道座（世界坐标：极角°, 轨道半径, 高度）：
# 照片不再钉在屏幕固定位，而是坐上绕树公转的星轨座舱——随 ang_y 与光针/旋臂同向同速旋转，
# 转到近侧变大变低、远侧变小略高；极角近均匀（45°±8°）、半径/高度交错，
# 任意角度互不重叠且不出画（离线搜索，最小间距比≈1.13）。
BURST_PHOTO_ORBIT = ((49.2, 346.0, -202.0), (93.8, 344.2, -21.2), (132.3, 346.0, -124.0),
                     (175.5, 346.0, -202.0), (220.5, 301.0, 33.7), (271.3, 345.4, 8.9),
                     (322.0, 311.6, -202.0), (359.2, 307.2, -23.6))
BURST_PHOTO_TILT = (-4.5, 3.0, 2.2, -2.6, 3.8, -3.2, 4.2, -2.0)
BURST_PHOTO_FRAMES = (64, 78, 92)      # 爆发态照片宽度阶梯（比树上小图略大、清晰可读）

# 模型 / 照片
MODEL_FILE = "hand_landmarker.task"
PHOTO_DIR = "photos"
PHOTO_ASPECT = 0.8                         # 画幅宽/高：4:5 竖幅（美术馆印刷品比例）
PHOTO_SMALL_W, PHOTO_SMALL_H = 168, 210    # 挂树小图
PHOTO_BIG_W, PHOTO_BIG_H = 456, 570        # 放大凝视用原片
PHOTO_FRAMES = (34, 42, 52, 64)            # 树上照片宽度的离散阶梯（杜绝逐帧缩放卡顿）
PHOTO_FRAME = 12                           # 大相框金边厚度（原始像素）
PHOTO_GAP = 2                              # 金边内缘与相片之间的细缝
PHOTO_MARGIN = 18                          # 画布留白（落影空间）
BIG_MED_RAD = 24                           # 放大相框圆角（原始像素）

# 鼠标 / 巡航
MOUSE_DEADZONE = 0.02
MOUSE_ROT_GAIN = 0.12
MOUSE_ROT_SLEW = 0.16
IDLE_CRUISE_SEC = 15.0
IDLE_ROT_SPEED = 0.014

# 手势滤波与迟滞参数（全部基于刚性掌长的无量纲比值）
# 实测阈值调优：捏合/张手入口放宽、确认帧减到 2 帧、EMA 加快，手势响应更跟手
PINCH_ENTER = 0.34           # 拇指-食指尖距 / 掌长 < 此值视为捏合（原 0.28 偏紧）
PINCH_EXIT = 0.48            # 松开回滞上限（拉大回滞，避免临界抖动）
PINCH_ENTER_FRAMES = 2       # 连续 2 帧确认（30Hz 下约 67ms 生效）
PINCH_EXIT_FRAMES = 2
SCATTER_ENTER = 1.42         # 五指均值/掌长 > 此值视为张手（原 1.65 接近满张手均值，很难触发）
SCATTER_EXIT = 1.20          # 收手回滞下限
SCATTER_CONFIRM_FRAMES = 2
HAND_GRACE_SEC = 0.45
EMA_PINCH = 0.55             # 0.45 → 0.55：捏合/松开响应更快
EMA_SPREAD = 0.45            # 0.35 → 0.45
EMA_HAND_X = 0.38            # 0.25 → 0.38：旋转跟手更紧
HAND_X_DEADZONE = 0.020      # 死区 3.5% → 2%：小幅移动也有响应
ROT_GAIN = 0.15
ROT_SLEW = 0.24              # 0.18 → 0.24：转向到位更快

# 放大览片：切到某张后锁定，只由明确操作换片；到头即停、不循环绕回；换片用推入 + 淡入过渡
ZOOM_SWAP_DUR = 0.30         # 换片过渡时长（秒）
ZOOM_GAP = 12                # 换片时新旧卡片之间的固定间隙（px，胶片式并排滑过）
ZOOM_SWIPE_X = 0.14          # 按住/捏合时左右滑动超过画幅的 14% 触发上一张/下一张
ZOOM_SWIPE_RETURN = 0.05     # 换过一张后需移回锚点附近才允许下一次，防手抖连跳

# ---------------------------------------------------------------------------
# 配色：四套独立美术指导
#   sky   : 夜空（顶/中/地平/树后体积光/极光两色/星色）
#   lake  : 冰湖（远/近/波光/光池）
#   pine  : 冷杉光针 6 档色阶（树心 → 枝梢）
#   warm  : 灯珠；spark：冷星点；orn：4 种玻璃挂饰；star：主星
#   mount : 远山 / 近山 / 岸线冷杉剪影
# ---------------------------------------------------------------------------
PALETTES = [
    {   # 极夜鎏金 —— 默认主打：墨蓝极夜，翡翠冷杉自树心向枝梢渐染香槟金
        "name": "极夜鎏金", "en": "NOCTURNE OR",
        "sky": {"top": (3, 5, 16), "mid": (9, 15, 38), "hor": (24, 44, 86),
                "glow": (44, 66, 124), "aurora": (30, 118, 116), "aurora2": (86, 74, 172),
                "star": (214, 228, 255)},
        "lake": {"far": (26, 48, 88), "near": (6, 12, 26), "glint": (140, 180, 244),
                 "pool": (92, 116, 122)},
        "pine": ((6, 36, 50), (12, 88, 82), (26, 154, 108), (96, 214, 162),
                 (198, 244, 220), (255, 226, 168)),
        "warm": (255, 204, 138), "spark": (208, 246, 230),
        "orn": ((255, 172, 92), (226, 72, 92), (150, 182, 250), (238, 230, 214)),
        "orn_rim": (255, 228, 186),
        "star": {"core": (255, 248, 236), "ray": (255, 224, 186),
                 "halo": (160, 190, 246), "ring": (244, 220, 176)},
        "mount": {"far": (18, 30, 62), "near": (8, 14, 32), "tree": (5, 10, 22)},
    },
    {   # 青瓷极光 —— 墨绿松石夜色，青瓷釉色冷杉，末端一点蜜色
        "name": "青瓷极光", "en": "CELADON AURORA",
        "sky": {"top": (2, 12, 7), "mid": (6, 48, 26), "hor": (20, 114, 60),
                "glow": (26, 140, 78), "aurora": (48, 222, 146), "aurora2": (168, 230, 120),
                "star": (224, 250, 236)},
        "lake": {"far": (10, 100, 60), "near": (2, 15, 10), "glint": (150, 244, 206),
                 "pool": (58, 152, 94)},
        "pine": ((3, 34, 20), (10, 98, 56), (28, 174, 96), (104, 238, 146),
                 (204, 252, 212), (255, 236, 166)),
        "warm": (255, 216, 146), "spark": (214, 252, 226),
        "orn": ((150, 236, 196), (255, 130, 104), (255, 214, 132), (150, 222, 250)),
        "orn_rim": (212, 250, 228),
        "star": {"core": (246, 255, 246), "ray": (218, 250, 214),
                 "halo": (110, 224, 180), "ring": (232, 244, 196)},
        "mount": {"far": (12, 78, 48), "near": (4, 28, 18), "tree": (2, 12, 8)},
    },
    {   # 绛夜玫瑰 —— 酒红暗夜，梅紫冷杉渐入雾粉与香槟
        "name": "绛夜玫瑰", "en": "VELVET ROSE",
        "sky": {"top": (12, 4, 12), "mid": (34, 10, 26), "hor": (88, 28, 56),
                "glow": (96, 34, 64), "aurora": (152, 44, 98), "aurora2": (98, 42, 152),
                "star": (255, 232, 236)},
        "lake": {"far": (86, 26, 54), "near": (14, 4, 10), "glint": (255, 180, 196),
                 "pool": (128, 72, 70)},
        "pine": ((26, 12, 28), (66, 26, 56), (126, 48, 84), (200, 96, 124),
                 (250, 180, 184), (255, 216, 170)),
        "warm": (255, 204, 160), "spark": (255, 228, 222),
        "orn": ((240, 84, 108), (255, 170, 182), (255, 206, 132), (250, 236, 226)),
        "orn_rim": (255, 218, 204),
        "star": {"core": (255, 248, 240), "ray": (255, 222, 204),
                 "halo": (224, 142, 176), "ring": (250, 214, 174)},
        "mount": {"far": (40, 16, 34), "near": (16, 6, 14), "tree": (10, 4, 9)},
    },
    {   # 月白鸢尾 —— 明亮月夜紫蓝，鸢尾银蓝冷杉，月白与碎金收尾
        "name": "月白鸢尾", "en": "LUNAR IRIS",
        "sky": {"top": (10, 12, 34), "mid": (30, 30, 86), "hor": (96, 92, 184),
                "glow": (112, 104, 206), "aurora": (124, 132, 255), "aurora2": (188, 140, 246),
                "star": (238, 240, 255)},
        "lake": {"far": (66, 66, 146), "near": (12, 12, 34), "glint": (204, 208, 255),
                 "pool": (112, 112, 176)},
        "pine": ((12, 18, 56), (40, 52, 118), (86, 108, 196), (150, 172, 240),
                 (222, 228, 255), (255, 236, 200)),
        "warm": (255, 222, 186), "spark": (238, 240, 255),
        "orn": ((110, 140, 255), (186, 136, 255), (232, 240, 255), (255, 216, 156)),
        "orn_rim": (228, 232, 255),
        "star": {"core": (250, 252, 255), "ray": (228, 234, 255),
                 "halo": (164, 164, 255), "ring": (238, 230, 255)},
        "mount": {"far": (38, 40, 102), "near": (14, 14, 40), "tree": (8, 8, 24)},
    },
]
def make_sample_photos(folder=PHOTO_DIR, n=4):
    """纯 numpy + pygame 生成 4 张竖版柔光散景示例照片，无需安装 Pillow。"""
    os.makedirs(folder, exist_ok=True)
    pygame.init()
    schemes = [
        ((18, 28, 62), (118, 188, 245), (255, 215, 140)),
        ((64, 18, 42), (232, 142, 172), (255, 232, 190)),
        ((14, 52, 42), (125, 225, 175), (255, 212, 128)),
        ((48, 32, 16), (225, 182, 115), (255, 244, 214)),
    ]
    w, h = 600, 750
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    rng = random.Random(20251225)

    for i, (c1, c2, accent) in enumerate(schemes[:n], 1):
        arr = np.empty((h, w, 3), np.float32)
        for ch in range(3):
            arr[..., ch] = c1[ch] * (1.0 - yy) + c2[ch] * (yy ** 1.15)
        for _ in range(14):
            bx, by = rng.uniform(0.12, 0.88), rng.uniform(0.15, 0.85)
            br = rng.uniform(0.06, 0.18)
            amp = rng.uniform(0.12, 0.34)
            d2 = ((xx - bx) ** 2 + ((yy - by) * (h / w)) ** 2) / (br * br)
            bokeh = np.clip(1.0 - d2, 0.0, 1.0) ** 0.7 * amp
            for ch in range(3):
                arr[..., ch] += bokeh * accent[ch]
        whc = np.ascontiguousarray(np.clip(arr, 0, 255).astype(np.uint8).transpose(1, 0, 2))
        surf = pygame.surfarray.make_surface(whc)
        out_path = os.path.join(folder, "sample_%02d.png" % i)
        pygame.image.save(surf, out_path)
    print("已生成 %d 张示例照片到 %s/" % (min(n, len(schemes)), folder))


def crop_cover(surf, tw, th):
    """等比缩放铺满 tw×th 并居中裁切（cover）：任意画幅的原片都不会被拉伸变形。"""
    w, h = surf.get_size()
    if w <= 0 or h <= 0:
        return pygame.Surface((tw, th), pygame.SRCALPHA)
    scale = max(tw / float(w), th / float(h))
    nw, nh = max(tw, int(round(w * scale))), max(th, int(round(h * scale)))
    sc = pygame.transform.smoothscale(surf, (nw, nh))
    if nw == tw and nh == th:
        return sc
    out = pygame.Surface((tw, th), pygame.SRCALPHA)
    # 2:3 竖图裁 4:5 时取景重心略上移（0.42）：保住天空与倒影，又不让高塔/角楼尖顶贴边
    out.blit(sc, ((tw - nw) // 2, int((th - nh) * 0.42)))
    return out


def load_photos(folder=PHOTO_DIR):
    """返回 (树上小图列表, 放大用大图列表)，统一为 4:5 竖幅。"""
    small, big = [], []
    if not os.path.isdir(folder):
        return small, big
    exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(exts):
            try:
                s = pygame.image.load(os.path.join(folder, name)).convert_alpha()
                big.append(crop_cover(s, PHOTO_BIG_W, PHOTO_BIG_H))
                small.append(crop_cover(s, PHOTO_SMALL_W, PHOTO_SMALL_H))
            except Exception as e:
                print("照片加载失败 %s: %s" % (name, e))
    return small, big


# ---------------------------------------------------------------------------
# 手势识别（mediapipe 1.x Tasks API）—— 只在后台线程碰 cv2 / mediapipe
# ---------------------------------------------------------------------------
class HandTracker:
    def __init__(self, model_path=MODEL_FILE):
        self.ok = False
        self.reason = ""
        self._det = None
        self._mp = None
        self._last_ts_ms = 0
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_py
            from mediapipe.tasks.python import vision

            if not os.path.isabs(model_path):
                model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          model_path)
            if not os.path.exists(model_path):
                raise FileNotFoundError("找不到模型文件 " + model_path)

            opts = vision.HandLandmarkerOptions(
                base_options=mp_py.BaseOptions(model_asset_path=model_path),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.5,
                min_hand_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self._det = vision.HandLandmarker.create_from_options(opts)
            self._mp = mp
            self.ok = True
        except Exception as e:
            self.reason = "%s: %s" % (type(e).__name__, e)

    def detect(self, rgb, ts_ms):
        """rgb: 连续内存 RGB ndarray(H,W,3)；保证时间戳严格单调递增。

        VIDEO 模式要求时间戳严格递增，同一毫秒重复会报错或丢帧，
        所以这里自己兜一层。
        """
        if not self.ok or self._det is None:
            return None
        ts_ms = int(ts_ms)
        if ts_ms <= self._last_ts_ms:
            ts_ms = self._last_ts_ms + 1
        self._last_ts_ms = ts_ms
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        res = self._det.detect_for_video(img, ts_ms)
        if res.hand_landmarks:
            return res.hand_landmarks[0]
        return None

    def close(self):
        if self._det is not None:
            try:
                self._det.close()
            except Exception:
                pass
            self._det = None


class CameraReader:
    """单一后台线程独占摄像头全生命周期：

        import cv2 → 加载 HandTracker → VideoCapture(0) → 首帧预热
        → 30Hz 取流 + 手势推理（只算关键点，不渲染任何预览窗口）

    为什么要这样：实测 cv2.VideoCapture(0)（Media Foundation）打开要 3.0 秒，
    首帧 read 又要 1.2 秒。这两步如果在主线程、且在首帧之前，用户就看到一个
    黑窗口卡 4 秒。放进线程后主循环从第一帧起就跑满，摄像头就绪后再切手势模式。

    cap 从创建到 release 只在这一个线程里碰，主线程只读结果，不共享 cap。
    """

    def __init__(self, model_path=MODEL_FILE):
        self.model_path = model_path
        self._lock = threading.Lock()
        self._frame_size = (640, 480)
        self._lm = None
        self._stamp = 0.0
        self._stage = "准备启动"
        self._ready = False
        self._tracker_ok = False
        self._starting = True              # 启动中（开设备 / 载模型 / 预热），失败或就绪后置 False
        self._alive = True
        self._running = True
        self._fails = 0
        self._holder = {"tracker": None, "done": False, "error": None}
        self._t_born = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="camera-reader", daemon=True)

    def start(self):
        self._thread.start()
        return self

    @property
    def alive(self):
        return self._alive

    @property
    def ready(self):
        return self._ready

    @property
    def tracker_ok(self):
        return self._tracker_ok

    @property
    def starting(self):
        return self._starting

    @property
    def stage(self):
        with self._lock:
            return self._stage

    def _set_stage(self, text):
        with self._lock:
            self._stage = text

    def _ingest_frame(self, cv2, tracker, frame):
        """镜像翻转 → 转 RGB → 手势推理 → 一次性把关键点丢给主线程。
        模型未就绪时不做翻转/色彩转换（预热期只记一帧心跳，不空转 CPU）。"""
        h, w = frame.shape[:2]
        if tracker is None or not tracker.ok:
            with self._lock:
                self._frame_size = (w, h)
                self._lm = None
                self._stamp = time.monotonic()
            return
        frame = cv2.flip(frame, 1)
        rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        lm = tracker.detect(rgb, int(time.monotonic() * 1000))
        with self._lock:
            self._frame_size = (w, h)
            self._lm = lm
            self._stamp = time.monotonic()

    def _run(self):
        """启动顺序按"用户多快看到手势生效"重排：

            ① 模型加载线程最先点火（mediapipe 1.1s，与后面全部重叠）
            → ② import cv2（0.5s）→ ③ DirectShow 打开摄像头（0.5s，默认 MSMF 要 4.7s）
            → ④ 首帧预热 → ⑤ 模型就绪后先做一次预热推理（首次 detect 惰性建图）再宣布就绪。

        早期版本是"摄像头开完再开始载模型"，手势就绪要 2.2s+（叠加上层初始化约 4s）；
        模型线程提前到最前面并行后，与开设备/首帧完全重叠。
        cap 从创建到 release 始终只在本线程里碰。
        """
        _set_thread_below_normal()          # 后台推理线程降优先级，别和主渲染抢 CPU
        cap = None
        tracker = None
        holder = self._holder
        try:
            # ⓪ 模型加载最先启动：不依赖 cv2 / 摄像头，先跑起来
            self._set_stage("加载手势模型…")

            def _load_model():
                try:
                    holder["tracker"] = HandTracker(self.model_path)
                except Exception as e:
                    holder["error"] = e
                finally:
                    holder["done"] = True

            threading.Thread(target=_load_model, name="hand-model", daemon=True).start()

            self._set_stage("打开摄像头…")
            try:
                import cv2
            except ImportError as e:
                print("[摄像头] 没装 opencv，用鼠标模式：%s" % e)
                self._set_stage("无 OpenCV（鼠标）")
                self._alive = False
                return

            if not self._running:
                return

            # ① 摄像头：DirectShow 优先（实测 open 0.5s vs MSMF 3.8~4.7s），失败再退回默认后端
            self._set_stage("打开摄像头…")
            for backend in (cv2.CAP_DSHOW, cv2.CAP_ANY):
                try:
                    c = cv2.VideoCapture(0, backend)
                except Exception:
                    c = None
                if c is not None and c.isOpened():
                    cap = c
                    break
                if c is not None:
                    try:
                        c.release()
                    except Exception:
                        pass
            if cap is None:
                print("[摄像头] 打不开（可能被占用），用鼠标模式")
                self._set_stage("无摄像头（鼠标）")
                self._alive = False
                return

            # 注意：DirectShow 下每次 cap.set() 都会触发设备重配（实测 4 次 set 共 1.9s！）。
            # DSHOW 默认就是 640x480，只有确实不符时才调整，避免白等两秒。
            try:
                cur_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                cur_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                if cur_w != 640 or cur_h != 480:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                # 有些摄像头默认只给 15fps，手势会显得发涩；低于 24fps 时请求 30fps
                cur_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                if 0.0 < cur_fps < 24.0:
                    cap.set(cv2.CAP_PROP_FPS, 30)
            except Exception:
                pass

            if not self._running:
                return

            # ② 首帧预热（模型线程已在后台加载，无需等待）
            self._set_stage("摄像头预热…")
            ok, first_frame = cap.read()
            if not ok or first_frame is None:
                print("[摄像头] 首帧读取失败，用鼠标模式")
                self._set_stage("预热失败（鼠标）")
                self._alive = False
                return

            # 首帧立即出图（此时手势模型可能还在加载，lm=None 不影响画面与控制台状态）
            self._ingest_frame(cv2, None, first_frame)
            self._ready = True
            self._fails = 0
            print("[摄像头] 画面已就绪（%.2fs），等待手势模型…" % (time.monotonic() - self._t_born))

            # 等待模型（期间继续刷新摄像头帧，避免缓冲积压）
            last_frame = first_frame
            while self._running and not holder["done"]:
                ok, frame = cap.read()
                if ok and frame is not None:
                    last_frame = frame
                    self._ingest_frame(cv2, None, frame)
                else:
                    time.sleep(0.004)

            if not self._running:          # 退出时打断：不再判定/预热，直接进 finally 收尾
                return

            tracker = holder.get("tracker")
            if tracker is not None and tracker.ok:
                # 预热一次推理：MediaPipe 首次 detect 会惰性建图（0.2~0.5s），放在“就绪”
                # 之前做掉，之后用户看到手势就绪时第一帧就能按正常延迟响应
                try:
                    self._ingest_frame(cv2, tracker, last_frame)
                except Exception:
                    pass
                self._tracker_ok = True
                self._starting = False
                self._set_stage("手势就绪")
                print("[摄像头] 手势已就绪（%.2fs）" % (time.monotonic() - self._t_born))
            else:
                reason = getattr(tracker, "reason", None) or holder.get("error")
                print("[手势] 初始化失败，用鼠标模式：%s" % (reason,))
                self._tracker_ok = False
                self._starting = False
                self._set_stage("无手势模型（鼠标）")

            use_tracker = tracker if self._tracker_ok else None
            last_seen = time.monotonic()       # 最近一次画面里检到手
            last_infer = 0.0
            while self._running:
                now_c = time.monotonic()
                if (use_tracker is not None and now_c - last_seen > 1.0
                        and now_c - last_infer < 0.085):
                    # 无手待命：推理降到 ~12Hz，中间只 grab 丢旧帧并刷新心跳，待机 CPU 降 ~2/3；
                    # 手一入画下一帧检测到即刻恢复 30Hz，不损失灵敏度（分辨率保持 640×480）
                    cap.grab()
                    with self._lock:
                        self._stamp = now_c
                    time.sleep(0.008)
                    continue
                ok, frame = cap.read()
                if not ok or frame is None:
                    self._fails += 1
                    if self._fails > 45:
                        self._set_stage("摄像头掉线（鼠标）")
                        self._alive = False
                        break
                    time.sleep(0.02)
                    continue
                self._fails = 0
                last_infer = now_c
                self._ingest_frame(cv2, use_tracker, frame)
                if use_tracker is not None and self._lm is not None:
                    last_seen = now_c
        except Exception as e:
            print("[摄像头] 后台线程异常，切回鼠标模式：%s" % e)
            self._set_stage("摄像头异常（鼠标）")
            self._alive = False
        finally:
            self._starting = False
            # 回收模型线程；若仍在加载则等它结束再关，避免后台残留（退出时不傻等）
            t_end = time.monotonic() + (3.0 if self._running else 0.15)
            while not holder.get("done") and time.monotonic() < t_end:
                time.sleep(0.01)
            tr = holder.get("tracker")
            if tr is not None:
                try:
                    tr.close()
                except Exception:
                    pass
            if tracker is not None and tracker is not tr:
                try:
                    tracker.close()
                except Exception:
                    pass
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass

    def latest(self):
        with self._lock:
            return self._frame_size, self._lm, self._stamp

    def stop(self):
        self._running = False
        self._alive = False
        try:
            # 多等一会：让取流线程做完当前推理并把 MediaPipe 原生库关掉再退进程
            #（原生图未 close 时解释器退出阶段会卡在原生库析构上，留下僵尸进程占着摄像头）
            self._thread.join(timeout=1.2)
        except Exception:
            pass


def read_gesture(lm, frame_size=(640, 480)):
    """在像素空间算各向同性距离，再用刚性掌骨长做尺度归一化。

    为什么必须这样做：
      ① 640x480 是 4:3，直接在归一化 [0,1] 空间 hypot 会把竖直方向的距离
         人为放大 640/480 = 1.333 倍，导致"竖着捏"永远捏不进去；
         16:9 摄像头更夸张（1.78 倍）。所以先还原成像素坐标再算欧氏距离。
      ② 绝对像素距离跟人站多远强相关，必须除以一个刚性的身体尺度。
         选 腕(0)→中指MCP(9) 而不是掌宽(5↔17)：
           - 侧转手掌 60° 时，掌宽按 cos 投影缩短一半，分母暴跌 → pinch_norm 翻倍；
             而掌中轴几乎不受绕竖轴旋转影响。
           - 握拳时第四五掌骨内收会让掌宽缩 ~15%，掌中轴是刚性骨长。
         再取 0.85×掌宽 做下限兜底，防止手掌俯仰到极端角度时轴向退化。

    返回 (pinch_norm, hand_x, spread_norm, pinch_px, palm_ref)
    """
    fw, fh = float(frame_size[0]), float(frame_size[1])

    def dist_px(i, j):
        return math.hypot((lm[i].x - lm[j].x) * fw,
                          (lm[i].y - lm[j].y) * fh)

    palm_ref = max(dist_px(0, 9), 0.85 * dist_px(5, 17), 24.0)
    pinch_px = dist_px(4, 8)
    pinch_norm = pinch_px / palm_ref

    tips = (4, 8, 12, 16, 20)
    spread_px = sum(dist_px(t, 0) for t in tips) / 5.0
    spread_norm = spread_px / palm_ref

    return pinch_norm, lm[9].x, spread_norm, pinch_px, palm_ref



# ---------------------------------------------------------------------------
# 像素原语：纯 NumPy 生成像素数组（后台线程只做到数组），主线程再转 Surface
# ---------------------------------------------------------------------------
def _to_whc_u8(arr):
    """(y, x, 3) float → (W, H, 3) uint8 连续内存。"""
    np.clip(arr, 0, 255, out=arr)
    return np.ascontiguousarray(arr.astype(np.uint8).transpose(1, 0, 2))


def _to_surface(arr, as_array=False):
    whc = _to_whc_u8(arr)
    if as_array:
        return whc
    return pygame.surfarray.make_surface(whc)


def _rgba_surface(rgba):
    """(y, x, 4) uint8 → 带逐像素 alpha 的 Surface。"""
    h, w = rgba.shape[:2]
    data = np.ascontiguousarray(rgba).tobytes()
    return pygame.image.frombytes(data, (w, h), "RGBA")


def _grid(rb):
    r = int(rb)
    size = r * 2 + 2
    c = (size - 1) * 0.5
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = (xx - c) / r
    dy = (yy - c) / r
    return size, dx, dy, np.sqrt(dx * dx + dy * dy)


def _rim(d):
    return np.clip((1.0 - d) * 5.0, 0.0, 1.0)


# ---- 精灵：灯珠 / 星点 / 光晕 / 失焦雪片 -------------------------------------
def make_bulb_sprite(rb, col, soft=1.0, as_array=False):
    """枝梢灯珠：白热亮核 + 暖色光晕 + 很淡的外圈空气光。"""
    size, dx, dy, d = _grid(rb)
    core = np.exp(-(d / 0.24) ** 2)
    halo = np.exp(-(d / 0.60) ** 2)
    out = np.exp(-(d / 0.96) ** 2)
    val = (core * 0.92 + halo * 0.22 + out * 0.055) * _rim(d)
    rgb = val[..., None] * np.array(col, np.float32)
    rgb += (core * core * 0.40)[..., None] * np.array([255, 250, 240], np.float32)
    return _to_surface(rgb, as_array)


def make_spark_sprite(rb, col, soft=1.0, as_array=False):
    """冷星点：亮核 + 小十字星芒。"""
    size, dx, dy, d = _grid(rb)
    core = np.exp(-(d / 0.28) ** 2)
    halo = np.exp(-(d / 0.70) ** 2)
    ax = np.exp(-(np.abs(dx) / 0.90) ** 1.6) * np.exp(-(dy / 0.135) ** 2)
    ay = np.exp(-(np.abs(dy) / 0.90) ** 1.6) * np.exp(-(dx / 0.135) ** 2)
    val = (core * 0.66 + halo * 0.12 + (ax + ay) * 0.30) * _rim(d)
    rgb = val[..., None] * np.array(col, np.float32)
    rgb += (core * core * 0.30)[..., None] * np.array([255, 248, 236], np.float32)
    return _to_surface(rgb, as_array)


def make_bokeh_orb_sprite(rb, col, shape=0, as_array=False):
    """星野柔光斑：摄影失焦光斑——平顶透光圆盘 + 柔和内亮边 + 淡外晕，整体压得很薄。
    shape: 0=圆（主）/ 1=六边（光圈叶片）/ 2=横椭圆（镜头边缘猫眼）。
    亮边用宽高斯（不描死线），读作光斑的"发光边界"而不是肥皂泡；色彩全靠叠加透出。"""
    size, dx, dy, d = _grid(rb)
    if shape == 1:
        d = np.maximum(np.abs(dx), np.maximum(np.abs(dx * 0.5 + dy * 0.8660254),
                                              np.abs(dx * 0.5 - dy * 0.8660254))) / 0.8660254
    elif shape == 2:
        d = np.sqrt(dx * dx + (dy / 0.74) ** 2)
    disc = np.clip((1.0 - d) / 0.34, 0.0, 1.0)
    disc = disc * disc * (3.0 - 2.0 * disc)
    edge = np.exp(-((d - 0.66) / 0.20) ** 2) * 0.24 * (0.35 + 0.65 * disc)
    body = np.exp(-((d / 0.56) ** 2.0)) * 0.19
    halo = np.exp(-((d / 1.0) ** 2.0)) * 0.055
    val = (disc * 0.15 + edge + body + halo) * _rim(d)
    rgb = val[..., None] * np.array(col, np.float32)
    rgb += (np.exp(-((d / 0.30) ** 2.0)) * 0.10 * _rim(d))[..., None] * np.array([255, 250, 240], np.float32)
    return _to_surface(rgb, as_array)


def make_chip_sprite(rb, col, angle=0.45, as_array=False):
    """星野金屑：细长四芒星闪片（暖金/奶白，取代彩纸方块）：两对锐角星芒 + 亮核 + 柔晕。"""
    size, dx, dy, d = _grid(rb)
    cs, sn = math.cos(angle), math.sin(angle)
    ax = dx * cs + dy * sn
    ay = -dx * sn + dy * cs
    arm1 = np.exp(-(np.abs(ax) / 0.96) ** 1.7) * np.exp(-(ay / 0.115) ** 2)
    arm2 = np.exp(-(np.abs(ay) / 0.96) ** 1.7) * np.exp(-(ax / 0.115) ** 2)
    core = np.exp(-(d / 0.26) ** 2)
    halo = np.exp(-(d / 0.66) ** 2) * 0.18
    val = ((arm1 + arm2) * 0.52 + core * 0.62 + halo) * _rim(d)
    rgb = val[..., None] * np.array(col, np.float32)
    rgb += (core * 0.34)[..., None] * np.array([255, 250, 238], np.float32)
    return _to_surface(rgb, as_array)


def make_halo_sprite(rb, col, soft=1.0, as_array=False):
    """挂饰周围的柔和光晕。"""
    size, dx, dy, d = _grid(rb)
    g = np.exp(-(d / 0.56) ** 2) * 0.24 + np.exp(-(d / 0.94) ** 2) * 0.075
    rgb = (g * _rim(d))[..., None] * np.array(col, np.float32)
    return _to_surface(rgb, as_array)


def make_bokeh_sprite(rb, col, soft=1.0, as_array=False):
    """近景失焦雪片：高斯柔斑（无硬边圆环，避免"气泡感"）。"""
    size, dx, dy, d = _grid(rb)
    core = np.exp(-(d / 0.44) ** 2)
    soft_edge = np.clip((1.0 - d) / 0.42, 0.0, 1.0)
    g = (core * 0.34 + soft_edge * soft_edge * 0.10) * _rim(d)
    rgb = g[..., None] * np.array(col, np.float32)
    return _to_surface(rgb, as_array)


# ---- 电影感氛围精灵：枝头碎钻 / 流星 / 地面光环 / 湖面涟漪 / 星顶光瀑 / 暗角与颗粒 ----
def make_glint_sprite(rb, col, as_array=False):
    """枝头碎钻：锐利亮核 + 细长正十字芒 + 很淡的斜十字，像针尖上的钻石反光。"""
    size, dx, dy, d = _grid(rb)
    core = np.exp(-(d / 0.20) ** 2)
    halo = np.exp(-(d / 0.62) ** 2)
    ax = np.exp(-(np.abs(dx) / 0.95) ** 1.35) * np.exp(-(dy / 0.085) ** 2)
    ay = np.exp(-(np.abs(dy) / 0.95) ** 1.35) * np.exp(-(dx / 0.085) ** 2)
    rx = (dx + dy) * 0.7071
    ry = (dx - dy) * 0.7071
    bx = np.exp(-(np.abs(rx) / 0.50) ** 1.5) * np.exp(-(ry / 0.12) ** 2)
    by = np.exp(-(np.abs(ry) / 0.50) ** 1.5) * np.exp(-(rx / 0.12) ** 2)
    val = (core * 0.86 + halo * 0.10 + (ax + ay) * 0.46 + (bx + by) * 0.20) * _rim(d)
    rgb = val[..., None] * np.array(col, np.float32)
    rgb += (core * core * 0.46)[..., None] * np.array([255, 250, 240], np.float32)
    return _to_surface(rgb, as_array)


def make_meteor_pair(length, col, angle=0.52):
    """流星（向右下 / 向左下两枚）：亮头 + 指数渐隐长尾。"""
    L = int(length * 1.35)
    Hh = int(length * 1.15)
    yy, xx = np.mgrid[0:Hh, 0:L].astype(np.float32)
    hx = L * 0.86
    hy = Hh * 0.72
    dxv, dyv = math.cos(angle), math.sin(angle)
    lx = (xx - hx) * dxv + (yy - hy) * dyv
    ly = -(xx - hx) * dyv + (yy - hy) * dxv
    tail = np.where(lx <= 0.0, np.exp(lx / (length * 0.28)), 0.0)
    prof = np.exp(-(ly / 1.45) ** 2)
    head = np.exp(-((lx / 5.5) ** 2 + (ly / 2.0) ** 2))
    val = tail * prof * 0.95 + head * 0.9
    edge = np.clip(1.0 - np.hypot((xx - hx) / (L * 0.92), (yy - hy) / (Hh * 0.92)), 0.0, 1.0)
    val *= edge ** 0.35
    rgb = val[..., None] * np.array(col, np.float32) * 0.86
    rgb += (head * 0.55)[..., None] * np.array([255, 250, 246], np.float32)
    whc = _to_whc_u8(rgb)
    left = np.ascontiguousarray(whc[::-1])
    return pygame.surfarray.make_surface(whc), pygame.surfarray.make_surface(left)


def make_ground_halo(w, h, col, as_array=False):
    """树脚冰面上的暖金光环（体积光落地形成的椭圆光池）。"""
    cx = (w - 1) * 0.5
    cy = (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - cx) / (w * 0.5)
    ny = (yy - cy) / (h * 0.5)
    d2 = nx * nx + ny * ny
    g = np.exp(-d2 * 3.2) * 0.52 + np.exp(-d2 * 1.15) * 0.18
    g *= np.clip(1.0 - d2, 0.0, 1.0) ** 0.6
    rgb = g[..., None] * np.array(col, np.float32)
    rgb += (np.exp(-d2 * 9.0) * 0.18)[..., None] * np.array([255, 244, 222], np.float32)
    return _to_surface(rgb, as_array)


def make_ripple_sprite(w, h, col, thick=0.045, as_array=False):
    """冰面光涟漪：一圈带柔边的椭圆光环。"""
    cx = (w - 1) * 0.5
    cy = (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - cx) / (w * 0.5)
    ny = (yy - cy) / (h * 0.5)
    rr = np.sqrt(nx * nx + ny * ny)
    ring = (np.exp(-((rr - 0.84) / thick) ** 2)
            + np.exp(-((rr - 0.84) / (thick * 3.2)) ** 2) * 0.30)
    ring *= np.clip((1.0 - rr) / 0.08, 0.0, 1.0)
    rgb = ring[..., None] * np.array(col, np.float32) * 0.55
    return _to_surface(rgb, as_array)


def make_ray_sprite(w, h, col, as_array=False):
    """星顶光瀑：自顶星向下散开的数道柔和体积光柱（丁达尔光）。"""
    cx = w * 0.5
    cy = 6.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    dist = np.sqrt(dx * dx + dy * dy) / float(h)
    ang = np.arctan2(dx, np.maximum(dy, 1.0))
    fan = (0.15 * np.exp(-(ang / 0.085) ** 2)
           + 0.10 * np.exp(-((ang - 0.20) / 0.075) ** 2)
           + 0.10 * np.exp(-((ang + 0.20) / 0.075) ** 2)
           + 0.065 * np.exp(-((ang - 0.42) / 0.065) ** 2)
           + 0.065 * np.exp(-((ang + 0.42) / 0.065) ** 2)
           + 0.04 * np.exp(-((ang - 0.68) / 0.06) ** 2)
           + 0.04 * np.exp(-((ang + 0.68) / 0.06) ** 2))
    fade = np.exp(-dist * 2.1) * (1.0 - np.exp(-dist * 14.0)) * (dy > 0.0)
    rgb = (fan * fade * 0.95)[..., None] * np.array(col, np.float32)
    return _to_surface(rgb, as_array)


# ---- 背景：极光天幕 + 银河星野 + 覆雪群山 + 岸线冷杉 + 冰湖 ------------------
def _stamp(arr, px, py, sig, amp, tint):
    H, W = arr.shape[:2]
    ext = max(2.0, sig * 3.8)
    x0 = max(0, int(px - ext))
    x1 = min(W, int(px + ext) + 2)
    y0 = max(0, int(py - ext))
    y1 = min(H, int(py + ext) + 2)
    if x1 <= x0 or y1 <= y0:
        return
    ysg = np.arange(y0, y1, dtype=np.float32) - py
    xsg = np.arange(x0, x1, dtype=np.float32) - px
    g = np.exp(-0.5 * (xsg[None, :] ** 2 + ysg[:, None] ** 2) / (sig * sig)) * amp
    arr[y0:y1, x0:x1] += g[..., None] * np.asarray(tint, np.float32)


def _ridge(xn, base, amp, p):
    """分形山脊线（像素行，Y 向下）：多频 |sin| 叠加成尖峰山形，幅度随水平缓变。"""
    r = (0.44 * np.abs(np.sin(xn * 5.1 + p[0]))
         + 0.24 * np.abs(np.sin(xn * 11.3 + p[1]))
         + 0.17 * np.abs(np.sin(xn * 23.0 + p[2]))
         + 0.10 * np.abs(np.sin(xn * 47.0 + p[3]))
         + 0.06 * np.abs(np.sin(xn * 83.0 + p[1] * 2.0)))
    env = 0.72 + 0.28 * np.sin(xn * 6.3 + p[0] * 1.7)
    return base - amp * r * env


def _curtain(yy, X, yc, rf, det, phase, up, down):
    """极光帘幕：下缘一线锐利、向上拖出柔化的竖直光柱（双频叠加，避免条形码感）。"""
    v = yy - yc
    r1 = (0.5 + 0.5 * np.sin(X * rf + det + phase)) ** 2.4
    r2 = (0.5 + 0.5 * np.sin(X * rf * 2.17 + det * 1.6 + phase * 2.0)) ** 2.0
    env = np.where(v > 0.0, np.exp(-(v / down) ** 2), np.exp(-(v / up) ** 2))
    return env * (0.07 + 0.72 * r1 + 0.32 * r1 * r2)


def make_background(pal, as_array=False):
    W, H = WIDTH, HEIGHT
    sk = pal["sky"]
    lk = pal["lake"]
    mt = pal["mount"]
    asp = W / float(H)
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    X = (xx - 0.5) * asp
    hor = HORIZON_Y / float(H)

    top = np.array(sk["top"], np.float32)
    mid = np.array(sk["mid"], np.float32)
    horc = np.array(sk["hor"], np.float32)
    glow = np.array(sk["glow"], np.float32)
    aur = np.array(sk["aurora"], np.float32)
    aur2 = np.array(sk["aurora2"], np.float32)
    starc = np.array(sk["star"], np.float32)

    # ① 夜空：墨黑 → 深蓝 → 地平辉光 + 树后体积光
    gy = np.clip(yy / hor, 0.0, 1.0)
    t = gy * gy * (3.0 - 2.0 * gy)
    arr = np.array(np.broadcast_to(top[None, None, :] + (mid - top)[None, None, :] * t[..., None], (H, W, 3)), dtype=np.float32)
    arr += horc * (np.exp(-((yy - hor) / 0.115) ** 2) * 0.60)[..., None]
    arr += glow * (np.exp(-((X / 0.60) ** 2 + ((yy - hor + 0.03) / 0.19) ** 2)) * 0.40)[..., None]

    # ② 极光帘幕（右上一带青绿、左上一带蓝紫、高处一缕淡纱；沿水平方向自然聚散）
    above = np.clip((hor - 0.02 - yy) / 0.06, 0.0, 1.0) * np.clip(yy / 0.030, 0.0, 1.0)
    yc1 = 0.210 + 0.086 * np.sin(X * 1.35 + 0.6) + 0.032 * np.sin(X * 3.1 + 2.0)
    cur1 = _curtain(yy, X, yc1, 36.0, 2.4 * np.sin(X * 6.0 + yy * 8.0), 1.1, 0.155, 0.018)
    cur1 *= np.exp(-((X - 0.21) / 0.50) ** 2)
    yc2 = 0.335 + 0.062 * np.sin(X * 1.9 + 3.4) + 0.028 * np.sin(X * 4.6 + 0.9)
    cur2 = _curtain(yy, X, yc2, 28.0, 3.0 * np.sin(X * 4.6 - yy * 6.0), 2.6, 0.125, 0.017)
    cur2 *= np.exp(-((X + 0.42) / 0.40) ** 2)
    cur3 = _curtain(yy, X, 0.100 + 0.045 * np.sin(X * 1.1 + 4.2), 42.0,
                    2.0 * np.sin(X * 8.5 + yy * 10.0), 0.3, 0.100, 0.018)
    cur3 *= 0.55 + 0.45 * np.cos(X * 2.2 + 0.9)
    arr += aur * (cur1 * above * 1.08)[..., None]
    arr += aur2 * (cur2 * above * 0.86)[..., None]
    arr += (aur * 0.6 + aur2 * 0.4) * (cur3 * above * 0.40)[..., None]

    # ③ 银河斜带（自左下向右上）+ 淡雾
    mw_c = 0.445 - 0.355 * xx + 0.035 * np.sin(xx * 6.0 + 0.7)
    mw = np.exp(-((yy - mw_c) / 0.066) ** 2) * (0.60 + 0.40 * np.sin(X * 5.0 + 1.0))
    arr += (mw * 0.50)[..., None] * (glow * 0.52 + mid * 0.66 + starc * 0.07)

    # ④ 星野
    rng = random.Random(1205)
    for _ in range(320):
        sx = rng.uniform(0.0, 1.0)
        sy = rng.uniform(0.0, 1.0) ** 1.08 * (hor - 0.035)
        amp = rng.uniform(28.0, 132.0)
        sig = rng.uniform(0.62, 1.18)
        if rng.random() < 0.085:
            amp *= 1.85
            sig *= 1.30
        tint = (1.0, 0.93, 0.84) if rng.random() < 0.20 else (0.80, 0.88, 1.0)
        _stamp(arr, sx * W, sy * H, sig, amp, tint)
    for _ in range(640):
        sx = rng.uniform(0.0, 1.0)
        c0 = 0.445 - 0.355 * sx + 0.035 * math.sin(sx * 6.0 + 0.7)
        sy = c0 + rng.gauss(0.0, 0.050)
        if sy > hor - 0.05 or sy < 0.005:
            continue
        _stamp(arr, sx * W, sy * H, rng.uniform(0.5, 0.95), rng.uniform(8.0, 34.0), (0.78, 0.86, 1.0))
    for sx, sy, amp in ((0.085, 0.520, 150), (0.865, 0.360, 168), (0.722, 0.095, 190),
                        (0.300, 0.082, 150), (0.938, 0.600, 110), (0.612, 0.212, 122)):
        _stamp(arr, sx * W, sy * H, 1.35, amp, (0.88, 0.93, 1.0))
        _stamp(arr, sx * W, sy * H, 5.2, amp * 0.10, (0.72, 0.82, 1.0))

    # ⑤ 覆雪群山（远 / 近两层，带山脊雪线受光）
    xn = xx
    px_y = np.arange(H, dtype=np.float32)[:, None]
    far_c = np.array(mt["far"], np.float32)
    near_c = np.array(mt["near"], np.float32)
    snow_c = starc * 0.42 + horc * 0.30

    r_far = _ridge(xn, HORIZON_Y - 4.0, 96.0, (0.4, 1.9, 3.1, 0.7))
    d_far = px_y - r_far
    m_far = (d_far >= 0.0) & (px_y <= HORIZON_Y)
    body_far = (far_c[None, None, :] * (0.86 + 0.30 * np.exp(-np.clip(d_far, 0, 400) / 55.0))[..., None]
                + horc[None, None, :] * (np.exp(-np.clip(d_far, 0, 400) / 95.0) * 0.20)[..., None])
    arr = np.where(m_far[..., None], body_far, arr)
    snow_far = (np.exp(-(np.clip(d_far, 0.0, 60.0) / 1.9) ** 2)
                * (0.28 + 0.72 * (0.5 + 0.5 * np.sin(xn * 71.0 + 2.0)) * (0.50 + 0.50 * np.sin(xn * 17.0 + 0.4))))
    arr += (snow_far * m_far * 0.30)[..., None] * snow_c

    r_near = _ridge(xn, HORIZON_Y + 3.0, 48.0, (2.2, 0.3, 1.4, 4.4))
    d_near = px_y - r_near
    m_near = (d_near >= 0.0) & (px_y <= HORIZON_Y)
    body_near = (near_c[None, None, :] * (0.92 + 0.22 * np.exp(-np.clip(d_near, 0, 400) / 40.0))[..., None]
                 + horc[None, None, :] * (np.exp(-np.clip(d_near, 0, 400) / 40.0) * 0.10)[..., None])
    arr = np.where(m_near[..., None], body_near, arr)
    snow_near = (np.exp(-(np.clip(d_near, 0.0, 60.0) / 1.6) ** 2)
                 * (0.20 + 0.80 * (0.5 + 0.5 * np.sin(xn * 103.0 + 0.6)) * (0.45 + 0.55 * np.sin(xn * 23.0 + 1.9))))
    arr += (snow_near * m_near * 0.22)[..., None] * snow_c

    # ⑥ 岸线冷杉林剪影
    Htop = int(HORIZON_Y)
    tree_c = np.array(mt["tree"], np.float32)
    rng2 = random.Random(1225)
    mask = np.zeros((Htop + 2, W), np.float32)
    for _ in range(140):
        xc = rng2.uniform(0.0, 1.0) * W
        hgt = rng2.uniform(9.0, 28.0)
        if rng2.random() < 0.14:
            hgt *= 1.75
        half = hgt * rng2.uniform(0.30, 0.44)
        rows = int(hgt)
        if rows < 3:
            continue
        ybase = Htop - 1
        for iy in range(rows):
            fr = iy / float(rows)
            hw = half * (fr ** 0.82) * (0.78 + 0.30 * abs(math.sin(fr * 15.0 + xc * 0.13)))
            y = ybase - rows + iy
            x0 = int(max(0, xc - hw))
            x1 = int(min(W - 1, xc + hw))
            if x1 >= x0:
                mask[y, x0:x1 + 1] = 1.0
    top_mask = arr[:Htop + 2]
    top_mask *= (1.0 - mask[..., None] * 0.93)
    top_mask += tree_c[None, None, :] * (mask[..., None] * 0.93)

    # ⑦ 冰湖
    yl_all = (np.arange(Htop, H, dtype=np.float32)[:, None] - HORIZON_Y) / float(H - HORIZON_Y)
    d = np.clip(yl_all, 0.0, 1.0)
    farc = np.array(lk["far"], np.float32)
    nearc = np.array(lk["near"], np.float32)
    glc = np.array(lk["glint"], np.float32)
    poolc = np.array(lk["pool"], np.float32)
    k = (1.0 - d) ** 2.4
    lake = np.array(np.broadcast_to(farc[None, None, :] * k[..., None] + nearc[None, None, :] * (1.0 - k)[..., None], (d.shape[0], W, 3)), dtype=np.float32)
    lake += horc * (np.exp(-(d / 0.10) ** 2) * 0.32)[..., None]
    ph1 = d * 52.0 + 1.9 * np.sin(X * 7.5 + 1.2) + 0.9 * np.sin(X * 19.0 + 0.5)
    st1 = (0.5 + 0.5 * np.sin(ph1)) ** 7
    ph2 = d * 150.0 + 2.6 * np.sin(X * 13.0 + 2.2) + 1.2 * np.sin(X * 29.0 + 1.1)
    st2 = (0.5 + 0.5 * np.sin(ph2)) ** 9
    wst = st1 * (0.30 + 0.70 * (1.0 - d)) + st2 * 0.45 * (1.0 - d) ** 2
    lake += glc * (wst * 0.075)[..., None]
    pool = np.exp(-((X / 0.105) ** 2 + ((yl_all - 0.020) / 0.032) ** 2))
    lake += poolc * (pool * 0.58)[..., None]
    pool2 = np.exp(-((X / 0.27) ** 2 + ((yl_all - 0.05) / 0.10) ** 2))
    lake += poolc * (pool2 * 0.15)[..., None]
    lake *= (1.0 - 0.30 * np.clip((d - 0.35) / 0.65, 0.0, 1.0) ** 1.3)[..., None]
    arr[Htop:] = lake

    # ⑧ 地平雾带（罩住山脚与林线，让远景退后）
    mist = np.exp(-((yy - hor + 0.006) / 0.017) ** 2)
    arr += mist[..., None] * (horc * 0.46 + glow * 0.30) * 0.60
    # 冰面零星冰晶反光
    for _ in range(130):
        sx = rng.uniform(0.0, 1.0) * W
        sy = rng.uniform(hor + 0.012, 0.99) * H
        _stamp(arr, sx, sy, rng.uniform(0.55, 1.0), rng.uniform(14.0, 46.0), tuple(glc / 255.0))

    # ⑨ 暗角 + 胶片颗粒
    vx = (xx - 0.5) * 2.0
    vy = (yy - 0.5) * 2.0
    rr = np.sqrt((vx * 0.92) ** 2 + (vy * 0.97) ** 2)
    arr *= (1.0 - 0.44 * np.clip((rr - 0.46) / 0.78, 0.0, 1.0) ** 1.6)[..., None]
    grng = np.random.RandomState(20261225)
    arr += grng.uniform(-1.3, 1.3, (H, W, 1)).astype(np.float32)
    return _to_surface(arr, as_array)


_BG_CACHE_VER = 1           # 改了背景生成算法就 +1，旧缓存自动失效


def _cached_background(pal):
    """生成（或从 _cache 秒读）夜空/群山/冰湖底图：首次算约 0.6s，之后冷启动直接命中缓存。"""
    W, H = WIDTH, HEIGHT
    key = zlib.crc32(repr((_BG_CACHE_VER, W, H, pal)).encode("utf-8")) & 0xFFFFFFFF
    cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_cache")
    path = os.path.join(cache_dir, "bg_%dx%d_%08x.npy" % (W, H, key))
    if os.path.isfile(path):
        try:
            arr = np.load(path)
            if arr.shape == (W, H, 3) and arr.dtype == np.uint8:
                return arr
        except Exception:
            pass
    arr = make_background(pal, as_array=True)
    try:
        os.makedirs(cache_dir, exist_ok=True)
        tmp = path + ".tmp.npy"
        np.save(tmp, arr)
        os.replace(tmp, path)
    except Exception:
        pass
    return arr


# ---- 树下体积光 -------------------------------------------------------------
CORE_LEVELS = (0.55, 0.80, 1.00)


def make_core_glow(pal, level, as_array=False):
    w = int(WIDTH * 0.80) // 2 * 2
    h = int(HEIGHT * 1.00) // 2 * 2
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :] * (w / float(h))
    g = (np.exp(-((xx / 0.30) ** 2 + (yy / 0.50) ** 2))
         + 0.40 * np.exp(-((xx / 0.62) ** 2 + (yy / 0.80) ** 2)))
    col = (np.array(pal["sky"]["glow"], np.float32) * 0.52
           + np.array(pal["pine"][3], np.float32) * 0.26
           + np.array(pal["lake"]["pool"], np.float32) * 0.22)
    rgb = (g * level * 0.24)[..., None] * col
    return _to_surface(np.ascontiguousarray(rgb), as_array)


def _make_core_glow(width, col_core=(255, 246, 224), col_mid=(255, 198, 126)):
    """星野漫屏中心暖金光云：1.9:1 横扁椭圆（告别竖直/正圆白柱），奶白中心渐入香槟蜜桃金。"""
    height = max(4, int(width * 0.52) // 2 * 2)
    yy = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    d2 = (xx / 0.84) ** 2 + (yy / 0.54) ** 2
    g_core = np.exp(-d2 * 5.2) * 0.10
    g_mid = np.exp(-d2 * 1.55) * 0.19 * np.clip(1.0 - d2 * 0.52, 0.0, 1.0)
    c1 = np.array(col_core, np.float32)
    c2 = np.array(col_mid, np.float32)
    rgb = g_core[..., None] * c1 + g_mid[..., None] * c2
    return _to_surface(np.clip(rgb, 0.0, 255.0), False)


def _make_warm_glow(width, col=(255, 182, 102), peak=0.78):
    """星野漫屏底部宽幅橙金地平光：横向铺满冰湖上方，四边平滑归零。"""
    height = max(4, int(width * 0.34) // 2 * 2)
    yy = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    g = np.exp(-((xx / 0.62) ** 2 + (yy / 0.44) ** 2) * 1.6) * peak
    arr = np.empty((width, height, 3), np.uint8)
    gt = np.ascontiguousarray(g.T)
    for i in range(3):
        arr[..., i] = np.clip(gt * col[i], 0.0, 255.0).astype(np.uint8)
    return pygame.surfarray.make_surface(arr)


def _make_photo_glow(col=(255, 208, 142), w=204, h=252):
    """爆发态浮空相片的背光柔晕：椭圆高斯暖光，边缘收零。"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - (w - 1) * 0.5) / (w * 0.5)
    ny = (yy - (h - 1) * 0.5) / (h * 0.5)
    g = np.exp(-((nx / 0.74) ** 2 + (ny / 0.76) ** 2) * 2.4) * 0.20
    g *= np.clip((1.0 - np.abs(nx)) * 5.0, 0.0, 1.0) * np.clip((1.0 - np.abs(ny)) * 5.0, 0.0, 1.0)
    rgb = g[..., None] * np.array(col, np.float32)
    return _to_surface(np.clip(rgb, 0.0, 255.0), False)


# ---- 主星（八芒）/ 变形镜头拉丝 / 星环 / 玻璃挂饰 ----------------------------
def make_star_sprite(radius, gain, core, ray):
    r = int(radius)
    n = r * 2 + 1
    c = (n - 1) * 0.5
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    dx = (xx - c) / r
    dy = (yy - c) / r
    d = np.sqrt(dx * dx + dy * dy)
    # 四长芒（水平略长、垂直略短）
    ax = np.exp(-np.abs(dx) * 7.4) * np.exp(-(dy / 0.025) ** 2)
    ay = np.exp(-np.abs(dy) * 8.6) * np.exp(-(dx / 0.029) ** 2) * 0.82
    # 四条斜向短芒
    dg = (np.exp(-np.abs(dx + dy) * 17.0) * np.exp(-((dx - dy) / 0.026) ** 2)
          + np.exp(-np.abs(dx - dy) * 17.0) * np.exp(-((dx + dy) / 0.026) ** 2)) * 0.34
    core_g = np.exp(-(d / 0.075) ** 2)
    halo = np.exp(-(d / 0.30) ** 2)
    ring_g = np.exp(-((d - 0.52) / 0.05) ** 2) * 0.05
    ray_np = np.array(ray, np.float32)
    core_np = np.array(core, np.float32)
    rgb = ((ax + ay + dg)[..., None] * ray_np * 0.62
           + halo[..., None] * ray_np * 0.075
           + ring_g[..., None] * ray_np
           + core_g[..., None] * core_np * 1.0)
    rgb *= gain
    return _to_surface(np.clip(rgb, 0.0, 255.0), False)


def make_flare_sprite(w, h, tint):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xx - (w - 1) * 0.5) / (w * 0.5)
    v = (yy - (h - 1) * 0.5) / (h * 0.5)
    au = np.abs(u)
    # 三通道轻微色散：红收得紧、蓝散得开 → 光带两端微微泛冷
    g_r = np.exp(-(v * (3.8 + 2.6 * au)) ** 2) * np.exp(-(au * 2.00))
    g_g = np.exp(-(v * (3.1 + 2.4 * au)) ** 2) * np.exp(-(au * 2.12))
    g_b = np.exp(-(v * (2.5 + 2.2 * au)) ** 2) * np.exp(-(au * 2.28))
    rgb = np.stack([g_r * tint[0], g_g * tint[1], g_b * tint[2]], axis=-1) * 0.34
    rgb += np.exp(-(u * 2.8) ** 2 - (v * 1.3) ** 2)[..., None] * np.array(tint, np.float32) * 0.09
    # 左右两端柔和收束到 0：避免变形拉丝在画面中段出现硬截断的竖直边
    rgb *= (np.clip((1.0 - au) * 4.5, 0.0, 1.0) ** 1.5)[..., None]
    return _to_surface(np.clip(rgb, 0.0, 255.0), False)


def make_ring_sprite(color, rx=72.0, ry=15.0):
    w, h = 168, 50
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ex = (xx - (w - 1) * 0.5) / rx
    ey = (yy - (h - 1) * 0.5) / ry
    rho = np.sqrt(ex * ex + ey * ey)
    ring = np.exp(-((rho - 1.0) / 0.030) ** 2)
    glow = np.exp(-((rho - 1.0) / 0.16) ** 2) * 0.10
    front = 0.36 + 0.64 * np.clip(0.34 + ey * 0.9, 0.0, 1.0)
    val = (ring * front + glow) * 0.34
    rgb = val[..., None] * np.array(color, np.float32)
    rgb += (ring * front * ring * front * 0.10)[..., None] * np.array([255, 250, 240], np.float32)
    return _to_surface(np.clip(rgb, 0.0, 255.0), False)


def make_glass_bauble(size, base, rim, hot):
    """真实球面着色的玻璃挂饰：体色 + 菲涅尔边光 + 透射焦散 + 镜面高光。"""
    n = int(size)
    c = (n - 1) * 0.5
    rr = max(2.0, c - 0.5)
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    nx = (xx - c) / rr
    ny = (yy - c) / rr
    r2 = nx * nx + ny * ny
    nz = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))
    rho = np.sqrt(r2)
    lx, ly = -0.47, -0.50
    diff = np.clip(nx * lx + ny * ly + nz * 0.73, 0.0, 1.0)

    b = np.array(base, np.float32)
    rm = np.array(rim, np.float32)
    ht = np.array(hot, np.float32)

    body = (0.055 + 0.50 * diff ** 1.75
            + 0.18 * np.exp(-(((nx + 0.10) / 0.55) ** 2 + ((ny - 0.05) / 0.55) ** 2)))
    col = body[..., None] * b

    fres = (1.0 - nz) ** 2.7
    side = 0.28 + 0.72 * np.clip(-(nx * lx + ny * ly), 0.0, 1.0)
    col += (fres * side * 1.0)[..., None] * rm

    ang = np.arctan2(ny, nx)
    cres = np.exp(-((rho - 0.62) / 0.20) ** 2) * np.clip(np.cos(ang - 0.82), 0.0, 1.0) ** 4
    col += (cres * 0.66)[..., None] * (b * 0.58 + ht * 0.50)

    back = np.exp(-((rho - 0.80) / 0.10) ** 2) * np.clip(np.cos(ang - 2.55), 0.0, 1.0) ** 3
    col += (back * 0.34)[..., None] * rm

    s1 = np.exp(-(((nx + 0.40) / 0.155) ** 2 + ((ny + 0.46) / 0.092) ** 2))
    col += (s1 * 0.92)[..., None] * np.array([255, 250, 242], np.float32)
    s2 = np.exp(-(((nx - 0.34) / 0.045) ** 2 + ((ny - 0.08) / 0.045) ** 2))
    col += (s2 * 0.36)[..., None] * np.array([255, 248, 236], np.float32)

    alpha = np.clip((1.0 - rho) * rr * 0.9 + 0.5, 0.0, 1.0)
    rgba = np.empty((n, n, 4), np.uint8)
    rgba[..., :3] = np.clip(col, 0.0, 255.0).astype(np.uint8)
    rgba[..., 3] = (alpha * 255.0).astype(np.uint8)
    return _rgba_surface(rgba)


# ---------------------------------------------------------------------------
# 光杉模型：两万余枚三维"光针"沿十四层轮生枝分布（与配色无关，只建一次）
# ---------------------------------------------------------------------------
def build_fir():
    """返回光杉点云与枝梢挂钩。

    点属性（扁平元组）：
      x,y,z   树形世界坐标（y 向下）
      c       色阶参数 0..1（树心墨绿 → 枝梢香槟），按配色 ramp 查表
      amp     基础亮度（相对值）
      ph      独立相位（风摆 / 闪烁 / 星系角）
      sway    风摆权重（越靠树梢越大）
      gr,gphi,gh  星系落点：半径 / 初始方位角 / 盘厚（相机系）
    """
    rng = random.Random(1225)
    P = []
    bulb_a = []
    tip_a = []

    def add(x, y, z, c, amp, sway, ph):
        gr = 26.0 + 318.0 * (rng.random() ** 1.22)
        arm = rng.randrange(2)
        gphi = arm * math.pi + 2.55 * (gr / 318.0) + rng.gauss(0.0, 0.48)
        gh = rng.gauss(0.0, 11.0)
        if rng.random() < 0.085:         # 少量暖金点缀，像藏在针叶里的金箔
            c = rng.uniform(0.84, 0.99)
            amp *= 1.18
        P.append((x, y, z, c, amp, ph, sway, gr, gphi, gh))

    for k in range(TIERS):
        frac = k / float(TIERS - 1)
        s_k = 0.075 + 0.925 * (frac ** 0.95)
        y_k = TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * s_k
        R_k = 7.0 + R_BOT * (s_k ** 1.12)
        nb = int(round(6 + 13 * s_k))
        tier_h = (TREE_BOT_Y - TREE_TOP_Y) / TIERS
        base = rng.uniform(0.0, TAU) + k * 0.83
        for j in range(nb):
            theta = base + TAU * j / nb + rng.uniform(-0.18, 0.18)
            L = R_k * rng.uniform(0.80, 1.05)
            r0 = 2.0 + 0.05 * R_k
            rise = rng.uniform(0.015, 0.10)
            droop = rng.uniform(0.26, 0.50)
            curl = rng.uniform(-0.22, 0.22)
            yj = y_k + rng.uniform(-0.38, 0.34) * tier_h
            sway = (0.40 + 1.0 * (1.0 - s_k)) * (0.5 + 0.5 * rng.random())
            ph = rng.random()

            def bpos(v, theta=theta, curl=curl, r0=r0, L=L, yj=yj, droop=droop, rise=rise):
                r = r0 + (L - r0) * v
                th = theta + curl * v * v
                y = yj + L * (droop * v ** 2.05 - rise * v)
                return r * math.cos(th), y, r * math.sin(th), r, th

            # ① 主枝（微微上扬 → 下垂的弧线）
            n_main = int(max(11, L / 2.40))
            for i in range(n_main):
                v = (i + rng.uniform(0.1, 0.9)) / n_main
                x, y, z, r, th = bpos(v)
                jx, jz = rng.gauss(0.0, 1.5), rng.gauss(0.0, 1.5)
                cs_, sn_ = math.cos(th), math.sin(th)
                x += jx * cs_ * 0.7 - jz * sn_ * 0.4
                z += jx * sn_ * 0.7 + jz * cs_ * 0.4
                y += rng.gauss(0.0, 1.3)
                c = 0.05 + 0.30 * s_k + 0.40 * v + rng.gauss(0.0, 0.05)
                amp = (0.66 + 0.40 * v) * rng.uniform(0.70, 1.10) * 0.80
                add(x, y, z, c, amp, sway, ph)
                if i % 2 == 0:           # 下垂绒边：让枝腹有厚度
                    add(x + rng.gauss(0.0, 1.2), y + rng.uniform(1.5, 3.6), z + rng.gauss(0.0, 1.2),
                        c - 0.10, amp * 0.50, sway * 1.25, ph + 0.13)

            # ② 侧生小枝：左右交替斜出，各自再带一撮针叶
            ntw = 6 if L > 112 else 5
            for q in range(ntw):
                vj = 0.16 + 0.66 * (q + rng.uniform(0.15, 0.85)) / ntw
                side = 1 if (q % 2 == 0) else -1
                x0, y0, z0, rj, thj = bpos(vj)
                ang = thj + side * rng.uniform(0.50, 0.88)
                tl = L * rng.uniform(0.24, 0.40) * (1.0 - 0.42 * vj)
                dx, dz = math.cos(ang), math.sin(ang)
                dtw = rng.uniform(0.24, 0.44)
                nt = int(max(7, tl / 2.45))
                for i2 in range(nt):
                    wv = (i2 + rng.uniform(0.1, 0.9)) / nt
                    x = x0 + tl * wv * dx * (1.0 - 0.08 * wv) + rng.gauss(0.0, 1.5)
                    z = z0 + tl * wv * dz * (1.0 - 0.08 * wv) + rng.gauss(0.0, 1.5)
                    y = y0 + tl * (dtw * wv ** 1.7 - 0.07 * wv) + rng.gauss(0.0, 1.3)
                    tip = wv > 0.80
                    c = 0.06 + 0.30 * s_k + 0.36 * vj + 0.32 * wv + rng.gauss(0.0, 0.05)
                    if tip:
                        c += 0.20
                    amp = (0.55 + 0.45 * wv) * rng.uniform(0.70, 1.10) * (1.22 if tip else 1.0) * 0.80
                    add(x, y, z, c, amp, sway * (0.8 + 0.6 * vj + 0.5 * wv), ph + 0.07 * (q + 1))

            # ③ 挂钩：灯珠（枝干中后段 1~2 颗）与枝梢采样
            vb = rng.uniform(0.52, 0.98)
            bx, by_, bz, _, _ = bpos(vb)
            bulb_a.append((bx, by_ + 2.2, bz))
            if L > 110 and rng.random() < 0.68:
                vb2 = rng.uniform(0.22, 0.50)
                bx, by_, bz, _, _ = bpos(vb2)
                bulb_a.append((bx, by_ + 2.0, bz))
            tx, ty_, tz, _, _ = bpos(0.99)
            tip_a.append((tx, ty_ + 1.0, tz))

    A = np.array(P, np.float32)
    pts = {
        "x": np.ascontiguousarray(A[:, 0]), "y": np.ascontiguousarray(A[:, 1]),
        "z": np.ascontiguousarray(A[:, 2]), "c": np.clip(A[:, 3], 0.0, 1.0),
        "amp": np.ascontiguousarray(A[:, 4]), "phase": np.ascontiguousarray(A[:, 5]),
        "sway": np.ascontiguousarray(A[:, 6]), "gr": np.ascontiguousarray(A[:, 7]),
        "gphi": np.ascontiguousarray(A[:, 8]), "gh": np.ascontiguousarray(A[:, 9]),
    }
    pts["xs"] = (pts["x"] * 0.012).astype(np.float32)
    rad0 = np.sqrt(pts["x"] ** 2 + pts["z"] ** 2) + 1e-3
    pts["ux"] = (pts["x"] / rad0).astype(np.float32)
    pts["uz"] = (pts["z"] / rad0).astype(np.float32)
    # 柔边伴随点：每枚光针预先分配一个 8 邻域方向与弱权重（主点附近再撒一份柔光）
    nd = len(pts["x"])
    dir8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
    ox = np.empty(nd, np.int32)
    oy = np.empty(nd, np.int32)
    cwk = np.empty(nd, np.float32)
    for i in range(nd):
        ddx, ddy = dir8[rng.randrange(8)]
        ox[i] = ddx
        oy[i] = ddy
        cwk[i] = rng.uniform(0.14, 0.34)
    pts["ox"] = ox
    pts["oy"] = oy
    pts["cw"] = cwk
    # 预乘常数：风摆 / 流动光脉 / 闪烁 / 倒影涟漪的相位与权重一次算好，逐帧撒点层零乘法换算
    for key, mult in (("ph6", 6.2832), ("ph11", 11.0), ("ph16", 1.6), ("ph23", 23.0),
                      ("ph26", 2.6), ("sw38", 3.8), ("sw13", 1.3)):
        pts[key] = np.ascontiguousarray(pts["sway" if key.startswith("sw") else "phase"] * mult)
    return {"pts": pts, "bulb": bulb_a, "tip": tip_a}


def ramp_rgb(c, ramp):
    """把 0..1 色阶参数按 6 档色带插值成 (3, N) float32 RGB。"""
    n = len(ramp)
    cs = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out = np.empty((3, len(c)), np.float32)
    for k in range(3):
        out[k] = np.interp(c, cs, [col[k] for col in ramp]).astype(np.float32)
    return out


GLASS_SIZES = (22, 28, 36, 46)
BULB_RBINS = (6, 8, 12, 16)
SPARK_RBINS = (4, 6, 8, 12)
HALO_RBINS = (10, 14, 18, 24)
SNOW_RBINS = (4, 6, 8)
BOKEH_SIZES = (18, 28, 40)
PHOTO_TIER_TINT = ((140, 144, 166), (188, 182, 184), (232, 224, 212))   # 略压日景明度融入夜树，但不发灰


def build_scene(photo_slots=8):
    """装饰布局：灯珠 / 冷星点 / 玻璃挂饰 / 照片勋章 / 浮尘 / 雪（与配色无关）。"""
    rng = random.Random(20261225)
    fir = build_fir()
    pts = fir["pts"]

    def gal(thick=11.0):
        gr = 26.0 + 318.0 * (rng.random() ** 1.22)
        arm = rng.randrange(2)
        gphi = arm * math.pi + 2.55 * (gr / 318.0) + rng.gauss(0.0, 0.48)
        return gr, gphi, rng.gauss(0.0, thick)

    bulbs = []
    for (x, y, z) in fir["bulb"]:
        gr, gphi, gh = gal()
        bulbs.append((x, y, z, gr, gphi, gh, rng.random(), rng.choice((0, 1, 1, 2, 2))))

    sparks = []
    tips = list(fir["tip"])
    rng.shuffle(tips)
    # 冷星点收稀到 68 枚（与 48 枚碎钻错开节奏，减少树周高频噪点）
    for (x, y, z) in tips[:68]:
        gr, gphi, gh = gal()
        sparks.append((x, y, z, gr, gphi, gh, rng.random()))

    # 玻璃挂饰 18 颗：沿包络外缘错落垂挂
    orn = []
    ORN_S = (0.225, 0.300, 0.365, 0.420, 0.475, 0.525, 0.575, 0.625, 0.675,
             0.715, 0.750, 0.785, 0.815, 0.840, 0.858, 0.872, 0.880, 0.885)
    for i, s_ in enumerate(ORN_S):
        phi = 0.55 + i * 2.39996 + rng.uniform(-0.15, 0.15)
        rr = (8.0 + R_BOT * (s_ ** 1.12)) * rng.uniform(0.84, 0.93)
        yy_ = TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * s_ + rng.uniform(2.0, 6.0)
        yy_ = min(FLOOR_Y - 28.0, yy_)          # 最底层挂饰留在冷杉裙摆内，不再坠入冰湖
        x = rr * math.cos(phi)
        z = rr * math.sin(phi)
        wr = rng.choice((13.0, 15.0, 17.0, 19.0, 21.0)) * (0.70 + 0.30 * s_)
        gr = 96.0 + (i % 9) * 27.0 + rng.uniform(-8.0, 8.0)
        gphi = (i % 2) * math.pi + 2.55 * (gr / 318.0) + rng.uniform(-0.24, 0.24)
        orn.append((x, yy_, z, gr, gphi, rng.uniform(-4.0, 4.0), i % 4, wr))

    # 照片勋章：默认 8 枚自树腰向树脚错落垂挂；照片不足时循环取用，多余文件自动加位（上限 12 枚）
    n_slots = max(8, min(12, int(photo_slots)))
    photos = []
    for k in range(n_slots):
        s_ = 0.25 + 0.55 * (k / float(n_slots - 1))          # 0.25 → 0.80 沿树高均匀错落（不下探到冰湖）
        phi = 1.05 + k * 2.39996 + rng.uniform(-0.22, 0.22)  # 黄金角绕树均匀分布
        rr = (8.0 + R_BOT * (s_ ** 1.12)) * rng.uniform(0.90, 0.96)
        yy_ = TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * s_ + 12.0
        x = rr * math.cos(phi)
        z = rr * math.sin(phi)
        arm = k % 2
        lane = k // 2
        gr = min(292.0, 108.0 + 50.0 * lane + (12.0 if arm else 0.0))
        gphi = (arm * math.pi + 2.35 * (gr / 318.0) + lane * 0.40
                + (0.28 if arm else 0.0))                    # 两条旋臂上错开，星河中不叠压
        photos.append((x, yy_, z, gr, gphi, rng.uniform(-3.0, 6.0), k))

    # 悬浮星尘 24 颗（克制提纯，留给主星与灯带做主角）
    dust = []
    for _ in range(24):
        s_ = rng.uniform(0.12, 0.95)
        phi = rng.uniform(0.0, TAU)
        rr = (8.0 + R_BOT * (s_ ** 1.12)) * rng.uniform(0.55, 1.12)
        yy_ = TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * s_ + rng.uniform(-10.0, 10.0)
        gr, gphi, gh = gal()
        dust.append((rr * math.cos(phi), yy_, rr * math.sin(phi), gr, gphi, gh,
                     rng.random(), rng.choice((0, 1, 1, 2, 2))))

    # 雪：远层细雪 96 片（归一化坐标，随画布比例自适应）+ 近层散景 10 片
    snow_far = []
    for _ in range(96):
        snow_far.append((rng.uniform(0.0, 1.0), rng.uniform(0.0, 1.0), rng.uniform(15.0, 38.0),
                         rng.uniform(-7.0, 7.0), rng.choice((0, 0, 1, 1, 2)), rng.uniform(0.0, TAU)))
    snow_near = []
    for _ in range(10):
        snow_near.append((rng.uniform(0.0, 1.0), rng.uniform(0.0, 1.0), rng.uniform(20.0, 50.0),
                          rng.uniform(-14.0, 14.0), rng.choice((0, 1, 2)), rng.uniform(0.0, TAU),
                          rng.uniform(0.20, 0.62)))

    # 暖金余烬：48 枚细小火星绕树螺旋上升，到顶渐隐（粒子动势的点睛）
    embers = []
    for _ in range(48):
        embers.append((rng.uniform(0.0, TAU),            # 初始方位角
                       rng.uniform(0.72, 1.26),          # 相对树冠包络的半径倍率
                       rng.random(),                     # 起始高度相位
                       rng.uniform(0.030, 0.075),        # 上升速度（圈/秒）
                       rng.uniform(0.08, 0.30),          # 绕树摆幅
                       rng.random(),                     # 闪烁相位
                       rng.choice((0, 0, 0, 1, 1, 2))))  # 尺寸档

    # 金色螺旋灯带：210 枚香槟金小灯沿树冠 6 圈螺旋垂落（冷暖对撞的点睛之笔）
    garland = []
    G_N = 210
    for i in range(G_N):
        s_ = (i + 0.5) / G_N
        phi = 0.6 + s_ * 6.0 * TAU
        rr = (8.0 + R_BOT * (s_ ** 1.12)) * 1.035 + 2.0 * math.sin(phi * 3.0 + 0.7)
        yy_ = TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * s_ + 4.0 * math.sin(phi * 2.0 + 1.3)
        gr, gphi, gh = gal()
        garland.append((rr * math.cos(phi), yy_, rr * math.sin(phi),
                        gr, gphi, gh, rng.random(), rng.choice((0, 0, 1, 1, 1, 2))))

    # 枝头碎钻：48 枚针尖钻石反光，短促爆闪（与常亮的冷星点错开节奏）
    glints = []
    for (x, y, z) in tips[128:176]:
        gr, gphi, gh = gal()
        glints.append((x, y, z, gr, gphi, gh, rng.random(), rng.choice((0, 1, 1, 1, 2))))

    # 星野漫屏「光圈星尘 + 金屑」：连续 NumPy 数组，供每帧零分配向量化投影。
    # 三层景深（近景 14 颗大虚焦光斑 / 中景 86 颗柔光球 / 远景 280 颗微尘）+ 76 枚金屑星芒，
    # 尺寸与亮度预分层（sz / ti），随 bs 从树心飞散铺满全屏，构图如夜间摄影的散景。
    # 配色分工：光斑以冷白/雾青/雾紫的透光色为主（深蓝夜空上不发灰），
    # 香槟金主要交给锐利的金屑与少量光斑，像夜空里飞散的碎金。
    _orng = np.random.default_rng(20261224)
    N_NEAR, N_MID, N_FAR, N_MOTE = 14, 86, 280, 76
    N_ORB = N_NEAR + N_MID + N_FAR
    N_SEA = N_ORB + N_MOTE
    _th = _orng.uniform(0.0, TAU, N_SEA)
    _rr = np.empty(N_SEA, np.float32)
    _rr[:N_NEAR] = np.sqrt(_orng.uniform(0.20, 1.0, N_NEAR))
    _rr[N_NEAR:] = _orng.uniform(0.0, 1.0, N_SEA - N_NEAR) ** 0.55
    _bx = np.cos(_th) * _rr * 640.0 + _orng.normal(0.0, 42.0, N_SEA) + GAL_CX
    _by = np.sin(_th) * _rr * 385.0 + _orng.normal(0.0, 26.0, N_SEA) + 18.0
    _bz = _orng.uniform(-250.0, 240.0, N_SEA)
    # 8 色槽：0奶白 1香槟金 2蜜桃杏 3主题主饰 4雾青 5雾紫 6冷星 7暗玫瑰
    _slot = np.empty(N_SEA, dtype=np.int32)
    _slot[:N_ORB] = _orng.choice(8, N_ORB, p=(0.42, 0.07, 0.04, 0.06, 0.16, 0.10, 0.13, 0.02))
    _slot[N_ORB:] = _orng.choice(8, N_MOTE, p=(0.14, 0.40, 0.14, 0.04, 0.04, 0.03, 0.11, 0.10))
    _slot[_slot == 7] = 2          # 暗玫瑰叠在夜空上偏褐，并入蜜桃杏
    _slot[:N_NEAR] = np.array((0, 1, 2, 6), np.int32)[_orng.choice(4, N_NEAR, p=(0.42, 0.20, 0.14, 0.24))]
    _is_chip = np.zeros(N_SEA, dtype=np.int32)
    _is_chip[N_ORB:] = 1
    # 光圈形状（圆/六边/猫眼）：圆为主，六边与猫眼少量点缀（真实镜头光圈叶片与边缘彗差）
    _shp = _orng.choice(3, N_SEA, p=(0.56, 0.26, 0.18)).astype(np.int8)
    # 预分层尺寸 index（0..3 -> rb 5/8/12/17）：近 3 / 中 1~2 / 远 0~1 / 金屑 0~2
    _sz = np.empty(N_SEA, np.float32)
    _sz[:N_NEAR] = 3.0
    _sz[N_NEAR:N_NEAR + N_MID] = _orng.choice((1.0, 2.0), N_MID, p=(0.62, 0.38))
    _sz[N_NEAR + N_MID:N_ORB] = _orng.choice((0.0, 1.0), N_FAR, p=(0.68, 0.32))
    _sz[N_ORB:] = _orng.choice((0.0, 1.0, 2.0), N_MOTE, p=(0.42, 0.42, 0.16))
    # 预分层基础亮度档（0..2）：整体压暗一档，靠呼吸闪烁偶尔跳亮，避免满屏死白
    _ti = np.zeros(N_SEA, dtype=np.int8)
    _ti[:N_NEAR] = _orng.choice((0, 1), N_NEAR, p=(0.72, 0.28))
    _ti[N_NEAR:N_NEAR + N_MID] = _orng.choice((0, 1), N_MID, p=(0.66, 0.34))
    _ph = _orng.uniform(0.0, TAU, N_SEA).astype(np.float32)
    _spd = _orng.uniform(0.55, 1.55, N_SEA).astype(np.float32)
    _dr = _orng.uniform(4.0, 16.0, N_SEA).astype(np.float32)
    _s0 = _orng.uniform(0.08, 0.96, N_SEA)
    _p0 = _orng.uniform(0.0, TAU, N_SEA)
    _r0 = (8.0 + R_BOT * (_s0 ** 1.12)) * _orng.uniform(0.25, 0.95, N_SEA)
    orb_sea = {
        "x0": (_r0 * np.cos(_p0)).astype(np.float32),
        "y0": (TREE_TOP_Y + (TREE_BOT_Y - TREE_TOP_Y) * _s0).astype(np.float32),
        "z0": (_r0 * np.sin(_p0)).astype(np.float32),
        "bx": _bx.astype(np.float32), "by": _by.astype(np.float32), "bz": _bz.astype(np.float32),
        "slot": _slot, "chip": _is_chip, "sz": _sz, "ti": _ti, "sh": _shp,
        "ph": _ph, "spd": _spd, "dr": _dr,
    }

    return {"fir": pts, "bulbs": bulbs, "sparks": sparks, "orn": orn, "photos": photos,
            "dust": dust, "embers": embers, "garland": garland, "glints": glints,
            "snow_far": snow_far, "snow_near": snow_near, "orb_sea": orb_sea}


# ---------------------------------------------------------------------------
# 应用主类
# ---------------------------------------------------------------------------
class TreeApp:
    def __init__(self, selftest=False, fullscreen=True, vsync=True):
        global WIDTH, HEIGHT
        self.selftest = selftest
        # 只初始化真正用到的模块（display + font）：完整 pygame.init() 会顺带拉起 mixer/joystick 等，
        # 实测多花 ~0.6s；启动不再加载摄像头后，冷启动可压到 1 秒内。
        pygame.display.init()
        pygame.font.init()

        # ---- 全屏：逻辑画布固定高 750，宽按桌面宽高比自适应，SDL 等比放大铺满。
        #      直接把显示面当画布画（SCALED 模式下 SDL 内部已备好软件回退缓冲并在 flip 时
        #      用 GPU 纹理缩放上屏），省掉"每帧再整屏拷一次 3MB 内存"的离屏拷贝。
        #      vsync=1 让 flip() 对齐显示器真实刷新率（约 59Hz），消除 tick(60) 的拍频掉帧。 ----
        self.fullscreen = bool(fullscreen and not selftest)
        self._vsync_on = False
        want_vsync = bool(vsync) and not selftest
        if self.fullscreen:
            HEIGHT = 750
            WIDTH = 1000
            try:
                dw, dh = pygame.display.get_desktop_sizes()[0]
                if dw > 0 and dh > 0:
                    WIDTH = max(1000, min(1920, int(round(750.0 * dw / float(dh)))))
            except Exception:
                pass
            if want_vsync:
                try:
                    self._display = pygame.display.set_mode(
                        (WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED, vsync=1)
                    self._vsync_on = True
                except Exception:
                    self._display = pygame.display.set_mode(
                        (WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
            else:
                self._display = pygame.display.set_mode(
                    (WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
            self.screen = self._display
            try:
                pygame.mouse.set_visible(False)
            except Exception:
                pass
        else:
            # 窗口模式（flags=0）不建 renderer，实测 vsync=1 会被静默忽略（帧间隔仍 0.3ms），
            # 所以这里不传 vsync，帧节奏仍由 tick(FPS) 负责。
            self._display = pygame.display.set_mode((WIDTH, HEIGHT), 0)
            self.screen = self._display
        self._cursor_visible = self.fullscreen is False
        pygame.display.set_caption("光杉 · LUMIÈRE  |  ESC 退出")
        self.clock = pygame.time.Clock()

        self._pump_boot()

        # 照片解码/缩放以 C 与 IO 为主（pygame 内部释放 GIL），放后台线程与 build_scene
        # 的纯 Python 建模并行；8 张 1200×1800 时初始化省约 0.35s，首帧更早亮起。
        _photo_box = {}

        def _load_photos_bg():
            try:
                _photo_box["data"] = load_photos()
            except Exception as _e:
                _photo_box["error"] = _e

        _photo_th = threading.Thread(target=_load_photos_bg, name="photo-load", daemon=True)
        _photo_th.start()

        self.pal_idx = 0
        self.pal = PALETTES[0]

        # ---- 模型与装饰（先建，配色烘焙依赖点云色阶）----
        # 槽位数按照片文件数预估（个别文件加载失败只会多出一个循环位，不影响渲染）
        _n_img = 0
        try:
            _exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
            _n_img = sum(1 for _nm in os.listdir(PHOTO_DIR) if _nm.lower().endswith(_exts))
        except Exception:
            pass
        self.scene = build_scene(max(8, _n_img))
        _photo_th.join(timeout=8.0)
        if "data" in _photo_box:
            self.photos, self.photo_big = _photo_box["data"]
        else:
            self.photos, self.photo_big = load_photos()
        if not self.photos:
            print("[照片] %s/ 里没有图片，右键放大照片将无效果。可运行 --make-samples 生成示例。" % PHOTO_DIR)
        self._fir = self.scene["fir"]
        self.particles = (len(self._fir["x"]) + len(self.scene["bulbs"]) + len(self.scene["orn"])
                          + len(self.scene["sparks"]) + len(self.scene["garland"])
                          + len(self.scene["glints"]))

        # ---- 表面缓存（必须在首次烘焙配色前建好：相框模板会用到圆角蒙版）----
        self.med_cache = {}
        self.big_med_cache = {}                # (配色编号, 照片编号) → 固定尺寸放大卡片
        self._mask_cache = {}
        self._big_glass_cache = None
        self._photo_tpl_cache = {}             # 配色编号 → 大相框金框底层（启动时一次装裱完）
        self._star_cache = {}                  # 配色编号 → 主星四档星芒（启动时一次画完）
        self._zoom_R = int(HEIGHT * 0.268)     # 凝视大相片固定半高（上下留呼吸空间）
        self._cap_cache = {}
        self._font_cache = {}                  # 字体对象只建一次（新建字体 ≈2ms/个）
        self._tracked_cache = {}               # 逐字排版结果缓存（HUD 状态切换时零重建）

        # ---- 资源烘焙：第 1 套同步，其余后台线程纯 NumPy 算数组 → 主线程分帧转 Surface ----
        self.pal_assets = [None] * len(PALETTES)
        self._bg_arrays = {}
        self._bg_part = {}
        self._bg_lock = threading.Lock()
        self._bg_thread = None
        self._bg_started = False
        # 放大卡片逐帧预烘焙队列（第 1 套在启动时同步烘焙，其余配色见 _pump_zoom_cards）
        self._zc_todo = list(range(1, len(PALETTES)))
        self._zc_gen = None
        self._zc_gen_key = None

        self._pump_boot()
        self._bg_arrays[0] = self._palette_arrays(0)
        self._ensure_palette_ready(0)

        # 启动屏期间一次性把四套金框底版与主星芒画好（最重的两件不再留给后台，杜绝运行中整帧卡顿）
        for _pi in range(1, len(PALETTES)):
            self._pump_boot()
            if _pi not in self._photo_tpl_cache:
                self._photo_tpl_cache[_pi] = self._make_photo_template(PALETTES[_pi])
            if _pi not in self._star_cache:
                self._star_cache[_pi] = self._make_star_set(_pi)

        self._pump_boot()
        self._make_overlay_assets()
        self.title_art = self._make_title_art()
        self._warm_hud_cache()

        # 放大卡片 + 题注全部就绪：此后切换照片只剩一次 blit
        self._prebake_zoom_cards(0)
        for _pi in range(len(self.photos)):
            self._zoom_caption(_pi)

        self._rgb = self.pal_assets[0]["rgb"]
        self._bloom = None
        self._bloom_tick = 0
        self._bloom_fast = 0                 # 切配色后 8 帧加速换血（每帧推进），稳态 16 帧一轮
        self._bloom_phase = 0
        self._bl_tmp = {}                     # 分帧重建泛光的中间产物（每帧一步，见 _pump_bloom_step）
        self._pace_next = None               # 非 vsync 帧节奏的下一帧截止时刻（perf_counter 秒）

        # ---- 动画状态 ----
        self.angle_y = 0.0
        self.auto_rotate = IDLE_ROT_SPEED
        self.target_scatter = 0.0
        self.current_scatter = 0.0
        # 全屏扩散（第二阶段）：散开到位稳住 BURST_HOLD_SEC 后自动铺满屏幕
        self.target_burst = 0.0
        self.current_burst = 0.0
        self._burst_hold = 0.0
        # B 键「一键爆发」：锁定散开+扩散（跳过 BURST_HOLD_SEC 等待），再按一次解除
        self._burst_lock = False
        # H 键「纯净截图」：在 HUD 绘制前抓一帧不含文字的画面
        self._shot_pending = False
        self._shot_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screens")
        self.is_pinching = False
        self.zoomed_idx = None
        self.zoom_progress = 0.0
        self._zoom_held = False          # 本次凝视是否已锁定照片
        self._zoom_prev_idx = None       # 换片过渡中的上一张（None 表示无过渡）
        self._zoom_anim_t0 = -9.0        # 换片过渡起始时刻
        self._zoom_dir = 1               # +1 下一张（新卡自右推入）/ -1 上一张
        self._zoom_sw_anchor = 0.5       # 换片滑动的锚点（手/鼠标横向位置）
        self._zoom_sw_armed = True       # 滑回锚点附近后才允许下一次滑动换片
        self._zoom_sw_t = -9.0           # 上次换片时刻（静止 0.65s 后自动重设锚点，方便连续单向滑）

        # ---- 鼠标 / 键盘 / 巡航 / HUD ----
        self.mouse_x = 0.5
        self.mouse_y = 0.5
        self._prev_mouse_x = 0.5
        self.mouse_scatter = False
        self.mouse_pinch = False
        self.last_mouse_ts = -999.0
        self.is_auto_cruise = True
        self.input_mode = "自动巡航"
        self.show_hud = True
        self.hud_alpha = 220.0
        self._hud_cache_key = None
        self._hud_cache_surf = None
        self.toast_until = 0.0
        self._toast_surf = None
        # ---- 切配色零尖峰 + 极光拂幕（方案 7）----
        self._pending_pal = None          # 后台尚未烘焙完的配色：挂起，不阻塞主线程
        self._skip_pumps_once = False     # 切配色那一帧让路，不跑后台泵
        self._toast_cache = {}            # 按配色缓存提示条，避免切配色时现画玻璃面板
        self._toast_warm_done = False
        self._pal_wipe_active = False     # 极光拂幕：只叠一道扫过的柔光带，不再快照旧画面（不劈新 HUD）
        self._pal_wipe_t0 = -9.0
        self._pal_wipe_ribbon = None
        self._wipe_prof = None
        self._bloom_tint = (272, 256, 220)   # 256 定点泛光色偏，按配色刷新
        self._last_dt = 1.0 / 60.0

        # ---- 摄像头 & 手势（后台线程；首帧上屏后才异步启动，不拖慢打开速度）----
        self.cam = None
        self.cam_enabled = False
        self._cam_kicked = False
        self._gesture_announced = False
        self.last_stamp = 0.0
        self.last_lm = None
        self.last_frame_size = (640, 480)
        self.last_hand_ts = -999.0
        self.pinch_raw_px = 0.0
        self.pinch_norm_raw = 0.55
        self.pinch_ema = 0.55
        self.spread_norm_raw = 1.25
        self.spread_ema = 1.25
        self.palm_ref_px = 80.0
        self.hand_x_raw = 0.5
        self.hand_x_ema = 0.5
        self._ema_seeded = False
        self._pinch_state = False
        self._pinch_cnt = 0
        self._scatter_state = False
        self._scatter_cnt = 0
        self._rot_target = IDLE_ROT_SPEED

        self._start_bg_baker()
        self._sync_palette_tints(PALETTES[0])     # 灯带/泛光色温与首套配色对齐
        self._pump_boot()
        # 启动期建好的数万常驻对象（光针/精灵/缓存）移入永久代，不再被 Gen2 GC 反复扫描：
        # 消除长时间运行后偶发的整帧 GC 停顿（之后新建对象照常受 GC 管理，循环引用照常回收）
        try:
            gc.collect()
            gc.freeze()
        except Exception:
            pass

    # -- 启动阶段 --------------------------------------------------------
    def _present(self):
        # 画布即显示面（见 __init__）：直接翻转即可，无额外整屏拷贝。
        pygame.display.flip()

    def _pump_boot(self):
        """启动过渡：只铺一层夜空底色（不显示任何加载文字），顺便把中间帧刷上屏。"""
        try:
            self.screen.fill(PALETTES[0]["sky"]["top"])
            self._present()
        except Exception:
            pass

    # -- 资源烘焙 ---------------------------------------------------------
    def _palette_arrays(self, i):
        """纯 NumPy 计算第 i 套配色的全部像素数组（可在后台线程执行）。

        树脚三档体积光（cores）原本每帧在底图之上再叠一次全屏加色 blit；这里直接把
        bg + cores[lv] 预合成成三张 bg_levels（与 BLEND_RGB_ADD 同为 255 饱和加法，
        逐像素等价），render() 每帧只剩一次底图 blit。
        """
        pal = PALETTES[i]
        bg = _cached_background(pal)
        cores = [make_core_glow(pal, lv, as_array=True) for lv in CORE_LEVELS]
        W, H = bg.shape[0], bg.shape[1]
        bg_levels = []
        for cg in cores:
            cw, ch = cg.shape[0], cg.shape[1]
            ox = (W - cw) >> 1
            oy = int(CY - 34 - ch * 0.5)
            sx0, sy0 = max(0, ox), max(0, oy)
            sx1, sy1 = min(W, ox + cw), min(H, oy + ch)
            cx0, cy0 = sx0 - ox, sy0 - oy
            comp = bg.astype(np.uint16)
            comp[sx0:sx1, sy0:sy1] += cg[cx0:cx0 + (sx1 - sx0), cy0:cy0 + (sy1 - sy0)]
            np.minimum(comp, 255, out=comp)
            bg_levels.append(np.ascontiguousarray(comp.astype(np.uint8)))
        # 注：原始夜空底图 Surface 不再单独转换保存（render 只用 bg_levels 三档）；
        # 旧版每套配色白占一张 1333×750 面（四套约 12MB），已去掉。
        return {
            "bg_levels": bg_levels,
            "rgb": ramp_rgb(self._fir["c"], pal["pine"]),
        }

    def _make_star_set(self, i):
        """第 i 套配色的主星四档增益星芒（约 30ms，仅在启动屏阶段执行）。"""
        st = PALETTES[i]["star"]
        return tuple(make_star_sprite(92, g, st["core"], st["ray"]).convert()
                     for g in (0.82, 0.94, 1.06, 1.20))

    def _extras_steps(self, i):
        """主线程精细资源的分步构建器：每 yield 一小件（灯珠/挂饰/光晕/星芒…），
        后台烘焙时主循环按帧预算逐个推进，避免把上百毫秒的整批创建压进一帧。"""
        pal = PALETTES[i]
        st = pal["star"]
        hot = (255, 250, 240)

        def dim(base_surf, factors):
            out = {}
            for ti, f in enumerate(factors):
                fi = max(0, min(255, int(round(255.0 * f))))
                s = base_surf.copy()
                if fi < 255:
                    s.fill((fi, fi, fi), special_flags=pygame.BLEND_RGB_MULT)
                out[ti] = s
            return out

        # 灯珠：4 档尺寸 × 5 档明灭（先全亮烘焙，再整体压暗出 5 档）
        bulb = {}
        for rb in BULB_RBINS:
            tiers = dim(make_bulb_sprite(rb, pal["warm"]).convert(), (0.26, 0.46, 0.68, 0.88, 1.06))
            for ti, s in tiers.items():
                bulb[(ti, rb)] = s
        yield "bulb", bulb
        # 冷星点：4 档尺寸 × 5 档明灭
        spark = {}
        for rb in SPARK_RBINS:
            tiers = dim(make_spark_sprite(rb, pal["spark"]).convert(), (0.24, 0.44, 0.66, 0.88, 1.08))
            for ti, s in tiers.items():
                spark[(ti, rb)] = s
        yield "spark", spark
        # 玻璃挂饰：4 基色 × 4 尺寸（每个基色一步，约 3ms）
        glass = []
        for slot in range(4):
            row = {}
            base = pal["orn"][slot]
            for gs in GLASS_SIZES:
                row[gs] = make_glass_bauble(gs, base, pal["orn_rim"], hot).convert_alpha()
            glass.append(row)
            yield "glass", tuple(glass)
        # 挂饰光晕：4 基色 × 4 档尺寸 × 3 档（每个基色一步）
        halo = {}
        for slot in range(4):
            col = pal["orn"][slot]
            for rb in HALO_RBINS:
                tiers = dim(make_halo_sprite(rb, col).convert(), (0.42, 0.72, 1.0))
                for ti, s in tiers.items():
                    halo[(slot, ti, rb)] = s
            yield "halo", halo
        # 浮尘：冷色 3 档尺寸 × 4 档
        dust = {}
        dcol = tuple(min(255.0, pal["spark"][k] * 0.55 + 110.0) for k in range(3))
        for rb in SNOW_RBINS:
            tiers = dim(make_spark_sprite(rb, dcol).convert(), (0.30, 0.50, 0.74, 0.96))
            for ti, s in tiers.items():
                dust[(ti, rb)] = s
        # 近景散景雪片：3 档尺寸 × 2 档浓淡
        bokeh = []
        bcol = tuple(min(255.0, c * 0.80 + 40.0) for c in pal["sky"]["star"])
        for bs in BOKEH_SIZES:
            rb = max(8, int(round(bs * 0.5)))
            spr = make_bokeh_sprite(rb, bcol).convert()
            bokeh.append(dim(spr, (0.55, 1.0)))
        yield "dust", dust
        yield "bokeh", bokeh
        # 拉丝（3 档缩放）
        flare0 = make_flare_sprite(620, 44, st["ray"])
        flares = [pygame.transform.smoothscale(
            flare0, (int(620 * k) // 2 * 2, int(44 * k) // 2 * 2)).convert()
            for k in (0.88, 1.0, 1.14)]
        yield "flare", flares
        # 星环 + 挂线色
        yield "ring", make_ring_sprite(st["ring"]).convert()
        yield "thread", tuple(int(c * 0.50 + 46) for c in pal["orn_rim"])
        # 枝头碎钻：2 档尺寸 × 4 档爆闪亮度
        gcol = tuple(min(255.0, pal["spark"][k] * 0.66 + pal["orn_rim"][k] * 0.34) for k in range(3))
        glint = {}
        for rb in (5, 8):
            tiers = dim(make_glint_sprite(rb, gcol).convert(), (0.18, 0.40, 0.68, 1.0))
            for ti, s in tiers.items():
                glint[(ti, rb)] = s
        yield "glint", glint
        sk_ = pal["sky"]
        _aur_b = tuple(min(255, int(v * 240.0 / max(1, max(sk_["aurora"])))) for v in sk_["aurora"])
        _aur2_b = tuple(min(255, int(v * 220.0 / max(1, max(sk_["aurora2"])))) for v in sk_["aurora2"])

        # 星野漫屏「光圈星尘 + 金屑」色表（克制：香槟金 / 奶白为主，主题色只作点缀）
        def _satc(col, k, gain=1.0, add=0.0):
            """绕亮度轴提高饱和度：深色夜空上叠加时，低饱和暖色会被蓝底"中和"成灰褐，
            提纯后的色彩叠加才读作彩色光。"""
            l_ = 0.30 * col[0] + 0.59 * col[1] + 0.11 * col[2]
            return tuple(int(max(0, min(255, (l_ + (c - l_) * k) * gain + add))) for c in col)

        _sea_cols = (
            _satc(st["core"], 1.0),                                   # 奶白（少量点缀）
            _satc(pal["warm"], 1.55, 0.98),                           # 香槟金
            _satc(tuple(pal["warm"][k] * 0.55 + pal["orn"][0][k] * 0.45 for k in range(3)), 1.50, 0.98),  # 琥珀蜜桃
            _satc(pal["orn"][0], 1.22, 1.0),                          # 主题主饰
            _satc(_aur_b, 1.20, 0.86),                                # 极光青
            _satc(_aur2_b, 1.18, 0.86),                               # 极光紫
            _satc(pal["spark"], 1.20, 0.94),                          # 冷星
            _satc(pal["orn"][1], 1.18, 0.96, 6.0),                    # 玫瑰
        )
        # 光圈 LUT：索引 = slot * 36 + shape * 12 + sz * 3 + ti（shape：0圆/1六边/2猫眼）；
        # 2× 超采样后缩回目标尺寸（预烘焙一次）：边缘/六边形转角自带抗锯齿，叠加更细腻
        orb_lut = []
        for _col in _sea_cols:
            for _shp in range(3):
                for rb in (5, 8, 12, 17):
                    _hi = make_bokeh_orb_sprite(rb * 2, _col, _shp)
                    _hi = pygame.transform.smoothscale(_hi, ((rb * 2 + 2) * 2, (rb * 2 + 2) * 2))
                    _lo = pygame.transform.smoothscale(_hi, (rb * 2 + 2, rb * 2 + 2)).convert()
                    _tiers = dim(_lo, (0.50, 0.76, 1.0))
                    for ti in range(3):
                        s_ = _tiers[ti]
                        orb_lut.append((s_, s_.get_width() >> 1, s_.get_height() >> 1))
        yield "orb_lut", tuple(orb_lut)
        # 金屑 LUT：索引 = slot * 6 + sz * 2 + ti，sz ∈ {0..2} -> rb (3, 5, 7)
        chip_lut = []
        for si_, _col in enumerate(_sea_cols):
            for rb in (3, 5, 7):
                _tiers = dim(make_chip_sprite(rb, _col, angle=0.30 + si_ * 0.29).convert(), (0.46, 0.88))
                for ti in range(2):
                    s_ = _tiers[ti]
                    chip_lut.append((s_, s_.get_width() >> 1, s_.get_height() >> 1))
        yield "chip_lut", tuple(chip_lut)
        # 树脚暖金光环：3 档呼吸（地面光池，克制的一层暖光，不压过树身）
        gbase = pygame.transform.smoothscale(
            make_ground_halo(280, 64, pal["warm"]).convert(), (420, 96))
        yield "ground_halo", dim(gbase, (0.15, 0.26, 0.38))
        # 中心横宽暖金光云（3 档，取代正圆白核）：奶白中心 + 香槟蜜桃金中圈
        _c_core = tuple(int(st["core"][k] * 0.55 + pal["warm"][k] * 0.45) for k in range(3))
        _c_mid = tuple(int(pal["warm"][k] * 0.60 + pal["orn"][0][k] * 0.40) for k in range(3))
        yield "core_glow", tuple((d, _make_core_glow(d, _c_core, _c_mid).convert())
                                 for d in (440, 600, 760))
        # photo glow for floating burst photos
        _pgc = tuple(min(255, int(pal["warm"][k] * 0.80 + pal["orn_rim"][k] * 0.20)) for k in range(3))
        yield "photo_glow", _make_photo_glow(_pgc).convert()
        # 星野漫屏底部宽幅橙金地平光（3 档，横跨湖面，随扩散进度选档）
        wcol = tuple(int(pal["warm"][k] * 0.55 + pal["orn"][0][k] * 0.45) for k in range(3))
        yield "burst_warm", tuple((d, _make_warm_glow(d, wcol, 0.40).convert())
                                  for d in (820, 1080, 1320))
        # 湖面光涟漪：8 档尺寸连续扩散（原 3 档尺寸硬跳，圈边有可见跳变）；
        # 每档按生命周期中点 sin(πu) 预烘焙亮度，u→0/1 两端自然隐没
        ripple = []
        rcol = tuple(min(255.0, pal["orn_rim"][k] * 0.55 + pal["warm"][k] * 0.45) for k in range(3))
        for _k in range(8):
            _u = (_k + 0.5) / 8.0
            _rw = int(round(280 + 260 * _u))
            _rh = int(round(_rw * 0.2))
            _s = pygame.transform.smoothscale(
                make_ripple_sprite(_rw // 2, _rh // 2, rcol).convert(), (_rw, _rh))
            _f = int(round(255 * 0.42 * math.sin(math.pi * _u)))
            _s.fill((_f, _f, _f), special_flags=pygame.BLEND_RGB_MULT)
            ripple.append(_s)
        yield "ripple", tuple(ripple)
        # 流星：左右两个方向 × 3 档亮度
        mcol = tuple(min(255.0, c * 0.72 + 70.0) for c in st["ray"])
        met_r, met_l = make_meteor_pair(118, mcol)
        meteor = {}
        for ti, s in dim(met_r.convert(), (0.34, 0.66, 1.0)).items():
            meteor[(0, ti)] = s
        for ti, s in dim(met_l.convert(), (0.34, 0.66, 1.0)).items():
            meteor[(1, ti)] = s
        yield "meteor", meteor
        # 星顶光瀑：自顶星散开的体积光柱，3 档呼吸（半分辨率生成后平滑放大）
        rcol2 = tuple(min(255.0, st["ray"][k] * 0.58 + st["core"][k] * 0.42) for k in range(3))
        rays0 = pygame.transform.smoothscale(
            make_ray_sprite(180, 118, rcol2).convert(), (720, 470))
        yield "rays", dim(rays0, (0.20, 0.34, 0.50))
        # 主星：四档增益星芒（启动时已为四套配色画好，这里只取缓存）
        stars = self._star_cache.get(i)
        if stars is None:
            stars = self._make_star_set(i)
            self._star_cache[i] = stars
        yield "star", stars
        # 大相框底版（启动时已为四套配色装裱好，这里只取缓存）
        tpl = self._photo_tpl_cache.get(i)
        if tpl is None:
            tpl = self._make_photo_template(pal)
            self._photo_tpl_cache[i] = tpl
        yield "photo_tpl", tpl

    def _build_extras(self, i):
        """主线程同步构建整批精细资源（首套配色 / 兜底路径）。"""
        out = {}
        for k, v in self._extras_steps(i):
            out[k] = v
        return out

    def _start_bg_baker(self):
        if self._bg_started:
            return
        self._bg_started = True
        self._bg_thread = threading.Thread(target=self._bg_bake, daemon=True)
        self._bg_thread.start()

    def _bg_bake(self):
        _set_thread_below_normal()
        for i in range(1, len(PALETTES)):
            if not self._bg_started:
                return
            try:
                item = self._palette_arrays(i)
            except Exception as e:
                print("[配色] 后台烘焙第 %d 套失败：%s" % (i + 1, e))
                continue
            with self._bg_lock:
                self._bg_arrays[i] = item

    def _pump_bg_bakes(self, budget_ms=1.2):
        """逐帧推进后台配色：每一步只做一个小件，超出帧预算立即让出主线程。

        若有挂起的配色（切配色时该套还没烘焙完），把它排到队首优先推进，
        就绪后由 run() 自动切入——主线程全程不阻塞。
        """
        deadline = time.perf_counter() + budget_ms / 1000.0
        order = list(range(1, len(PALETTES)))
        pend = getattr(self, "_pending_pal", None)
        if pend is not None and pend in order:
            order.remove(pend)
            order.insert(0, pend)
        for i in order:
            if self.pal_assets[i] is not None:
                continue
            with self._bg_lock:
                arr = self._bg_arrays.get(i)
            if arr is None:
                continue
            part = self._bg_part.setdefault(i, {})
            levels = part.setdefault("bg_levels", [])
            if len(levels) < len(arr["bg_levels"]):
                # 三档"底图+体积光"预合成图逐帧各转一张（原先一次转三张会压出 ~10ms 的尖峰）
                levels.append(pygame.surfarray.make_surface(arr["bg_levels"][len(levels)]).convert())
                if time.perf_counter() >= deadline:
                    return
            gen = part.get("gen")
            if gen is None:
                gen = self._extras_steps(i)
                part["gen"] = gen
            while True:
                try:
                    k, v = next(gen)
                except StopIteration:
                    rgb = (np.ascontiguousarray(arr["rgb"][0]), np.ascontiguousarray(arr["rgb"][1]),
                           np.ascontiguousarray(arr["rgb"][2]))
                    extras = {ek: ev for ek, ev in part.items()
                              if ek not in ("bg_levels", "gen")}
                    self.pal_assets[i] = {"bg_levels": part["bg_levels"],
                                          "rgb": rgb, "extras": extras}
                    self._bg_part.pop(i, None)
                    break
                part[k] = v
                if time.perf_counter() >= deadline:
                    return
            if time.perf_counter() >= deadline:
                return

    def _ensure_palette_ready(self, i):
        pa = self.pal_assets[i]
        if pa is not None:
            return pa
        with self._bg_lock:
            arr = self._bg_arrays.get(i)
        if arr is None:
            arr = self._palette_arrays(i)
            with self._bg_lock:
                self._bg_arrays[i] = arr
        part = self._bg_part.pop(i, None) or {}
        levels = part.get("bg_levels")
        if levels is None or len(levels) < len(arr["bg_levels"]):
            levels = [pygame.surfarray.make_surface(c).convert() for c in arr["bg_levels"]]
        rgb = (np.ascontiguousarray(arr["rgb"][0]), np.ascontiguousarray(arr["rgb"][1]),
               np.ascontiguousarray(arr["rgb"][2]))
        extras = self._build_extras(i)
        pa = {"bg_levels": levels, "rgb": rgb, "extras": extras}
        self.pal_assets[i] = pa
        return pa

    # -- 字体与静态美术 ---------------------------------------------------
    def _font_face(self, size, *files, fallback=()):
        """优先按字体文件名直接加载（可控、不依赖字体缓存），失败再按族名查找。"""
        fdir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fn in files:
            p = os.path.join(fdir, fn)
            if os.path.isfile(p):
                try:
                    return pygame.font.Font(p, size)
                except Exception:
                    pass
        for name in fallback:
            try:
                p = pygame.font.match_font(name)
                if p:
                    return pygame.font.Font(p, size)
            except Exception:
                pass
        return None

    def _ui_font(self, size):
        """拉丁小标用细体无衬线（仅用于纯英文/数字）；同参数返回同一对象。"""
        cache = self.__dict__.setdefault("_font_cache", {})
        key = ("ui", size, False, False)
        f = cache.get(key)
        if f is None:
            f = self._font_face(size, "segoeuisl.ttf", "segoeuil.ttf", "corbell.ttf",
                                fallback=("Segoe UI Semilight", "Segoe UI", "Arial"))
            f = f or pygame.font.Font(None, size)
            cache[key] = f
        return f

    def _cn_font(self, size, bold=False, light=False):
        """含中文的界面文字必须走中文字体，否则渲染成方块；light 用细体更透气。"""
        cache = self.__dict__.setdefault("_font_cache", {})
        key = ("cn", size, bool(bold), bool(light))
        f = cache.get(key)
        if f is None:
            if light:
                f = self._font_face(size, "msyhl.ttc", "Dengl.ttf",
                                    fallback=("Microsoft YaHei Light", "DengXian", "Microsoft YaHei"))
            else:
                f = self._font_face(size, "msyhbd.ttc" if bold else "msyh.ttc",
                                    "Dengb.ttf" if bold else "Deng.ttf",
                                    fallback=("Microsoft YaHei", "DengXian", "SimHei", "SimSun"))
            f = f or pygame.font.SysFont("microsoftyahei", size, bold=bold)
            cache[key] = f
        return f

    def _display_font(self, size):
        cache = self.__dict__.setdefault("_font_cache", {})
        key = ("display", size, False, False)
        f = cache.get(key)
        if f is None:
            f = self._font_face(size, "BASKVILL.TTF", "pala.ttf", "GARA.TTF",
                                fallback=("Baskerville Old Face", "Perpetua", "Goudy Old Style", "Georgia"))
            f = f or pygame.font.SysFont("georgia", size)
            cache[key] = f
        return f

    def _tracked(self, font, text, col, tracking=0.0):
        """逐字排版：给大写小标和中文小字加一点字距，立刻从“默认排字”变成编辑级排版。
        结果按 (字体对象, 文本, 颜色, 字距) 缓存：HUD 状态切换时不再逐字重渲（原来一次 ~11ms）。"""
        if tracking <= 0.01:
            return font.render(text, True, col)
        cache = self.__dict__.setdefault("_tracked_cache", {})
        key = (id(font), text, col, tracking)
        cached = cache.get(key)
        if cached is not None:
            return cached
        sp = max(2, int(round(font.size(" ")[0] * 0.85)))
        items = []
        width = 0.0
        for ch in text:
            if ch == " ":
                items.append((None, sp))
                width += sp + tracking
            else:
                g = font.render(ch, True, col)
                gw = g.get_width()
                items.append((g, gw))
                width += gw + tracking
        out = pygame.Surface((max(1, int(round(width - tracking))), font.get_height()), pygame.SRCALPHA)
        x = 0.0
        for g, gw in items:
            if g is not None:
                out.blit(g, (int(round(x)), 0))
            x += gw + tracking
        if len(cache) > 512:
            cache.clear()
        cache[key] = out
        return out

    def _grad_text(self, font, text, top, bot, tracking=0.0):
        """纵向渐变文字（象牙白 → 香槟金），衬线大字用。"""
        mask = self._tracked(font, text, (255, 255, 255), tracking)
        w, h = mask.get_size()
        grad = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            t = y / float(max(1, h - 1))
            grad.fill((int(top[0] + (bot[0] - top[0]) * t),
                       int(top[1] + (bot[1] - top[1]) * t),
                       int(top[2] + (bot[2] - top[2]) * t), 255), (0, y, w, 1))
        out = mask.copy()
        out.blit(grad, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return out

    def _with_shadow(self, surf, blur=5, off=(0, 3), alpha=155, col=(0, 0, 0)):
        """给文字加柔和落影（缩小再放大做模糊），返回 (画布, 内边距)。"""
        w, h = surf.get_size()
        pad = blur * 2 + max(abs(off[0]), abs(off[1])) + 2
        sil = pygame.Surface((w, h), pygame.SRCALPHA)
        sil.fill(col + (255,))
        sil.blit(surf, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        sw, sh = max(1, w // blur), max(1, h // blur)
        bs = pygame.transform.smoothscale(pygame.transform.smoothscale(sil, (sw, sh)), (w, h))
        canvas = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
        bs.set_alpha(alpha)
        canvas.blit(bs, (pad + off[0], pad + off[1]))
        canvas.blit(surf, (pad, pad))
        return canvas, pad

    def _rich_line(self, font, parts, tracking=0.0, gap=0):
        """多段不同颜色的单行文字：[(text, col), ...] 依次排布（用于底部操作提示）。"""
        surfs = [self._tracked(font, text, col, tracking) for text, col in parts if text]
        w = sum(s.get_width() for s in surfs) + gap * max(0, len(surfs) - 1)
        out = pygame.Surface((max(1, w), font.get_height()), pygame.SRCALPHA)
        x = 0
        for s in surfs:
            out.blit(s, (x, 0))
            x += s.get_width() + gap
        return out

    def _hairline(self, width, col=(214, 190, 150), alpha=150, diamond=True):
        """渐隐发丝线：左端一枚小菱形，向右渐隐至透明（仅启动时画一次）。"""
        h = 9
        s = pygame.Surface((max(1, width), h), pygame.SRCALPHA)
        cy = h >> 1
        x0 = 0
        if diamond:
            cx = 4
            pts = [(cx, cy - 3), (cx + 3, cy), (cx, cy + 3), (cx - 3, cy)]
            pygame.draw.polygon(s, col + (min(255, alpha + 70),), pts)
            x0 = 13
        n = max(1, width - x0)
        for x in range(x0, width):
            f = 1.0 - (x - x0) / float(n)
            a = int((f ** 1.4) * alpha)
            if a > 0:
                s.set_at((x, cy), col + (a,))
        return s

    def _glass_panel(self, w, h, radius=16, fill=(5, 7, 15, 168), edge=(132, 122, 100, 52)):
        """深色玻璃底板：圆角 + 细金边 + 顶部中央一段对称渐隐高光。"""
        p = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(p, fill, (0, 0, w, h), border_radius=radius)
        pygame.draw.rect(p, edge, (0, 0, w - 1, h - 1), 1, border_radius=radius)
        inset = 40
        gw = w - inset * 2
        if gw > 24:
            g = pygame.Surface((gw, 1), pygame.SRCALPHA)
            for x in range(gw):
                f = 1.0 - abs((x + 0.5) / float(gw) * 2.0 - 1.0)
                a = int((f ** 1.6) * 78)
                if a > 0:
                    g.set_at((x, 0), (232, 212, 172, a))
            p.blit(g, (inset, 1))
        return p

    def _make_title_art(self):
        """左上编辑级字标：香槟金细体小标 + 菱形发丝线 + 渐变巴斯克维尔衬线大字 + 细体中文副题。"""
        f_eye = self._ui_font(12)
        f_m = self._display_font(70)
        f_c = self._display_font(62)
        f_sub = self._cn_font(14, light=True)

        eye = self._tracked(f_eye, "WINTER SOLSTICE   ·   MMXXVI", (216, 200, 168), 2.4)
        top, bot = (252, 247, 235), (208, 189, 156)
        m_raw = self._grad_text(f_m, "Merry", top, bot)
        ch_raw = self._grad_text(f_c, "Christmas", top, bot)
        m_s, pm = self._with_shadow(m_raw, blur=6, off=(0, 4), alpha=170)
        ch_s, pc = self._with_shadow(ch_raw, blur=6, off=(0, 4), alpha=170)
        sub_raw = self._tracked(f_sub, "圣诞快乐   ·   十二月二十五日", (214, 207, 192), 2.0)
        sub_s, ps = self._with_shadow(sub_raw, blur=4, off=(0, 2), alpha=135)

        ml = 6
        y_eye = 4
        y_rule = y_eye + eye.get_height() - 2
        rule_w = max(eye.get_width(), 246)
        rule = self._hairline(rule_w)
        y_m = y_rule + rule.get_height() + 2
        overlap = 13
        y_ch = y_m + m_raw.get_height() - overlap
        y_sub = y_ch + ch_raw.get_height() + 7

        w = int(max(eye.get_width(), rule_w, m_raw.get_width(), ch_raw.get_width(), sub_raw.get_width())) + ml * 2 + 8
        h = y_sub + sub_raw.get_height() + 8
        art = pygame.Surface((w, h), pygame.SRCALPHA)
        art.blit(eye, (ml + 2, y_eye))
        art.blit(rule, (ml, y_rule))
        art.blit(m_s, (ml - 3 - pm, y_m - pm))
        art.blit(ch_s, (ml + 11 - pc, y_ch - pc))
        art.blit(sub_s, (ml + 3 - ps, y_sub - ps))
        return art

    def _make_overlay_assets(self):
        W, H = WIDTH, HEIGHT
        # 凝视时的整屏压暗层：用纯 RGB 图做乘法混合（约 0.5ms，远快于逐像素 alpha 的 ~4.5ms）
        dim = pygame.Surface((W, H)).convert()
        dim.fill((255, 255, 255))
        self.zoom_dim = dim
        # 照片放大时的柔和落影
        sw, sh = 560, 130
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        nx = (xx - (sw - 1) * 0.5) / (sw * 0.5)
        ny = (yy - (sh - 1) * 0.5) / (sh * 0.5)
        g = np.exp(-((nx / 0.62) ** 2 + (ny / 0.55) ** 2) * 2.2)
        rgba = np.zeros((sh, sw, 4), np.uint8)
        rgba[..., 3] = (g * 150.0).astype(np.uint8)
        self.zoom_shadow = _rgba_surface(rgba).convert_alpha()
        # 光针层缓冲：低分辨率撒点 → tobytes → 零拷贝取面 → 平滑放大。
        # 分辨率随画布宽度自适应：窄画布（1000/1200）用 1/2；宽屏（16:9 全屏约 1333、
        # 21:9 约 1600）降到 1/3——撒点缓冲、np.add.at 与平滑放大一并减负，宽屏全屏仍稳 60fps。
        # _low_k 是低分辨率坐标/屏幕坐标的统一缩放比，投影与倒影衰减常数都按它换算。
        # TREE_LOW_DIV 仅供性能基准脚本覆盖（默认自适应，不改变正式逻辑）
        self._low_div = int(os.environ.get("TREE_LOW_DIV") or (2 if W <= 1200 else 3))
        lw, lh = max(2, W // self._low_div), max(2, H // self._low_div)
        k = 0.5 * (lw / float(W) + lh / float(H))
        self._low_size = (lw, lh)
        self._low_k = k
        # 光通量补偿：低分辨率像素放大到屏幕后覆盖面积按 1/k² 变大，撒点亮度按 (2k)² 回压，
        # 1/3 分辨率下整棵树的总亮度/泛光观感与 1/2 分辨率一致（k=0.5 时系数为 1，原样不变）
        self._splat_gain = SPLAT_GAIN * (2.0 * k) ** 2
        self._low_comp = (2.0 * k) ** 2
        self._conv = pygame.Surface(self._low_size).convert()
        self._up = pygame.Surface((W, H)).convert()
        # 树形态下光针与倒影全部落在画布中间约 46% 宽度内（实测屏幕 x∈[413,915]，
        # 含风摆/灯带/倒影涟漪余量），只对这块 ROI 做平滑放大与加色，缩放像素量腰斩。
        # 目标矩形按横向精确比例 W/lw 映射（与全幅 lw→W 完全一致，1333 不能被 3 整除
        # 也不会产生亚像素错位）；散开化星河（sc≥阈值）时自动切回全幅。
        sx = float(W) / float(lw)
        x0l = max(0, int((W * 0.5 - ROI_HALF_W) / sx))
        x1l = min(lw, int((W * 0.5 + ROI_HALF_W) / sx) + 1)
        x0s = int(round(x0l * sx))
        x1s = min(W, int(round(x1l * sx)))
        self._roi_low = pygame.Rect(x0l, 0, max(1, x1l - x0l), lh)
        self._roi_up_size = (max(1, x1s - x0s), H)
        self._roi_dst_x = x0s
        self._up_roi = pygame.Surface(self._roi_up_size).convert()
        self._pbuf = np.zeros((3, lw * lh), np.float32)
        f = self._fir
        self._fir_off = (f["oy"] * lw + f["ox"]).astype(np.int32)
        # 撒点层工作缓冲（全部原地复用：零逐帧分配、零大临时数组）
        n = len(f["x"])
        self._half_w_low = W * 0.5 * k
        self._cy_low = CY * k
        self._refl_sl = slice(None, None, REFL_STEP)
        nr = len(range(0, n, REFL_STEP))
        self._sbuf = {k: np.empty(n, np.float32)
                      for k in ("s", "s2", "x", "y", "z", "rx", "rz", "tmp", "ry", "dep",
                                "inv", "px", "py", "lam", "w", "rs", "gr2", "mx",
                                # 散开态星系盘投影的原地工作缓冲（原先每次分支新分配 6 个 33k 数组）
                                "ga", "cg", "vg", "gx", "gy", "gz",
                                # 星云混色工作缓冲：bi=混合权重·bs，ct=临时，c0/c1/c2=混色后色值
                                "bi", "ct", "c0", "c1", "c2")}
        self._sbuf.update({k: np.empty(n, np.int32) for k in ("idx", "idc", "idi", "i10", "i01", "i11")})
        self._sbuf.update({k: np.empty(n, np.float32)
                           for k in ("pxf", "pyf", "wx", "wy", "wx1", "wy1", "c00", "c10", "c01", "c11")})
        # 爆发态「星云星屑」：每颗光针预抽一个星云色槽（暖白/金/主饰/副饰/极光青/紫/冷星）
        # 与混合权重（约 NEB_SHARE 强混、其余弱混），配色切换时由 _sync_palette_tints 填色。
        _nrng = np.random.default_rng(20261223)
        self._neb_hue = _nrng.choice(7, n, p=(0.34, 0.26, 0.10, 0.05, 0.09, 0.03, 0.13)).astype(np.int8)
        _sw = _nrng.uniform(0.0, 1.0, n)
        self._neb_w = np.where(_sw < NEB_SHARE,
                               _nrng.uniform(0.70, 0.98, n),
                               _nrng.uniform(0.12, 0.42, n)).astype(np.float32)
        self._neb_rgb = np.empty((3, n), np.float32)
        # 全屏扩散（圆形放射）：① 径向归一化权重（内圈滞后 → 保住亮核）
        #           ② 每颗粒子的目标半径：半径盖住屏幕最远一角的圆盘，按角度调制出放射束
        self._burst_inv0 = FOV / CAM_DEPTH                     # 盘心深度处的投影比例
        _gcx = W * 0.5 + GAL_CX * self._burst_inv0            # 盘心在屏幕上的位置
        _gcy = CY + GAL_CY * self._burst_inv0
        self._burst_cx = _gcx
        self._burst_cy = _gcy
        _far = max(math.hypot(_gcx, _gcy), math.hypot(W - _gcx, _gcy),
                   math.hypot(_gcx, H - _gcy), math.hypot(W - _gcx, H - _gcy))
        self._burst_r = _far / self._burst_inv0 * 1.04        # 圆盘半径（世界单位，略溢出四角）
        # 爆发态「丝缕极光幕」：X 轴保满低分辨率全宽 lw（竖向流苏不糊），仅 Y 轴半高 lh2
        # 再 2× 写入光层（1/3 高时陡坡会出现 3 行一阶的阶梯块，2× 更平滑）；
        # 颜色由 _sync_palette_tints 按配色填（_aur_colA / _aur_colB）。
        lh2 = max(1, lh // 2)
        self._aur_lh2 = lh2
        self._aur_u = ((np.arange(lw, dtype=np.float32) + 0.5) / float(lw))[None, :]     # (1, lw)
        self._aur_v = ((np.arange(lh2, dtype=np.float32) + 0.5) / float(lh2))[:, None]   # (lh2, 1)
        self._aur_G = np.empty((lh2, lw), np.float32)
        self._aur_G2 = np.empty((lh2, lw), np.float32)
        self._aur_H3 = np.empty((3, lh2, lw), np.float32)
        self._aur_colA = (120.0, 255.0, 196.0)
        self._aur_colB = (140.0, 128.0, 230.0)
        self._aur_colC = (150.0, 110.0, 60.0)
        # 亮核柔光：按扩散进度选一档尺寸叠加（每套配色在 _extras_steps 里按星色生成，见 ex["core_glow"]）
        self._fir["gnorm"] = (np.clip(f["gr"] / BURST_GR_REF, 0.0, 1.0) ** BURST_POW
                              ).astype(np.float32)
        _rng = np.random.default_rng(20261220)
        _u = _rng.uniform(0.0, 1.0, n)
        _core = _rng.uniform(0.0, 1.0, n) < BURST_CORE_FRAC          # 亮核成分
        _ray_sel = (_rng.uniform(0.0, 1.0, n) < BURST_RAY_FRAC) & ~_core   # 放射束成分
        _fr = np.where(_core, self._burst_r * BURST_CORE_R * (_u ** 0.8),
                       self._burst_r * (_u ** BURST_RPOW))
        _fr = np.where(_ray_sel, self._burst_r * (_u ** 0.5), _fr)    # 束上粒子铺得更远
        _ray = (0.5 + 0.5 * np.cos(f["gphi"] * BURST_RAYS + 1.3)) ** 2.2   # 0..1 的放射起伏
        self._fir["fr"] = (_fr * (1.0 - BURST_RAY_AMP * 0.5 + BURST_RAY_AMP * _ray)
                           ).astype(np.float32)
        # 提亮权重：亮核成分聚成中心白光，放射束成分更清晰
        self._fir["boost"] = np.where(_core, BURST_CORE_BOOST,
                                      np.where(_ray_sel, BURST_RAY_BOOST, 0.0)
                                      ).astype(np.float32)
        # 放射束：把一部分粒子的角度吸附到最近的束方向（束内带抖动），扩散时沿弧线旋入
        _step = TAU / BURST_RAYS
        _snap = np.round(f["gphi"] / _step) * _step + _rng.normal(0.0, BURST_RAY_JIT, n)
        self._fir["dphi"] = np.where(_ray_sel, _snap - f["gphi"], 0.0).astype(np.float32)
        # 冲击波光环：圆周上的固定撒点（带半径抖动 → 柔边），扩散时并入光层
        _rth = np.linspace(0.0, TAU, BURST_RING_N, endpoint=False, dtype=np.float32)
        self._ring_cos = np.cos(_rth)
        self._ring_sin = np.sin(_rth)
        self._ring_rj = _rng.normal(0.0, 1.5, BURST_RING_N).astype(np.float32)
        self._ring_w = (0.55 + 0.45 * _rng.uniform(0.0, 1.0, BURST_RING_N)).astype(np.float32)
        self._ring_x = np.empty(BURST_RING_N, np.float32)
        self._ring_y = np.empty(BURST_RING_N, np.float32)
        self._ring_i = np.empty(BURST_RING_N, np.int32)
        self._ring_tmp = np.empty(BURST_RING_N, np.int32)
        self._ring_wt = np.empty(BURST_RING_N, np.float32)
        rb = {k: np.empty(nr, np.float32)
              for k in ("ys", "off2", "ry2", "dep2", "inv2", "rip", "px2", "py2",
                        "fade", "w2", "tmp")}
        rb.update({k: np.empty(nr, np.int32) for k in ("idx2", "idi2")})
        self._rbuf = rb
        # 金色螺旋灯带：转成数组并入撒点层（向量化绘制，暖金色直接写入光层）
        gl = self.scene["garland"]
        self._gar = {
            "x": np.array([p[0] for p in gl], np.float32),
            "y": np.array([p[1] for p in gl], np.float32),
            "z": np.array([p[2] for p in gl], np.float32),
            "gr": np.array([p[3] for p in gl], np.float32),
            "gphi": np.array([p[4] for p in gl], np.float32),
            "gh": np.array([p[5] for p in gl], np.float32),
            "ph6": np.array([p[6] * TAU for p in gl], np.float32),
            "amp": np.array([(0.95 + 0.45 * p[7]) * 2.2 * self._low_comp for p in gl], np.float32),
            "col": np.array([255.0, 172.0, 92.0], np.float32),
        }
        self._gar["gnorm"] = (np.clip(self._gar["gr"] / BURST_GR_REF, 0.0, 1.0) ** BURST_POW
                              ).astype(np.float32)
        _grng = np.random.default_rng(20261221)
        _gu = _grng.uniform(0.0, 1.0, len(gl))
        _gray_sel = _grng.uniform(0.0, 1.0, len(gl)) < BURST_RAY_FRAC
        _gray = (0.5 + 0.5 * np.cos(self._gar["gphi"] * BURST_RAYS + 1.3)) ** 2.2
        self._gar["fr"] = (self._burst_r * np.where(_gray_sel, _gu ** 0.5, _gu ** BURST_RPOW)
                           * (1.0 - BURST_RAY_AMP * 0.5 + BURST_RAY_AMP * _gray)
                           ).astype(np.float32)
        _gstep = TAU / BURST_RAYS
        _gsnap = (np.round(self._gar["gphi"] / _gstep) * _gstep
                  + _grng.normal(0.0, BURST_RAY_JIT, len(gl)))
        self._gar["dphi"] = np.where(_gray_sel, _gsnap - self._gar["gphi"], 0.0).astype(np.float32)
        ng = len(gl)
        self._gar_buf = {k: np.empty(ng, np.float32) for k in
                         ("x", "y", "z", "rx", "rz", "ry", "dep", "inv", "px", "py",
                          "w", "a", "b", "c", "d", "e", "f", "mx")}
        self._gar_buf.update({k: np.empty(ng, np.int32) for k in ("idx", "idi")})
        # 灯带柔边合并写：9 邻域 × 3 通道一次 add.at（24 次调用 → 1 次），缓冲与常量预先铺好
        nb_n = 9
        self._gar_buf["nb"] = np.empty((nb_n, ng), np.int32)
        self._gar_buf["idx_all"] = np.empty((3, nb_n, ng), np.int32)
        self._gar_buf["w_all"] = np.empty((3, nb_n, ng), np.float32)
        self._gar_buf["ga"] = np.empty((3, ng), np.float32)
        self._gar_nb_off = np.array((0, 1, -1, lw, -lw, lw + 1, lw - 1, 1 - lw, -lw - 1),
                                    np.int32)[:, None]
        # 九邻域中心改 2.0（原：灯带主点单独 add.at 一次 + 中心 1.0 → 中心处共 2.0 倍亮），
        # 现在主点不再单独写入，一次九邻域 add.at 就含灯带本体，省 3 次整段 add.at。
        self._gar_nb_k = np.array((2.0, 0.48, 0.48, 0.48, 0.48, 0.20, 0.20, 0.20, 0.20),
                                  np.float32)[None, :, None]
        self._ch_off3 = (np.arange(3, dtype=np.int32) * (lw * lh)).reshape(3, 1, 1)
        # 双尺度泛光的复用目标面 / 数组：每 8 帧重建不再新建 6 个 Surface（含 1333×750 全屏面）
        _w2, _h2 = WIDTH // 2, HEIGHT // 2
        _w4, _h4 = WIDTH // 4, HEIGHT // 4
        _w8, _h8 = WIDTH // 8, HEIGHT // 8
        self._bl_s2 = pygame.Surface((_w2, _h2)).convert()
        self._bl_s4 = pygame.Surface((_w4, _h4)).convert()
        self._bl_s8 = pygame.Surface((_w8, _h8)).convert()
        self._bl_s8u = pygame.Surface((_w4, _h4)).convert()
        self._bl_small = pygame.Surface((_w4, _h4)).convert()
        self._bl_sw = pygame.Surface((_w2, _h2)).convert()
        self._bl_full = pygame.Surface((WIDTH, HEIGHT)).convert()
        self._bl_m = np.empty((_w4, _h4, 3), np.int16)
        self._bl_t16 = np.empty((_w4, _h4, 3), np.int16)
        self._bl_o32 = np.empty((_w4, _h4), np.int32)
        # 电影感暗角已统一烘焙进夜空底图（_cached_background 末尾），不再每帧全屏乘法混合

    # -- 照片玻璃勋章 -----------------------------------------------------
    def _round_mask(self, w, h, rad):
        """圆角矩形蒙版（白=可见，用于把照片/镜片层裁成圆角相片）。"""
        key = (w, h, rad)
        m = self._mask_cache.get(key)
        if m is None:
            m = pygame.Surface((w, h), pygame.SRCALPHA)
            m.fill((0, 0, 0, 0))
            pygame.draw.rect(m, (255, 255, 255, 255), (0, 0, w, h), border_radius=rad)
            if len(self._mask_cache) > 220:
                self._mask_cache.clear()
            self._mask_cache[key] = m
        return m

    def medallion(self, idx, w, tier=2):
        """树上小相框：4:5 竖幅圆角照片 + 拉丝金框 + 镜面斜向反光（普通混合绘制）。"""
        w = max(14, int(w))
        h = max(14, int(round(w / PHOTO_ASPECT)))
        # 键含配色编号：切配色不清缓存，旧配色的相框也不会串色
        key = (self.pal_idx, idx, w, tier)
        s = self.med_cache.get(key)
        if s is not None:
            return s
        if len(self.med_cache) > 480:
            self.med_cache.clear()
        tint = PHOTO_TIER_TINT[tier]
        ring_tier = (0.62, 0.80, 1.0)[tier]
        ring_c = tuple(min(255, int(c * ring_tier * k))
                       for c, k in zip(self.pal["orn_rim"], (1.0, 0.88, 0.70)))
        ring_d = tuple(int(c * 0.48) for c in ring_c)
        fr = max(2, w // 21)
        rad = max(2, w // 10)
        pad = fr + 2
        sw_, sh_ = w + pad * 2, h + pad * 2
        out = pygame.Surface((sw_, sh_), pygame.SRCALPHA)
        # 落影
        pygame.draw.rect(out, (0, 0, 0, 84), (2, 3, sw_ - 1, sh_ - 1), border_radius=rad + pad)
        # 照片本体（色调分层 + 圆角裁切）
        ph = pygame.transform.smoothscale(self.photos[idx], (w, h)).convert_alpha()
        ph.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
        ph.blit(self._round_mask(w, h, rad), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        # 金框：外沿暗边 + 金属亮体
        outer = (pad - fr, pad - fr, w + fr * 2, h + fr * 2)
        pygame.draw.rect(out, ring_d + (240,), outer, fr + 1, border_radius=rad + fr + 1)
        pygame.draw.rect(out, ring_c + (255,), outer, fr, border_radius=rad + fr)
        out.blit(ph, (pad, pad))
        # 镜面高光：左上斜切光带
        if w >= 22:
            gl = pygame.Surface((w, h), pygame.SRCALPHA)
            pts = [(0, int(h * 0.30)), (int(w * 0.50), 0), (int(w * 0.78), 0),
                   (0, int(h * 0.66))]
            pygame.draw.polygon(gl, (255, 250, 240, 26), pts)
            gl.blit(self._round_mask(w, h, rad), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            out.blit(gl, (pad, pad))
        self.med_cache[key] = out
        return out

    def _burst_photo_med(self, idx, w, tier, slot):
        """爆发态浮空照片：金框照片带固定微倾角，缓存旋转结果。"""
        key = (self.pal_idx, idx, w, tier, slot % len(BURST_PHOTO_TILT))
        cache = self.__dict__.setdefault("_bmed_cache", {})
        s = cache.get(key)
        if s is None:
            base = self.medallion(idx, w, tier)
            ang = BURST_PHOTO_TILT[slot % len(BURST_PHOTO_TILT)]
            s = pygame.transform.rotozoom(base, ang, 1.0)
            if len(cache) > 240:
                cache.clear()
            cache[key] = s
        return s

    # -- 凝视大相框：光学级玻璃相片 + 拉丝金框（分层缓存，切换零卡顿） ----------
    @staticmethod
    def _sdf_rrect(xx, yy, cx, cy, hx, hy, r):
        """圆角矩形有符号距离场（内部为负）。"""
        qx = np.abs(xx - cx) - (hx - r)
        qy = np.abs(yy - cy) - (hy - r)
        return (np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2)
                + np.minimum(np.maximum(qx, qy), 0.0) - r)

    def _make_big_glass(self):
        """大相片的镜片光学层（与配色/照片无关，整个进程只算一次；半分辨率计算后放大）：
        边缘暗角 + 左上宽柔光带 + 右下细弱回光，裁进圆角相片。"""
        cache = getattr(self, "_big_glass_cache", None)
        if cache is not None:
            return cache
        W0, H0 = PHOTO_BIG_W, PHOTO_BIG_H
        gw, gh = W0 // 2, H0 // 2
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        nx = (xx - (gw - 1) * 0.5) / (gw * 0.5)
        ny = (yy - (gh - 1) * 0.5) / (gh * 0.5)
        # ① 边缘轻微暗角（印刷品质感）：四阶超椭圆场，四角不再出现 45° 切比雪夫折痕
        r4 = (nx * nx) ** 2 + (ny * ny) ** 2
        inner = np.clip((r4 - 0.48) / 0.98, 0.0, 1.0)
        sh_a = (inner ** 1.6) * 102.0
        # ② 斜向镜面反光（左上主光带 + 右下弱带）
        t = nx * 0.62 + ny * 0.78
        band = (np.exp(-((t + 0.46) / 0.24) ** 2)
                * np.clip(0.90 - nx * 0.55 - ny * 0.50, 0.0, 1.0) ** 0.6)
        hl_a = band * 42.0
        band2 = np.exp(-((t - 0.34) / 0.13) ** 2) * np.clip(0.28 - nx * 0.5, 0.0, 1.0)
        hl_a += band2 * 15.0
        mask = self._round_mask(gw, gh, max(2, BIG_MED_RAD // 2))
        hl = np.zeros((gh, gw, 4), np.float32)
        hl[..., 0] = 250.0
        hl[..., 1] = 243.0
        hl[..., 2] = 230.0
        hl[..., 3] = np.clip(hl_a, 0.0, 255.0)
        sh = np.zeros((gh, gw, 4), np.float32)
        sh[..., 0] = 4.0
        sh[..., 1] = 5.0
        sh[..., 2] = 10.0
        sh[..., 3] = np.clip(sh_a, 0.0, 255.0)
        hl_s = _rgba_surface(hl.astype(np.uint8))
        hl_s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        sh_s = _rgba_surface(sh.astype(np.uint8))
        sh_s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        combo = pygame.Surface((gw, gh), pygame.SRCALPHA)
        combo.blit(sh_s, (0, 0))
        combo.blit(hl_s, (0, 0))
        combo = pygame.transform.smoothscale(combo, (W0, H0))
        self._big_glass_cache = combo
        return combo

    def _make_photo_template(self, pal):
        """每套配色一份的大相框底层（落影 + 拉丝金框，与照片无关，按色缓存）。
        几何场在半分辨率上求值再平滑放大（117ms → ~30ms），观感无损。"""
        W0, H0 = PHOTO_BIG_W, PHOTO_BIG_H
        fr, gap = float(PHOTO_FRAME), float(PHOTO_GAP)
        G = PHOTO_FRAME + PHOTO_GAP + PHOTO_MARGIN
        cw, ch = W0 + 2 * G, H0 + 2 * G
        hw_, hh_ = cw // 2, ch // 2          # 半分辨率画布
        k = 0.5
        cx, cy = hw_ * 0.5, hh_ * 0.5
        yy, xx = np.mgrid[0:hh_, 0:hw_].astype(np.float32)
        hx_p, hy_p = W0 * 0.5 * k, H0 * 0.5 * k
        rad = BIG_MED_RAD * k
        frk, gapk = fr * k, gap * k
        d_o = self._sdf_rrect(xx, yy, cx, cy, hx_p + gapk + frk, hy_p + gapk + frk, rad + gapk + frk)
        d_i = self._sdf_rrect(xx, yy, cx, cy, hx_p + gapk, hy_p + gapk, rad + gapk)
        band = np.clip(0.5 - d_o, 0.0, 1.0) * np.clip(d_i + 0.5, 0.0, 1.0)
        # 金属法线：中心线圆角矩形的 SDF 数值梯度 → 真实的斜面受光
        d_m = self._sdf_rrect(xx, yy, cx, cy, hx_p + gapk + frk * 0.5,
                              hy_p + gapk + frk * 0.5, rad + gapk + frk * 0.5)
        gy_, gx_ = np.gradient(d_m)
        nrm = np.sqrt(gx_ * gx_ + gy_ * gy_) + 1e-5
        ndl = (gx_ * -0.60 + gy_ * -0.80) / nrm
        shade = 0.28 + 0.72 * np.clip(ndl, -1.0, 1.0)
        spec = np.clip((ndl - 0.62) / 0.38, 0.0, 1.0) ** 3.0
        # 倒角：越靠框心越亮（中间脊线），内外沿各压一道暗线
        ridge = np.clip(np.minimum(-d_o, d_i) / (frk * 0.5), 0.0, 1.0)
        bevel = 0.60 + 0.40 * ridge
        dark = (1.0 - 0.46 * np.exp(-(np.clip(d_i, 0.0, 30.0) / 0.70) ** 2)
                - 0.34 * np.exp(-(np.clip(-d_o, 0.0, 30.0) / 0.70) ** 2))
        # 底色从配色金线色压入暖金调（保持各配色色相，但不再偏白）
        gold = np.array(pal["orn_rim"], np.float32) * np.array([1.0, 0.86, 0.62], np.float32)
        rcol = gold[None, None, :] * (shade * bevel * dark * 1.06)[..., None]
        rcol += (spec * bevel * dark * 0.82)[..., None] * np.array([255, 242, 218], np.float32)
        # 背光侧环境回光（冷调），让金框有真实金属体积
        back = np.clip(-ndl, 0.0, 1.0) ** 2.0
        rcol += (back * 0.30)[..., None] * (gold * 0.38 + np.array([66, 80, 108], np.float32))
        frgba = np.zeros((hh_, hw_, 4), np.float32)
        # RGB 预乘 alpha 覆盖带：圆角外透明区的 RGB 也归零，smoothscale 上采样时不会把框外
        # 未预乘的颜色渗进边缘（旧版外缘那一圈 RGB 原样保留，放大后易泛出一线暗/亮毛边）
        frgba[..., :3] = np.clip(rcol * band[..., None], 0.0, 255.0)
        frgba[..., 3] = band * 255.0
        frame_s = pygame.transform.smoothscale(_rgba_surface(frgba.astype(np.uint8)), (cw, ch))
        # 柔和落影（1/4 分辨率绘制 → 逐级平滑放大）
        sh = pygame.Surface((cw // 4, ch // 4), pygame.SRCALPHA)
        pygame.draw.rect(sh, (0, 0, 0, 126),
                         (G // 4 - 1, G // 4 - 1, (cw - 2 * G) // 4 + 2, (ch - 2 * G) // 4 + 2),
                         border_radius=9)
        sh = pygame.transform.smoothscale(pygame.transform.smoothscale(sh, (cw // 2, ch // 2)), (cw, ch))
        base = pygame.Surface((cw, ch), pygame.SRCALPHA)
        base.blit(sh, (3, 6))
        base.blit(frame_s, (0, 0))
        return {"mask": self._round_mask(W0, H0, BIG_MED_RAD),
                "glass": self._make_big_glass(),
                "base": base, "off": (G, G), "size": (cw, ch)}

    def _compose_big_raw(self, idx, tpl):
        """合成一张大相片（底框副本 + 圆角照片 + 镜片光学层），约 1~2ms。"""
        W0, H0 = PHOTO_BIG_W, PHOTO_BIG_H
        src = self.photo_big[idx] if idx < len(self.photo_big) else self.photos[idx]
        if src.get_size() == (W0, H0):
            ph = src.copy()
        else:
            ph = pygame.transform.smoothscale(src, (W0, H0)).convert_alpha()
        if not (ph.get_flags() & pygame.SRCALPHA):
            ph = ph.convert_alpha()
        ph.blit(tpl["mask"], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        out = tpl["base"].copy()
        out.blit(ph, tpl["off"])
        out.blit(tpl["glass"], tpl["off"])
        return out

    def _zoom_card_steps(self, i, first=None):
        """第 i 套配色的放大卡片，拆成 4 小步构建（合成照片 ~1.1ms / 贴照片 ~1.1ms /
        贴镜片 ~1.9ms / 缩放 ~1.3ms）：每 next() 只做一步，由主循环按帧预算推进。
        first 指定最先烘焙的照片（当前凝视的那张），其余按编号顺序；结果与整批同步完全一致。"""
        pa = self.pal_assets[i]
        if pa is None or not self.photos:
            return
        tpl = pa.get("extras", {}).get("photo_tpl")
        if tpl is None:
            return
        W0, H0 = PHOTO_BIG_W, PHOTO_BIG_H
        off, mask, glass, base = tpl["off"], tpl["mask"], tpl["glass"], tpl["base"]
        sc = self._zoom_R / (H0 * 0.5)
        n = len(self.photos)
        order = ([first] + [k for k in range(n) if k != first]) if first is not None else range(n)
        for idx in order:
            key = (i, idx)
            if key in self.big_med_cache:
                continue
            try:
                src = self.photo_big[idx] if idx < len(self.photo_big) else self.photos[idx]
                if src.get_size() == (W0, H0):
                    ph = src.copy()
                else:
                    ph = pygame.transform.smoothscale(src, (W0, H0)).convert_alpha()
                if not (ph.get_flags() & pygame.SRCALPHA):
                    ph = ph.convert_alpha()
                ph.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                yield                                # ① 圆角照片就绪
                out = base.copy()
                out.blit(ph, off)
                yield                                # ② 照片贴入金框
                out.blit(glass, off)
                yield                                # ③ 镜片光学层完成
                if abs(sc - 1.0) < 0.01:
                    self.big_med_cache[key] = out
                else:
                    self.big_med_cache[key] = pygame.transform.smoothscale(
                        out, (max(8, int(round(out.get_width() * sc))),
                              max(8, int(round(out.get_height() * sc)))))
                yield                                # ④ 缩放入缓存
            except Exception:
                continue

    def _queue_zoom_cards(self, i):
        """切配色时把该套配色的放大卡片排到队首（不阻塞主线程，由主循环逐帧烘焙）。
        若正有另一套半途烘焙，其进度退回队首保留，稍后继续。"""
        if self._zc_gen is not None and self._zc_gen_key != i:
            if self._zc_gen_key not in self._zc_todo:
                self._zc_todo.insert(0, self._zc_gen_key)
            self._zc_gen = None
            self._zc_gen_key = None
        if i in self._zc_todo:
            self._zc_todo.remove(i)
        self._zc_todo.insert(0, i)

    def _pump_zoom_cards(self, budget_ms=0.7, only_pal=None):
        """逐帧推进放大卡片预烘焙：一次 next() 只做一小步（~1.3ms），超预算立刻让出主线程。
        预算取 0.7ms：正常一帧只做一小步（实测每帧中位 ~1.4ms、最大 ~2.8ms），
        不会把帧时间顶出 16.7ms；32 步约 0.43s 焙完全部 8 张。
        only_pal 非空时只推进该套配色（放大凝视中只续当前配色，保证换片不落到同步补焙）。"""
        if only_pal is not None and self._zc_gen is not None and self._zc_gen_key != only_pal:
            # 凝视中只关心当前配色：把别的配色半成品退回队列
            if self._zc_gen_key not in self._zc_todo:
                self._zc_todo.insert(0, self._zc_gen_key)
            self._zc_gen = None
            self._zc_gen_key = None
        deadline = time.perf_counter() + budget_ms / 1000.0
        while True:
            if self._zc_gen is None:
                i = None
                for j in self._zc_todo:
                    if (only_pal is None or j == only_pal) and self.pal_assets[j] is not None:
                        i = j
                        break
                if i is None:
                    return
                self._zc_todo.remove(i)
                self._zc_gen = self._zoom_card_steps(
                    i, first=(self.zoomed_idx if i == self.pal_idx else None))
                self._zc_gen_key = i
            try:
                next(self._zc_gen)
            except StopIteration:
                self._zc_gen = None
                self._zc_gen_key = None
                continue
            except Exception:
                self._zc_gen = None
                self._zc_gen_key = None
                continue
            if time.perf_counter() >= deadline:
                return

    def _prebake_zoom_cards(self, i):
        """为第 i 套配色同步烘焙全部照片的放大卡片（仅启动首套 / 自测走这里；
        运行中切配色改走 _queue_zoom_cards + _pump_zoom_cards 逐帧烘焙）。"""
        for _ in self._zoom_card_steps(i):
            pass

    def _build_one_zoom_card(self, i, idx):
        """同步补焙单张放大卡片（~5ms）：仅在目标卡片尚未排到时兜底，其余仍交逐帧泵。"""
        pa = self.pal_assets[i] or self._ensure_palette_ready(i)
        raw = self._compose_big_raw(idx, pa["extras"]["photo_tpl"])
        sc = self._zoom_R / (PHOTO_BIG_H * 0.5)
        if abs(sc - 1.0) < 0.01:
            s = raw
        else:
            s = pygame.transform.smoothscale(
                raw, (max(8, int(round(raw.get_width() * sc))),
                      max(8, int(round(raw.get_height() * sc)))))
        self.big_med_cache[(i, idx)] = s
        return s

    def _zoom_card(self, idx):
        """当前配色下第 idx 张照片的放大卡片（命中预烘焙则瞬时返回）。"""
        key = (self.pal_idx, idx)
        s = self.big_med_cache.get(key)
        if s is not None:
            return s
        return self._build_one_zoom_card(self.pal_idx, idx)

    # -- 摄像头 / 手势 ----------------------------------------------------
    def init_camera(self, enable=True):
        """只负责起线程立刻返回；打开摄像头与模型加载都在后台线程完成。"""
        self.cam_enabled = bool(enable and not self.selftest)
        if not self.cam_enabled:
            return
        self.cam = CameraReader().start()

    def attach_camera(self, cam):
        """接上在 main() 里提前启动的 CameraReader（与界面初始化并行，抢出 1.5s+）。"""
        if cam is None or self.selftest:
            if cam is not None:
                cam.stop()
            return
        self.cam = cam
        self.cam_enabled = True

    def poll_hand(self):
        """仅在后台线程产出新摄像头帧（30Hz）时推进 EMA、迟滞与状态机。"""
        if self.cam is None:
            return
        if not self.cam.alive:
            print("[摄像头] 取流不可用，切回鼠标模式")
            self.cam.stop()
            self.cam = None
            self.cam_enabled = False
            self.last_lm = None
            self._pinch_state = False
            self._scatter_state = False
            self._ema_seeded = False
            return

        fsize, lm, stamp = self.cam.latest()
        if stamp == 0.0 or stamp == self.last_stamp:
            return
        self.last_stamp = stamp
        self.last_frame_size = fsize
        self.last_lm = lm
        now = time.monotonic()
        if lm is None:
            # 丢手：清掉半截确认计数，短暂离开后再回来不残留误判；离开较久则重新播种 EMA
            self._pinch_cnt = 0
            self._scatter_cnt = 0
            if now - self.last_hand_ts > 0.20:
                self._ema_seeded = False
            return

        pinch_n, hx, spread_n, pinch_px, palm_ref = read_gesture(lm, fsize)
        self.pinch_raw_px = pinch_px
        self.pinch_norm_raw = pinch_n
        self.spread_norm_raw = spread_n
        self.palm_ref_px = palm_ref
        self.hand_x_raw = hx

        if (not self._ema_seeded) or (now - self.last_hand_ts > HAND_GRACE_SEC):
            self.pinch_ema = pinch_n
            self.spread_ema = spread_n
            self.hand_x_ema = hx
            self._ema_seeded = True
        else:
            self.pinch_ema += (pinch_n - self.pinch_ema) * EMA_PINCH
            self.spread_ema += (spread_n - self.spread_ema) * EMA_SPREAD
            self.hand_x_ema += (hx - self.hand_x_ema) * EMA_HAND_X

        self.last_hand_ts = now

        # ① 捏合：双阈值施密特 + 连续帧确认
        if not self._pinch_state:
            if self.pinch_ema < PINCH_ENTER and self.photos:
                self._pinch_cnt += 1
                if self._pinch_cnt >= PINCH_ENTER_FRAMES:
                    self._pinch_state = True
                    self._pinch_cnt = 0
            else:
                self._pinch_cnt = 0
        else:
            if self.pinch_ema > PINCH_EXIT:
                self._pinch_cnt += 1
                if self._pinch_cnt >= PINCH_EXIT_FRAMES:
                    self._pinch_state = False
                    self._pinch_cnt = 0
            else:
                self._pinch_cnt = 0

        # ② 张手散开：捏合看图期间冻结，防 OK 手势误触发
        if not self._pinch_state:
            if not self._scatter_state:
                if self.spread_ema > SCATTER_ENTER:
                    self._scatter_cnt += 1
                    if self._scatter_cnt >= SCATTER_CONFIRM_FRAMES:
                        self._scatter_state = True
                        self._scatter_cnt = 0
                else:
                    self._scatter_cnt = 0
            else:
                if self.spread_ema < SCATTER_EXIT:
                    self._scatter_cnt += 1
                    if self._scatter_cnt >= SCATTER_CONFIRM_FRAMES:
                        self._scatter_state = False
                        self._scatter_cnt = 0
                else:
                    self._scatter_cnt = 0

        # ③ 水平旋转：中心死区 + 线性映射
        dx = self.hand_x_ema - 0.5
        if abs(dx) <= HAND_X_DEADZONE:
            self._rot_target = 0.0
        else:
            eff = (abs(dx) - HAND_X_DEADZONE) / (0.5 - HAND_X_DEADZONE)
            self._rot_target = math.copysign(eff, dx) * ROT_GAIN

    # -- 状态更新 ---------------------------------------------------------
    def update(self, dt=1.0 / 60.0):
        # 全动画按真实帧间隔 dt 推进（基准 60Hz：s60=1 时与原每帧固定步长完全等价），
        # 掉帧时旋转/散开/放大不再"变慢发涩"。dt 钳制防切屏/断点后的跳变。
        dt = 0.001 if dt < 0.001 else (0.05 if dt > 0.05 else dt)
        s60 = dt * 60.0
        self._last_dt = dt
        now = time.monotonic()
        if self._burst_lock:
            # 一键爆发锁定：伪装成持续按住散开 + 鼠标刚活动，避免自动巡航把状态切走
            self.mouse_scatter = True
            self.last_mouse_ts = now
        if (abs(self.mouse_x - self._prev_mouse_x) > 1e-5
                or self.mouse_scatter or self.mouse_pinch):
            self.last_mouse_ts = now
            self._prev_mouse_x = self.mouse_x

        gesture_cam = (self.cam is not None and self.cam.ready
                       and self.cam.tracker_ok)
        hand_age = now - self.last_hand_ts
        gesture_live = gesture_cam and hand_age <= HAND_GRACE_SEC
        was_pinching = self.is_pinching
        if gesture_cam:
            mouse_takeover = (self.last_mouse_ts > self.last_hand_ts
                              and (now - self.last_mouse_ts) < 2.5)
            use_cruise = not (gesture_live or mouse_takeover)
        else:
            use_cruise = (not self.selftest) and ((now - self.last_mouse_ts) > IDLE_CRUISE_SEC)

        if gesture_live:
            self.is_auto_cruise = False
            self.input_mode = "手势互动"
            self.is_pinching = self._pinch_state and bool(self.photos)
            if self.is_pinching and self._burst_lock:
                self._burst_lock = False          # 捏合看照片时解除 B 键爆发锁定
                self.mouse_scatter = False       # 同步清掉锁定期间写入的散开标记，避免手离开后仍散开
            self.target_scatter = 1.0 if (self._scatter_state or self._burst_lock) else 0.0
            if self.is_pinching:
                self.auto_rotate += (0.0 - self.auto_rotate) * (1.0 - 0.70 ** s60)
            elif hand_age > 0.16:
                # 仅当摄像头帧明显断档时才衰减（原 0.08 在推理稍慢时会把转向一起压掉）
                self.auto_rotate *= 0.96 ** s60
            else:
                self.auto_rotate += (self._rot_target - self.auto_rotate) * (1.0 - (1.0 - ROT_SLEW) ** s60)
        elif use_cruise:
            self.is_auto_cruise = True
            if gesture_cam:
                self.input_mode = "手势待命"        # 摄像头/模型就绪，等手入画
            elif self.cam is not None and self.cam.alive and self.cam.starting:
                self.input_mode = "手势启动中"      # 开设备 / 载模型 / 首帧预热
            else:
                self.input_mode = "自动巡航"
            self.is_pinching = False
            self.target_scatter = 0.0
            self.auto_rotate += (IDLE_ROT_SPEED - self.auto_rotate) * (1.0 - (1.0 - MOUSE_ROT_SLEW) ** s60)
        else:
            self.is_auto_cruise = False
            self.input_mode = "鼠标互动"
            self.is_pinching = self.mouse_pinch and bool(self.photos)
            if self.is_pinching and self._burst_lock:
                self._burst_lock = False
                self.mouse_scatter = False        # 右键看照片：收回爆发态，不叠在星野上凝视
            self.target_scatter = 1.0 if (self.mouse_scatter or self._burst_lock) else 0.0
            if self.is_pinching:
                rot_goal = 0.0
            else:
                dx = self.mouse_x - 0.5
                if abs(dx) <= MOUSE_DEADZONE:
                    rot_goal = 0.0
                else:
                    eff = (abs(dx) - MOUSE_DEADZONE) / (0.5 - MOUSE_DEADZONE)
                    rot_goal = math.copysign(eff, dx) * MOUSE_ROT_GAIN
            slew = 0.25 if self.is_pinching else MOUSE_ROT_SLEW
            self.auto_rotate += (rot_goal - self.auto_rotate) * (1.0 - (1.0 - slew) ** s60)

        # 爆发推进期间（上一帧 target_burst 已置 1）散开也同步提速，消除"先慢散星河再慢爆"的拖沓
        _sc_rate = 0.85 if (self.target_burst > 0.5 and self.target_scatter > 0.5) else 0.92
        self.current_scatter += (self.target_scatter - self.current_scatter) * (1.0 - _sc_rate ** s60)
        self.angle_y += self.auto_rotate * s60

        # 全屏扩散：散开基本到位（≥0.97）并稳住 BURST_HOLD_SEC 秒后自动铺满屏幕；
        # 一旦松开散开，扩散立刻开始收回（比散开回聚更快），避免"星河还没铺开就被拉回树"
        if self._burst_lock or (self._scatter_state and self.input_mode == "手势互动"):
            # 跳过 1 秒等待：B 键 / 张手手势直接铺满成星野漫屏（与参考视频张手即爆一致）
            self._burst_hold = BURST_HOLD_SEC
        elif self.target_scatter > 0.5 and self.current_scatter > 0.97:
            self._burst_hold += dt
        else:
            self._burst_hold = 0.0
        self.target_burst = 1.0 if self._burst_hold >= BURST_HOLD_SEC else 0.0
        _brate = BURST_IN_RATE if self.target_burst > self.current_burst else BURST_OUT_RATE
        self.current_burst += (self.target_burst - self.current_burst) * (1.0 - _brate ** s60)
        if self.current_burst < 1e-4:
            self.current_burst = 0.0
        elif self.current_burst > 0.9999:
            self.current_burst = 1.0

        # 凝视中换片：按住右键 / 捏合时左右滑动（手向左 = 下一张，内容跟着手走）
        if self.is_pinching and not was_pinching:
            self._zoom_sw_anchor = self.hand_x_ema if gesture_live else self.mouse_x
            self._zoom_sw_armed = True
        elif self.is_pinching:
            cur_x = self.hand_x_ema if gesture_live else self.mouse_x
            dxs = cur_x - self._zoom_sw_anchor
            if self._zoom_sw_armed:
                if abs(dxs) > ZOOM_SWIPE_X:
                    if self._zoom_step(1 if dxs < 0.0 else -1):
                        # 成功换片：保留原锚点、只记时刻 → 必须回移到锚点附近（或静止 0.65s）
                        # 才重新武装，防手抖/惯性连跳；到头时不换片、轻放锚点方便反向滑回
                        self._zoom_sw_t = now
                        self._zoom_sw_armed = False
                    else:
                        self._zoom_sw_anchor = cur_x
            elif abs(dxs) < ZOOM_SWIPE_RETURN or (now - self._zoom_sw_t) > 0.65:
                self._zoom_sw_anchor = cur_x
                self._zoom_sw_armed = True

        target_zoom = 1.0 if self.is_pinching else 0.0
        self.zoom_progress += (target_zoom - self.zoom_progress) * (1.0 - 0.85 ** s60)
        if not self.is_pinching and self.zoom_progress < 0.02:
            self.zoom_progress = 0.0
            self.zoomed_idx = None
            self._zoom_prev_idx = None
            self._zoom_held = False

    def _add_aurora(self, buf, lw, lh, t, bs):
        """爆发态「丝绸极光」：三条细长光带斜掠夜空。
        主带自左下 0.68 斜升至右上 0.17，下缘一线锐利、向上拉出细丝拖尾；
        上方雾紫副带伴行，下沿压一线琥珀暖边（冷极光的暖色折射）。
        X 轴保满低分辨率全宽（竖向丝缕不糊），仅 Y 轴半高后 2× 写入光层。"""
        u = self._aur_u          # (1, lw)
        v = self._aur_v          # (lh2, 1)
        G = self._aur_G
        G2 = self._aur_G2
        H3 = self._aur_H3
        lh2 = self._aur_lh2
        a = bs * AURORA_GAIN
        b3 = buf.reshape(3, lh, lw)

        # 起爆时极光从下方抬升舒展
        lift = (1.0 - bs) * 0.14
        # ---- 主带：斜升丝绸（左下 → 右上），低频缓波 + 高频轻颤 ----
        yc = (0.66 + lift - 0.42 * u
              + 0.055 * np.sin(TAU * (1.55 * u + 0.015 * t) + 0.6)
              + 0.018 * np.sin(TAU * (3.7 * u - 0.028 * t) + 1.9))
        np.subtract(v, yc, out=G)
        # 单次 exp 的非对称包络：下缘急收 (1/0.017) + 向上长尾 (1/0.074)
        np.multiply(G, np.where(G > 0.0, 58.0, 13.5), out=G2)
        np.multiply(G2, G2, out=G2)
        np.negative(G2, out=G2)
        np.exp(G2, out=G2)
        # 细密竖丝（随高度略斜）+ 宽幅明暗起伏
        fine = 0.60 + 0.40 * (0.5 + 0.5 * np.sin(TAU * (24.0 * u + 0.045 * t) + v * 3.6))
        broad = 0.70 + 0.30 * (0.5 + 0.5 * np.sin(TAU * (4.1 * u - 0.032 * t) + 0.7))
        # 水平自然聚散（中段亮、两端渐隐）
        h_env = ((0.34 + 0.66 * np.sin(TAU * (0.92 * u + 0.022 * t) + 0.35) ** 2)
                 * np.clip((u - 0.02) * 7.0, 0.0, 1.0) * np.clip((1.0 - u) * 5.5, 0.0, 1.0))
        np.multiply(G2, fine, out=G2)
        np.multiply(G2, broad, out=G2)
        np.multiply(G2, h_env, out=G2)
        np.multiply(G2, a, out=G2)
        colA = self._aur_colA
        for c in range(3):
            np.multiply(G2, colA[c], out=H3[c])

        # ---- 副带：主带上方伴行的雾紫细绸（更窄、约六成亮）----
        yc2 = yc - 0.105 + 0.035 * np.sin(TAU * (1.15 * u - 0.02 * t) + 2.2)
        np.subtract(v, yc2, out=G)
        np.multiply(G, np.where(G > 0.0, 74.0, 20.0), out=G2)
        np.multiply(G2, G2, out=G2)
        np.negative(G2, out=G2)
        np.exp(G2, out=G2)
        s3 = 0.58 + 0.42 * (0.5 + 0.5 * np.sin(TAU * (15.0 * u - 0.05 * t) + v * 4.0))
        np.multiply(G2, s3, out=G2)
        np.multiply(G2, broad, out=G2)
        np.multiply(G2, h_env, out=G2)
        np.multiply(G2, a * 0.58, out=G2)
        colB = self._aur_colB
        for c in range(3):
            np.multiply(G2, colB[c], out=G)
            H3[c] += G

        # ---- 暖边：紧贴主带下沿的一线琥珀反光（冷极光底缘的暖色折射）----
        yc3 = yc + 0.035 + 0.010 * np.sin(TAU * (2.3 * u + 0.04 * t) + 1.1)
        np.subtract(v, yc3, out=G)
        np.multiply(G, np.where(G > 0.0, 22.0, 90.0), out=G2)
        np.multiply(G2, G2, out=G2)
        np.negative(G2, out=G2)
        np.exp(G2, out=G2)
        np.multiply(G2, h_env, out=G2)
        np.multiply(G2, a * 0.80, out=G2)
        colC = self._aur_colC
        for c in range(3):
            np.multiply(G2, colC[c], out=G)
            H3[c] += G

        # 仅 Y 轴 2× 写入光层（保留全横宽 lw 锐度，比 2D 上采样快且不糊丝缕）
        h2 = lh2 * 2
        for c in range(3):
            b3[c, 0:h2:2, :] += H3[c]
            b3[c, 1:h2:2, :] += H3[c]

    # -- 光针层：向量化投影 → 低分辨率撒点累积 → 行主序字节流 --------------
    def _splat_layer(self, t, ang_y, sc, cp, sp, cam_d, bs=0.0):
        """向量化投影全部光针 → 低分辨率撒点累积（主点 + 柔边伴随点 + 湖面倒影）。

        全程原地运算 + 低分辨率坐标直算（焦距折半，省去逐点 ×0.5），工作缓冲复用；
        主点保持针尖锐度，伴随点给针叶绒毛般的微光体积。
        """
        f = self._fir
        lw, lh = self._low_size
        k = self._low_k
        lwm = lw - 1
        lhm = lh - 1
        nbuf = lw * lh
        buf = self._pbuf
        buf.fill(0.0)
        ca = math.cos(ang_y)
        sa = math.sin(ang_y)
        B = self._sbuf
        # 风摆：两层低频 + 枝梢权重（越靠梢摆幅越大），相位已在建模时预乘
        s = B["s"]
        np.add(f["xs"], t * 1.15, out=s)
        s += f["ph6"]
        np.sin(s, out=s)
        s *= f["sw38"]
        s2 = B["s2"]
        np.add(f["ph11"], t * 2.30, out=s2)
        np.sin(s2, out=s2)
        s2 *= f["sw13"]
        s += s2
        x = B["x"]; y = B["y"]; z = B["z"]
        np.multiply(s, 0.85, out=x); x += f["x"]
        np.multiply(s, -0.30, out=y); y += f["y"]
        np.multiply(s, 0.35, out=z); z += f["z"]
        rx = B["rx"]; rz = B["rz"]; tmp = B["tmp"]
        np.multiply(x, ca, out=rx); np.multiply(z, sa, out=tmp); rx -= tmp
        np.multiply(x, sa, out=rz); np.multiply(z, ca, out=tmp); rz += tmp
        if sc > 0.0:
            # 相机系星系盘：双旋臂 + 盘厚，绕盘心缓转（不被 y 轴旋转拉扯变形）。
            # 全程原地写入 B 复用缓冲（原先本分支每帧新分配 ~10 个 33k 临时数组 ≈ 数十 MB/s）。
            ga = B["ga"]; cg = B["cg"]; vg = B["vg"]
            gx = B["gx"]; gy = B["gy"]; gz = B["gz"]
            np.add(f["gphi"], t * 0.06 - ang_y * 0.35, out=ga)
            if bs > 0.0:
                # 圆形放射扩散：每颗粒子保持自己的角度 ga，只把半径从星系盘推到全屏圆盘；
                # 盘面压扁（0.64 / 0.72）同步放松成圆，深度压平避免透视把圆扯歪；
                # 放射束成分的角度被吸附到最近的束方向（随 bs 沿弧线旋入）
                mx = B["mx"]; rs = B["rs"]; gr2 = B["gr2"]
                np.multiply(f["dphi"], bs, out=mx); ga += mx
                np.multiply(f["gnorm"], 1.0 - BURST_CORE_KEEP, out=mx); mx += BURST_CORE_KEEP
                mx *= bs                                    # 推进权重：内圈略滞后 → 亮核
                np.multiply(f["gr"], 1.0 + bs * BURST_GAIN, out=gr2)      # 盘自身舒展
                np.subtract(f["fr"], gr2, out=rs); rs *= mx; rs += gr2    # 半径 = 盘 + mx·(目标 − 盘)
                np.cos(ga, out=cg); cg *= rs
                np.sin(ga, out=vg); vg *= rs; vg *= (0.64 + bs * 0.36)
                _fy = 0.72 + bs * 0.28
                _fz = 0.18 * (1.0 - bs * 0.85)
                _dx = 26.0 * math.sin(t * 0.11) * bs        # 全屏星野整体缓慢漂移
                _dy = 16.0 * math.cos(t * 0.09) * bs
            else:
                np.cos(ga, out=cg); cg *= f["gr"]
                np.sin(ga, out=vg); vg *= f["gr"]; vg *= 0.64
                _fy = 0.72
                _fz = 0.18
                _dx = 0.0
                _dy = 0.0
            np.multiply(cg, 0.885, out=gx); np.multiply(vg, 0.466, out=tmp); gx -= tmp
            gx += GAL_CX + _dx
            np.multiply(cg, 0.466, out=gy); np.multiply(vg, 0.885, out=tmp); gy += tmp
            gy *= _fy
            np.multiply(f["gh"], 1.0 + bs * BURST_THICK, out=tmp); gy += tmp
            _dip = -22.0 * math.sin(math.pi * sc)
            np.multiply(f["phase"], _dip * 0.6, out=tmp); gy += tmp
            gy += GAL_CY + _dip * 0.4 + _dy
            np.multiply(vg, _fz, out=gz)
            np.subtract(gx, rx, out=tmp); tmp *= sc; rx += tmp
            np.subtract(gy, y, out=tmp); tmp *= sc; y += tmp
            np.subtract(gz, rz, out=tmp); tmp *= sc; rz += tmp
        ry = B["ry"]; dep = B["dep"]; inv = B["inv"]; px = B["px"]; py = B["py"]
        np.multiply(y, cp, out=ry); np.multiply(rz, sp, out=tmp); ry -= tmp
        np.multiply(y, sp, out=dep); np.multiply(rz, cp, out=tmp); dep += tmp; dep += cam_d
        np.maximum(dep, 1.0, out=tmp)
        np.divide(FOV * k, tmp, out=inv)
        np.multiply(rx, inv, out=px); px += self._half_w_low
        np.multiply(ry, inv, out=py); py += self._cy_low
        # 受光（左前上冷光，按预存径向向量投影）+ 下行的流动光脉 + 呼吸闪烁 + 景深衰减
        lam = B["lam"]
        la = sa * 0.80 - ca * 0.52
        lb = sa * 0.52 + ca * 0.80
        np.multiply(f["ux"], la, out=lam); np.multiply(f["uz"], lb, out=tmp); lam += tmp
        np.clip(lam, -1.0, 1.0, out=lam); lam *= 0.42; lam += 0.58
        np.multiply(y, -0.046, out=tmp); tmp += f["ph16"]; tmp += t * 2.05
        np.sin(tmp, out=tmp); tmp *= 0.17; tmp += 0.88; lam *= tmp
        np.add(f["ph23"], t * 2.4, out=tmp); np.sin(tmp, out=tmp)
        tmp *= 0.15; tmp += 0.86; lam *= tmp
        np.multiply(dep, -0.0022, out=tmp); tmp += 2.068   # (940 - dep) * 0.0022
        np.clip(tmp, 0.0, 1.0, out=tmp); tmp *= 0.65; tmp += 0.35; lam *= tmp
        w = B["w"]
        np.multiply(f["amp"], lam, out=w); w *= self._splat_gain
        if bs > 0.0:
            w *= (1.0 + bs * BURST_BRIGHT)      # 铺开后单位面积粒子变稀，按比例回补亮度
            np.multiply(f["boost"], bs, out=tmp); tmp += 1.0; w *= tmp   # 亮核 / 放射束额外提亮
        w *= (dep > 150.0)
        w *= (px >= 0.0) & (px <= lwm) & (py >= 0.0) & (py <= lhm)
        # → 亚像素双线性撒点：按小数坐标把光针摊到相邻 4 像素（移动连续、不整格跳动）
        np.clip(px, 0.0, float(lwm) - 0.999, out=px)
        np.clip(py, 0.0, float(lhm) - 0.999, out=py)
        pxf = B["pxf"]; pyf = B["pyf"]; wx = B["wx"]; wy = B["wy"]
        np.floor(px, out=pxf); np.subtract(px, pxf, out=wx)
        np.floor(py, out=pyf); np.subtract(py, pyf, out=wy)
        idx = B["idx"]; idi = B["idi"]
        np.copyto(idx, pyf, casting="unsafe"); idx *= lw
        np.copyto(idi, pxf, casting="unsafe"); idx += idi
        r0, r1, r2 = self._rgb
        if bs > 0.0:
            # 星云混色：随 bs 把一部分光针渐染成多彩星屑（原地复用缓冲，零分配）
            bi = B["bi"]; tp = B["ct"]
            np.multiply(self._neb_w, bs, out=bi)
            c0 = B["c0"]; c1 = B["c1"]; c2 = B["c2"]
            nr = self._neb_rgb
            np.subtract(1.0, bi, out=c0); np.multiply(r0, c0, out=c0)
            np.multiply(nr[0], bi, out=tp); c0 += tp; np.multiply(c0, w, out=c0)
            np.subtract(1.0, bi, out=c1); np.multiply(r1, c1, out=c1)
            np.multiply(nr[1], bi, out=tp); c1 += tp; np.multiply(c1, w, out=c1)
            np.subtract(1.0, bi, out=c2); np.multiply(r2, c2, out=c2)
            np.multiply(nr[2], bi, out=tp); c2 += tp; np.multiply(c2, w, out=c2)
            a0, a1, a2 = c0, c1, c2
        else:
            a0 = r0 * w; a1 = r1 * w; a2 = r2 * w
        # 四角权重 + 角点索引（i10=右邻，i01=下邻，i11=右下）
        wx1 = B["wx1"]; wy1 = B["wy1"]
        np.subtract(1.0, wx, out=wx1); np.subtract(1.0, wy, out=wy1)
        c00 = B["c00"]; c10 = B["c10"]; c01 = B["c01"]; c11 = B["c11"]
        np.multiply(wx1, wy1, out=c00); np.multiply(wx, wy1, out=c10)
        np.multiply(wx1, wy, out=c01); np.multiply(wx, wy, out=c11)
        i10 = B["i10"]; i01 = B["i01"]; i11 = B["i11"]
        np.add(idx, 1, out=i10); np.add(idx, lw, out=i01); np.add(i10, lw, out=i11)
        ct = B["ct"]
        for _ci, _a in ((0, a0), (1, a1), (2, a2)):
            _bc = buf[_ci]
            np.multiply(_a, c00, out=ct); np.add.at(_bc, idx, ct)
            np.multiply(_a, c10, out=ct); np.add.at(_bc, i10, ct)
            np.multiply(_a, c01, out=ct); np.add.at(_bc, i01, ct)
            np.multiply(_a, c11, out=ct); np.add.at(_bc, i11, ct)
        # 柔边伴随点：相邻低分辨率像素补一份弱光（针尖锐 + 针身绒）
        cw = f["cw"]; idc = B["idc"]
        np.add(idx, self._fir_off, out=idc)
        np.clip(idc, 0, nbuf - 1, out=idc)
        np.add.at(buf[0], idc, a0 * cw)
        np.add.at(buf[1], idc, a1 * cw)
        np.add.at(buf[2], idc, a2 * cw)
        # 湖面倒影（隔点采样即可，倒影本身是柔晕）：
        # 镜像 y 后重投影 + 每点独立涟漪横移 + 越远离岸越淡
        if sc < 0.92:              # 散开越过 ~0.92 后树已悬成星河：倒影随淡出归零并整段跳过
            sl = self._refl_sl
            R = self._rbuf
            ys = R["ys"]; off2 = R["off2"]; rt = R["tmp"]
            np.copyto(ys, y[sl])
            np.multiply(ys, -2.0, out=off2); off2 += 2.0 * FLOOR_Y
            ry2 = R["ry2"]; dep2 = R["dep2"]; inv2 = R["inv2"]
            np.multiply(off2, cp, out=rt); np.add(ry[sl], rt, out=ry2)
            np.multiply(off2, sp, out=rt); np.add(dep[sl], rt, out=dep2)
            np.maximum(dep2, 1.0, out=rt); np.divide(FOV * k, rt, out=inv2)
            rip = R["rip"]
            np.multiply(ys, 0.105, out=rip); rip += f["ph26"][sl]; rip += t * 1.7
            np.sin(rip, out=rip); rip *= 1.2
            np.multiply(ys, 0.038, out=rt); rt -= t * 0.9; np.sin(rt, out=rt); rt *= 1.3; rip += rt
            pix = R["px2"]; piy = R["py2"]
            np.multiply(rx[sl], inv2, out=pix); pix += self._half_w_low; pix += rip
            np.multiply(ry2, inv2, out=piy); piy += self._cy_low
            fade = R["fade"]
            # 倒影自地平线起 104 屏幕像素内渐隐（低分辨率下标：×1/(104k)，与分辨率无关）
            np.multiply(piy, -1.0 / (104.0 * k), out=fade)
            fade += 1.0 + HORIZON_Y / 104.0
            np.clip(fade, 0.0, 1.0, out=fade); fade *= fade
            w2 = R["w2"]
            np.multiply(w[sl], 0.50, out=w2); w2 *= fade; w2 *= (1.0 - sc * 1.087)
            # 阈值必须是"低分辨率坐标下的地平线" HORIZON_Y * k：早先写死 0.5（=302）在
            # _low_div=3（lh=250）下恒大于画布高度，宽屏倒影被整片清零；改回按 k 换算后
            # 倒影落在 piy∈(201,250]（屏幕 604~750 的湖面区）重新可见。
            w2 *= (piy > HORIZON_Y * k) & (dep2 > 150.0) & (pix >= 0.0) & (pix <= lwm) \
                & (piy >= 0.0) & (piy <= lhm)
            np.clip(pix, 0.0, float(lwm), out=pix)
            np.clip(piy, 0.0, float(lhm), out=piy)
            idx2 = R["idx2"]; idi2 = R["idi2"]
            np.copyto(idx2, piy, casting="unsafe"); idx2 *= lw
            np.copyto(idi2, pix, casting="unsafe"); idx2 += idi2
            np.add.at(buf[0], idx2, r0[sl] * w2)
            np.add.at(buf[1], idx2, r1[sl] * w2)
            np.add.at(buf[2], idx2, r2[sl] * w2)

        # ---- 金色螺旋灯带：并入撒点层（NumPy 向量化，零 Python 逐灯开销）----
        g = self._gar
        G = self._gar_buf
        gx = G["x"]; gy = G["y"]; gz = G["z"]
        np.copyto(gx, g["x"]); np.copyto(gy, g["y"]); np.copyto(gz, g["z"])
        if sc > 0.0:
            ga = g["gphi"] + (t * 0.06 - ang_y * 0.35)
            cg = G["a"]; np.cos(ga, out=cg)
            vg = G["b"]; np.sin(ga, out=vg)
            rad = G["c"]
            if bs > 0.0:
                # 圆形放射：与光针同一套规则（保持角度、只推半径；盘面压扁放松成圆；束成分角度吸附）
                mx = G["mx"]; np.multiply(g["dphi"], bs, out=mx)
                np.cos(ga + mx, out=cg); np.sin(ga + mx, out=vg)
                np.multiply(g["gnorm"], 1.0 - BURST_CORE_KEEP, out=mx)
                mx += BURST_CORE_KEEP; mx *= bs
                np.multiply(g["gr"], 1.0 + bs * BURST_GAIN, out=rad)
                np.subtract(g["fr"], rad, out=G["d"]); G["d"] *= mx; rad += G["d"]
                cg *= rad; vg *= rad
                vg *= (0.64 + bs * 0.36)
                _fy = 0.72 + bs * 0.28
                _fz = 0.18 * (1.0 - bs * 0.85)
                _dx = 26.0 * math.sin(t * 0.11) * bs
                _dy = 16.0 * math.cos(t * 0.09) * bs
            else:
                cg *= g["gr"]; vg *= g["gr"]; vg *= 0.64
                _fy = 0.72
                _fz = 0.18
                _dx = 0.0
                _dy = 0.0
            tx = G["c"]; np.multiply(cg, 0.885, out=tx)
            np.multiply(vg, 0.466, out=G["d"]); tx -= G["d"]; tx += GAL_CX + _dx
            ty = G["e"]; np.multiply(cg, 0.466, out=ty)
            np.multiply(vg, 0.885, out=G["d"]); ty += G["d"]
            ty *= _fy; ty += g["gh"] * (1.0 + bs * BURST_THICK); ty += GAL_CY + _dy
            tz = G["f"]; np.multiply(vg, _fz, out=tz)
            np.subtract(tx, gx, out=G["d"]); G["d"] *= sc; gx += G["d"]
            np.subtract(ty, gy, out=G["d"]); G["d"] *= sc; gy += G["d"]
            np.subtract(tz, gz, out=G["d"]); G["d"] *= sc; gz += G["d"]
        grx = G["rx"]; grz = G["rz"]; tmp = G["d"]
        np.multiply(gx, ca, out=grx); np.multiply(gz, sa, out=tmp); grx -= tmp
        np.multiply(gx, sa, out=grz); np.multiply(gz, ca, out=tmp); grz += tmp
        gry = G["ry"]; gdep = G["dep"]; ginv = G["inv"]
        np.multiply(gy, cp, out=gry); np.multiply(grz, sp, out=tmp); gry -= tmp
        np.multiply(gy, sp, out=gdep); np.multiply(grz, cp, out=tmp); gdep += tmp; gdep += cam_d
        np.maximum(gdep, 1.0, out=tmp)
        np.divide(FOV * k, tmp, out=ginv)
        gpx = G["px"]; gpy = G["py"]
        np.multiply(grx, ginv, out=gpx); gpx += self._half_w_low
        np.multiply(gry, ginv, out=gpy); gpy += self._cy_low
        gw = G["w"]
        np.add(g["ph6"], t * 2.6, out=gw); np.sin(gw, out=gw)
        gw *= 0.45; gw += 0.55
        gw *= g["amp"]
        gw *= (gdep > 150.0)
        gw *= (gpx >= 0.0) & (gpx <= lwm) & (gpy >= 0.0) & (gpy <= lhm)
        np.clip(gpx, 0.0, float(lwm), out=gpx)
        np.clip(gpy, 0.0, float(lhm), out=gpy)
        gidx = G["idx"]; gidi = G["idi"]
        np.copyto(gidx, gpy, casting="unsafe"); gidx *= lw
        np.copyto(gidi, gpx, casting="unsafe"); gidx += gidi
        gc = g["col"]
        ga = G["ga"]
        np.multiply(gw[None, :], gc[:, None], out=ga)      # (3, ng) 主点色 × 亮度
        # 灯带本体不再单独 add.at：已并入下方九邻域的中心权重（_gar_nb_k[0] = 2.0，
        # 等于原主点 1.0 + 中心 1.0）；gidx 经裁剪必在界内，中心 gnb 与它逐元素相同。
        # 九邻域柔边（十字 0.48、斜角 0.20）：合并为一次 add.at，
        # 小灯呈圆润的暖金光点，同时省下 24 次 Python 级 ufunc.at 调用
        gnb = G["nb"]
        np.add(gidx[None, :], self._gar_nb_off, out=gnb)
        np.clip(gnb, 0, nbuf - 1, out=gnb)
        idx_all = G["idx_all"]
        np.add(gnb[None, :, :], self._ch_off3, out=idx_all)
        w_all = G["w_all"]
        np.multiply(ga[:, None, :], self._gar_nb_k, out=w_all)
        np.add.at(buf.reshape(-1), idx_all.reshape(-1), w_all.reshape(-1))

        # ---- 冲击波光环：扩散瞬间一道冲击波 + 之后周期性的"新星脉冲" ----
        #      沿圆周撒点并入同一张低分辨率光层，放大后自带柔边（参考视频没有的一层）
        if bs > 0.0:
            _rk = self._burst_r * self._burst_inv0 * k          # 圆盘半径（低分辨率像素）
            _cx = self._half_w_low + GAL_CX * self._burst_inv0 * k
            _cy = self._cy_low + GAL_CY * self._burst_inv0 * k
            _ph = (t * BURST_PULSE_HZ) % 1.0
            for _rad, _amp in ((_rk * (bs ** 0.8), 1.6 * bs * (1.0 - bs) ** 0.6),
                               (_rk * (0.12 + 0.88 * _ph),
                                BURST_PULSE_AMP * bs * (1.0 - _ph) ** 2)):
                if _amp <= 0.01 or _rad <= 1.0:
                    continue
                _rx = self._ring_x; _ry = self._ring_y
                np.multiply(self._ring_cos, _rad, out=_rx); _rx += self._ring_rj; _rx += _cx
                np.multiply(self._ring_sin, _rad, out=_ry); _ry += self._ring_rj; _ry += _cy
                _wt = self._ring_wt
                np.multiply(self._ring_w, _amp * 85.0, out=_wt)
                _wt *= (_rx >= 0.0) & (_rx <= lwm) & (_ry >= 0.0) & (_ry <= lhm)
                np.clip(_rx, 0.0, float(lwm), out=_rx)
                np.clip(_ry, 0.0, float(lhm), out=_ry)
                _ri = self._ring_i
                np.copyto(_ri, _ry, casting="unsafe"); _ri *= lw
                np.copyto(self._ring_tmp, _rx, casting="unsafe"); _ri += self._ring_tmp
                np.add.at(buf[0], _ri, _wt)
                np.add.at(buf[1], _ri, _wt * 0.93)
                np.add.at(buf[2], _ri, _wt * 0.80)

        if bs > 0.06:
            self._add_aurora(buf, lw, lh, t, bs)
        b3 = buf.reshape(3, lh, lw)
        # 注：曾试过 Filmic 高光软压缩（暗部保通透、高光向主星核收拢），实测多花 ~2.0ms/帧
        # 且肉眼改善极小，性价比不成立，保留单次上界钳制
        np.minimum(b3, 255.0, out=b3)          # 累积量恒非负，只需压上界
        # 直接写入卷积面 _conv 的像素内存（零拷贝）：省掉 uint8 中间面 → tobytes 333KB 拷贝
        # → frombuffer 包装 → _conv.blit 三次搬运。pixels3d 的锁在 del 时释放，
        # render() 之后才对该面做 smoothscale / blit。
        _pix3 = pygame.surfarray.pixels3d(self._conv)     # (lw, lh, 3)
        np.copyto(_pix3[..., 0], b3[0].T, casting="unsafe")
        np.copyto(_pix3[..., 1], b3[1].T, casting="unsafe")
        np.copyto(_pix3[..., 2], b3[2].T, casting="unsafe")
        del _pix3

    # -- 主渲染 -----------------------------------------------------------
    def render(self, t):
        screen = self.screen
        W, H = WIDTH, HEIGHT
        half_w = W * 0.5
        pa = self.pal_assets[self.pal_idx]
        if pa is None:
            pa = self._ensure_palette_ready(self.pal_idx)
        ex = pa["extras"]
        scene = self.scene
        ADD = pygame.BLEND_RGB_ADD

        # 底图 + 树下体积光呼吸（已在 _palette_arrays 里预合成成三档，逐像素等价，
        # 每帧只剩一次整屏 blit，省掉一次全屏加色）；
        # 爆发态锁定最暗底图 bg_levels[0]：去掉竖直树心冷蓝体积光，避免中心显"竖直白柱"
        if self.current_burst > 0.15:
            ci = 0
        else:
            ci = int(1.15 + 0.95 * math.sin(t * 0.55))
            if ci < 0:
                ci = 0
            elif ci > 2:
                ci = 2
        screen.blit(pa["bg_levels"][ci], (0, 0))

        # 散开进度（Hermite 平滑）+ 过渡期轻微旋拧 + 相机
        sc_lin = self.current_scatter
        sc = sc_lin * sc_lin * (3.0 - 2.0 * sc_lin)
        ang_y = self.angle_y + sc_lin * (1.0 - sc_lin) * 0.9
        ca = math.cos(ang_y)
        sa = math.sin(ang_y)
        my_off = 0.0 if self.is_auto_cruise else (self.mouse_y - 0.5) * 0.055
        pitch = CAM_PITCH_BASE + 0.016 * math.sin(t * 0.37) + my_off
        cp = math.cos(pitch)
        sp = math.sin(pitch)
        cam_d = CAM_DEPTH + 10.0 * math.cos(t * 0.29)

        # ---- ⓪ 氛围层：流星 / 星顶光瀑 / 树脚暖金光池 / 湖面光涟漪 ----
        hwi = W >> 1
        met = ex["meteor"]
        for k in range(3):
            per = (5.6, 7.9, 6.8)[k]
            off = (0.17, 0.63, 0.42)[k]
            dur = 0.95
            phm = (t / per + off) % 1.0
            tt = phm * per
            if tt >= dur:
                continue
            pm = tt / dur
            cyc = int(t / per + off)
            h1 = math.sin(cyc * 12.9898 + k * 78.233 + 0.5) * 43758.5453
            r1 = h1 - math.floor(h1)
            h2 = math.sin(cyc * 4.1414 + k * 21.7 + 1.3) * 24634.6345
            r2 = h2 - math.floor(h2)
            r3 = (r1 * 7.13) % 1.0
            vx = 190.0 + 70.0 * r2
            vy = 105.0 + 52.0 * r1
            sdir = 0 if r1 >= 0.5 else 1
            if sdir == 0:
                mx = (0.08 + 0.50 * r2) * W + vx * tt
            else:
                mx = (0.34 + 0.58 * r2) * W - vx * tt
            my = (0.030 + 0.150 * r3) * H + vy * tt
            br = min(1.0, pm / 0.14) * (1.0 - max(0.0, (pm - 0.55) / 0.45))
            ti = 0 if br < 0.45 else (1 if br < 0.80 else 2)
            mspr = met.get((sdir, ti))
            if mspr is not None:
                sw_, sh_ = mspr.get_size()
                if sdir == 0:
                    screen.blit(mspr, (int(mx - sw_ * 0.86), int(my - sh_ * 0.72)),
                                special_flags=ADD)
                else:
                    screen.blit(mspr, (int(mx - sw_ * 0.14), int(my - sh_ * 0.72)),
                                special_flags=ADD)
        # 主星屏幕位置（光瀑对齐）
        s_ry = STAR_Y * cp
        s_dep = STAR_Y * sp + cam_d
        if s_dep > 140.0:
            star_sx = int(half_w)
            star_sy = int(CY + s_ry * (FOV / s_dep))
        else:
            star_sx, star_sy = hwi, int(CY - 250)
        if sc < 0.88:
            rti = int(1.15 + 1.05 * math.sin(t * 0.62) - sc * 1.2)
            if rti < 0:
                rti = 0
            elif rti > 2:
                rti = 2
            rsp = ex["rays"][rti]
            screen.blit(rsp, (star_sx - (rsp.get_width() >> 1), star_sy - 16),
                        special_flags=ADD)
        gy_c = int(HORIZON_Y + 28)
        if sc < 0.55:
            gti = int(1.05 + 1.0 * math.sin(t * 0.47 + 0.6) - sc * 1.6)
            if gti < 0:
                gti = 0
            elif gti > 2:
                gti = 2
            gspr = ex["ground_halo"][gti]
            screen.blit(gspr, (hwi - (gspr.get_width() >> 1), gy_c - (gspr.get_height() >> 1)),
                        special_flags=ADD)
        if sc < 0.32:
            rip = ex["ripple"]
            for k in range(3):
                u = (t * 0.135 + k * 0.3333) % 1.0
                if math.sin(math.pi * u) < 0.22:
                    continue
                rspr = rip[int(u * 8) % 8]
                screen.blit(rspr, (hwi - (rspr.get_width() >> 1),
                                   gy_c - (rspr.get_height() >> 1)), special_flags=ADD)

        # ---- ①a 装饰件（挂饰 / 照片）先投影并按深度分前后半球 ----
        #      旧版把 18 颗玻璃球 + 8 张照片全部画在光针层之后（永远"浮在树上"）且不排序；
        #      现在远半球（dep > cam_d）先画：光针随后 ADD 叠上去，像隔着一层发光的针叶
        #      透出微光；近半球仍在最上层。同半球内远 → 近排序，球体之间也正确遮挡。
        _b = self.current_burst
        bs = _b * _b * (3.0 - 2.0 * _b)          # Hermite 平滑，扩散起步/收尾更柔
        # 装饰件循环的公共常量（提到循环外，数百次调用不再重复算三角函数）
        _ang_off = t * 0.06 - ang_y * 0.35
        _drift_x = 26.0 * math.sin(t * 0.11)
        _drift_y = 16.0 * math.cos(t * 0.09)
        _iv0 = self._burst_inv0
        _gcx0 = half_w + GAL_CX * _iv0                    # 盘心屏幕坐标
        _gcy0 = CY + GAL_CY * _iv0

        def pr(x, y, z, gr, gphi, gh, deco=False, photo_k=None):
            """装饰件投影：树形坐标 ↔ 星系落点 按 sc 混合（bs>0 时沿自身角度做圆形放射）。
            deco=True 只给挂饰/照片：爆发时避开左上字标与底部提示条；灯珠/星点等小粒子
            不避让（否则左上会被整片镜像成空白，星野铺满的均匀感被挖出黑洞）。"""
            if sc > 0.0:
                ga = gphi + _ang_off
                cg_ = math.cos(ga) * gr
                vg = math.sin(ga) * gr * 0.64
                tx = cg_ * 0.885 - vg * 0.466 + GAL_CX
                ty = GAL_CY + (cg_ * 0.466 + vg * 0.885) * 0.72 + gh
                tz = vg * 0.18
                if bs > 0.0 and gr > 0.0:
                    # 固定落点（gphi/gr 哈希得到，逐件固定不闪跳，不随旋转绕圈）。
                    gn = gr / BURST_GR_REF
                    if gn > 1.0:
                        gn = 1.0
                    m_ = bs * (0.72 + 0.28 * gn)
                    h1 = math.sin(gphi * 12.9898 + gr * 78.233) * 43758.5453
                    u_ = h1 - math.floor(h1)
                    if photo_k is not None:
                        # 照片：坐上「星轨相簿」轨道座（世界坐标固定），随树体 ang_y 一起绕 y 轴公转——
                        # 转到近侧变大变低、远侧变小略高，与旋臂/光针同向同速，不再钉在屏幕上"悬浮"。
                        _oa, _orr, _oy = BURST_PHOTO_ORBIT[photo_k % len(BURST_PHOTO_ORBIT)]
                        _oa *= 0.017453292519943295
                        sx_ = math.cos(_oa) * _orr
                        sy_ = _oy + 4.5 * math.sin(t * 0.37 + photo_k * 1.9)
                        _tz2 = math.sin(_oa) * _orr
                        m_ = bs               # 照片直达轨道座，不混入旋臂落点，公转半径稳定不抖
                    elif deco:
                        # 挂饰：散落到整屏各处（哈希均匀落在安全矩形内，
                        # 底部让给提示条；落进左上字标区的镜像到右侧）。哈希必须混入世界坐标
                        # x,y,z：照片的 gr/gphi 是强相关的（同一条旋臂公式），只用 gr/gphi
                        # 哈希会挤成一列。

                        hh = math.sin(x * 0.1371 + y * 0.3117 + z * 0.1733
                                      + gphi * 12.9898 + gr * 0.7331) * 43758.5453
                        u_ = hh - math.floor(hh)
                        hh = math.sin(x * 0.0917 + y * 0.2113 + z * 0.3319
                                      + gphi * 39.3467 + gr * 11.1351 + 1.7) * 24634.6345
                        v_ = hh - math.floor(hh)
                        _px = 58.0 + (W - 116.0) * u_ + _drift_x * 0.5
                        _py = 58.0 + (H - 200.0) * v_ + _drift_y * 0.5
                        if _px < 352.0 and _py < 312.0:
                            _px = W - _px
                        # 目标屏幕坐标 → 世界坐标的精确反解（z 取相机系零平面）：爆发到位后
                        # 挂饰/照片就钉在这几个屏幕落点上，不被 ang_y 绕 y 轴旋转横向压扁。
                        _dpy = _py - CY
                        _yt = cam_d * _dpy / (cp * FOV - _dpy * sp)
                        _dept = _yt * sp + cam_d
                        if _dept < 160.0:
                            _dept = 160.0
                        _rxt = (_px - half_w) * _dept / FOV
                        sx_ = _rxt * ca
                        _sz = -_rxt * sa
                        sy_ = _yt
                        _tz2 = tz * (1.0 + bs * BURST_GAIN) * (1.0 - m_) + _sz * m_
                    else:
                        # 灯珠/星点等小粒子：保持自身角度，只把半径推到圆盘上的固定落点；
                        # 半径按该方向到屏幕安全区的距离封顶，保证不出画。
                        _cg = math.cos(ga)
                        _vg = math.sin(ga) * (0.64 + bs * 0.36)
                        _ux = _cg * 0.885 - _vg * 0.466
                        _uy = (_cg * 0.466 + _vg * 0.885) * (0.72 + bs * 0.28)
                        _un = math.hypot(_ux, _uy) or 1.0
                        _ux /= _un
                        _uy /= _un
                        _lx = (W - 90.0 - _gcx0) if _ux > 0.0 else (_gcx0 - 90.0)
                        _ly = (H - 120.0 - _gcy0) if _uy > 0.0 else (_gcy0 - 90.0)
                        _lim = min(_lx / abs(_ux) if abs(_ux) > 1e-6 else 1e9,
                                   _ly / abs(_uy) if abs(_uy) > 1e-6 else 1e9)
                        _rad = _lim * (BURST_DECO_RMIN + (BURST_DECO_RMAX - BURST_DECO_RMIN) * u_)
                        _px = _gcx0 + _ux * _rad
                        _py = _gcy0 + _uy * _rad
                        sx_ = (_px - half_w) / _iv0 + _drift_x * bs
                        sy_ = (_py - CY) / _iv0 + _drift_y * bs
                        _tz2 = tz * (1.0 + bs * BURST_GAIN) * (1.0 - m_)
                    tx = tx * (1.0 + bs * BURST_GAIN) * (1.0 - m_) + sx_ * m_
                    ty = (ty * (1.0 + bs * BURST_GAIN) + gh * bs * BURST_THICK) * (1.0 - m_) + sy_ * m_
                    tz = _tz2
                x += (tx - x) * sc
                y += (ty - y) * sc
                z += (tz - z) * sc
            rx = x * ca - z * sa
            rz = x * sa + z * ca
            ry = y * cp - rz * sp
            dep = y * sp + rz * cp + cam_d
            if dep < 160.0:
                return None
            inv = FOV / dep
            return half_w + rx * inv, CY + ry * inv, dep, inv

        halo_s = ex["halo"]
        deco_back = []       # (dep, kind, payload..., px, py)  kind 0=挂饰(slot,gs,ht,hrb) / 1=照片(med)
        deco_front = []
        _cam_split = cam_d + 4.0          # 略过半程才算背面（边缘挂饰在旋转中自然过渡）
        for (x, y, z, gr, gphi, gh, slot, wr) in scene["orn"]:
            r = pr(x, y, z, gr, gphi, gh, True)
            if r is None:
                continue
            px_, py_, dep, inv = r
            if px_ < -64.0 or px_ > W + 64.0 or py_ < -64.0 or py_ > H + 64.0:
                continue
            if bs > 0.3 and slot == 3:   # hide pearl ornament in burst (looks grey)
                continue
            raw = wr * 2.0 * inv * (1.0 - 0.18 * bs)   # 爆发态挂饰略缩，融进彩球海成"有光泽的前景主球"
            gs = GLASS_SIZES[0]
            best = 1e9
            for cand in GLASS_SIZES:
                dd = abs(cand - raw)
                if dd < best:
                    best = dd
                    gs = cand
            near = (940.0 - dep) * 0.0022
            if near < 0.0:
                near = 0.0
            elif near > 1.0:
                near = 1.0
            ht = 0 if near < 0.38 else (1 if near < 0.72 else 2)
            hrb = HALO_RBINS[1] if gs <= 22 else (HALO_RBINS[2] if gs <= 28 else
                                                 (HALO_RBINS[2] if gs <= 36 else HALO_RBINS[3]))
            item = (dep, 0, slot, gs, ht, hrb, int(px_), int(py_))
            if dep > _cam_split:
                deco_back.append(item)
            else:
                deco_front.append(item)

        best_dep = 1e9
        best_idx = None
        if self.photos:
            nph = len(self.photos)
            for (x, y, z, gr, gphi, gh, k) in scene["photos"]:
                pi = k % nph                     # 相框多于照片时循环取图，每张都可展示
                r = pr(x, y, z, gr, gphi, gh, True, photo_k=k)
                if r is None:
                    continue
                px_, py_, dep, inv = r
                if px_ < -70.0 or px_ > W + 70.0 or py_ < -70.0 or py_ > H + 70.0:
                    continue
                near = (940.0 - dep) * 0.0022
                if near < 0.0:
                    near = 0.0
                elif near > 1.0:
                    near = 1.0
                tier = 0 if near < 0.34 else (1 if near < 0.68 else 2)
                if bs > 0.08:
                    raw_w = 46.0 * inv + 36.0 * bs
                    w2 = min(BURST_PHOTO_FRAMES, key=lambda v: abs(v - raw_w))
                    med = self._burst_photo_med(pi, w2, tier, k)
                else:
                    raw_w = 40.0 * inv + 6.0 * sc
                    w2 = min(PHOTO_FRAMES, key=lambda v: abs(v - raw_w))
                    med = self.medallion(pi, w2, tier)
                item = (dep, 1, med, 0, 0, 0, int(px_), int(py_))
                deco_front.append(item)
                if dep < best_dep:
                    best_dep = dep
                    best_idx = pi
        if self.is_pinching:
            if not self._zoom_held:
                # 凝视第一帧：锁定离镜头最近的那张；凝视期间不再随树体缓转自动轮换
                self._zoom_held = True
                self.zoomed_idx = (best_idx if best_idx is not None
                                   else (self.zoomed_idx if self.zoomed_idx is not None else 0))
                self._zoom_prev_idx = None
        else:
            self._zoom_held = False
        deco_back.sort(key=lambda it: it[0], reverse=True)      # 远的先画
        deco_front.sort(key=lambda it: it[0], reverse=True)

        thread_col = ex["thread"]
        line_k = 1.0 - sc * 4.0             # 化星河时挂线自动收起（不留"天线"）
        line_col = tuple(int(c * line_k) for c in thread_col) if line_k > 0.05 else (0, 0, 0)

        def _deco_halo(items, dst):
            for it in items:
                if it[1] == 0:
                    hspr = halo_s.get((it[2], it[4], it[5]))
                    if hspr is not None:
                        dst.append((hspr, (it[6] - (hspr.get_width() >> 1),
                                           it[7] - (hspr.get_height() >> 1)), None, ADD))

        def _deco_draw(items, want=-1):
            """want=-1 全画（远半球）；0 只画挂饰；1 只画照片。
            照片改到泛光之后画：泛光是 16 帧分步重建的（滞后 ~0.27s），照片公转/回收时
            亮金框会在泛光里拖出半透明的"鬼影方框"；移出泛光源后鬼影根除，照片本身仍有背光柔晕。"""
            for it in items:
                if want >= 0 and it[1] != want:
                    continue
                px_ = it[6]
                py_ = it[7]
                if it[1] == 0:
                    gs = it[3]
                    gspr = ex["glass"][it[2]].get(gs)
                    if gspr is None:
                        continue
                    rr = gs >> 1
                    if line_k > 0.05:
                        pygame.draw.line(screen, line_col, (px_, py_ - rr - 10), (px_, py_ - rr + 2), 1)
                    screen.blit(gspr, (px_ - rr, py_ - rr))
                else:
                    med = it[2]
                    hw = med.get_width() >> 1
                    hh = med.get_height() >> 1
                    if line_k > 0.05:
                        pygame.draw.line(screen, line_col, (px_, py_ - hh - 13), (px_, py_ - hh + 4), 1)
                    if bs > 0.05:
                        pg = ex.get("photo_glow")
                        if pg is not None:
                            gw_, gh_ = pg.get_size()
                            screen.blit(pg, (px_ - (gw_ >> 1), py_ - (gh_ >> 1)),
                                        special_flags=ADD)
                    screen.blit(med, (px_ - hw, py_ - hh))
                    if bs > 0.05 and px_ - hw < 452 and py_ - hh < 350:
                        # 公转经过左上字标区：照片压在标题后"沉"下去（压暗），标题始终清晰可读
                        _dz = min(452.0 - (px_ - hw), 350.0 - (py_ - hh))
                        if _dz > 0.0:
                            _shm = self.__dict__.setdefault("_deco_shade", {})
                            _szk = med.get_size()
                            _ssh = _shm.get(_szk)
                            if _ssh is None:
                                _ssh = pygame.Surface(_szk, pygame.SRCALPHA)
                                _ssh.fill((5, 8, 18, 255))
                                _shm[_szk] = _ssh
                            _ssh.set_alpha(int(165.0 * min(1.0, _dz / 70.0)))
                            screen.blit(_ssh, (px_ - hw, py_ - hh))

        if deco_back:
            # 远半球：光晕先加色，再画挂线 + 球体 / 照片；随后叠加的光针隔着一层暖光盖上去
            _hb = []
            _deco_halo(deco_back, _hb)
            if _hb:
                screen.blits(_hb, doreturn=0)
            _deco_draw(deco_back)

        # ---- ① 光针层：撒点 → 零拷贝取面 → 平滑放大加色 ----
        self._splat_layer(t, ang_y, sc, cp, sp, cam_d, bs)   # 原地直接写入 self._conv（零拷贝）
        if sc < ROI_MAX_SC:
            # 树形态：只放大中间 ROI（像素量约腰斩）
            pygame.transform.smoothscale(self._conv.subsurface(self._roi_low),
                                         self._roi_up_size, self._up_roi)
            screen.blit(self._up_roi, (self._roi_dst_x, 0), special_flags=ADD)
        else:
            pygame.transform.smoothscale(self._conv, (W, H), self._up)
            screen.blit(self._up, (0, 0), special_flags=ADD)
        if bs > 0.02:
            # 底部宽幅橙金地平光（横跨湖面，随扩散进度放宽渐亮）
            _wd, _ws = ex["burst_warm"][min(2, int(bs * 2.999))]
            _wy = int(H * 0.86 + 4.0 * math.sin(t * 0.43))
            screen.blit(_ws, (int(half_w - _wd * 0.5), _wy - (_ws.get_height() >> 1)),
                        special_flags=ADD)
            # 中心偏下横宽暖金光云云团（1.9:1 椭圆，彻底替代竖直白柱）
            _gd, _gs = ex["core_glow"][min(2, int(bs * 2.999))]
            _gx = half_w + GAL_CX * 0.6 + _drift_x * bs * self._burst_inv0 * 0.6
            _gy = H * 0.56 + _drift_y * bs * self._burst_inv0 * 0.6
            screen.blit(_gs, (int(_gx - _gd * 0.5), int(_gy - (_gs.get_height() >> 1))),
                        special_flags=ADD)
        blits = []
        bapp = blits.append
        _deco_halo(deco_front, blits)   # 正面挂饰光晕并入加色批（与球体同批先后无所谓）

        # ---- ② 暖色灯珠（呼吸明灭）----
        bulb_s = ex["bulb"]
        for (x, y, z, gr, gphi, gh, ph, base_ti) in scene["bulbs"]:
            r = pr(x, y, z, gr, gphi, gh)
            if r is None:
                continue
            px_, py_, dep, inv = r
            if px_ < -26.0 or px_ > W + 26.0 or py_ < -26.0 or py_ > H + 26.0:
                continue
            near = (940.0 - dep) * 0.0022
            if near < 0.0:
                near = 0.0
            elif near > 1.0:
                near = 1.0
            breath = 0.5 + 0.5 * math.sin(t * 1.9 + ph * 6.283 + 1.2 * math.sin(t * 0.7 + ph * 9.0))
            ti = int(base_ti + breath * 2.4 + near * 1.0 + 0.3)
            if ti < 0:
                ti = 0
            elif ti > 4:
                ti = 4
            rb = 6 if near < 0.42 else (8 if near < 0.72 else 12)
            spr = bulb_s.get((ti, rb)) or bulb_s[(ti, 8)]
            bapp((spr, (int(px_) - (spr.get_width() >> 1), int(py_) - (spr.get_height() >> 1)), None, ADD))

        # ---- ③ 冷星点（短促闪烁）----
        spark_s = ex["spark"]
        for (x, y, z, gr, gphi, gh, ph) in scene["sparks"]:
            r = pr(x, y, z, gr, gphi, gh)
            if r is None:
                continue
            px_, py_, dep, inv = r
            if px_ < -22.0 or px_ > W + 22.0 or py_ < -22.0 or py_ > H + 22.0:
                continue
            near = (940.0 - dep) * 0.0022
            if near < 0.0:
                near = 0.0
            elif near > 1.0:
                near = 1.0
            tws = 0.5 + 0.5 * math.sin(t * 2.6 + ph * 6.283)
            ti = 1 + int(tws * tws * 3.2 + near * 0.6)
            if ti > 4:
                ti = 4
            rb = 4 if near < 0.45 else (6 if near < 0.70 else (8 if near < 0.88 else 12))
            spr = spark_s.get((ti, rb)) or spark_s[(2, 6)]
            bapp((spr, (int(px_) - (spr.get_width() >> 1), int(py_) - (spr.get_height() >> 1)), None, ADD))

        # ---- ③b 景深星尘 + 金屑（仅爆发态）：近景大虚焦光斑 / 中景柔光球 / 远景微尘 + 金屑星芒 ----
        # NumPy 批量投影（Z 纵深做轻微视差），尺寸/亮度按预分层查扁平 LUT，一次 blits 合批。
        # 随 bs 从树心飞散铺满全屏，缓慢漂移 + 独立呼吸明灭。
        if bs > 0.04:
            orb_lut = ex.get("orb_lut")
            chip_lut = ex.get("chip_lut")
            if orb_lut is not None and chip_lut is not None:
                S = scene["orb_sea"]
                e_b = bs
                ox = S["x0"] + (S["bx"] - S["x0"]) * e_b + np.sin(t * 0.22 + S["ph"]) * (S["dr"] * e_b)
                oy = S["y0"] + (S["by"] - S["y0"]) * e_b + np.cos(t * 0.19 + S["ph"]) * (S["dr"] * 0.7 * e_b)
                oz = S["z0"] + (S["bz"] - S["z0"]) * e_b
                # 随树体轻微旋转（0.22 倍角）产生 3D 视差，不抢树 / 照片的旋转主导感
                ca_s = math.cos(ang_y * 0.22)
                sa_s = math.sin(ang_y * 0.22)
                rx_s = ox * ca_s - oz * sa_s
                rz_s = ox * sa_s + oz * ca_s
                ry_s = oy * cp - rz_s * sp
                dep_s = oy * sp + rz_s * cp + cam_d
                inv_s = FOV / np.maximum(dep_s, 120.0)
                px_s = half_w + rx_s * inv_s
                py_s = CY + ry_s * inv_s
                vis = np.flatnonzero((dep_s > 140.0) & (px_s > -32.0) & (px_s < W + 32.0)
                                     & (py_s > -32.0) & (py_s < H + 32.0))
                if vis.size:
                    sz_f = S["sz"][vis] + (inv_s[vis] - 0.98) * 1.4
                    tw_s = (0.5 + 0.5 * np.sin(t * S["spd"][vis] + S["ph"][vis])) * e_b
                    sl_v = S["slot"][vis]
                    sz_o = np.clip(sz_f, 0.0, 3.0).astype(np.int32)
                    ti_o = np.clip(S["ti"][vis] + (tw_s * 1.25).astype(np.int32), 0, 2)
                    ki_o = (sl_v * 36 + S["sh"][vis] * 12 + sz_o * 3 + ti_o).tolist()
                    sz_c = np.clip(S["sz"][vis], 0.0, 2.0).astype(np.int32)
                    ti_c = (tw_s > 0.30).astype(np.int32)
                    ki_c = (sl_v * 6 + sz_c * 2 + ti_c).tolist()
                    ix_l = px_s[vis].astype(np.int32).tolist()
                    iy_l = py_s[vis].astype(np.int32).tolist()
                    om_l = (S["chip"][vis] == 0).tolist()
                    for x_, y_, is_orb, ko, kc in zip(ix_l, iy_l, om_l, ki_o, ki_c):
                        spr, hw_, hh_ = orb_lut[ko] if is_orb else chip_lut[kc]
                        bapp((spr, (x_ - hw_, y_ - hh_), None, ADD))

        # ---- ④ 悬浮星尘 ----
        dust_s = ex["dust"]
        for (x, y, z, gr, gphi, gh, ph, bti) in scene["dust"]:
            yy_ = y + 5.0 * math.sin(t * 0.6 + ph * 6.283)
            r = pr(x, yy_, z, gr, gphi, gh)
            if r is None:
                continue
            px_, py_, dep, inv = r
            if px_ < -16.0 or px_ > W + 16.0 or py_ < -16.0 or py_ > H + 16.0:
                continue
            near = (940.0 - dep) * 0.0022
            if near < 0.0:
                near = 0.0
            elif near > 1.0:
                near = 1.0
            rb = SNOW_RBINS[0] if near < 0.45 else (SNOW_RBINS[1] if near < 0.75 else SNOW_RBINS[2])
            ti = min(3, bti + int(0.5 + 0.5 * math.sin(t * 1.7 + ph * 12.0) + near * 0.4))
            spr = dust_s.get((ti, rb)) or dust_s[(1, 6)]
            bapp((spr, (int(px_) - (spr.get_width() >> 1), int(py_) - (spr.get_height() >> 1)), None, ADD))

        # ---- ④b 暖金余烬：沿树冠螺旋上升的火星，到顶渐隐 ----
        if sc < 0.90:               # 散开后余烬已淡到 0（fadea=(1-sc)≤0.1），整段跳过
            for (phi, rrk, y0, spd, wob, ph_, esz) in scene["embers"]:
                u = (y0 + t * spd) % 1.0
                yy_ = TREE_BOT_Y + 26.0 - (TREE_BOT_Y - TREE_TOP_Y + 58.0) * u
                sk = (yy_ - TREE_TOP_Y) / (TREE_BOT_Y - TREE_TOP_Y)
                if sk < 0.0:
                    sk = 0.0
                elif sk > 1.0:
                    sk = 1.0
                env = (8.0 + R_BOT * (sk ** 1.12)) * rrk
                ang = phi + t * 0.15 + wob * math.sin(t * 1.15 + ph_ * 6.283)
                ex_ = math.cos(ang) * env
                ez_ = math.sin(ang) * env
                erx = ex_ * ca - ez_ * sa
                erz = ex_ * sa + ez_ * ca
                ery = yy_ * cp - erz * sp
                edep = yy_ * sp + erz * cp + cam_d
                if edep < 170.0:
                    continue
                einv = FOV / edep
                spx = half_w + erx * einv
                spy = CY + ery * einv
                if spx < -18.0 or spx > W + 18.0 or spy < -18.0 or spy > H + 18.0:
                    continue
                a_in = min(1.0, u / 0.10)
                a_out = min(1.0, (1.0 - u) / 0.24)
                fadea = a_in * a_out * (1.0 - sc)
                if fadea < 0.10:
                    continue
                twk = 0.5 + 0.5 * math.sin(t * 2.9 + ph_ * 21.0 + wob * 4.0)
                ti = int(0.6 + 2.6 * twk * fadea + 0.4)
                if ti < 0:
                    ti = 0
                elif ti > 4:
                    ti = 4
                erb = 6 if fadea < 0.55 else (12 if (esz == 2 and fadea >= 0.8) else 8)
                spr = bulb_s.get((ti, erb)) or bulb_s[(ti, 8)]
                bapp((spr, (int(spx) - (spr.get_width() >> 1),
                            int(spy) - (spr.get_height() >> 1)), None, ADD))

        # ---- ④c 枝头碎钻：针尖钻石反光，短促爆闪 ----
        glint_s = ex["glint"]
        for (x, y, z, gr, gphi, gh, ph, gb) in scene["glints"]:
            r = pr(x, y, z, gr, gphi, gh)
            if r is None:
                continue
            px_, py_, dep, inv = r
            if px_ < -16.0 or px_ > W + 16.0 or py_ < -16.0 or py_ > H + 16.0:
                continue
            sw_ = math.sin(t * 1.33 + ph * 6.283 + 0.6 * math.sin(t * 0.5 + ph * 8.0))
            if sw_ <= 0.25:
                continue
            tw = (sw_ - 0.25) * (1.0 / 0.75)
            ti = int(0.15 + tw * tw * tw * 3.2)
            if ti > 3:
                ti = 3
            rb = 5 if gb < 2 else 8
            spr = glint_s.get((ti, rb)) or glint_s[(ti, 8)]
            bapp((spr, (int(px_) - (spr.get_width() >> 1),
                        int(py_) - (spr.get_height() >> 1)), None, ADD))

        # ---- ⑦ 主星：星环 / 七颗环绕卫星 / 拉丝 / 八芒星四档呼吸 ----
        # 散开时光针/挂饰/照片都落向星系盘，主星与主星环也一并归入星系核中心
        sr = pr(0.0, STAR_Y + 4.0 * math.sin(t * 0.8), 0.0, 0.0, 0.0, 0.0)
        if sr is None:
            star_px, star_py, sscale = int(half_w), int(CY - 250), 0.9
        else:
            star_px, star_py, sscale = int(sr[0]), int(sr[1]), sr[3]

        ring = ex["ring"]
        bapp((ring, (star_px - (ring.get_width() >> 1),
                     star_py - (ring.get_height() >> 1) + 2), None, ADD))
        for k in range(N_SAT):
            a = ang_y * 1.3 + k * (TAU / N_SAT) + t * 0.28
            sn = math.sin(a)
            bxp = star_px + 72.0 * math.cos(a) * sscale
            byp = star_py + 2.0 + 72.0 * sn * 0.21 * sscale
            bti = 2 if sn > 0.25 else (1 if sn > -0.35 else 0)
            spr = dust_s.get((bti, 6)) or dust_s[(1, 6)]
            bapp((spr, (int(bxp) - (spr.get_width() >> 1),
                        int(byp) - (spr.get_height() >> 1)), None, ADD))
        flares = ex["flare"]
        if sc < 0.45:
            fi = int(1.05 + 0.95 * math.sin(t * 1.25))
            if fi < 0:
                fi = 0
            elif fi > 2:
                fi = 2
            fl = flares[fi]
            bapp((fl, (star_px - (fl.get_width() >> 1), star_py - (fl.get_height() >> 1)), None, ADD))
        stars = ex["star"]
        si = int(1.5 + 1.5 * math.sin(t * 1.65))
        if si < 0:
            si = 0
        elif si > 3:
            si = 3
        sspr = stars[si]
        bapp((sspr, (star_px - (sspr.get_width() >> 1), star_py - (sspr.get_height() >> 1)), None, ADD))

        # ---- ⑧ 雪：远层细雪 + 近层散景雪片 ----
        for (fx, fy, spd, drift, bi, ph) in scene["snow_far"]:
            py_ = ((fy + t * spd / H) % 1.0) * H
            px_ = ((fx + t * drift / W + 0.010 * math.sin(t * 0.45 + ph)) % 1.0) * W
            ti = 1 + int((0.5 + 0.5 * math.sin(t * 1.3 + ph * 3.0)) * 1.8 + 0.2)
            if ti > 3:
                ti = 3
            rb = SNOW_RBINS[bi]
            spr = dust_s.get((ti, rb)) or dust_s[(2, 6)]
            bapp((spr, (int(px_) - (spr.get_width() >> 1), int(py_) - (spr.get_height() >> 1)), None, ADD))
        bokeh_s = ex["bokeh"]
        for (fx, fy, spd, drift, bi, ph, bright) in scene["snow_near"]:
            if bs > 0.2:
                continue
            py_ = ((fy + t * spd / H) % 1.0) * H
            px_ = ((fx + t * drift / W + 0.028 * math.sin(t * 0.33 + ph)) % 1.0) * W
            spr = bokeh_s[bi][0 if bright < 0.62 else 1]
            bapp((spr, (int(px_) - (spr.get_width() >> 1), int(py_) - (spr.get_height() >> 1)), None, ADD))

        if blits:
            screen.blits(blits, doreturn=0)

        _deco_draw(deco_front, 0)       # 正面挂饰（光针与泛光之前）
        # ---- ⑨ 双尺度泛光 ----
        self._apply_bloom()
        _deco_draw(deco_front, 1)       # 正面照片：泛光之后画，免得分步泛光把移动的金框拖成鬼影

        # ---- ⑨b 电影感收尾：暗角已烘焙进夜空底图（省去每帧一次全屏乘法混合）----

        # ---- ⑨c 切配色「极光拂幕」：0.35s 内一道当前配色的柔光竖带从左扫到右 ----
        #      画在场景与泛光之上、放大卡片与 HUD 之下：HUD 永远完整盖在最上层，
        #      不再用旧帧快照遮挡（旧做法会把新旧 HUD / 提示条竖向劈成两半，还多一次全屏 copy）
        if self._pal_wipe_active and self._pal_wipe_ribbon is not None:
            u = (time.perf_counter() - self._pal_wipe_t0) / 0.35
            if u >= 1.0 or u < 0.0:
                self._pal_wipe_active = False
                self._pal_wipe_ribbon = None
            else:
                e = u * u * (3.0 - 2.0 * u)
                wx = int(e * (W + 64)) - 32
                screen.blit(self._pal_wipe_ribbon, (wx - 32, 0), special_flags=ADD)

        # ---- ⑩ 照片凝视 / HUD ----
        if self.zoomed_idx is not None and self.zoom_progress > 0.02:
            self._draw_zoom(self.zoomed_idx, self.zoom_progress, t)
        self._draw_hud(t)

    # -- 泛光（1/4 紧致高光 + 1/8 宽空气晕；重建拆成两帧交替摊平尖峰）----
    def _apply_bloom(self):
        if self._bloom is None:
            # 首帧：同步跑完 8 步（全部写入预建复用面），此后只走分帧增量重建
            for s in range(8):
                self._pump_bloom_step(s)
            self._bl_tmp.clear()
            self._bloom_tick = 0
            self._bloom_fast = 0
            self._bloom_phase = 0
        elif not (self.mouse_pinch or self.is_pinching or self.zoom_progress > 0.02):
            # 照片凝视 / 淡出期间屏幕已被压暗，锁住泛光刷新（仍显示已有泛光），
            # 省下每帧的分步重建开销，让放大/淡出更稳
            if self._bloom_fast > 0:
                self._bloom_fast -= 1
                run_step = True                       # 切配色后 8 帧：每帧推进，8 帧内完成换血
            else:
                self._bloom_phase ^= 1
                run_step = (self._bloom_phase == 0)   # 稳态：16 帧一轮（柔光晕 3.7Hz 足够，开销减半）
            if run_step:
                slot = self._bloom_tick & 7
                if slot == 0:
                    self._bl_tmp.clear()
                self._pump_bloom_step(slot)
                self._bloom_tick += 1
        self.screen.blit(self._bloom, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def _pump_bloom_step(self, slot):
        """泛光增量重建（8 步）：全部写入预建复用面 / 数组，稳态每 16 帧一轮，每步 0.2~0.9ms。
        旧版每轮新建 6 个 Surface（含 1333×750 全屏面）再 make_surface，是周期性的分配/GC
        抖动来源；现在零逐轮分配（仅两次 187KB 的 surfarray 读取，数组本身也不保留）。"""
        T = self._bl_tmp
        w2, h2 = WIDTH // 2, HEIGHT // 2
        w4, h4 = WIDTH // 4, HEIGHT // 4
        w8, h8 = WIDTH // 8, HEIGHT // 8
        if slot == 0:
            pygame.transform.scale(self.screen, (w2, h2), self._bl_s2)
        elif slot == 1:
            pygame.transform.smoothscale(self._bl_s2, (w4, h4), self._bl_s4)
        elif slot == 2:
            pygame.transform.smoothscale(self._bl_s4, (w8, h8), self._bl_s8)
            T["a4"] = pygame.surfarray.array3d(self._bl_s4)
        elif slot == 3:
            pygame.transform.smoothscale(self._bl_s8, (w4, h4), self._bl_s8u)
            T["a8"] = pygame.surfarray.array3d(self._bl_s8u)
        elif slot == 4:
            a4 = T.pop("a4")
            a8 = T.pop("a8")
            m = self._bl_m
            t16 = self._bl_t16
            # 紧致高光（阈值 152，权 25）+ 宽晕（阈值 124，权 33），合并 //100
            np.maximum(a4, 152, out=t16); t16 -= 152
            np.multiply(t16, 25, out=m)           # int(round(55 * 0.46))
            np.maximum(a8, 124, out=t16); t16 -= 124
            t16 *= 33                             # int(round(72 * 0.46))
            m += t16
            m //= 100
        elif slot == 5:
            m = self._bl_m
            tr, tg, tb = self._bloom_tint         # 256 定点，随配色刷新
            o32 = self._bl_o32
            ps = pygame.surfarray.pixels3d(self._bl_small)
            for ch, tc in ((0, tr), (1, tg), (2, tb)):
                np.multiply(m[..., ch], tc, out=o32)
                o32 >>= 8
                np.minimum(o32, 255, out=o32)
                ps[..., ch] = o32
            del ps
        elif slot == 6:
            pygame.transform.smoothscale(self._bl_small, (w2, h2), self._bl_sw)
        elif slot == 7:
            pygame.transform.scale(self._bl_sw, (WIDTH, HEIGHT), self._bl_full)
            self._bloom = self._bl_full


    # -- 照片凝视：玻璃勋章放大 + 柔和落影 + 画廊式题注 ---------------------
    def _zoom_step(self, step):
        """放大览片时切到相邻照片：到头即停（不绕回，避免循环重复），
        新卡从滑动方向推入并淡入盖住旧卡，旧卡反向轻推。"""
        if self.zoomed_idx is None or len(self.photos) < 2:
            return False
        now = time.monotonic()
        if self._zoom_prev_idx is not None and (now - self._zoom_anim_t0) < ZOOM_SWAP_DUR * 0.9:
            return False                     # 上一段过渡未收尾，忽略连按，防画面拖影
        nxt = self.zoomed_idx + step
        if nxt < 0 or nxt >= len(self.photos):
            return False
        self._zoom_prev_idx = self.zoomed_idx
        self.zoomed_idx = nxt
        self._zoom_anim_t0 = now
        self._zoom_dir = 1 if step > 0 else -1
        return True

    def _draw_zoom(self, idx, prog, t):
        """放大照片：固定尺寸预烘焙卡片；入场整卡上浮 + 压暗/题注淡入，
        松开后卡片随暗幕回收同步渐隐；换片时新旧卡整幅并排滑过（胶片式），落影跟着新卡走。"""
        screen = self.screen
        W, H = WIDTH, HEIGHT
        # 压暗：亮屏 × 系数（乘法混合，替代逐像素 alpha 整屏混合，省下 ~4ms/帧）
        v = int(255.0 * (1.0 - 0.745 * prog))
        self.zoom_dim.fill((v, v, 255 if v > 249 else v + 6))
        screen.blit(self.zoom_dim, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        R = self._zoom_R
        cy = int(H * 0.50) - 24 + int(4.0 * math.sin(t * 0.9))
        # 淡变系数：prog ≥ 0.55 全亮；淡出尾段用 smoothstep 渐隐，prog→0.02 时已几乎透明
        k = prog * (1.0 / 0.55)
        if k > 1.0:
            k = 1.0
        k = k * k * (3.0 - 2.0 * k)
        lift = int((1.0 - prog) * (1.0 - prog) * 26.0)
        med = self._zoom_card(idx)
        mx = (W - med.get_width()) >> 1
        my = cy - (med.get_height() >> 1) + lift
        # 换片过渡：新旧卡片整幅并排滑过（胶片式），始终保持 ZOOM_GAP 间隙，无重影/无叠化；
        # 旧卡移出的距离与新卡推入的距离相等，e→1 时旧卡恰好被新卡完全接替，收尾不跳帧。
        prev = self._zoom_prev_idx
        e = 1.0
        if prev is not None and prev != idx:
            e = (time.monotonic() - self._zoom_anim_t0) / ZOOM_SWAP_DUR
            if e >= 1.0:
                e = 1.0
                self._zoom_prev_idx = None
                prev = None
            else:
                e = e * e * (3.0 - 2.0 * e)
        swapping = (prev is not None and e < 1.0)
        dx_in = 0
        if swapping:
            pdir = float(self._zoom_dir)
            span = float(med.get_width() + ZOOM_GAP)
            dx_in = int(pdir * (1.0 - e) * span)
            dx_out = int(-pdir * e * span)

        # 落影：换片时跟着正在入场的新卡走，静止时居中
        sh = self.zoom_shadow
        sh.set_alpha(int(200 * prog))
        screen.blit(sh, (((W - sh.get_width()) >> 1) + dx_in, cy + R + 2))

        a_open = 255 if k >= 0.996 else max(1, int(255.0 * k))
        if swapping:
            old = self._zoom_card(prev)
            old.set_alpha(a_open)
            screen.blit(old, (mx + dx_out, my))
            med.set_alpha(a_open)
            screen.blit(med, (mx + dx_in, my))
        else:
            # 用 255 而非 None：set_alpha(None) 在 SDL2 下会关掉整面混合，令圆角蒙版外留白变不透明
            med.set_alpha(a_open)
            screen.blit(med, (mx, my))

        if prog > 0.55:
            a = int(255 * min(1.0, (prog - 0.55) / 0.35))
            cap_y = cy + R + 54
            if swapping:
                # 题注交接：旧编号先淡出（0→0.32），空一拍，新编号再淡入（0.68→1），两行不叠影
                if e < 0.32:
                    cap = self._zoom_caption(prev)
                    cap.set_alpha(int(a * (1.0 - e / 0.32)))
                    screen.blit(cap, ((W - cap.get_width()) >> 1, cap_y))
                elif e > 0.68:
                    cap = self._zoom_caption(idx)
                    cap.set_alpha(int(a * ((e - 0.68) / 0.32)))
                    screen.blit(cap, ((W - cap.get_width()) >> 1, cap_y))
            else:
                cap = self._zoom_caption(idx)
                cap.set_alpha(a)
                screen.blit(cap, ((W - cap.get_width()) >> 1, cap_y))

    def _zoom_caption(self, idx):
        """画廊式题注：衬线渐变大字 + 两侧渐隐金线夹住的全大写细体编号。"""
        key = ("cap", idx)
        cache = getattr(self, "_cap_cache", None)
        if cache is None:
            cache = self._cap_cache = {}
        s = cache.get(key)
        if s is not None:
            return s
        f_main = self._display_font(27)
        f_small = self._ui_font(11)
        main_raw = self._grad_text(f_main, "Merry Christmas", (250, 244, 232), (212, 194, 162))
        main_s, pm = self._with_shadow(main_raw, blur=5, off=(0, 3), alpha=160)
        eyebrow = self._tracked(f_small, "No. %02d   ·   WINTER ARCHIVE" % (idx + 1),
                                (196, 186, 164), 2.1)
        flank_w = 28
        fl = self._hairline(flank_w, col=(210, 188, 148), alpha=135, diamond=False)
        left_line = pygame.transform.flip(fl, True, False)   # 靠文字一端亮，向外渐隐

        gap = 7
        w = max(main_raw.get_width(), eyebrow.get_width() + (flank_w + 8) * 2) + 12
        h = 2 + main_raw.get_height() + gap + eyebrow.get_height() + 4
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.blit(main_s, (((w - main_raw.get_width()) >> 1) - pm, 2 - pm))
        ey = 2 + main_raw.get_height() + gap
        ex = (w - eyebrow.get_width()) >> 1
        s.blit(eyebrow, (ex, ey))
        ly = ey + ((eyebrow.get_height() - fl.get_height()) >> 1)
        s.blit(left_line, (ex - flank_w - 8, ly))
        s.blit(fl, (ex + eyebrow.get_width() + 8, ly))
        cache[key] = s
        return s

    # -- HUD：编辑级字标 / 配色提示 / 底部操作胶囊 --------------------------
    @staticmethod
    def _hud_colors():
        return (208, 192, 160), (184, 192, 212), (146, 130, 104)   # 操作词 / 说明词 / 分隔点

    def _hud_hints(self, gesture, zooming):
        """底部胶囊第二行文案（操作词, 说明词, 分隔点 三段配色），按输入方式与是否放大取不同提示。"""
        gold, txt, sep = self._hud_colors()
        if gesture:
            if zooming:
                return [("手左右滑", gold), (" 换照片", txt), ("   ·   ", sep),
                        ("松开", gold), (" 放回", txt), ("   ·   ", sep),
                        ("C", gold), (" 配色", txt), ("   ·   ", sep),
                        ("ESC", gold), (" 退出", txt)]
            return [("挥手", gold), (" 旋转", txt), ("   ·   ", sep),
                    ("张手", gold), (" 星野漫屏", txt), ("   ·   ", sep),
                    ("捏合", gold), (" 看照片", txt), ("   ·   ", sep),
                    ("C", gold), (" 配色", txt), ("   ·   ", sep),
                    ("H", gold), (" 截图", txt), ("   ·   ", sep),
                    ("ESC", gold), (" 退出", txt)]
        if zooming:
            return [("滚轮 / ← →", gold), (" 换照片", txt), ("   ·   ", sep),
                    ("左右拖动", gold), (" 也行", txt), ("   ·   ", sep),
                    ("松开右键", gold), (" 放回", txt)]
        return [("移动", gold), (" 旋转", txt), ("   ·   ", sep),
                ("左键/空格", gold), (" 化星河", txt), ("   ·   ", sep),
                ("右键", gold), (" 照片", txt), ("   ·   ", sep),
                ("C", gold), (" 配色", txt), ("   ·   ", sep),
                ("B", gold), (" 爆发", txt), ("   ·   ", sep),
                ("H", gold), (" 截图", txt), ("   ·   ", sep),
                ("ESC", gold), (" 退出", txt)]

    def _warm_hud_cache(self):
        """启动时把底部胶囊各种文案的逐字排版预先算好：运行中首次切入某状态也无重建尖峰。"""
        f_top = self._cn_font(14, light=True)
        f_bot = self._cn_font(12, light=True)
        for g in (False, True):
            for z in (False, True):
                self._rich_line(f_bot, self._hud_hints(g, z), tracking=1.0)
        states = ["光杉初成", "光羽化星河", "照片凝视"]
        states += ["照片凝视  %02d / %02d" % (k + 1, len(self.photos)) for k in range(len(self.photos))]
        modes = ["自动巡航", "鼠标互动", "手势互动", "手势待命", "手势启动中"]
        warm_cols = [(164, 174, 198), (214, 219, 235), (146, 130, 104)]
        for _pal in PALETTES:
            accent = tuple(min(255, int(c * 0.60 + 240 * 0.40)) for c in _pal.get("warm", (255, 204, 138)))
            self._tracked(f_top, _pal["name"], accent, 1.1)
        for t in states:
            self._tracked(f_top, t, warm_cols[0], 1.1)
        for t in modes:
            self._tracked(f_top, t, warm_cols[1], 1.1)
        self._tracked(f_top, "   ·   ", warm_cols[2], 1.1)

    def _save_shot(self):
        """H 键：把不含 HUD / 提示条的当前画面存成 PNG（展示、对比、做封面用）。
        主线程只复制一份独立副本（~0.3ms），PNG 编码与写盘放后台线程，按 H 不卡帧。"""
        try:
            os.makedirs(self._shot_dir, exist_ok=True)
            name = "shot_%s_%03d.png" % (time.strftime("%Y%m%d_%H%M%S"),
                                         int(time.time() * 1000) % 1000)
            path = os.path.join(self._shot_dir, name)
            snap = self.screen.copy()          # 副本独立于显示面，后台线程只读它

            def _write():
                try:
                    pygame.image.save(snap, path)
                    print("[截图] 已保存", path)
                except Exception as e:
                    print("[截图] 失败", e)

            threading.Thread(target=_write, name="shot-save", daemon=True).start()
            self._show_toast("已保存画面", name, hold=1.6)
        except Exception as e:
            print("[截图] 失败", e)

    def _draw_hud(self, t):
        if self._shot_pending:
            # HUD 尚未绘制，此刻的 screen 正是"纯净画面"
            self._shot_pending = False
            self._save_shot()
        if not self.show_hud:
            return
        screen = self.screen
        W, H = WIDTH, HEIGHT

        now = time.monotonic()
        last_act = max(self.last_mouse_ts, self.last_hand_ts)
        idle_for = 0.0 if (self.selftest or last_act < 0) else (now - last_act)

        # 左上字标：放大照片时同步退场（不撞相框），自动巡航时柔和收暗
        zfade = 1.0 - self.zoom_progress * 1.45
        if zfade < 0.0:
            zfade = 0.0
        base_a = 255.0 if (idle_for < 5.0 or self.is_pinching) else 135.0
        art_a = int(base_a * zfade)
        if art_a > 1:
            self.title_art.set_alpha(art_a)
            screen.blit(self.title_art, (46, int(H * 0.146)))

        if now < self.toast_until and self._toast_surf is not None:
            rem = self.toast_until - now
            self._toast_surf.set_alpha(int(235 * min(1.0, rem / 0.5)))
            screen.blit(self._toast_surf, ((W - self._toast_surf.get_width()) >> 1, 24))

        target_a = 216.0 if (idle_for < 5.0 or self.is_pinching) else 0.0
        s60 = getattr(self, "_last_dt", 1.0 / 60.0) * 60.0
        self.hud_alpha += (target_a - self.hud_alpha) * (1.0 - 0.90 ** s60)
        if self.hud_alpha < 3.0:
            return

        zooming = (self.zoomed_idx is not None and self.zoom_progress > 0.35)
        bursting = self.current_burst > 0.5
        state_key = (self.pal_idx, self.input_mode, self.is_pinching,
                     self.current_scatter > 0.5, bursting, len(self.photos),
                     self.zoomed_idx if zooming else None)
        if state_key != self._hud_cache_key or self._hud_cache_surf is None:
            self._hud_cache_key = state_key
            pill_cache = self.__dict__.setdefault("_hud_pill_cache", {})
            cached_pill = pill_cache.get(state_key)
            if cached_pill is not None:
                self._hud_cache_surf = cached_pill
                self._hud_cache_surf.set_alpha(int(self.hud_alpha))
                screen.blit(self._hud_cache_surf,
                            ((W - self._hud_cache_surf.get_width()) >> 1, H - 72))
                return
            if zooming and self.zoomed_idx is not None:
                st_txt = "照片凝视  %02d / %02d" % (self.zoomed_idx + 1, len(self.photos))
            elif self.is_pinching:
                st_txt = "照片凝视"
            else:
                if bursting:
                    st_txt = "星野漫屏"
                else:
                    st_txt = "光羽化星河" if self.current_scatter > 0.5 else "光杉初成"
            warm = self.pal.get("warm", (255, 204, 138))
            accent = tuple(min(255, int(c * 0.60 + 240 * 0.40)) for c in warm)   # 配色暖色提亮
            gold, txt, sep = self._hud_colors()
            f_top = self._cn_font(14, light=True)
            row1 = self._rich_line(f_top, [
                (self.pal["name"], accent),
                ("   ·   ", sep),
                (self.input_mode, (214, 219, 235)),
                ("   ·   ", sep),
                (st_txt, (164, 174, 198)),
            ], tracking=1.1)
            f_bot = self._cn_font(12, light=True)
            gesture_ui = self.input_mode in ("手势互动", "手势待命", "手势启动中")
            row2 = self._rich_line(f_bot, self._hud_hints(gesture_ui, zooming), tracking=1.0)
            tw = max(row1.get_width(), row2.get_width())
            pw = tw + 60
            ph = 60
            pill = self._glass_panel(pw, ph, radius=17)
            pill.blit(row1, ((pw - row1.get_width()) >> 1, 9))
            pill.blit(row2, ((pw - row2.get_width()) >> 1, 32))
            if len(pill_cache) > 96:
                pill_cache.clear()
            pill_cache[state_key] = pill
            self._hud_cache_surf = pill

        self._hud_cache_surf.set_alpha(int(self.hud_alpha))
        screen.blit(self._hud_cache_surf,
                    ((W - self._hud_cache_surf.get_width()) >> 1, H - 72))

    # -- 主循环 -----------------------------------------------------------
    def _build_toast_surf(self, main_text, sub_text=""):
        """顶部居中玻璃提示条的像素构建（抽离出来，便于按配色缓存）。"""
        f_main = self._cn_font(22, light=True)
        m = self._tracked(f_main, main_text, (247, 239, 222), 3.2)
        sub = None
        if sub_text:
            has_cn = any("\u4e00" <= ch <= "\u9fff" for ch in sub_text)
            if has_cn:
                sub = self._tracked(self._cn_font(12, light=True), sub_text, (190, 194, 210), 1.8)
            else:
                sub = self._tracked(self._ui_font(11), sub_text, (198, 184, 156), 2.6)
        gap = 1 if sub is not None else 0
        tw = max(m.get_width(), sub.get_width() if sub is not None else 0)
        pad_x, pad_y = 36, 8
        ph = pad_y * 2 + m.get_height() + gap + (sub.get_height() if sub is not None else 0) - 3
        pw = tw + pad_x * 2
        surf = self._glass_panel(pw, ph, radius=18, fill=(5, 7, 15, 150), edge=(150, 136, 110, 62))
        surf.blit(m, ((pw - m.get_width()) >> 1, pad_y - 2))
        if sub is not None:
            surf.blit(sub, ((pw - sub.get_width()) >> 1, pad_y + m.get_height() + gap - 3))
        return surf

    def _show_toast(self, main_text, sub_text="", hold=1.9):
        """顶部居中玻璃提示条（配色切换 / 手势就绪等一次性提示，约 2 秒淡出）。"""
        self._toast_surf = self._build_toast_surf(main_text, sub_text)
        self.toast_until = time.monotonic() + hold

    def _show_toast_cached(self, pal_i, hold=1.9):
        """按配色取缓存的提示条：切配色时零字形渲染、零玻璃面板像素循环。"""
        surf = self._toast_cache.get(pal_i)
        if surf is None:
            pal = PALETTES[pal_i]
            surf = self._build_toast_surf(pal["name"], pal["en"])
            self._toast_cache[pal_i] = surf
        self._toast_surf = surf
        self.toast_until = time.monotonic() + hold

    def _warm_toast_one(self):
        """运行时分帧预热提示条：每次只建一套（避免拖慢秒开），空闲时逐步补齐四套。"""
        for i in range(len(PALETTES)):
            if i not in self._toast_cache:
                pal = PALETTES[i]
                self._toast_cache[i] = self._build_toast_surf(pal["name"], pal["en"])
                return True
        return False

    def _sync_palette_tints(self, pal):
        """让螺旋灯带与泛光随配色联动（原先两处都写死暖色，四套配色辨识度被冲淡）。

        灯带：原写死配色 0 的主饰色 (255,172,92)，四套配色全挂同一条橙灯带；改为以当前
        配色的主饰色 orn[0] 为主、混入 35% 暖色保住"金色骨架"——极夜鎏金仍是暖金，
        青瓷/绛夜/月白三套的灯带分别带上青、玫红、蓝紫。
        泛光：在原暖偏（r×1.0625 / g×1 / b×0.859）基础上按主星光色做 ±12% 的微偏。
        """
        o = np.array(pal["orn"][0], np.float32)
        w = np.array(pal["warm"], np.float32)
        if hasattr(self, "_gar"):
            self._gar["col"] = np.clip(o * 0.65 + w * 0.35, 0.0, 255.0)
        ray = np.array(pal["star"]["ray"], np.float32)
        mx = max(1.0, float(ray.max()))
        base = (1.0625, 1.0, 0.859)
        self._bloom_tint = tuple(int(round(256.0 * base[i] * (0.88 + 0.24 * float(ray[i]) / mx)))
                                 for i in range(3))
        # 爆发态「星云星屑」色表：向暖白收一档饱和度（复古胶片感），整体略压暗
        if hasattr(self, "_neb_hue"):
            cols = np.array((pal["star"]["core"], pal["warm"], pal["orn"][0],
                             tuple(min(255, int(c * 0.78 + 62)) for c in pal["orn"][1]),
                             pal["sky"]["aurora"], pal["sky"]["aurora2"], pal["spark"]), np.float32)
            kmix = 0.74
            cols = cols * kmix + np.array((250.0, 238.0, 220.0), np.float32) * (1.0 - kmix)
            cols = np.clip(cols * 0.98 + 8.0, 0.0, 255.0)
            for c in range(3):
                np.take(cols[:, c], self._neb_hue, out=self._neb_rgb[c])
        # 爆发态「丝绸极光」配色：主带取配色极光色提亮（保持各配色自身色相），
        # 副带取副极光色更淡，暖边取配色暖金。
        if hasattr(self, "_aur_colA"):
            aur = np.array(pal["sky"]["aurora"], np.float32)
            aur2 = np.array(pal["sky"]["aurora2"], np.float32)
            spk = np.array(pal["spark"], np.float32)
            a_n = aur * (245.0 / max(1.0, float(aur.max())))
            cA = np.clip(a_n * 0.84 + spk * 0.24, 0.0, 255.0) * 0.92
            cA[1] = min(255.0, cA[1] * 1.15)
            cA[0] *= 0.88
            cA[2] *= 0.76
            self._aur_colA = tuple(float(v) for v in cA)
            a2_n = aur2 * (220.0 / max(1.0, float(aur2.max())))
            self._aur_colB = tuple(float(v) for v in
                                   np.clip(a2_n * 0.72 + spk * 0.20, 0.0, 255.0) * 0.50)
            w_arr = np.array(pal["warm"], np.float32)
            w_n = w_arr * (230.0 / max(1.0, float(w_arr.max())))
            self._aur_colC = tuple(float(v) for v in
                                   np.clip(w_n * 0.78 + spk * 0.12, 0.0, 255.0) * 0.62)

    def _set_palette(self, n):
        n = n % len(PALETTES)
        if n == self.pal_idx and self._pending_pal is None:
            return                      # 已是当前配色：不重复拂幕 / 提示（按当前套号不空刷）
        pa = self.pal_assets[n]
        if pa is None:
            # 后台尚未烘焙完：挂起并让后台泵优先处理它，绝不同步整批构建（原先会冻 90ms）
            self._pending_pal = n
            self._show_toast_cached(n)
            return
        self._pending_pal = None
        self._skip_pumps_once = True
        # 0.35s「极光拂幕」：只生成一道当前配色的柔光竖带扫过（不截旧帧、不遮 HUD，
        # 也省掉切色瞬间的全屏 copy）
        if self.zoom_progress < 0.02:
            try:
                self._pal_wipe_t0 = time.perf_counter()
                if self._wipe_prof is None:
                    xx = np.linspace(-1.0, 1.0, 64, dtype=np.float32)[None, :]
                    self._wipe_prof = np.exp(-(xx / 0.42) ** 2) * 0.65
                ac = (np.array(PALETTES[n]["sky"]["aurora"], np.float32) * 0.55
                      + np.array(PALETTES[n]["star"]["ray"], np.float32) * 0.45)
                rib = np.broadcast_to((self._wipe_prof[..., None] * ac[None, None, :]),
                                      (HEIGHT, 64, 3)).astype(np.uint8)
                self._pal_wipe_ribbon = pygame.surfarray.make_surface(
                    np.ascontiguousarray(rib.transpose(1, 0, 2))).convert()
                self._pal_wipe_active = True
            except Exception:
                self._pal_wipe_active = False
                self._pal_wipe_ribbon = None
        self.pal_idx = n
        self.pal = PALETTES[n]
        self._rgb = pa["rgb"]
        self._sync_palette_tints(self.pal)
        # 泛光不再置 None（省掉 6~13ms 的同步重建）：保留旧泛光，从 slot 0 起 8 帧内换血
        self._bloom_tick = 0
        self._bloom_fast = 8             # 换色后 8 帧每帧推进（快速换血），之后恢复 16 帧一轮
        # med_cache / big_med_cache 的键已含配色编号，切换配色无需重建也不串色
        self._queue_zoom_cards(n)                # 该套配色的放大卡片排到队首，主循环逐帧烘焙（不再同步整批）
        self._show_toast_cached(n)

    def _pace_frame(self, period):
        """无 vsync 时的精准帧节奏：perf_counter 截止时刻 + sleep + 亚毫秒微忙等。
        59Hz 屏用 1/59s（16.95ms）而不是 tick(60) 的 16.67ms，消除每秒一次的拍频顿挫；
        也消掉 SDL Delay 取整毫秒的误差。只在 vsync 不可用（窗口 / 回退 / --no-vsync）时走。"""
        now = time.perf_counter()
        nxt = self._pace_next
        if nxt is None or nxt < now - period * 2.0:
            nxt = now + period              # 首帧 / 长卡顿后重新对齐，不补债
        rem = nxt - now
        if rem > 0.0018:
            time.sleep(rem - 0.0010)
        while time.perf_counter() < nxt:
            pass
        self._pace_next = nxt + period

    def run(self, max_frames=None):
        running = True
        frames = 0
        t0 = time.perf_counter()
        prev_p = t0
        vs_probe = []
        vs_prev_p = None
        vs_checked = not self._vsync_on
        hz_fallback = FPS if not self._vsync_on else 0
        if not self._vsync_on:
            hz_fallback = max(30, _query_display_hz(FPS))
        pace_period = 1.0 / float(hz_fallback or FPS)
        self._pace_next = None
        if self._vsync_on:
            print("[帧节奏] vsync=1：帧率跟随显示器刷新率（帧内尖峰由 vblank 对齐消除）")
        else:
            print("[帧节奏] vsync 未启用：按 %.0fHz 精准定帧（--no-vsync 可强制关闭）"
                  % (1.0 / pace_period))

        while running:
            now_p = time.perf_counter()
            dt = now_p - prev_p
            prev_p = now_p
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    self.last_mouse_ts = time.monotonic()
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key == pygame.K_c:
                        # 循环切换 4 套配色（_set_palette 内部会 % len(PALETTES)）。
                        # 若上一套还在后台烘焙（_pending_pal 挂起），从挂起目标继续往下数，
                        # 这样连按 C 不会丢步；稳态下 _pending_pal 为 None，等价于 pal_idx + 1。
                        cur = (self._pending_pal if self._pending_pal is not None
                               else self.pal_idx)
                        self._set_palette(cur + 1)
                    elif event.key == pygame.K_b:
                        # 一键爆发：立刻化星河并铺满全屏，再按一次收回成树
                        self._burst_lock = not self._burst_lock
                        self.mouse_scatter = self._burst_lock
                        self.last_mouse_ts = time.monotonic()
                    elif event.key == pygame.K_h:
                        self._shot_pending = True
                    elif event.key == pygame.K_f:
                        # 纯净录屏：隐藏 / 恢复全部界面文字（隐藏期间 H 截图照常可用）
                        self.show_hud = not self.show_hud
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        # 数字键直接选套（与 C 的循环切换并存）
                        self._set_palette((pygame.K_1, pygame.K_2, pygame.K_3,
                                           pygame.K_4).index(event.key))
                    elif event.key in (pygame.K_LEFT, pygame.K_a):
                        self._zoom_step(-1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_d):
                        self._zoom_step(1)
                    elif event.key == pygame.K_SPACE:
                        self.mouse_scatter = True
                elif event.type == pygame.KEYUP:
                    if event.key == pygame.K_SPACE:
                        self.mouse_scatter = False
                        self.last_mouse_ts = time.monotonic()
                elif event.type == pygame.MOUSEMOTION:
                    self.mouse_x = event.pos[0] / float(WIDTH)
                    self.mouse_y = event.pos[1] / float(HEIGHT)
                    self.last_mouse_ts = time.monotonic()
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    self.last_mouse_ts = time.monotonic()
                    if event.button == 1:
                        self.mouse_scatter = True
                    elif event.button == 3:
                        self.mouse_pinch = True
                elif event.type == pygame.MOUSEBUTTONUP:
                    self.last_mouse_ts = time.monotonic()
                    if event.button == 1:
                        self.mouse_scatter = False
                    elif event.button == 3:
                        self.mouse_pinch = False
                elif event.type == pygame.MOUSEWHEEL:
                    self.last_mouse_ts = time.monotonic()
                    if event.y:
                        self._zoom_step(1 if event.y < 0 else -1)

            self.poll_hand()
            # 手势模型就绪的瞬间给一次顶部提示，让用户知道现在抬手就能控制
            if (not self._gesture_announced and self.cam is not None
                    and self.cam.tracker_ok):
                self._gesture_announced = True
                self._show_toast("手势已就绪",
                                 "挥手旋转  ·  张手星野漫屏  ·  捏合看照片", hold=2.0)
            # 照片凝视/淡出期间暂停后台配色烘焙；摄像头还在启动时也让出 CPU 给模型加载
            cam_starting = (self.cam is not None and self.cam.alive and self.cam.starting)
            idle_bg = not (self.mouse_pinch or self.is_pinching or self.zoom_progress > 0.02
                           or cam_starting)
            # 切配色那一帧让路（不跑后台泵）；挂起的配色一旦就绪立刻自动切入
            skip = self._skip_pumps_once
            self._skip_pumps_once = False
            pend = self._pending_pal
            if pend is not None and self.pal_assets[pend] is not None:
                self._set_palette(pend)
                skip = True
            if not skip:
                if idle_bg or pend is not None:
                    self._pump_bg_bakes(2.0 if pend is not None else 1.2)
                # 放大卡片逐帧预烘焙：全景空闲时每帧只推进一小步（预算 0.7ms，切配色不再整批卡顿）；
                # 放大凝视中只续当前配色，换片过渡进行中暂停，其余情况让出 CPU
                if not cam_starting and (idle_bg or (self.zoom_progress > 0.02
                                                     and self._zoom_prev_idx is None)):
                    self._pump_zoom_cards(0.7, only_pal=None if idle_bg else self.pal_idx)
                # 提示条分帧预热：每帧只建一套（不拖慢秒开），四套建完即停
                if idle_bg and not cam_starting and not self._toast_warm_done:
                    if not self._warm_toast_one():
                        self._toast_warm_done = True
            self.update(dt)
            self.render(now_p - t0)
            if self.fullscreen:
                want_vis = (time.monotonic() - self.last_mouse_ts) < 1.5
                if want_vis != self._cursor_visible:
                    self._cursor_visible = want_vis
                    try:
                        pygame.mouse.set_visible(want_vis)
                    except Exception:
                        pass
            self._present()
            # main() 已提前点火摄像头（与界面初始化并行）则直接沿用；
            # 仅在未提前启动时，首帧上屏后再异步补启（--no-camera / 自测不启）。
            if not self._cam_kicked:
                self._cam_kicked = True
                if (self.cam is None and not self.selftest
                        and "--no-camera" not in sys.argv):
                    self.init_camera(True)
            if self._vsync_on:
                # 帧节奏交给显示器 vblank（flip() 内部阻塞对齐），不再用 tick(60) 抢节奏
                self.clock.tick(0)
                # 自检只做一次（只统计窗口激活时的前 120 帧）：vsync 生效时帧间隔贴近刷新周期；
                # 中位 < 11ms（>90fps）说明驱动/模式没真正限帧 → 改按真实刷新率精准定帧。
                # 旧版无限循环自检，切窗/最小化/锁屏时 flip 不阻塞会被误判成永久关掉 vsync。
                if not vs_checked:
                    if pygame.display.get_active():
                        now_p = time.perf_counter()
                        if vs_prev_p is not None:
                            vs_probe.append(now_p - vs_prev_p)
                            if len(vs_probe) >= 120:
                                med = sorted(vs_probe)[60]
                                vs_probe.clear()
                                vs_checked = True
                                if med < 0.011:
                                    self._vsync_on = False
                                    hz_fallback = max(30, _query_display_hz(FPS))
                                    pace_period = 1.0 / float(hz_fallback)
                                    self._pace_next = time.perf_counter() + pace_period
                                    print("[帧节奏] vsync 未生效（中位 %.1fms），改用 %dHz 精准定帧"
                                          % (med * 1000, hz_fallback))
                        vs_prev_p = now_p
                    else:
                        vs_prev_p = None
            else:
                self._pace_frame(pace_period)

            frames += 1
            if max_frames and frames >= max_frames:
                running = False

        self.close()

    def close(self):
        self._bg_started = False
        try:
            if self.cam is not None:
                self.cam.stop()
                self.cam = None
        except Exception:
            pass
        try:
            pygame.mouse.set_visible(True)
        except Exception:
            pass
        pygame.quit()


# ---------------------------------------------------------------------------
# 自测：不显示窗口（SDL dummy），渲染若干帧并存图
# ---------------------------------------------------------------------------
def selftest():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

    if not os.path.isdir(PHOTO_DIR) or not os.listdir(PHOTO_DIR):
        make_sample_photos()

    app = TreeApp(selftest=True)
    if not app.photos:
        app.close()
        print("SELFTEST SKIP: 没有照片")
        return 1

    for _i in range(len(PALETTES)):
        app._ensure_palette_ready(_i)

    t0 = time.time()
    _cost = 0.0
    _n = 250
    shots = {12: "_frame_normal.png", 36: "_frame_zoom.png",
             66: "_frame_mid.png", 98: "_frame_scatter.png",
             215: "_frame_burst.png"}
    for i in range(_n):
        app.is_pinching = 22 <= i < 40
        app.mouse_pinch = app.is_pinching
        app.mouse_scatter = 44 <= i < 228
        app.mouse_x = 0.5 + 0.3 * math.sin(i * 0.1)
        app.update()
        _t = time.perf_counter()
        app.render(time.time() - t0)
        _cost += time.perf_counter() - _t
        pygame.display.flip()
        if i in shots:
            pygame.image.save(app.screen, shots[i])
        app.clock.tick(0)

    # 其余配色各出一张预览图，便于核对四套主题
    app.is_pinching = False
    app.mouse_pinch = False
    app.mouse_scatter = False
    app.current_scatter = 0.0
    app.target_scatter = 0.0
    app.current_burst = 0.0
    app.target_burst = 0.0
    app._burst_hold = 0.0
    app.zoom_progress = 0.0
    app.zoomed_idx = None
    app._zoom_held = False
    app._zoom_prev_idx = None
    for pi in (1, 2, 3):
        pa = app._ensure_palette_ready(pi)
        app.pal_idx = pi
        app.pal = PALETTES[pi]
        app._rgb = pa["rgb"]
        app._sync_palette_tints(app.pal)      # 灯带/泛光色温随配色（否则导出图会串用首套色）
        app._bloom = None
        app._bloom_tick = 0
        # 走运行时的同一路径：排队 + 逐帧泵推进放大卡片预烘焙
        app._queue_zoom_cards(pi)
        for _ in range(400):
            app._pump_zoom_cards(0.7)
            if app._zc_gen is None and not app._zc_todo:
                break
        app.update()
        app.render(3.0)
        pygame.image.save(app.screen, "_frame_pal%d.png" % pi)

    n_scene = app.particles
    print("SELFTEST OK  photos=%d  filaments=%d  render=%.1fms  (约 %.0f fps)  截图: %s"
          % (len(app.photos), n_scene, _cost / _n * 1000, float(_n) / max(_cost, 1e-6),
             ", ".join(shots.values())))
    app.close()
    return 0


def main():
    args = sys.argv[1:]
    if "--make-samples" in args:
        make_sample_photos()
        return 0
    if "--selftest" in args:
        return selftest()

    # 摄像头在界面构建前就于后台线程点火：cv2 导入 / 开设备 / 载手势模型与建场景并行，
    # 首帧照常先出画面，但“抬手就能用”的时间比首帧后再启动提前约 1s。
    cam = None
    if "--no-camera" not in args:
        try:
            cam = CameraReader().start()
        except Exception as e:
            print("[摄像头] 启动失败，用鼠标模式：%s" % e)
    app = TreeApp(fullscreen="--windowed" not in args,
                  vsync="--no-vsync" not in args)
    if cam is not None:
        app.attach_camera(cam)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
