"""渲染耗时基准：1333x750（16:9 全屏逻辑画布），常态 / 爆发态分别计时。
用法：TREE_LOW_DIV=2 python _bench.py    # 低分辨率缓冲除数（2/3）对比
"""
import os
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
import time
import statistics
import pygame

import christmas_tree_pro as m

m.WIDTH, m.HEIGHT = 1333, 750          # 模拟 16:9 全屏逻辑画布

app = m.TreeApp(selftest=True)
for i in range(len(m.PALETTES)):
    app._ensure_palette_ready(i)
app._set_palette(0)
app.toast_until = -1.0

def run(tag, n=24):
    ts = []
    for k in range(n + 6):
        app.update(1.0 / 60.0)
        t0 = time.perf_counter()
        app.render(k / 60.0)
        if k >= 6:
            ts.append((time.perf_counter() - t0) * 1000.0)
    print("%-8s low_div=%s mean=%.2fms med=%.2fms p95=%.2fms" % (
        tag, getattr(app, "_low_div", "?"), statistics.mean(ts),
        statistics.median(ts), sorted(ts)[int(len(ts) * 0.95) - 1]))

# 常态
app._burst_lock = False
app.mouse_scatter = False
for k in range(30):
    app.update(1.0 / 60.0)
    app.render(k / 60.0)
run("normal")

# 爆发态
app._burst_lock = True
app.mouse_scatter = True
for k in range(95):
    app.update(1.0 / 60.0)
    app.render(k / 60.0)
run("burst")
print("burst=%.2f scatter=%.2f" % (app.current_burst, app.current_scatter))
app.close()
