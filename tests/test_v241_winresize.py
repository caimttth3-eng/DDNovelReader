# -*- coding: utf-8 -*-
"""v2.4.1 主窗口边框拖动延迟渲染回归：拖动期间冻结，松手恢复。"""
import os
import sys
import time
import ctypes
import ctypes.wintypes as wt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DOUBAO_NOVEL_DATA", os.path.join(ROOT, "_tmp", "test_v241_winresize_data"))

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import tkinter as tk
from novelreader.gui import NovelReaderApp
from novelreader.book_loader import parse_book
from novelreader.content_key import content_key_of_chapters

FAIL = 0


def check(name, cond, detail=None):
    global FAIL
    if cond:
        print("[ OK ] %s" % name)
    else:
        FAIL += 1
        print("[FAIL] %s -> %r" % (name, detail))


def main():
    root = tk.Tk()
    app = NovelReaderApp(root)
    for _ in range(160):
        root.update()
        time.sleep(0.01)
        if getattr(app, "_loading_done", False):
            break
    sample = os.path.join(ROOT, "sample", "星火.txt")
    content = parse_book(sample)
    bid = app.storage.book_id(sample)
    ck = content_key_of_chapters(content.title, content.chapters)
    app.storage.add_book({
        "id": bid, "content_key": ck, "title": content.title,
        "author": content.author, "format": content.format, "path": sample,
        "added_at": time.time(), "last_read_at": time.time(),
        "total_chars": content.total_chars,
        "chapter_titles": [c.title for c in content.chapters],
        "progress": {"chapter_idx": 0, "char_offset": 0, "percent": 0.0},
    })
    app.storage.write_cache(bid, content)
    app.open_book(bid)
    root.geometry("1500x900+40+40")
    root.deiconify()
    root.update()
    time.sleep(0.25)
    root.update()
    app._toggle_shelf()
    app._toggle_toc()
    root.update()
    time.sleep(0.25)
    root.update()

    check("windows subclass installed", bool(getattr(app, "_wr_subclass", None)))
    _u32 = ctypes.windll.user32
    _u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    _u32.GetAncestor.restype = wt.HWND
    _u32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _u32.SendMessageW.restype = ctypes.c_ssize_t
    hwnd = int(_u32.GetAncestor(root.winfo_id(), 2) or root.winfo_id())
    _child = root.winfo_id()
    _hset = set(getattr(app, "_wr_subclass_hwnds", []) or [])
    check("subclass installed on top-level and client windows",
          hwnd in _hset and _child in _hset and hwnd != _child,
          (_hset, hwnd, _child))
    x, y = root.winfo_x(), root.winfo_y()
    w, h = root.winfo_width(), root.winfo_height()

    # 1) 仅移动窗口（尺寸不变）不应冻结主体
    ctypes.windll.user32.SendMessageW(hwnd, 0x0231, 0, 0)  # WM_ENTERSIZEMOVE
    time.sleep(0.03)
    root.update()
    check("move only does not freeze", not app._wr_frozen)
    ctypes.windll.user32.SendMessageW(hwnd, 0x0232, 0, 0)  # WM_EXITSIZEMOVE
    time.sleep(0.03)
    root.update()
    check("move exit keeps main packed", app._main.winfo_manager() == "pack")

    # 2) 拖动边框改尺寸：首帧后冻结主体，拖动帧明显低于冻结前
    ctypes.windll.user32.SendMessageW(hwnd, 0x0231, 0, 0)
    w -= 8
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.update()
    time.sleep(0.03)
    root.update()
    check("resize freezes main", app._wr_frozen)
    check("main unmapped during drag", app._main.winfo_manager() == "")
    check("cover shown during drag", app._wr_cover is not None and app._wr_cover.winfo_exists())
    frames = []
    for _ in range(6):
        w -= 8
        t0 = time.perf_counter()
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.update()
        frames.append((time.perf_counter() - t0) * 1000.0)
    avg = sum(frames) / len(frames)
    check("drag frames < 12ms avg", avg < 12.0, frames)

    # 3) 松手恢复布局，正文与窗格仍完整可见
    ctypes.windll.user32.SendMessageW(hwnd, 0x0232, 0, 0)
    for _ in range(20):
        root.update()
        time.sleep(0.005)
    check("unfreeze after release", not app._wr_frozen and app._wr_cover is None)
    check("main repacked after release", app._main.winfo_manager() == "pack")
    check("text still mapped", app.text.winfo_ismapped())
    check("panes width sane", app._left.winfo_width() >= 140 and app.text.winfo_width() >= 320,
          (app._left.winfo_width(), app.text.winfo_width()))

    # 3.5) 最大化/还原：先原生隐藏主体只露主题底色，布局绘制完成后恢复显示
    u32 = ctypes.windll.user32
    u32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    u32.IsWindowVisible.restype = ctypes.c_bool
    root.state("normal")
    for _ in range(15):
        root.update()
        time.sleep(0.008)
    root.state("zoomed")
    check("maximize hides main natively", bool(getattr(app, "_wr_sys_hidden", False)),
          getattr(app, "_wr_sys_hidden", None))
    check("maximize main not visible during cover",
          not u32.IsWindowVisible(int(app._wr_main_hwnd)))
    for _ in range(40):
        root.update()
        time.sleep(0.01)
    check("maximize restores main after render",
          (not app._wr_sys_hidden) and u32.IsWindowVisible(int(app._wr_main_hwnd)))
    check("maximized state kept", root.state() == "zoomed", root.state())
    root.state("normal")
    check("restore hides main natively", bool(app._wr_sys_hidden))
    for _ in range(40):
        root.update()
        time.sleep(0.01)
    check("restore shows main after render",
          (not app._wr_sys_hidden) and u32.IsWindowVisible(int(app._wr_main_hwnd)))
    check("restored state kept", root.state() == "normal", root.state())

    # 4) 清理不报错
    app._on_winresize_destroy()
    root.destroy()
    assert FAIL == 0, "FAIL=%d" % FAIL
    print("ALL PASS")


if __name__ == "__main__":
    main()