# -*- coding: utf-8 -*-
"""窗口几何字符串的解析与矫正（主窗口 / 桌面模式记忆共用）。

三个必须挡住的情况：
1. 窗口还没真正映射时 `winfo_geometry()/geometry()` 返回 `1x1+x+y`，直接存下来
   下次就还原成 1 像素宽；这里把宽高 < 2 视为无效值。
2. 尺寸小于可用下限（主窗口 800×500、桌面模式 1000×200）时抬到下限，
   大于可用区域时压到可用区域内，避免还原出一个看不全或没法操作的窗口。
3. 位置落在所有显示器之外（换显示器 / 拔掉外接屏 / 拖出边界）时拉回到至少留
   一条可抓取区域的位置；完全不可信的字符串交给调用方给默认值。

多显示器：Windows 用 `GetSystemMetrics(SM_*VIRTUALSCREEN)` 取**所有显示器并集**
（副屏在主屏右侧 x 为正、左侧 x 为负、上下也同理），只要窗口落在并集里就原样保留，
不再拿主屏尺寸把副屏坐标夹回主屏。其他平台退回主屏矩形。
"""
import ctypes
import os
import re

# Tk 的 geometry 串：宽x高+左+上；Windows 上负坐标写作 `+-300`（Tk 原样回吐）
_GEOM_RE = re.compile(r"^\s*(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)\s*$")

# 位置矫正时至少要留在屏幕内的像素
KEEP_X = 160
KEEP_Y_MIN = 60
KEEP_Y_MAX = 120

_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79
_SPI_GETWORKAREA = 0x0030


def _to_int(s):
    """`'+300'` / `'+-300'` / `'-300'` → 300 / -300 / -300。"""
    s = str(s or "").strip()
    if not s:
        return 0
    sign = -1 if s[0] == "-" else 1
    body = s[1:] if s[0] in "+-" else s
    if body.startswith("-"):
        return -int(body[1:])
    if body.startswith("+"):
        body = body[1:]
    return sign * int(body)


def parse(geo):
    """`'1280x720+100+50'` → `(1280, 720, 100, 50)`；不合规或宽高异常返回 None。"""
    m = _GEOM_RE.match(str(geo or ""))
    if not m:
        return None
    try:
        w = int(m.group(1))
        h = int(m.group(2))
        x = _to_int(m.group(3))
        y = _to_int(m.group(4))
    except Exception:
        return None
    if w < 2 or h < 2:   # 未映射窗口的占位值，不可信
        return None
    return w, h, x, y


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT),
                ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


def _virtual_screen():
    """虚拟桌面矩形 (x, y, w, h)；非 Windows 或取不到返回 None。"""
    if os.name != "nt":
        return None
    try:
        u = ctypes.windll.user32
        x = int(u.GetSystemMetrics(_SM_XVIRTUALSCREEN))
        y = int(u.GetSystemMetrics(_SM_YVIRTUALSCREEN))
        w = int(u.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
        h = int(u.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
    except Exception:
        return None
    if w < 320 or h < 240:
        return None
    return x, y, w, h


def screen_bounds(screen_w=0, screen_h=0):
    """可用屏幕区域 (x, y, w, h)：优先虚拟桌面，其次调用方给的主屏尺寸。"""
    b = _virtual_screen()
    if b:
        return b
    try:
        sw, sh = int(screen_w or 0), int(screen_h or 0)
    except Exception:
        sw, sh = 0, 0
    if sw >= 320 and sh >= 240:
        return 0, 0, sw, sh
    return None


def primary_work_area():
    """主屏工作区（去掉任务栏）(x, y, w, h)；取不到返回 None。"""
    if os.name != "nt":
        return None
    try:
        r = _RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0,
                                                          ctypes.byref(r), 0):
            return None
        w = int(r.right - r.left)
        h = int(r.bottom - r.top)
        if w < 320 or h < 240:
            return None
        return int(r.left), int(r.top), w, h
    except Exception:
        return None


def monitor_work_area(x, y):
    """(x, y) 所在显示器的工作区 (x, y, w, h)；取不到退回主屏工作区。"""
    if os.name == "nt":
        try:
            u = ctypes.windll.user32
            found = []

            def _cb(hmon, hdc, lprect, lparam):
                info = _MONITORINFO()
                info.cbSize = ctypes.sizeof(_MONITORINFO)
                if u.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcWork
                    found.append((int(r.left), int(r.top),
                                  int(r.right - r.left), int(r.bottom - r.top)))
                return 1

            _MONPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                                          ctypes.POINTER(_RECT), ctypes.c_void_p)
            u.EnumDisplayMonitors(0, 0, _MONPROC(_cb), 0)
            for mx, my, mw, mh in found:
                if mx <= x < mx + mw and my <= y < my + mh:
                    return mx, my, mw, mh
        except Exception:
            pass
    return primary_work_area()


def fit(geo, min_w, min_h, screen_w, screen_h, fallback="", bounds=None):
    """把 geometry 串矫正成安全值；不可用时返回 fallback（调用方给默认位置）。

    `bounds` 为可用区域 (x, y, w, h)；不传时自动取虚拟桌面（多显示器并集）。
    位置只在**完全越界**时拉回：副屏坐标、跨两块屏的中间位置都原样保留。
    """
    p = parse(geo)
    if p is None:
        return fallback
    w, h, x, y = p
    vb = bounds or screen_bounds(screen_w, screen_h)
    if not vb:
        # 拿不到屏幕尺寸时只做尺寸下限，位置原样（负坐标在 Tk 里能正常还原）
        return "%dx%d+%d+%d" % (max(int(min_w), w), max(int(min_h), h), x, y)
    vx, vy, vw, vh = [int(v) for v in vb]
    w = max(int(min_w), min(w, vw))
    h = max(int(min_h), min(h, vh))
    keep_x = KEEP_X if w > KEEP_X * 2 else max(40, w // 2)
    keep_y = min(KEEP_Y_MAX, max(KEEP_Y_MIN, h // 2))
    # 完全在并集外才拉回；并集内的负坐标（左侧副屏）保持原值
    if x > vx + vw - keep_x:
        x = vx + vw - keep_x
    if x < vx:
        x = vx
    if y > vy + vh - keep_y:
        y = vy + vh - keep_y
    if y < vy:
        y = vy
    return "%dx%d+%d+%d" % (w, h, x, y)


def current(win):
    """读取窗口当前真实几何（含负坐标），不可信时返回 ""。"""
    try:
        win.update_idletasks()
    except Exception:
        pass
    try:
        w = int(win.winfo_width())
        h = int(win.winfo_height())
        x = int(win.winfo_x())
        y = int(win.winfo_y())
    except Exception:
        return ""
    if w < 2 or h < 2:
        return ""
    return "%dx%d+%d+%d" % (w, h, x, y)


def apply(win, geo):
    """把 geometry 串应用到窗口；负坐标先按 Tk 原生写法，失败再夹回主屏。"""
    p = parse(geo)
    if p is None:
        return False
    try:
        win.geometry(geo)
        return True
    except Exception:
        pass
    w, h, x, y = p
    vb = screen_bounds()
    if vb:
        vx, vy, vw, vh = vb
        x = min(max(x, vx), vx + vw - max(40, w // 2))
        y = min(max(y, vy), vy + vh - max(40, h // 2))
    else:
        x, y = max(0, x), max(0, y)
    try:
        win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        return True
    except Exception:
        return False
