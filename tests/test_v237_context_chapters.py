# -*- coding: utf-8 -*-
"""v2.3.7：阅读区右键菜单增加「上一章 / 下一章」。"""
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
TMP = tempfile.mkdtemp(prefix="novel_v237_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk

from novelreader import book_loader
from novelreader.gui import NovelReaderApp

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


def make_book():
    parts = []
    names = "一二三"
    for ci in range(1, 4):
        body = "\n".join(
            "第%d段：他沿着河往前走，看见远处的灯火，心里忽然安静下来。" % i for i in range(1, 121))
        parts.append("第%s章 测试%s\n\n%s\n" % (names[ci - 1], names[ci - 1], body))
    path = os.path.join(TMP, "v237_chapters.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return path


def find_command(menu, needle):
    end = menu.index("end")
    if end is None:
        return None
    for i in range(end + 1):
        try:
            if menu.type(i) != "command":
                continue
            label = menu.entrycget(i, "label")
        except Exception:
            continue
        if needle in label:
            return i
    return None


def main():
    threading.Thread(target=lambda: (time.sleep(90), os._exit(2)), daemon=True).start()

    root = tk.Tk()
    root.geometry("760x620+2200+80")
    try:
        root.attributes("-alpha", 0.05)
    except Exception:
        pass
    app = NovelReaderApp(root)
    for _ in range(200):
        root.update()
        if getattr(app, "_loading_done", False):
            break
        time.sleep(0.02)
    root.update()

    path = make_book()
    content = book_loader.parse_book(path)
    bid = app.storage.book_id(path)
    app.storage.add_book({
        "id": bid, "title": content.title, "author": content.author,
        "format": content.format, "path": path,
        "added_at": time.time(), "last_read_at": time.time(),
        "total_chars": content.total_chars,
        "chapter_titles": [c.title for c in content.chapters],
        "progress": {"chapter_idx": 0, "char_offset": 0, "percent": 0.0},
    })
    app.storage.write_cache(bid, content)
    app._cache[bid] = content
    app.open_book(bid)
    for _ in range(200):
        root.update()
        try:
            if app.book is not None and "正在加载书籍" not in app.text.get("1.0", "end"):
                break
        except Exception:
            pass
        time.sleep(0.05)
    root.update()

    check("书籍有 3 章", len(content.chapters) == 3, str(len(content.chapters)))
    prev_i = find_command(app.text_menu, "上一章")
    next_i = find_command(app.text_menu, "下一章")
    refresh_i = find_command(app.text_menu, "刷新TTS")
    check("右键菜单含上一章", prev_i is not None, str(prev_i))
    check("右键菜单含下一章", next_i is not None, str(next_i))
    check("上一章为纯文字无符号", app.text_menu.entrycget(prev_i, "label") == "上一章" if prev_i is not None else False)
    check("下一章为纯文字无符号", app.text_menu.entrycget(next_i, "label") == "下一章" if next_i is not None else False)
    check("上一章紧接刷新TTS下面", refresh_i is not None and prev_i == refresh_i + 1, f"{refresh_i},{prev_i}")
    check("下一章紧随上一章", next_i == prev_i + 1, f"{prev_i},{next_i}")

    app._goto_chapter(1)
    root.update()
    check("初始定位第 2 章", app.chapter_idx == 1, str(app.chapter_idx))
    app.text_menu.invoke(next_i)
    root.update()
    check("右键下一章跳到第 3 章", app.chapter_idx == 2, str(app.chapter_idx))
    app.text_menu.invoke(prev_i)
    root.update()
    check("右键上一章回到第 2 章", app.chapter_idx == 1, str(app.chapter_idx))

    try:
        app._on_close()
    except Exception:
        pass
    print("=" * 40)
    if FAIL:
        print("FAILED: " + ", ".join(FAIL))
        os._exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()