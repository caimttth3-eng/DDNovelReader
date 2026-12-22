# -*- coding: utf-8 -*-
"""v2.4.0：校对高亮 / 校对保存重映射 TTS / 刷新 TTS 不自动下载 回归测试。"""
import os
import sys
import tempfile
import threading

from novelreader.book_loader import BookContent, Chapter
from novelreader.tts_engine import SpeechController, voice_display_name, build_chapter_tts_tasks, build_tts_tasks
from novelreader.reader_ui import ReaderMixin

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


# 1) 语音显示名
check("语音显示名映射", voice_display_name("zh-CN-XiaoxiaoNeural") == "晓晓·女声·温柔", voice_display_name("zh-CN-XiaoxiaoNeural"))
check("未知语音回退原 ID", voice_display_name("custom-voice") == "custom-voice")

# 2) 校对高亮范围
class _H:
    _PROOFREAD_CN_NUM = ReaderMixin._PROOFREAD_CN_NUM


h = _H()
is_alert = lambda c: ReaderMixin._proofread_char_is_alert(h, c)
check("中文汉字不高亮", not is_alert("中"))
check("中文数字高亮", all(is_alert(c) for c in "零一二三十百千万亿两壹贰叁"))
check("中文全角标点高亮", all(is_alert(c) for c in "，。！？；：“”‘’（）【】《》、"))
check("阿拉伯数字/英文高亮", all(is_alert(c) for c in "0123abcABC"))
check("符号与全角空格高亮", all(is_alert(c) for c in "@#￥%…—　"))
check("普通空格与换行不高亮", not is_alert(" ") and not is_alert("\n"))

# 3) 校对重映射 + 刷新 TTS
voice = "zh-CN-XiaoxiaoNeural"
rate = 200
key = "bk_proof"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    old_book = BookContent("校对书", "", "txt", [Chapter("第一章", "第一句。第二句。")])
    new_book = BookContent("校对书", "", "txt", [Chapter("第一章", "开头。第一句。第二句。")])
    old_ch = Chapter("第一章", "第一句。第二句。")

    ctrl = object.__new__(SpeechController)
    ctrl._cv = threading.Condition()
    ctrl._backend = "edge"
    ctrl._edge_voice = voice
    ctrl._external_voice = "ext"
    ctrl._rate = rate
    ctrl._tts_cache_dir = td
    ctrl._bid_keys = {"bid1": key}
    ctrl._book_cachers = {}
    ctrl._book_cachers_lock = threading.Lock()
    ctrl._migrate_lock = threading.Lock()
    ctrl._size_lock = threading.Lock()
    ctrl._size_entries = {}
    d = os.path.join(td, key, voice, "0")
    os.makedirs(d, exist_ok=True)
    old_tasks = build_chapter_tts_tasks(0, old_ch, voice, False)
    for _ci, off, text in old_tasks:
        with open(os.path.join(d, "%04d_%08d.mp3" % (0, off)), "wb") as f:
            f.write(("MP3:" + text).encode("utf-8"))
        with open(os.path.join(d, "%04d_%08d.words.json" % (0, off)), "w", encoding="utf-8") as f:
            f.write("{}")

    # 刷新前：2 句都已缓存
    st0 = ctrl.refresh_tts_tasks(new_book, "bid1")
    check("改前刷新：总数 3 句", st0["total"] == 3, str(st0))

    # 重映射：旧 0->3、4->7
    ctrl.remap_proofread_chapter(new_book, "bid1", 0, old_ch)
    new_tasks = build_chapter_tts_tasks(0, new_book.chapters[0], voice, False)
    offs = [off for _ci, off, _t in new_tasks]
    keep_offs = [o for o in offs if o != 0]
    check("重映射后未改句子按新偏移命中", all(os.path.isfile(os.path.join(d, "%04d_%08d.mp3" % (0, o))) for o in keep_offs) and len(keep_offs) == 2, str(offs))
    check("重映射后旧偏移文件清理", not os.path.exists(os.path.join(d, "%04d_%08d.mp3" % (0, 0))) and not os.path.exists(os.path.join(d, "%04d_%08d.mp3" % (0, 4))), os.listdir(d))

    st1 = ctrl.refresh_tts_tasks(new_book, "bid1")
    check("重映射后刷新：共 3 句已缓存 2 句缺 1 句", st1["total"] == 3 and st1["done"] == 2 and st1["missing"] == 1, str(st1))
    check("刷新 TTS 写入 progress.json", os.path.isfile(os.path.join(d, "progress.json")))

    # 原地改字（偏移不变）也应删除旧缓存
    ch2_old = Chapter("第一章", "第一句。第二句。")
    book2 = BookContent("校对书", "", "txt", [Chapter("第一章", "改句。第二句。")])
    ctrl.remap_proofread_chapter(book2, "bid1", 0, ch2_old)
    check("同偏移改字旧缓存被删除", not os.path.exists(os.path.join(d, "%04d_%08d.mp3" % (0, 0))), os.listdir(d))

    # 后台刷新不打断用户新启动的缓存器
    class _FakeCacher:
        def status(self):
            return {"state": "caching", "done": 1, "total": 3}
        def cancel(self):
            raise AssertionError("cancel_active=False 不应 cancel 活跃缓存器")
    ctrl._book_cachers["bid1"] = _FakeCacher()
    st_skip = ctrl.refresh_tts_tasks(book2, "bid1", cancel_active=False)
    check("后台刷新遇到新缓存器时跳过", st_skip.get("state") == "caching", str(st_skip))
    ctrl._book_cachers.pop("bid1", None)

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)