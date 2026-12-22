# -*- coding: utf-8 -*-
"""v2.4.0 回归：整本缓存完成后按章节合并 mp3（顺序 / 前缀 / 暂停续传 / 100% 校验）。"""
import json
import os
import sys
import tempfile
import time

from novelreader.book_loader import BookContent, Chapter
from novelreader.tts_engine import build_tts_tasks
from novelreader.chapter_merger import ChapterAudioMerger, sanitize_merge_prefix, build_id3v2_tag
from novelreader.download_ui import DownloadMixin

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def wait_state(m, states, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = m.status()
        if st["state"] in states:
            return st
        time.sleep(0.02)
    return m.status()


book = BookContent("测试书", "", "txt", [
    Chapter("第一章", "第一句。第二句。"),
    Chapter("第二章", "第三句。第四句。第五句。"),
    Chapter("第三章", "第六句。"),
])
voice = "zh-CN-XiaoxiaoNeural"
rate = 200
key = "bk1"
prefix = sanitize_merge_prefix('测:试/书')

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    cache_root = os.path.join(td, "tts")
    src = os.path.join(cache_root, key, voice, "0")
    os.makedirs(src, exist_ok=True)
    tasks = build_tts_tasks(book, voice, False)
    for ci, off, text in tasks:
        with open(os.path.join(src, "%04d_%08d.mp3" % (ci, off)), "wb") as f:
            f.write((b"%04d%s" % (ci, text.encode("utf-8"))) * 20)
    out_dir = os.path.join(td, "out")
    m = ChapterAudioMerger(book, key, cache_root, key, voice, rate, out_dir, "测:试/书", title="测试书", artist="晓晓·女声·温柔")
    st0 = m.start()
    st = wait_state(m, ("done", "error", "incomplete"))
    check("合并完成", st["state"] == "done", str(st))
    check("章数统计 3", st["done"] == 3 and st["total"] == 3, str(st))
    check("前缀非法字符被替换", m.status()["prefix"] == "测_试_书", str(m.status()))
    outs = sorted(os.listdir(out_dir))
    check("每章一个 mp3 且按章号命名",
          outs == ["%s_0001.mp3" % m.status()["prefix"],
                   "%s_0002.mp3" % m.status()["prefix"],
                   "%s_0003.mp3" % m.status()["prefix"]], str(outs))
    # 第1章字节数应等于其 2 句缓存之和
    exp1 = sum(os.path.getsize(os.path.join(src, "%04d_%08d.mp3" % (ci, off)))
               for ci, off, _ in tasks if ci == 0)
    tag = build_id3v2_tag("测试书", "晓晓·女声·温柔")
    with open(os.path.join(out_dir, outs[0]), "rb") as f:
        got1_bytes = f.read()
    check("拼接内容前置 ID3v2.3 标签并接源句", got1_bytes.startswith(tag) and len(got1_bytes) == len(tag) + exp1, (len(got1_bytes), len(tag), exp1))
    check("ID3 标签标题=书名，艺术家=语音名", b"TIT2" in tag and b"TPE1" in tag and "测试书".encode("utf-16-le") in tag and "晓晓·女声·温柔".encode("utf-16-le") in tag, repr(tag[:80]))
    with open(os.path.join(src, "merge_progress.json"), "r", encoding="utf-8") as f:
        prog = json.load(f)
    check("进度文件写入完成状态", prog.get("state") == "done" and sorted(prog.get("completed", [])) == [0, 1, 2], str(prog))

    # 整本合并为一个 mp3：支持暂停 / 续传，文件头带 ID3 标签
    out_whole = os.path.join(td, "out_whole")
    mw = ChapterAudioMerger(book, key, cache_root, key, voice, rate, out_whole, "测:试/书", mode="whole", title="测试书", artist="晓晓·女声·温柔")
    mw.start()
    stw = wait_state(mw, ("done", "error", "incomplete"))
    whole_path = os.path.join(out_whole, "%s.mp3" % mw.status()["prefix"])
    check("整本合并完成且只有一个 mp3", stw["state"] == "done" and sorted(os.listdir(out_whole)) == [os.path.basename(whole_path)] and os.path.isfile(whole_path), str(stw))
    exp_all = sum(os.path.getsize(os.path.join(src, "%04d_%08d.mp3" % (ci, off))) for ci, off, _ in tasks)
    with open(whole_path, "rb") as f:
        wb = f.read()
    check("整本输出=ID3标签+全部源句", wb.startswith(tag) and len(wb) == len(tag) + exp_all, (len(wb), len(tag), exp_all))
    check("整本 status 返回 out_path", str(stw.get("out_path", "")).endswith(".mp3") and stw.get("mode") == "whole", str(stw))

    # 续传：删掉第 2 章输出，新建合并器只补缺失的那章
    os.remove(os.path.join(out_dir, outs[1]))
    m2 = ChapterAudioMerger(book, key, cache_root, key, voice, rate, out_dir, "测:试/书")
    m2.start()
    st2 = wait_state(m2, ("done", "error", "incomplete"))
    check("续传跳过已完成章节并补齐缺失章", st2["state"] == "done" and os.path.isfile(os.path.join(out_dir, outs[1])), str(st2))

    # 暂停后恢复
    os.remove(os.path.join(out_dir, outs[2]))
    m3 = ChapterAudioMerger(book, key, cache_root, key, voice, rate, out_dir, "测:试/书")
    m3.start()
    m3.pause()
    time.sleep(0.2)
    stp = m3.status()
    check("暂停状态生效", stp["state"] in ("paused", "done"), str(stp))
    if stp["state"] == "paused":
        m3.resume()
        st3 = wait_state(m3, ("done", "error", "incomplete"))
        check("恢复后完成剩余章节", st3["state"] == "done" and os.path.isfile(os.path.join(out_dir, outs[2])), str(st3))
    else:
        check("恢复后完成剩余章节", True)

# 缓存不完整时拒绝合并
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    cache_root = os.path.join(td, "tts")
    src = os.path.join(cache_root, key, voice, "0")
    os.makedirs(src, exist_ok=True)
    tasks = build_tts_tasks(book, voice, False)
    # 只写第 1 句，其余缺失
    ci, off, _ = tasks[0]
    with open(os.path.join(src, "%04d_%08d.mp3" % (ci, off)), "wb") as f:
        f.write(b"x" * 10)
    out_dir = os.path.join(td, "out")
    m = ChapterAudioMerger(book, key, cache_root, key, voice, rate, out_dir, "测试书")
    m.start()
    st = wait_state(m, ("done", "error", "incomplete"))
    check("缓存不完整时拒绝合并", st["state"] == "incomplete" and not os.path.isdir(out_dir), str(st))


# 100% 缓存校验
class _DummyTTS:
    def __init__(self, st):
        self._st = st

    def book_cache_status(self, bid):
        return self._st

    def book_cache_history(self, bid):
        return self._st


class _Dummy:
    def __init__(self, st):
        self.tts = _DummyTTS(st)


check("done 100% 视为可生成", DownloadMixin._cache_mgr_is_fully_cached(_Dummy({"state": "done", "done": 10, "total": 10}), "b"))
check("paused 但 100% 视为可生成", DownloadMixin._cache_mgr_is_fully_cached(_Dummy({"state": "paused", "done": 10, "total": 10}), "b"))
check("未到 100% 不可生成", not DownloadMixin._cache_mgr_is_fully_cached(_Dummy({"state": "caching", "done": 9, "total": 10}), "b"))
check("无进度不可生成", not DownloadMixin._cache_mgr_is_fully_cached(_Dummy(None), "b"))

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)