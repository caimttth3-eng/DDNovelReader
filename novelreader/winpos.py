# -*- coding: utf-8 -*-
"""窗口几何字符串的解析与矫正（主窗口 / 桌面模式记忆共用）。

三个必须挡住的情况：
1. 窗口还没真正映射时 `winfo_geometry()/geometry()` 返回 `1x1+x+y`，直接存下来
   下次就还原成 1 像素宽；这里把宽高 < 2 视为无效值。
2. 尺寸小于可用下限（主窗口 800×500、桌面模式 1000×200）时抬到下限，
   大于屏幕时压到屏幕内，避免还原出一个看不全或没法操作的窗口。
3. 位置落在屏幕外（换显示器 / 拔掉外接屏 / 拖出边界）时拉回到至少留
   一条可抓取区域的位置；完全不可信的字符串交给调用方给默认值。
"""
import re

# Tk 的 geometry 串：宽x高+左+上（左/上可为负，符号直接跟在数字前）
_GEOM_RE = re.compile(r"^\s*(\d+)x(\d+)([+-]\d+)([+-]\d+)\s*$")

# 位置矫正时至少要留在屏幕内的像素
KEEP_X = 160
KEEP_Y_MIN = 60
KEEP_Y_MAX = 120


def parse(geo):
    """`'1280x720+100+50'` → `(1280, 720, 100, 50)`；不合规或宽高异常返回 None。"""
    m = _GEOM_RE.match(str(geo or ""))
    if not m:
        return None
    try:
        w = int(m.group(1))
        h = int(m.group(2))
        x = int(m.group(3))
        y = int(m.group(4))
    except Exception:
        return None
    if w < 2 or h < 2:   # 未映射窗口的占位值，不可信
        return None
    return w, h, x, y


def fit(geo, min_w, min_h, screen_w, screen_h, fallback=""):
    """把 geometry 串矫正成安全值；不可用时返回 fallback（调用方给默认位置）。"""
    p = parse(geo)
    if p is None:
        return fallback
    w, h, x, y = p
    try:
        sw = int(screen_w or 0)
        sh = int(screen_h or 0)
    except Exception:
        sw, sh = 0, 0
    if sw < 320 or sh < 240:      # 拿不到屏幕尺寸时不做位置矫正
        return "%dx%d+%d+%d" % (max(int(min_w), w), max(int(min_h), h), x, max(0, y))
    w = max(int(min_w), min(w, sw))
    h = max(int(min_h), min(h, sh))
    keep_x = KEEP_X if w > KEEP_X * 2 else max(40, w // 2)
    # 左/上坐标一律不小于 0：Tk 里负坐标按「距右/下边」解释，跨平台不一致，
    # 而且窗口左边缘跑到屏幕外本来就抓不住标题栏。
    x = min(max(x, 0), max(0, sw - keep_x))
    keep_y = min(KEEP_Y_MAX, max(KEEP_Y_MIN, h // 2))
    y = min(max(y, 0), max(0, sh - keep_y))
    return "%dx%d+%d+%d" % (w, h, x, y)
