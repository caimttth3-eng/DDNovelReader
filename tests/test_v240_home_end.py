# -*- coding: utf-8 -*-
"""v2.4.0：Home / End 跳到当前章节开头 / 结尾 回归测试。"""
from novelreader.book_loader import BookContent, Chapter
from novelreader.shortcuts_ui import ShortcutsMixin

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


class _Root:
    def focus_get(self):
        return None


class _App:
    _chapter_edge_key = ShortcutsMixin._chapter_edge_key

    def __init__(self):
        self.root = _Root()
        self.book = BookContent("书", "", "txt", [Chapter("一", "一二三。"), Chapter("二", "四五六七。")])
        self.chapter_idx = 1
        self.text = None
        self.calls = []

    def _goto_chapter(self, ci, off=0):
        self.calls.append((ci, off))
        self.chapter_idx = ci


app = _App()
r = app._chapter_edge_key("start")
check("Home 返回 break", r == "break", r)
check("Home 跳到当前章开头", app.calls[-1] == (1, 0), app.calls)
r = app._chapter_edge_key("end")
check("End 返回 break", r == "break", r)
check("End 跳到当前章结尾", app.calls[-1] == (1, len(app.book.chapters[1].content)), app.calls)
app.book = None
check("无书时不拦截", app._chapter_edge_key("start") is None)

if FAIL:
    raise SystemExit(1)
print("ALL PASS")