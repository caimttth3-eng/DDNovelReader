# -*- coding: utf-8 -*-
"""v2.3.6：朗读中手动滚动不丢朗读位置 + 几秒后自动回朗读点 + 朗读中防熄屏。"""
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
TMP = tempfile.mkdtemp(prefix="novel_v236_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk

from novelreader import book_loader
from novelreader.gui import NovelReaderApp
from novelreader import power_keep

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


def make_book():
    lines = ["第%d段：他沿着河往前走，看见远处的灯火和水面的倒影，心里忽然安静下来。" % i
             for i in range(1, 121)]
    path = os.path.join(TMP, "v236_scroll.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("第一章 测试\n\n" + "\n".join(lines) + "\n")
    return path


class FakeLyric:
    def __init__(self):
        self.calls = []

    def show_sentence(self, title, text):
        self.calls.append((title, text))

    def clear(self):
        self.calls.append(("", ""))


def main():
    threading.Thread(target=lambda: (time.sleep(120), os._exit(2)), daemon=True).start()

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
    check("书籍已加载", app.book is not None and "正在加载书籍" not in app.text.get("1.0", "end"))

    if app._page_active():
        app.settings["page_mode"] = "scroll"
        app._page_mode_changed()
        root.update()
    check("滚动模式", not app._page_active())

    # 模拟正在朗读（不动真实 TTS 线程）
    app.tts.is_playing = lambda: True
    app.tts.is_active = lambda: True
    app._tts_pos = (app.chapter_idx, -1)
    app._follow_suspended = False
    app._hl_offset = None
    app._hl_chapter = None
    app._highlight_index = None
    lyric = FakeLyric()
    app._lyric = lyric
    gen = app.tts.current_gen

    def start_evt(off, text):
        return {"type": "sentence_start", "chapter_idx": app.chapter_idx,
                "char_offset": off, "text": text, "gen": gen}

    def done_evt(off):
        return {"type": "sentence_done", "chapter_idx": app.chapter_idx,
                "char_offset": off, "gen": gen}

    print("[v236] 首句开始 + 手动滚到下文")
    app._handle_tts_event(start_evt(0, "第1段：他沿着河往前走"))
    root.update()
    check("首句高亮生效", app._hl_offset == 0 and app._highlight_index is not None)
    check("桌面模式收到首句", len(lyric.calls) == 1)

    app.text.yview_scroll(900, "pixels")
    root.update()
    after_scroll_off = app._current_offset()
    app._on_scroll()
    root.update()
    check("朗读中滚动不改 char_offset", app.char_offset == 0, f"char_offset={app.char_offset}")
    check("滚出范围后进入等待回跳", app._follow_suspended is True)
    check("已排自动回跳定时器", app._scroll_return_timer is not None)
    check("视口停在下文", after_scroll_off > 50, f"top_off={after_scroll_off}")
    check("此时高亮不在可视范围", app._highlight_offscreen() is True)

    print("[v236] 下一句开始：高亮/字幕继续走，但不抢视口")
    off1 = 30
    app._handle_tts_event(start_evt(off1, "看见远处的灯火"))
    root.update()
    check("下一句高亮更新", app._hl_offset == off1, f"_hl_offset={app._hl_offset}")
    check("桌面模式字幕继续更新", len(lyric.calls) == 2, f"calls={len(lyric.calls)}")
    check("等待期间不抢视口", abs(app._current_offset() - after_scroll_off) <= 2,
          f"{after_scroll_off} -> {app._current_offset()}")

    print("[v236] 定时到点自动回朗读点")
    app._return_to_reading_point()
    root.update()
    check("回跳后恢复跟读", app._follow_suspended is False)
    check("回跳后高亮在可视范围内", app._highlight_offscreen() is False)
    check("定时器已清空", app._scroll_return_timer is None)
    check("回跳后视口回到朗读点", app._current_offset() < after_scroll_off,
          f"top_off={app._current_offset()}")

    print("[v236] 位移守卫：旧位置事件仍被丢弃，sentence_done 正常推进")
    app._handle_tts_event(start_evt(10, "旧句子"))
    check("回退位置事件被丢弃", app._hl_offset == off1, f"_hl_offset={app._hl_offset}")
    app._handle_tts_event(done_evt(60))
    check("sentence_done 推进 char_offset", app.char_offset == 60, f"char_offset={app.char_offset}")

    print("[v236] 滚动条拖动也能检测离开朗读点")
    app._handle_tts_event(start_evt(60, "水面倒影"))
    root.update()
    app._on_text_scrollbar("scroll", 30, "units")
    root.update()
    check("拖动滚动条标记等待回跳", app._follow_suspended is True)
    app._return_to_reading_point()
    root.update()
    check("拖动滚动条后能回跳", app._highlight_offscreen() is False)

    print("[v236] 手动滚回朗读点：取消等待")
    app.text.yview_scroll(900, "pixels")
    root.update()
    app._on_scroll()
    check("滚出后挂起", app._follow_suspended is True)
    hi = app._highlight_index[1]
    app._pin_highlight_top(hi)
    root.update()
    app._on_scroll()
    root.update()
    check("滚回范围内恢复跟读", app._follow_suspended is False)
    check("定时器取消", app._scroll_return_timer is None)

    print("[v236] 非朗读时滚动仍按原逻辑更新进度")
    app.tts.is_playing = lambda: False
    app.tts.is_active = lambda: False
    app.char_offset = 0
    app.text.yview_scroll(900, "pixels")
    root.update()
    app._on_scroll()
    expect = app._current_offset()
    check("非朗读滚动更新 char_offset", app.char_offset == expect and expect > 0,
          f"char_offset={app.char_offset} expect={expect}")
    app._clear_highlight()

    print("[v236] 朗读防熄屏")
    calls = []
    orig_win = power_keep._win_set
    orig_state = dict(power_keep._state)
    power_keep._win_set = lambda enable: calls.append(bool(enable)) or 0
    power_keep._state["on"] = False
    power_keep._state["proc"] = None
    try:
        app._set_tts_ui("playing")
        check("播放中开启防熄屏", power_keep.is_awake() is True and calls[-1:] == [True], f"{calls}")
        app._set_tts_ui("playing")
        check("重复播放不重复调用", calls.count(True) == 1, f"{calls}")
        app._set_tts_ui("paused")
        check("暂停立即恢复", power_keep.is_awake() is False and calls[-1:] == [False], f"{calls}")
        app._set_tts_ui("playing")
        app._set_tts_ui("stopped")
        check("停止/播完立即恢复", power_keep.is_awake() is False and calls[-1:] == [False], f"{calls}")
        power_keep.set_awake(True)
        power_keep.reset()
        check("关闭兜底释放", power_keep.is_awake() is False and calls[-1:] == [False], f"{calls}")
    finally:
        power_keep._win_set = orig_win
        power_keep._state.update(orig_state)

    try:
        app._lyric = None
        root.destroy()
    except Exception:
        pass

    print("=" * 40)
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()