# -*- coding: utf-8 -*-
"""自动限章批次显示修正：100 章批次完成不能显示为整本 100%，需按全书章节覆盖展示。"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novelreader.book_loader import BookContent, Chapter
from novelreader.tts_engine import WholeBookCacher
from novelreader.download_ui import DownloadMixin

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


class _DummyTTS:
    def __init__(self, st):
        self._st = st

    def book_cache_status(self, bid):
        return self._st

    def book_cache_history(self, bid):
        return self._st

    def tts_cache_size(self, bid):
        return 180 * 1024 * 1024


class _DummyStorage:
    def __init__(self, meta):
        self._meta = meta

    def get_book(self, bid):
        return self._meta


class _DummyDl(DownloadMixin):
    def __init__(self, st, meta=None):
        self.tts = _DummyTTS(st)
        self.storage = _DummyStorage(meta)
        self.current_bid = "other-book"
        self._cache_prog_data = {}
        self._format_bytes = lambda n: "%.2f MB" % (n / 1048576.0)


tmp = tempfile.mkdtemp(prefix="dd_v245_display_")
try:
    chapters = [Chapter("第%d章" % i, "第%d章第一句。" % i) for i in range(619)]
    book = BookContent("长书", "作者", "txt", chapters)
    meta = {
        "id": "bid-book",
        "title": "长书",
        "path": "x.txt",
        "chapter_titles": [c.title for c in chapters],
        "chapter_count": len(chapters),
        "progress": {"chapter_idx": 204},
    }

    print("[1] WholeBookCacher.status 返回 chapters_covered")
    c_auto = WholeBookCacher(book, "bid-book", tmp, "zh-CN-XiaoxiaoNeural", 200,
                             chapter_indices=set(range(182, 282)),
                             preset_tasks=[], auto_limited=True)
    st = c_auto.status()
    check("自动批次 chapters_covered=100",
          st.get("chapters_covered") == 100 and st.get("auto_limited") is True, st)
    c_full = WholeBookCacher(book, "bid-book", tmp, "zh-CN-XiaoxiaoNeural", 200,
                             chapter_indices=None, preset_tasks=[])
    stf = c_full.status()
    check("整本任务 chapters_covered=619", stf.get("chapters_covered") == 619, stf)

    print("[2] 多书缓存管理：自动限章批次按全书章节覆盖显示")
    done_st = {
        "state": "auto_limited", "done": 13560, "total": 13560,
        "bytes_written": 0, "auto_limited": True, "chapters_covered": 100,
    }
    dl = _DummyDl(done_st, meta)
    vals, tag = dl._cache_mgr_row_values("bid-book", meta)
    payload = dl._cache_prog_data.get("bid-book")
    check("状态列显示自动缓存 100 章", vals[1] == "✔ 自动缓存 100 章", vals)
    check("进度按 100/619 章计算，不显示 100%",
          payload is not None and abs(payload[0] - (100 / 619 * 100)) < 0.01
          and payload[1] == "16% · 100/619 章",
          payload)
    check("行仍带 limited 标签", tag == "limited", tag)

    paused_st = {
        "state": "paused", "done": 50, "total": 100,
        "bytes_written": 0, "auto_limited": True, "chapters_covered": 100,
    }
    dl2 = _DummyDl(paused_st, meta)
    vals2, tag2 = dl2._cache_mgr_row_values("bid-book", meta)
    payload2 = dl2._cache_prog_data.get("bid-book")
    check("自动批次暂停中进度按全书折算（约 8%）",
          payload2 is not None and abs(payload2[0] - (50 / 100 * 100 * 100 / 619)) < 0.01
          and payload2[1] == "8% · 100/619 章",
          payload2)

    print("[3] 兼容旧状态（无 chapters_covered）与整本完成")
    legacy_st = {
        "state": "auto_limited", "done": 100, "total": 100,
        "bytes_written": 0, "auto_limited": True,
    }
    dl3 = _DummyDl(legacy_st, meta)
    vals3, tag3 = dl3._cache_mgr_row_values("bid-book", meta)
    payload3 = dl3._cache_prog_data.get("bid-book")
    check("缺 chapters_covered 时回退旧行为不报错",
          vals3[1] == "✔ 自动缓存完成" and payload3 is not None
          and payload3[1] == "100% · 100/100",
          (vals3, payload3))

    full_st = {
        "state": "done", "done": 130, "total": 130,
        "bytes_written": 0, "auto_limited": False, "chapters_covered": 130,
    }
    small_meta = dict(meta, chapter_titles=meta["chapter_titles"][:130], chapter_count=130)
    dl4 = _DummyDl(full_st, small_meta)
    vals4, tag4 = dl4._cache_mgr_row_values("bid-book", small_meta)
    payload4 = dl4._cache_prog_data.get("bid-book")
    check("整本完成仍显示 100% · 130/130",
          vals4[1] == "✔ 已完成" and payload4 is not None
          and payload4[1] == "100% · 130/130",
          (vals4, payload4))

    print("[4] 部分章节完成不被当作整本已缓存")
    part_st = {
        "state": "done", "done": 100, "total": 100,
        "bytes_written": 0, "auto_limited": False, "chapters_covered": 100,
    }
    dl5 = _DummyDl(part_st, meta)
    check("手动只缓存 100/619 章不算整本缓存完成", dl5._cache_mgr_is_fully_cached("bid-book") is False)
    all_st = {
        "state": "done", "done": 619, "total": 619,
        "bytes_written": 0, "auto_limited": False, "chapters_covered": 619,
    }
    dl6 = _DummyDl(all_st, meta)
    check("覆盖 619/619 章算整本缓存完成", dl6._cache_mgr_is_fully_cached("bid-book") is True)

    print("[5] 五语言词条齐全")
    import novelreader.i18n as i18n
    from novelreader.i18n.locales import load_messages
    keys = [
        "✔ 自动缓存 {n} 章",
        "{pct}% · {done}/{total} 章",
        "自动缓存完成 {done}/{total} 章",
        "正在缓存本批 {done}/{total} 句（全书 {pct}%）…",
        "已暂停：本批 {done}/{total} 句（全书 {pct}%）",
        "已缓存 {done}/{total} 章",
    ]
    for lang in ("en", "ja", "ko", "zh_tw"):
        msgs = load_messages(lang)
        missing = [k for k in keys if k not in msgs]
        check("语言 %s 新增词条齐全" % lang, not missing, missing)
        i18n.set_lang(lang)
        txt = i18n.T("{pct}% · {done}/{total} 章").format(pct="16", done=100, total=619)
        check("语言 %s 进度格式可渲染" % lang, "16" in txt and "100" in txt and "619" in txt, txt)
    i18n.set_lang("zh")

    print("[6] GUI 多书管理窗口与主界面标签")
    os.environ["DOUBAO_NOVEL_DATA"] = tmp
    import tkinter as tk
    from novelreader.gui import NovelReaderApp

    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.update_idletasks()
    try:
        app.storage.add_book(meta)
        orig_status = app.tts.book_cache_status
        orig_history = app.tts.book_cache_history
        app.tts.book_cache_status = lambda bid: dict(done_st) if bid == "bid-book" else None
        app.tts.book_cache_history = lambda bid: dict(done_st) if bid == "bid-book" else None
        try:
            app._open_cache_dialog()
            root.update()
            item = app._cache_tree.get_children()[0]
            vals = app._cache_tree.item(item, "values")
            payload = app._cache_prog_data.get("bid-book")
            check("多书窗口行显示 ✔ 自动缓存 100 章", vals[1] == "✔ 自动缓存 100 章", vals)
            check("多书窗口进度显示 16% · 100/619 章",
                  payload is not None and payload[1] == "16% · 100/619 章", payload)
            try:
                app._cache_dlg.destroy()
            except Exception:
                pass

            app.book = book
            app.current_bid = "bid-book"
            app._update_book_cache_ui()
            root.update()
            check("主界面标签显示 自动缓存完成 100/619 章",
                  app.book_cache_label.cget("text") == "自动缓存完成 100/619 章",
                  app.book_cache_label.cget("text"))
        finally:
            app.tts.book_cache_status = orig_status
            app.tts.book_cache_history = orig_history
    finally:
        try:
            root.destroy()
        except Exception:
            pass
finally:
    try:
        shutil.rmtree(tmp)
    except Exception:
        pass

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)
