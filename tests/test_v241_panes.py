# -*- coding: utf-8 -*-
"""v2.4.1 窗格分隔条拖动、边界约束与书架底部按钮回归。"""
import os
import sys
import time
import ctypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DOUBAO_NOVEL_DATA", os.path.join(ROOT, "_tmp", "test_v241_panes_data"))

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import tkinter as tk
from novelreader.gui import NovelReaderApp
from novelreader.book_loader import parse_book
from novelreader.content_key import content_key_of_chapters
from novelreader.skin import RoundButton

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
    p = app._inner_paned

    def sashes():
        return [int(p.tk.call(str(p), "sashpos", i)) for i in range(len(p.panes()) - 1)]

    def widths():
        return [p.nametowidget(x).winfo_width() for x in p.panes()]

    def drag(idx, span, steps=30):
        x0 = int(p.tk.call(str(p), "sashpos", idx)) + 2
        p.event_generate("<ButtonPress-1>", x=x0, y=200)
        root.update()
        ts = []
        mid = None
        for k in range(steps):
            dx = int(span * k / (steps - 1))
            t = time.perf_counter()
            p.event_generate("<B1-Motion>", x=x0 + dx, y=200)
            root.update()
            ts.append((time.perf_counter() - t) * 1000)
        mid = sashes()
        p.event_generate("<ButtonRelease-1>", x=x0 + span, y=200)
        root.update()
        return ts, mid

    check("书架与目录均已显示", len(p.panes()) == 3, p.panes())
    w0 = widths()
    check("默认窗格宽度正常", w0[0] >= 250 and w0[1] >= 300 and w0[2] >= 150, w0)

    before = sashes()
    ts, mid = drag(0, -100)
    after = sashes()
    check("拖动书架分隔条时不实时改布局",
          mid == before and abs(after[0] - (before[0] - 100)) <= 6,
          (before, mid, after))
    check("拖动书架分隔条流畅", sum(ts) / max(1, len(ts)) < 20.0,
          (sum(ts) / max(1, len(ts)), max(ts)))

    drag(0, 100)
    before = sashes()
    ts, mid = drag(1, 80)
    after = sashes()
    check("拖动目录分隔条时不实时改布局", mid == before, (before, mid))
    check("拖动目录分隔条松手后生效", abs(after[1] - (before[1] + 80)) <= 6 or widths()[2] <= 155,
          (before, after, widths()))
    check("目录拖动流畅", sum(ts) / max(1, len(ts)) < 20.0,
          (sum(ts) / max(1, len(ts)), max(ts)))

    # 往极限拖：阅读区和书架、目录都不能被挤没
    drag(1, -1600)
    w = widths()
    check("目录向左拖到极限时保留最小宽度", w[1] >= 315 and w[2] >= 145 and w[0] >= 140, w)
    drag(1, 1600)
    w = widths()
    check("目录向右拖到极限时保留最小宽度", w[2] >= 145 and w[1] >= 315, w)
    drag(0, 1600)
    w = widths()
    check("书架向右拖到极限时保留最小宽度", w[0] >= 140 and w[1] >= 315, w)

    # 隐藏再显示目录不应报错、不应塌陷
    ok_toggle = True
    try:
        app._toggle_toc()
        root.update()
        time.sleep(0.15)
        root.update()
        app._toggle_toc()
        root.update()
        time.sleep(0.25)
        root.update()
    except Exception:
        ok_toggle = False
    w = widths()
    check("目录隐藏后再显示正常", ok_toggle and len(w) == 3 and w[1] >= 300 and w[2] >= 145, w)

    # 书架底部按钮已换成自绘 Canvas 按钮，宽度随窗格拉伸
    bottom = list(app._left.winfo_children())[-1]
    rows = list(bottom.winfo_children())
    btns = [c for row in rows for c in row.winfo_children()]
    check("书架底部按钮全部为圆角自绘按钮",
          len(btns) == 5 and all(isinstance(b, RoundButton) for b in btns),
          [type(b).__name__ for b in btns])
    check("书架底部按钮随窗格拉伸",
          all(b.winfo_width() >= 140 for b in btns),
          [(b.winfo_width(), b.winfo_height()) for b in btns])

    try:
        root.destroy()
    except Exception:
        pass


main()
if FAIL:
    raise SystemExit(1)
print("ALL PASS")