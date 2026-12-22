# -*- coding: utf-8 -*-
"""回归：缓存章节选择「从本章起」必须以章节列表里点选的章节为起点，不能退回整本缓存。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append(name)
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


tmp_data = tempfile.mkdtemp(prefix="ddcache_sel_")
os.environ["DOUBAO_NOVEL_DATA"] = tmp_data

import tkinter as tk
from novelreader.gui import NovelReaderApp
from novelreader.content_key import content_key_of_chapters
from novelreader.book_loader import parse_book

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sample = os.path.join(root_dir, "sample", "星火.txt")

root = tk.Tk()
root.withdraw()
app = NovelReaderApp(root)
root.update_idletasks()

content = parse_book(sample)
bid = app.storage.book_id(sample)
ckey = content_key_of_chapters(content.title, content.chapters)
app.storage.add_book({
    "id": bid, "content_key": ckey, "title": content.title, "author": content.author,
    "format": content.format, "path": sample, "added_at": 0, "last_read_at": 0,
    "total_chars": content.total_chars,
    "chapter_titles": [c.title for c in content.chapters],
    "progress": {"chapter_idx": 0, "char_offset": 0, "percent": 0.0},
})
app.storage.write_cache(bid, content)
app.open_book(bid)
root.update_idletasks()
check("样书章节数足够用于回归", len(content.chapters) >= 6, str(len(content.chapters)))

# 场景一：当前正在读第 1 章（chapter_idx=0），在列表里点选第 5 章后按「从本章起」
app.chapter_idx = 0
app._open_book_cache_dialog(bid)
root.update_idletasks()
lb = app._cache_lb
check("打开弹窗默认全选", tuple(lb.curselection()) == tuple(range(len(content.chapters))), str(lb.curselection()))

lb.selection_clear(0, "end")
lb.selection_set(4)
lb.activate(4)
lb.event_generate("<<ListboxSelect>>")
root.update()
check("点选章节后锚点跟随列表选择", getattr(app, "_cache_from_anchor", None) == 4,
      str(getattr(app, "_cache_from_anchor", None)))
app._cache_select_from_anchor()
root.update_idletasks()
check("从点选章节起只选中后半段", tuple(lb.curselection()) == (4, 5), str(lb.curselection()))
check("选中集合不是整本", app._cache_selected() == {4, 5}, str(app._cache_selected()))

# 验证开始缓存时传给后端的是该子集，而不是 None(整本)
captured = {}
orig_ensure = app._ensure_gptsovits_for_cache
orig_start = app.tts.start_book_cache
app._ensure_gptsovits_for_cache = lambda cb=None: True
def _capture_start(book, b, idx=None, resume=False):
    captured["idx"] = idx
    return None
app.tts.start_book_cache = _capture_start
try:
    app._cache_start()
finally:
    app._ensure_gptsovits_for_cache = orig_ensure
    app.tts.start_book_cache = orig_start
check("传给 start_book_cache 的是子集", captured.get("idx") == {4, 5}, str(captured.get("idx")))
app._cache_book_dlg.destroy()

# 场景二：缓存管理里选的是非当前书；弹窗默认从第 1 章起，但用户点选第 4 章后必须从第 4 章起
other_path = os.path.join(tmp_data, "另一本.txt")
with open(sample, "r", encoding="utf-8", errors="ignore") as src:
    raw_text = src.read()
with open(other_path, "w", encoding="utf-8") as f:
    f.write(raw_text)
other_content = parse_book(other_path)
other_bid = app.storage.book_id(other_path)
other_ckey = content_key_of_chapters(other_content.title, other_content.chapters)
app.storage.add_book({
    "id": other_bid, "content_key": other_ckey, "title": other_content.title,
    "author": other_content.author, "format": other_content.format, "path": other_path,
    "added_at": 0, "last_read_at": 0, "total_chars": other_content.total_chars,
    "chapter_titles": [c.title for c in other_content.chapters],
    "progress": {"chapter_idx": 0, "char_offset": 0, "percent": 0.0},
})
app.storage.write_cache(other_bid, other_content)
app._open_book_cache_dialog(other_bid)
root.update_idletasks()
lb2 = app._cache_lb
lb2.selection_clear(0, "end")
lb2.selection_set(3)
lb2.activate(3)
lb2.event_generate("<<ListboxSelect>>")
root.update()
app._cache_select_from_anchor()
root.update_idletasks()
check("非当前书也按点选章节起算", tuple(lb2.curselection()) == (3, 4, 5), str(lb2.curselection()))
check("非当前书选中集合不是整本", app._cache_selected() == {3, 4, 5}, str(app._cache_selected()))
app._cache_book_dlg.destroy()

root.destroy()
print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)