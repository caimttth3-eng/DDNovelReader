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
from tkinter import ttk

from novelreader.gui import NovelReaderApp
from novelreader.book_source_ui import _build_ai_book_source_prompt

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

    check("默认列表视图", getattr(app, "_shelf_view", "") == "list")
    check("默认不显示封面网格", not app.shelf_grid.winfo_ismapped())
    check("列表视图可见", app._shelf_list_frame.winfo_ismapped())
    check("切换按钮显示封面", app._shelf_view_btn.cget("text") == "封面")
    check("网格存在", hasattr(app, "shelf_grid"))
    check("列表兼容同步", len(app.shelf_tree.get_children()) == 3)
    check("搜索框已移除", not hasattr(app, "shelf_search_entry"))

    # 状态筛选
    app._set_shelf_status_filter("done")
    root.update_idletasks()
    check("状态筛选", list(app._shelf_visible_bids) == ["b2"], str(app._shelf_visible_bids))
    app._set_shelf_status_filter("all")

    # 点击选中（直接调用事件对象）——先切到封面网格再测卡片选中
    app._toggle_shelf_view_mode()
    root.update_idletasks()
    root.update()
    check("切到网格视图", app._shelf_view == "grid")
    check("网格绘制卡片", len(app.shelf_grid.find_withtag("shelf_card")) >= 3 * 6,
          f"items={len(app.shelf_grid.find_withtag('shelf_card'))}")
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
    check("切回列表视图", app._shelf_view == "list")
    app._toggle_shelf_view_mode()
    root.update_idletasks()
    check("再切到网格视图", app._shelf_view == "grid")
    app._toggle_shelf_view_mode()
    root.update_idletasks()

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
    def _walk(w):
        out = [w]
        try:
            for c in w.winfo_children():
                out.extend(_walk(c))
        except Exception:
            pass
        return out

    top = app._open_book_source_manager()
    root.update_idletasks()
    root.update()
    check("书源管理弹窗", top is not None and top.winfo_exists())
    mgr_btns = [w._text for w in _walk(top) if hasattr(w, "_text") and hasattr(w, "invoke")]
    check("管理弹窗按钮完整可见",
          all(x in mgr_btns for x in ("导入文件", "从网址导入", "从剪贴板导入", "检测可用",
                                      "启用/停用", "删除", "导入教程", "AI 生成书源", "书源搜索")),
          str(mgr_btns))
    bar_btns = [w for w in _walk(top) if hasattr(w, "_text") and w._text in ("AI 生成书源", "检测可用", "书源搜索")]
    check("管理弹窗两行按钮实际布局可见",
          len(bar_btns) >= 3 and all(b.winfo_ismapped() and b.winfo_height() > 0 for b in bar_btns))
    top.destroy()

    tut = app._open_book_source_tutorial()
    root.update_idletasks()
    root.update()
    check("书源导入教程弹窗", tut is not None and tut.winfo_exists())
    tut_text = " ".join(str(w.cget("text")) for w in _walk(tut) if isinstance(w, tk.Label))
    check("教程含导入步骤与 AI 生成说明",
          "导入文件" in tut_text and "从剪贴板导入" in tut_text and "AI 生成书源" in tut_text)
    tut.destroy()

    ai_top = app._open_book_source_ai()
    root.update_idletasks()
    root.update()
    check("AI 生成书源弹窗", ai_top is not None and ai_top.winfo_exists())
    entries = [w for w in _walk(ai_top) if isinstance(w, tk.Entry)]
    ai_texts = [w for w in _walk(ai_top) if isinstance(w, tk.Text)]
    ai_gen = [w for w in _walk(ai_top) if hasattr(w, "_text") and w._text == "生成提示词"]
    if entries and ai_texts and ai_gen:
        entries[0].delete(0, "end")
        entries[0].insert(0, "www.example.com")
        ai_gen[0].invoke()
        root.update_idletasks()
        ptxt = ai_texts[0].get("1.0", "end")
        check("填写网站后输出 AI 提示词",
              "https://www.example.com" in ptxt and "JSON 数组" in ptxt
              and "@css:" in ptxt and "F12" in ptxt and "禁止使用 <js>" in ptxt)
    else:
        check("填写网站后输出 AI 提示词", False, "控件缺失")
    ai_top.destroy()

    p = _build_ai_book_source_prompt("novel.example.org")
    check("AI 提示词含网址与支持规则",
          "https://novel.example.org" in p and "ruleSearch" in p and "ruleContent" in p and "@xpath:" in p)

    top2 = app._open_book_source_search()
    root.update_idletasks()
    check("书源搜索弹窗", top2 is not None and top2.winfo_exists())
    search_btns = [w._text for w in _walk(top2) if hasattr(w, "_text") and hasattr(w, "invoke")]
    check("书源搜索含书源发现入口", "书源发现" in search_btns, str(search_btns))
    top2.destroy()
    # 等前面元数据弹窗的自动关闭 after 定时器先跑完，避免误关后续弹窗
    time.sleep(0.45)
    root.update()

    ex_top = app._open_book_source_explore()
    root.update_idletasks()
    root.update()
    check("书源发现弹窗", ex_top is not None and ex_top.winfo_exists(),
          f"top={ex_top!r} walk={len(_walk(ex_top)) if ex_top is not None else -1}")
    ex_trees = [w for w in _walk(ex_top) if isinstance(w, ttk.Treeview)]
    cat_roots = ex_trees[0].get_children("") if ex_trees else ()
    check("书源发现加载内置源分类", len(cat_roots) >= 3, str(cat_roots))
    ex_btns = [w._text for w in _walk(ex_top) if hasattr(w, "_text") and hasattr(w, "invoke")]
    check("书源发现按钮完整", all(x in ex_btns for x in ("浏览选中分类", "查看详情/抓取")), str(ex_btns))
    ex_top.destroy()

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