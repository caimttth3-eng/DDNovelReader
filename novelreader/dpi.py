# -*- coding: utf-8 -*-
"""Windows 系统缩放（DPI）适配工具。

Tk 的「点」字号会随 tk scaling 自动放大，但大量写死的像素尺寸（按钮高度、
控件内边距、窗口与弹窗宽高、行高、滚动条箭头等）不会。这里统一按
``系统 DPI / 96`` 计算 UI 缩放系数，把这些像素尺寸一起放大，从而在
150% / 200% 缩放下得到与 100% 相同比例、但整体更大的界面。
"""

from __future__ import annotations

import re

_MAX_SCALE = 3.0


def factor(widget=None):
    """当前窗口的系统缩放系数（96 DPI = 1.0，150% = 1.5）。"""
    if widget is None:
        return 1.0
    try:
        s = float(widget.tk.call("tk", "scaling"))
        f = s / (96.0 / 72.0)
    except Exception:
        try:
            f = float(widget.winfo_fpixels("1i")) / 96.0
        except Exception:
            f = 1.0
    if f < 1.0:
        f = 1.0
    if f > _MAX_SCALE:
        f = _MAX_SCALE
    return f


def px(widget, value):
    """把 100% 设计稿里的像素值换算为当前 DPI 下的像素值。"""
    try:
        v = float(value)
    except Exception:
        return value
    return int(round(v * factor(widget)))


def space(widget, *values):
    """换算 padding / pady / padx 里的每个像素分量（支持二元组写法）。"""
    out = []
    for item in values:
        if isinstance(item, (tuple, list)):
            out.append(space(widget, *item))
        else:
            out.append(px(widget, item))
    if len(out) == 1:
        return out[0]
    return tuple(out)


_SIZE_RE = re.compile(r"^(\d+)x(\d+)(.*)$")


def geometry(widget, spec):
    """设置窗口几何：只放大 ``WxH`` 里的宽高，保留后面的位置部分。"""
    try:
        m = _SIZE_RE.match(str(spec).strip())
        if m:
            w = px(widget, int(m.group(1)))
            h = px(widget, int(m.group(2)))
            try:
                sw = int(widget.winfo_screenwidth())
                sh = int(widget.winfo_screenheight())
                w = min(w, max(200, sw - 20))
                h = min(h, max(150, sh - 60))
            except Exception:
                pass
            widget.geometry("%dx%d%s" % (w, h, m.group(3) or ""))
            return
    except Exception:
        pass
    try:
        widget.geometry(spec)
    except Exception:
        pass


def minsize(widget, w, h):
    """设置按 DPI 放大后的最小窗口尺寸。"""
    try:
        widget.minsize(px(widget, w), px(widget, h))
    except Exception:
        pass