# 赛博粒子圣诞树 · 手势交互版 · Cyber Christmas Tree

同一棵 3D 光绘冷杉，两个版本：**网页版**（单文件 WebGL1，`index.html`，手机微信可开，触控交互）与 **桌面版 · 光杉 LUMIÈRE**（`desktop/christmas_tree_pro.py`，pygame + numpy，**摄像头手势交互**：挥手旋转 / 张手星河 / 捏合凝视照片）。

<p>
  <img src="screenshots/01_portrait_normal.jpg" width="220" alt="竖屏常态">
  <img src="screenshots/02_portrait_starburst.jpg" width="220" alt="竖屏星河爆发">
  <img src="screenshots/03_portrait_starburst_celadon.jpg" width="220" alt="青瓷极光配色">
</p>
<img src="screenshots/04_landscape_starburst.jpg" width="720" alt="横屏星河爆发">

**桌面版预览**（CPU 实时渲染）

<p>
  <img src="screenshots/desktop_01_normal.jpg" width="420" alt="桌面版常态">
  <img src="screenshots/desktop_02_starburst.jpg" width="420" alt="桌面版张手星河">
</p>

## 网页版 · 在线体验

- GitHub Pages 在线体验：<https://a3266360076-maker.github.io/cyber-christmas-tree/>（手机微信、手机浏览器、电脑浏览器直接点开）
- GitHub 仓库：<https://github.com/a3266360076-maker/cyber-christmas-tree>
- 也可以直接把 `index.html` 下载到本地双击打开（不需要服务器、不需要联网）

## 网页版特性

- **纯手写 WebGL1，单文件 `index.html`**：不加载任何外部 JS、字体、图片或音频，照片以 base64 内嵌；ES5 语法 + 标准 WebGL1，无扩展依赖。
- **光针冷杉**：14 层轮生枝、约 3 万根发光针叶（手机自动抽稀到 80%），树顶八芒冬至星套着柔环与横长芒。
- **星轨相簿**：8 张金框照片常态挂在枝头；进入「星河」后沿 3D 公转轨道分布并绕树旋转，带倾斜角与轻微摆动；再点一次收束回树上。
- **浮光星瀑**：300 枚三层失焦光斑（圆形 / 六边形 / 横椭圆猫眼，带柔亮边）、76 粒金色四芒星屑、96 片远雪 + 60 粒微尘、3 条斜升极光丝绸、树心柔光。
- **4 套配色**：极夜鎏金 / 青瓷极光 / 绛夜玫瑰 / 月白鸢尾，一键循环；切换时背景、山脊、冷杉剪影、树体、玻璃球图集、照片金框与光斑色同步重建。
- **湖面与夜空**：2D canvas 预烘焙的夜空渐变、星点、两层山脊、冷杉林剪影、湖面光池与暗角，再叠 WebGL 极光幕；树体光针在湖面有镜面投影。
- **手机优先交互**：单指拖动旋转（左右 yaw、上下 pitch，松手后缓慢自转）、长按约 0.3 秒触发星河、底部胶囊按钮（配色 / 星河 / 换照片 / 保存）、右上角「横屏」一键强制页面横屏（竖持也能横着看）、直接点树上任意一张照片即可替换它。
- **保存贺卡**：把当前画面加上标题合成为 JPEG，全屏展示，手机长按即可存相册（已按微信长按存图适配）。
- **自适应**：竖屏 / 横屏 / 桌面窗口自动重排；DPR 上限 2 且限制物理像素总量；`env(safe-area-inset-*)` 适配刘海屏。

## 网页版操作

| 操作 | 效果 |
| --- | --- |
| 按住拖动（手指 / 鼠标） | 旋转圣诞树：左右 yaw，上下 pitch；松手后继续缓慢自转 |
| 长按屏幕约 0.3 秒，或点底部「星河」 | 星河爆发：照片飞上公转轨道，极光丝绸、失焦光斑、金屑铺满屏幕；再点一次收回 |
| 点底部「配色」 | 4 套配色循环切换 |
| 点底部「换照片」，或直接点树上某张照片 | 从相册选图替换（最多 8 张，多出的按顺序轮流替换） |
| 点底部「保存」 | 合成带标题的贺卡，全屏显示，长按图片保存到相册 |
| 右上角「横屏」 | 页面强制横屏铺满（并尽量锁定方向 / 进入全屏），再点一次恢复竖屏 |
| 手机真的横过来 / 电脑窗口缩放 | 自动走横屏或竖屏布局，无需手动切换 |

## 桌面版 · 光杉 LUMIÈRE（摄像头手势交互）

纯 pygame + numpy 的 CPU 实时渲染：3 万余根三维「光针」沿 14 层轮生枝分布，没有贴图、没有视频、没有 shader。摄像头就绪后自动切到手势互动，手放下则回到自动巡航。

### 运行

```bash
pip install pygame numpy                 # 必需
pip install mediapipe opencv-python      # 可选：摄像头手势（不装则自动退回鼠标 / 键盘）
python desktop/christmas_tree_pro.py     # 默认全屏启动
```

Windows 也可以直接双击 `desktop/run_tree.bat`。其他参数：

| 参数 | 作用 |
| --- | --- |
| `--windowed` | 窗口模式（1000×750） |
| `--no-camera` | 关闭摄像头，仅鼠标 / 键盘 |
| `--make-samples` | 在 photos/ 生成 4 张示例照片后退出 |
| `--selftest` | 无窗口自测并导出截图到 `_frame_*.png` |

- 手势模型 `desktop/hand_landmarker.task`（MediaPipe HandLandmarker，约 7.8MB）已随仓库提供；模型加载、开摄像头、首帧渲染并行跑，不等它们画面先出。
- 照片放在 `desktop/photos/`（已带 8 张示例）：直接替换或往里加图即可，挂点从 8 个自动扩展到最多 12 个。没有照片也能跑，只是右键凝视无图可看（可用 `--make-samples` 生成示例）。
- HUD 顶部会提示状态：`手势启动中` → `手势已就绪`；没有摄像头或没装 mediapipe 时提示 `无手势模型（鼠标）`。

### 手势（摄像头就绪后自动启用）

| 手势 | 效果 |
| --- | --- |
| 挥手 | 旋转圣诞树 |
| 张手 | 星野漫屏：3 万光针沿两条旋臂卷成斜悬星系 + 多彩星云 + 极光绸带（同 B 键）；收手聚拢回杉 |
| 捏合 | 放大离镜头最近的照片凝视（锁定期间不随树转动自动换片）；凝视中手左右滑动 → 上一张 / 下一张（到头即停） |

### 鼠标 / 键盘（桌面版）

| 操作 | 效果 |
| --- | --- |
| 左右移动 | 旋转（无操作 15 秒后自动恢复慢自转） |
| 按住左键 / 空格 | 光羽化星河，松开聚拢 |
| 按住右键 | 放大离镜头最近的照片凝视；滚轮 / ← → / A D 切换（到头即停，不循环） |
| C / 1 2 3 4 | 切换配色 / 直接选第 1–4 套（极夜鎏金 / 青瓷极光 / 绛夜玫瑰 / 月白鸢尾） |
| B | 一键爆发成星野（同张手），再按一次收回 |
| H | 纯净截图到 `screens/shot_*.png`（后台写盘不卡帧） |
| F | 隐藏 / 显示全部界面（纯净录屏；隐藏期间 H 照常可用） |
| ESC | 退出 |

渲染耗时基准：`cd desktop && python _bench.py`（可加环境变量 `TREE_LOW_DIV=2` 对比低分辨率缓冲）。

## 目录结构

```
.
├── index.html              # 网页版成品：单文件，直接打开即可（照片已内嵌）
├── src/
│   ├── _tpl.html           # 网页版源模板（含占位符 __PHOTOS_JSON__，不要直接打开）
│   └── _photos.json        # 8 张照片的 base64 dataURL 数组，按顺序对应树上 8 个挂点
├── tools/
│   └── build_index.py      # 把 src/_photos.json 注入 src/_tpl.html → 生成 index.html
├── desktop/
│   ├── christmas_tree_pro.py  # 桌面版主程序（pygame + numpy，手势 / 鼠标 / 键盘）
│   ├── hand_landmarker.task   # MediaPipe 手势模型
│   ├── requirements.txt
│   ├── run_tree.bat           # Windows 一键启动
│   ├── _bench.py              # 渲染耗时基准
│   └── photos/                # 桌面版照片（8 张示例，可换成自己的）
├── photos/                 # 网页版用的 8 张照片（420×630 JPEG 源文件）
├── screenshots/            # 预览截图（网页版 4 张 + 桌面版 2 张）
├── LICENSE
└── README.md
```

## 换成你自己的照片

**方式 A：在页面上直接换（最简单）**
点底部「换照片」或直接点树上那张照片 → 从相册选图。替换只在本次打开有效，刷新即恢复。

**方式 B：写进文件里（永久生效）**
1. 准备 8 张竖幅照片（建议 2:3，会自动居中裁剪），压缩成 420×630 左右的 JPEG；
2. 转成 base64 dataURL，写进 `src/_photos.json`（JSON 数组，8 个字符串，顺序对应 8 个挂点）：

   ```python
   import base64, json, glob
   urls = []
   for p in sorted(glob.glob("photos/*.jpg")):
       b = open(p, "rb").read()
       urls.append("data:image/jpeg;base64," + base64.b64encode(b).decode())
   json.dump(urls, open("src/_photos.json", "w"))
   ```

3. 重新构建：`python tools/build_index.py` → 生成新的 `index.html`。

## 开发提示

- `index.html` 由 `tools/build_index.py` 从 `src/_tpl.html` 生成，只改 `index.html` 会在下次构建时被覆盖；要改代码请改 `src/_tpl.html` 再构建。
- 配色表在 `src/_tpl.html` 的 `PAL` 数组（4 套，每套含夜空、湖面、松针色阶、灯珠、挂饰、星色、山、极光、星云 9 组颜色）。
- 调试用 hash：`index.html#pal=2` 直接选第 3 套配色；`#burst` 直接进入星河态；`#dbg` 在 `window.__xmas` 暴露 `state / L / photos` 方便在控制台调参。
- 渲染顺序：全屏背景（烘焙底图 + 极光）→ 加色叠加（倒影光针、树体光针、灯珠 / 四芒星 / 主星 / 浮尘 / 碎钻光晕精灵、光斑 / 金屑 / 雪 / 微尘）→ 预乘 α 纹理（玻璃球、照片卡片，按深度排序）→ DOM 标题与按钮。

## 兼容性

iOS Safari、微信内置浏览器（WKWebView / XWeb）、Chrome / Edge / Firefox 均可。长按触发的轻微震动 `navigator.vibrate` 仅部分安卓浏览器有效，已做 try/catch；本项目不含音频，不受微信禁止自动播放限制。

## 许可

[MIT](LICENSE)
