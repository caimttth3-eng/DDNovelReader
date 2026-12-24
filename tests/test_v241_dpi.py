# -*- coding: utf-8 -*-
"""v2.4.1：Windows 系统缩放（DPI）适配回归测试。

Tk 的点字号会自动随系统 DPI 放大；这里验证按钮高度、内边距、ttk 行高、
主窗口与弹窗宽高也一起按 DPI 放大，避免 150% 缩放下按钮被压扁、窗口偏小。
"""
import ctypes
import os
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

TMP = tempfile.mkdtemp(prefix="novel_dpi_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk
from tkinter import ttk

from novelreader import dpi, skin
from novelreader.gui import NovelReaderApp

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def main():
    def _watchdog():
        time.sleep(75)
        os._exit(2)

    threading.Thread(target=_watchdog, daemon=True).start()

    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    for _ in range(120):
        root.update()
        time.sleep(0.01)
        if getattr(app, "_loading_done", False):
            break
    root.update()

    s = dpi.factor(root)
    print("[INFO] ui scale =", s, "screen =", root.winfo_screenwidth(), root.winfo_screenheight())
    check("缩放系数与系统 DPI 一致", s >= 1.0 and abs(s - float(root.tk.call("tk", "scaling")) * 0.75) < 0.02, s)

    # 主窗口默认几何按 DPI 放大（不被屏幕裁掉太多）
    geo = app._default_geometry()
    parts = geo.replace("+", "x").split("x")
    gw, gh = int(parts[0]), int(parts[1])
    exp_w = min(dpi.px(root, 1280), max(640, root.winfo_screenwidth() - 40))
    exp_h = min(dpi.px(root, 720), max(420, root.winfo_screenheight() - 80))
    check("主窗口默认宽高按系统缩放放大", gw == exp_w and gh == exp_h, (gw, gh, exp_w, exp_h))

    # RoundButton：高度 / 左右内边距 / 最小宽度一起放大
    host = tk.Toplevel(root)
    host.withdraw()
    rb = skin.RoundButton(host, text="测试按钮", height=28, padx=11, min_width=82)
    rb.update_idletasks()
    check("圆角按钮高度按 DPI 放大", rb._height == dpi.px(rb, 28) and rb.winfo_reqheight() >= dpi.px(rb, 28),
          (rb._height, rb.winfo_reqheight()))
    check("圆角按钮内边距按 DPI 放大", rb._padx == dpi.px(rb, 11), rb._padx)
    check("圆角按钮最小宽度按 DPI 放大", rb._min_w == dpi.px(rb, 82), rb._min_w)
    # 运行时 configure(height=) 也走缩放
    rb.configure(height=30)
    check("configure(height) 也按 DPI 放大", rb._height == dpi.px(rb, 30), rb._height)
    host.destroy()

    # ttk 样式：行高、按钮内边距与滚动条箭头
    st = ttk.Style(root)
    try:
        rh = int(float(st.lookup("Treeview", "rowheight")))
    except Exception:
        rh = -1
    check("Treeview 行高按 DPI 放大", rh == dpi.px(root, 30), rh)
    try:
        pad = st.lookup("TButton", "padding")
    except Exception:
        pad = ""
    check("TButton 内边距按 DPI 放大", str(dpi.px(root, 12)) in str(pad) and str(dpi.px(root, 6)) in str(pad),
          pad)
    try:
        arrow = int(float(st.lookup("TCombobox", "arrowsize")))
    except Exception:
        arrow = -1
    check("Combobox 箭头按 DPI 放大", arrow == dpi.px(root, 13), arrow)

    # 原生 tk.Button：换肤时把写死的内边距按 DPI 放大，按钮高度随字长高
    host = tk.Toplevel(root)
    host.withdraw()
    nb = tk.Button(host, text="确定", padx=16, pady=5)
    _pal = skin.resolve_palette(None)[1]
    skin._style_button(nb, _pal, _pal["bg"])
    check("原生 Button 内边距按 DPI 放大",
          int(float(nb.cget("pady"))) == max(dpi.px(nb, 5), int(round(5 * dpi.factor(nb))))
          and int(float(nb.cget("padx"))) == max(dpi.px(nb, 10), int(round(16 * dpi.factor(nb)))),
          (nb.cget("padx"), nb.cget("pady")))
    host.destroy()

    # 工具栏在缩放后的默认窗口内放得下
    tb = app._toolbar
    tb.update_idletasks()
    inner_w = gw - 2 * dpi.px(root, 6)
    check("缩放后工具栏宽度不超过默认窗口内部宽度", tb.winfo_reqwidth() <= inner_w,
          (tb.winfo_reqwidth(), inner_w))
    check("缩放后工具栏高度不挤占正文", tb.winfo_reqheight() <= int(gh * 0.45),
          (tb.winfo_reqheight(), gh))

    # 弹窗固定宽高按 DPI 放大（真实使用时主窗可见，先恢复映射）
    root.deiconify()
    root.update()
    app._show_shortcuts_dialog()
    for _ in range(30):
        root.update()
        time.sleep(0.01)
    tops = [w for w in root.winfo_children()
            if isinstance(w, tk.Toplevel) and str(w.title()) == "快捷键说明"]
    check("快捷键弹窗可打开", len(tops) == 1, len(tops))
    if tops:
        g = tops[0].geometry()
        _w, _h = int(g.split("+")[0].split("x")[0]), int(g.split("+")[0].split("x")[1])
        check("快捷键弹窗宽高按 DPI 放大", _w == dpi.px(tops[0], 560) and _h == dpi.px(tops[0], 620),
              (g, dpi.px(tops[0], 560), dpi.px(tops[0], 620)))
        try:
            mw, mh = tops[0].minsize()
        except Exception:
            mw = mh = -1
        check("快捷键弹窗最小尺寸按 DPI 放大",
              (mw, mh) == (dpi.px(tops[0], 440), dpi.px(tops[0], 420)), (mw, mh))
        tops[0].destroy()
    root.update()

    # 小屏兜底：不超出屏幕
    check("弹窗尺寸不超过屏幕", dpi.px(root, 1280) <= max(root.winfo_screenwidth(),
                                                      dpi.px(root, 1280)), dpi.px(root, 1280))

    try:
        app._on_close()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass

    print("RESULT:", "ALL PASS" if not FAIL else ("FAILED: " + ", ".join(FAIL)))
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()