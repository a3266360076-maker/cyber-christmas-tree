# 赛博粒子圣诞树 · Cyber Christmas Tree

一个**单文件、零依赖**的 3D 粒子圣诞树网页：手写 WebGL1 着色器实时绘制冷杉光针、玻璃挂饰、极光天幕与失焦光斑；8 张金框照片挂在树上，触发「星河漫屏」后飞上公转轨道随树旋转。手机微信里点开就能玩。

<p>
  <img src="screenshots/01_portrait_normal.jpg" width="220" alt="竖屏常态">
  <img src="screenshots/02_portrait_starburst.jpg" width="220" alt="竖屏星河爆发">
  <img src="screenshots/03_portrait_starburst_celadon.jpg" width="220" alt="青瓷极光配色">
</p>
<img src="screenshots/04_landscape_starburst.jpg" width="720" alt="横屏星河爆发">

## 在线体验

- GitHub Pages 在线体验：<https://a3266360076-maker.github.io/cyber-christmas-tree/>（手机微信、手机浏览器、电脑浏览器直接点开）
- GitHub 仓库：<https://github.com/a3266360076-maker/cyber-christmas-tree>
- 也可以直接把 `index.html` 下载到本地双击打开（不需要服务器、不需要联网）

## 特性

- **纯手写 WebGL1，单文件 `index.html`**：不加载任何外部 JS、字体、图片或音频，照片以 base64 内嵌；ES5 语法 + 标准 WebGL1，无扩展依赖。
- **光针冷杉**：14 层轮生枝、约 3 万根发光针叶（手机自动抽稀到 80%），树顶八芒冬至星套着柔环与横长芒。
- **星轨相簿**：8 张金框照片常态挂在枝头；进入「星河」后沿 3D 公转轨道分布并绕树旋转，带倾斜角与轻微摆动；再点一次收束回树上。
- **浮光星瀑**：300 枚三层失焦光斑（圆形 / 六边形 / 横椭圆猫眼，带柔亮边）、76 粒金色四芒星屑、96 片远雪 + 60 粒微尘、3 条斜升极光丝绸、树心柔光。
- **4 套配色**：极夜鎏金 / 青瓷极光 / 绛夜玫瑰 / 月白鸢尾，一键循环；切换时背景、山脊、冷杉剪影、树体、玻璃球图集、照片金框与光斑色同步重建。
- **湖面与夜空**：2D canvas 预烘焙的夜空渐变、星点、两层山脊、冷杉林剪影、湖面光池与暗角，再叠 WebGL 极光幕；树体光针在湖面有镜面投影。
- **手机优先交互**：单指拖动旋转（左右 yaw、上下 pitch，松手后缓慢自转）、长按约 0.3 秒触发星河、底部胶囊按钮（配色 / 星河 / 换照片 / 保存）、右上角「横屏」一键强制页面横屏（竖持也能横着看）、直接点树上任意一张照片即可替换它。
- **保存贺卡**：把当前画面加上标题合成为 JPEG，全屏展示，手机长按即可存相册（已按微信长按存图适配）。
- **自适应**：竖屏 / 横屏 / 桌面窗口自动重排；DPR 上限 2 且限制物理像素总量；`env(safe-area-inset-*)` 适配刘海屏。

## 操作

| 操作 | 效果 |
| --- | --- |
| 按住拖动（手指 / 鼠标） | 旋转圣诞树：左右 yaw，上下 pitch；松手后继续缓慢自转 |
| 长按屏幕约 0.3 秒，或点底部「星河」 | 星河爆发：照片飞上公转轨道，极光丝绸、失焦光斑、金屑铺满屏幕；再点一次收回 |
| 点底部「配色」 | 4 套配色循环切换 |
| 点底部「换照片」，或直接点树上某张照片 | 从相册选图替换（最多 8 张，多出的按顺序轮流替换） |
| 点底部「保存」 | 合成带标题的贺卡，全屏显示，长按图片保存到相册 |
| 右上角「横屏」 | 页面强制横屏铺满（并尽量锁定方向 / 进入全屏），再点一次恢复竖屏 |
| 手机真的横过来 / 电脑窗口缩放 | 自动走横屏或竖屏布局，无需手动切换 |

## 目录结构

```
.
├── index.html              # 构建产物：单文件成品，直接打开即可（照片已内嵌）
├── src/
│   ├── _tpl.html           # 源模板（含占位符 __PHOTOS_JSON__，不要直接打开）
│   └── _photos.json        # 8 张照片的 base64 dataURL 数组，按顺序对应树上 8 个挂点
├── tools/
│   └── build_index.py      # 把 src/_photos.json 注入 src/_tpl.html → 生成 index.html
├── photos/                 # 示例照片原图（可选，仅供替换时参考构图）
├── screenshots/            # 预览截图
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
