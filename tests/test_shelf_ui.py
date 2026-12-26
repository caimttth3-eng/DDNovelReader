# -*- coding: utf-8 -*-
"""新书架 UI 冒烟：封面网格、搜索筛选、视图切换、元数据入口、书源弹窗、线程队列轮询。"""
import os
import queue
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

TMP = tempfile.mkdtemp(prefix="novel_shelf_ui_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk

from novelreader.gui import NovelReaderApp

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


def _close_toplevels(root):
    for w in list(root.winfo_children()):
        try:
            if isinstance(w, tk.Toplevel):
                w.destroy()
        except Exception:
            pass


def main():
    def _watchdog():
        time.sleep(45)
        os._exit(2)

    threading.Thread(target=_watchdog, daemon=True).start()

    root = tk.Tk()
    app = NovelReaderApp(root)
    root.geometry("1000x700")
    root.update_idletasks()
    root.update()
    if not getattr(app, "_shelf_visible", False):
        app._toggle_shelf()
        root.update()
        root.update_idletasks()

    # 三本书：不同状态/标签/系列
    specs = [
        ("b1", "星火", "作者甲", "银河", 1, ["科幻"], "reading"),
        ("b2", "长夜", "作者乙", "", 0, ["悬疑"], "done"),
        ("b3", "归途", "作者丙", "银河", 2, [], "unread"),
    ]
    for bid, title, author, series, si, tags, status in specs:
        app.storage.add_book({
            "id": bid, "title": title, "author": author, "series": series,
            "series_index": si, "tags": tags, "status": status,
            "content_key": bid, "total_chars": 100,
            "progress": {"chapter_idx": 0, "char_offset": 0,
                         "percent": 50.0 if status == "reading" else 0.0},
        })
    app._refresh_bookshelf()
    root.update_idletasks()
    root.update()

    check("默认网格视图", getattr(app, "_shelf_view", "") == "grid")
    check("网格存在", hasattr(app, "shelf_grid"))
    check("网格绘制卡片", len(app.shelf_grid.find_withtag("shelf_card")) >= 3 * 6,
          f"items={len(app.shelf_grid.find_withtag('shelf_card'))}")
    check("列表兼容同步", len(app.shelf_tree.get_children()) == 3)
    check("搜索框存在", hasattr(app, "shelf_search_entry"))

    # 搜索
    app.shelf_search_var.set("星火")
    app._refresh_bookshelf()
    root.update_idletasks()
    check("搜索过滤", list(app._shelf_visible_bids) == ["b1"], str(app._shelf_visible_bids))
    app.shelf_search_var.set("")
    app._set_shelf_status_filter("done")
    root.update_idletasks()
    check("状态筛选", list(app._shelf_visible_bids) == ["b2"], str(app._shelf_visible_bids))
    app._set_shelf_status_filter("all")

    # 点击选中（直接调用事件对象）
    ev = type("E", (), {"x": 0, "y": 0, "state": 0})()
    # 通过卡片标签定位第一个卡片中心
    items = app.shelf_grid.find_withtag("shelf_card")
    bbox = app.shelf_grid.bbox(items[0])
    if bbox:
        ev.x = bbox[0] + 5
        ev.y = bbox[1] + 5
        app._shelf_grid_click(ev)
        check("网格点击选中", len(app._shelf_selected) >= 1, str(app._shelf_selected))
    else:
        check("网格点击选中", False, "no bbox")

    # 视图切换
    app._toggle_shelf_view_mode()
    root.update_idletasks()
    check("切到列表视图", app._shelf_view == "list")
    app._toggle_shelf_view_mode()
    root.update_idletasks()
    check("切回网格视图", app._shelf_view == "grid")

    # 进度更新不重绘整页
    app._update_shelf_progress("b1", 88)
    check("进度更新", (app._shelf_rows_data.get("b1") or {}).get("progress") == 88.0)

    # 元数据弹窗（自动关闭）
    root.after(350, lambda: _close_toplevels(root))
    app._open_book_meta_dialog("b1")
    check("编辑信息弹窗可打开", True)

    # 批量编辑弹窗（自动关闭）
    root.after(350, lambda: _close_toplevels(root))
    app._open_batch_meta_dialog(["b1", "b2"])
    check("批量编辑弹窗可打开", True)

    # 书源管理/搜索弹窗
    top = app._open_book_source_manager()
    root.update_idletasks()
    check("书源管理弹窗", top is not None and top.winfo_exists())
    top.destroy()
    top2 = app._open_book_source_search()
    root.update_idletasks()
    check("书源搜索弹窗", top2 is not None and top2.winfo_exists())
    top2.destroy()

    # 线程队列轮询（替代工作线程 root.after）
    frame = tk.Frame(root)
    q = queue.Queue()
    got = []

    def handler(item):
        got.append(item)

    def feed():
        time.sleep(0.15)
        q.put(("done", 42))

    threading.Thread(target=feed, daemon=True).start()
    app._bs_poll(frame, q, handler, interval=30)
    deadline = time.time() + 3
    while time.time() < deadline and not got:
        root.update()
        time.sleep(0.03)
    check("工作线程队列轮询生效", got == [("done", 42)], str(got))

    app._on_close()
    check("正常关闭", True)

    print()
    if FAIL:
        print(f"共 {len(FAIL)} 项失败: {FAIL}")
        sys.exit(1)
    print("新书架 UI 冒烟测试通过")
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()