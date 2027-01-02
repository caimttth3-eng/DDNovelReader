# -*- coding: utf-8 -*-
"""v2.4.6 字幕字体弹窗随当前界面主题换肤（浅色/深色）。"""
import os
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
VENV = os.path.join(BASE, ".venv")
os.environ.setdefault("TCL_LIBRARY", os.path.join(VENV, "Lib", "tcl8.6"))
os.environ.setdefault("TK_LIBRARY", os.path.join(VENV, "Lib", "tk8.6"))
TMP = tempfile.mkdtemp(prefix="novel_font_dialog_theme_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk
from tkinter import ttk

from novelreader.gui import NovelReaderApp
from novelreader.lyric_ui import LyricWindow
from novelreader.skin import RoundButton, RoundedEntry, apply_app_theme, resolve_palette

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


def _walk(widget):
    yield widget
    try:
        for ch in widget.winfo_children():
            yield from _walk(ch)
    except Exception:
        return


def _find(widget, cls, text=None):
    out = []
    for w in _walk(widget):
        if isinstance(w, cls):
            if text is None:
                out.append(w)
            else:
                try:
                    if w.cget("text") == text:
                        out.append(w)
                except Exception:
                    pass
    return out


def _pump(root, seconds=0.45):
    end = time.time() + seconds
    while time.time() < end:
        try:
            root.update()
        except Exception:
            break
        time.sleep(0.02)


def _check_theme(dlg, c, name):
    check("%s：弹窗背景跟随主题" % name, dlg.cget("bg") == c["bg"], dlg.cget("bg"))
    lbs = [x for x in _walk(dlg) if isinstance(x, tk.Listbox)]
    check("%s：字体列表底色/选中色跟随主题" % name,
          len(lbs) == 1 and lbs[0].cget("bg") == c["field"]
          and lbs[0].cget("selectbackground") == c["selected"],
          lbs[0].cget("bg") if lbs else "no listbox")
    preview = [x for x in _walk(dlg)
               if isinstance(x, tk.Label) and "床前" in str(x.cget("text"))]
    check("%s：预览区使用卡片底色" % name,
          len(preview) == 1 and preview[0].cget("bg") == c["card"],
          preview[0].cget("bg") if preview else "no preview")
    sbs = [x for x in _walk(dlg) if isinstance(x, ttk.Scrollbar)]
    check("%s：滚动条使用深色/主题 ttk 样式（非系统浅灰 tk.Scrollbar）" % name,
          len(sbs) == 1 and str(sbs[0].cget("style")) == "DD.Vertical.TScrollbar",
          [x.cget("style") for x in sbs])
    btns = [x for x in _walk(dlg) if isinstance(x, RoundButton)]
    check("%s：三个操作按钮均为圆角主题按钮" % name, len(btns) == 3, len(btns))
    if btns:
        pal_ok = all(getattr(b, "_palette", None) is c for b in btns)
        kinds = [getattr(b, "_kind", "") for b in btns]
        check("%s：按钮调色板为当前主题，确定为主按钮" % name,
              pal_ok and "primary" in kinds, (pal_ok, kinds))
    ents = [x for x in _walk(dlg) if isinstance(x, RoundedEntry)]
    check("%s：搜索框使用圆角输入框" % name, len(ents) == 1)
    if ents:
        check("%s：搜索框内输入区底色跟随主题" % name,
              ents[0].entry.cget("bg") == c["field"], ents[0].entry.cget("bg"))
    if sys.platform == "win32":
        sig = getattr(dlg, "_dd_titlebar_sig", None)
        expect = (0 if c["bg"] == "#FAF3E0" else 1, c["panel"], c["title"], c["border"])
        check("%s：Windows 标题栏已染色" % name, sig == expect, (sig, expect))


def main():
    threading.Thread(target=lambda: (time.sleep(120), os._exit(2)), daemon=True).start()
    root = tk.Tk()
    root.geometry("1000x640+120+40")
    root.update()
    app = NovelReaderApp(root)
    root.update()
    w = None
    try:
        apply_app_theme(app, "A·米黄暖读")
        _pump(root, 0.2)
        _, c_light = resolve_palette("A·米黄暖读")
        w = LyricWindow(root, app)
        root.update()
        w.show_sentence("第一章", "床前明月光，疑是地上霜。")
        w._open_font_dialog()
        _pump(root, 0.5)
        dlg = w._font_dlg
        check("弹窗已打开", dlg is not None and dlg.winfo_exists())
        check("弹窗挂在主 root 下（参与全局换肤）", dlg.master is root, str(dlg.master))
        _check_theme(dlg, c_light, "A·米黄暖读")

        # 打开期间切换主题：弹窗应跟着全局皮肤监听刷新
        apply_app_theme(app, "B·深色夜间")
        _pump(root, 0.55)
        _, c_dark = resolve_palette("B·深色夜间")
        if dlg.winfo_exists():
            _check_theme(dlg, c_dark, "B·深色夜间")
            cancel = _find(dlg, RoundButton, "取消")
            if cancel:
                cancel[0].invoke()
                _pump(root, 0.1)
        check("取消后弹窗关闭", w._font_dlg is None)
    finally:
        try:
            if w is not None:
                w.close()
        except Exception:
            pass
        try:
            app._on_close()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    print("\n==== %d FAIL ====" % len(FAIL))
    for f in FAIL:
        print(f)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
