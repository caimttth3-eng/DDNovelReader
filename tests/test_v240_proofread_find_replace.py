# -*- coding: utf-8 -*-
"""v2.4.0：校对模式查找替换栏（Ctrl+F / Ctrl+H、计数、单替换、全部替换、撤销）回归测试。"""
import os
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
VENV = os.path.join(BASE, ".venv")
os.environ.setdefault("TCL_LIBRARY", os.path.join(VENV, "Lib", "tcl8.6"))
os.environ.setdefault("TK_LIBRARY", os.path.join(VENV, "Lib", "tk8.6"))
os.environ.setdefault("DOUBAO_NOVEL_DATA", tempfile.mkdtemp(prefix="novel_find_test_"))

import tkinter as tk
from novelreader.gui import NovelReaderApp
from novelreader.book_loader import BookContent, Chapter

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


root = tk.Tk()
root.withdraw()
app = NovelReaderApp(root)
while not getattr(app, "_loading_done", False):
    root.update()
    time.sleep(0.01)
app.book = BookContent("测试书", "", "txt", [Chapter("第一章", "帮帮主，help 茜。HELP 帮。")])
app.current_bid = "find_smoke"
app._cache = {"find_smoke": app.book}
app.chapter_idx = 0
app.char_offset = 0
app._render_chapter()
app._enter_proofread()
root.update()

check("进入校对后可撤销", bool(app.text.cget("undo")))
check("校对模式鼠标为文本光标", app.text.cget("cursor") == "xterm", app.text.cget("cursor"))
check("校对模式定位插入光标", app.text.index("insert").startswith("3."), app.text.index("insert"))
check("初始查找栏隐藏", app.find_bar.winfo_manager() == "")

app._open_proofread_find(False)
root.update()
check("Ctrl+F 显示查找栏", app.find_bar.winfo_manager() == "pack")
app.find_var.set("帮")
app._proofread_find_query_changed()
root.update()
check("匹配计数 3 个帮", len(app._find_matches) == 3, len(app._find_matches))
check("状态文本 1/3", app.find_status_label.cget("text") == "1/3", app.find_status_label.cget("text"))
app._proofread_find_step(1)
check("下一个到 2/3", app.find_status_label.cget("text") == "2/3", app.find_status_label.cget("text"))
app._proofread_find_step(-1)
check("上一个回 1/3", app.find_status_label.cget("text") == "1/3", app.find_status_label.cget("text"))

app.replace_var.set("包")
app._proofread_find_replace_one()
root.update()
body = app.text.get("3.0", "end-1c")
check("单次替换只改当前一处", body == "包帮主，help 茜。HELP 帮。", body)
check("替换后跳到下一个匹配 1/2", app.find_status_label.cget("text") == "1/2", app.find_status_label.cget("text"))

app.find_var.set("help")
app.find_case_var.set(False)
app._proofread_find_query_changed()
check("不区分大小写命中 2 个", len(app._find_matches) == 2, len(app._find_matches))
app.replace_var.set("X")
app._proofread_find_replace_all()
root.update()
body = app.text.get("3.0", "end-1c")
check("全部替换命中 2 处", body.count("X") == 2 and "help" not in body.lower(), body)
check("全部替换后计数清零", app.find_status_label.cget("text") == "0/0", app.find_status_label.cget("text"))

app._proofread_undo()
root.update()
body = app.text.get("3.0", "end-1c")
check("Ctrl+Z 撤销全部替换", body == "包帮主，help 茜。HELP 帮。", body)

app.find_var.set("HELP")
app.find_case_var.set(True)
app._proofread_find_query_changed()
check("区分大小写只命中大写", len(app._find_matches) == 1, len(app._find_matches))

app._close_proofread_find_bar()
root.update()
check("关闭后查找栏隐藏", app.find_bar.winfo_manager() == "")
check("关闭后查找高亮清理", not app.text.tag_ranges("find_all") and not app.text.tag_ranges("find_cur"))
app._discard_proofread()
root.update()
check("退出校对后撤销关闭", not bool(app.text.cget("undo")))
check("退出校对后鼠标恢复箭头", app.text.cget("cursor") == "arrow", app.text.cget("cursor"))
check("退出校对后内容还原", app.book.chapters[0].content == "帮帮主，help 茜。HELP 帮。")
root.destroy()

if FAIL:
    print("FAILED:", FAIL)
    raise SystemExit(1)
print("ALL PASS")