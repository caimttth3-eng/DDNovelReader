# -*- coding: utf-8 -*-
"""v2.4.4：点播放自动走整本缓存「从本章起」+ 启动自动续传有进度的整本缓存 + 设置开关。"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novelreader import tts_engine
from novelreader.book_loader import BookContent, Chapter
from novelreader.content_key import content_key_of_chapters, rate_dir_key, rate_from_pct
from novelreader.storage import DEFAULT_SETTINGS
from novelreader.tts_engine import (
    SpeechController, WholeBookCacher, _voice_cache_dir, build_tts_tasks,
)

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


def make_book(title="测试书", chapters=None):
    if chapters is None:
        chapters = [("第一章", "第一句。第二句。"), ("第二章", "第三句。")]
    return BookContent(title, "", "txt", [Chapter(t, c) for t, c in chapters])


_orig_synth = tts_engine.synth_audio
_synth_calls = []


def _fake_synth(text, voice="", rate=200):
    _synth_calls.append(text)
    return b"ID3FAKE" + b"\x00" * 32, []


tts_engine.synth_audio = _fake_synth

TMP_DIRS = []


def _make_tmp(tag):
    d = tempfile.mkdtemp(prefix="dd_auto_cache_%s_" % tag)
    TMP_DIRS.append(d)
    return d


try:
    # 1) 设置默认项存在且默认开
    check("设置默认开启「启动自动续传缓存」",
          DEFAULT_SETTINGS.get("tts_auto_resume_cache") is True)

    # 2) 点播放（SpeechController.start）自动启动整本缓存，范围=当前章到末尾，已缓存跳过
    book = make_book("播放自动缓存", [
        ("第零章", "零章一句。"),
        ("第一章", "一章一句。一章二句。"),
        ("第二章", "二章一句。"),
    ])
    voice = "zh-CN-XiaoxiaoNeural"
    ck = content_key_of_chapters(book.title, book.chapters)
    root2 = _make_tmp("play")
    ctl = SpeechController()
    ctl.set_tts_cache_dir(root2)
    ctl.set_voice(voice)
    ctl.set_cache_workers(2)
    ctl.set_read_chapter_title(False)
    ctl.set_book_id("bid-play", ck)
    ctl._speak_edge_play = lambda *a, **k: True
    _synth_calls.clear()
    ctl.start(book, 1, 0)
    cacher = None
    deadline = time.time() + 10
    while time.time() < deadline:
        cacher = ctl._cacher_for("bid-play")
        if cacher is not None:
            d = cacher._dir
            if os.path.isdir(d):
                mp3s = [f for f in os.listdir(d) if f.endswith(".mp3")]
                if len(mp3s) >= 3:
                    break
        time.sleep(0.05)
    check("点播放自动创建整本缓存任务", cacher is not None)
    check("自动缓存范围是当前章到全书末（不含前面章节）",
          cacher is not None and set(cacher._chapter_indices or []) == {1, 2},
          str(getattr(cacher, "_chapter_indices", None)))
    mp3s = [f for f in os.listdir(cacher._dir) if f.endswith(".mp3")] if cacher else []
    check("当前章及后续章节已写盘，前面章节未写",
          len(mp3s) >= 3 and not any(f.startswith("0000_") for f in mp3s)
          and any(f.startswith("0001_") for f in mp3s)
          and any(f.startswith("0002_") for f in mp3s), str(sorted(mp3s)))
    check("状态栏 30/30 预取进度已停用（prefetch_progress 恒 None）",
          ctl.prefetch_progress() is None and ctl._edge_prefetch is None)
    try:
        ctl.stop()
    except Exception:
        pass

    # 3) 当前句优先：优先堆先于顺序游标被领取
    t3 = _make_tmp("prio")
    book3 = make_book("优先测试", [("第一章", "一。二。三。四。")])
    b3 = WholeBookCacher(book3, "bid-prio", t3, voice, 200, None, cache_key="ck-prio")
    b3._build_ready.wait(timeout=5)
    with b3._lock:
        b3._tasks = [(0, 0, "一"), (0, 10, "二"), (0, 20, "三"), (0, 30, "四")]
        b3._total = 4
    b3.prioritize_from(0, 20)
    order = []
    for _ in range(4):
        idx = b3._claim_task()
        if idx is None:
            break
        order.append(idx)
    check("当前句起本章剩余任务优先领取", order[:2] == [2, 3], str(order))

    # 4) 进度章节范围不一致时不复用索引（防串目录）
    t4 = _make_tmp("chpad")
    book4 = make_book("章节校验", [("第一章", "甲。"), ("第二章", "乙。")])
    c4a = WholeBookCacher(book4, "bid-ch", t4, voice, 200, {1}, cache_key="ck-ch")
    c4a._build_ready.wait(timeout=5)
    os.makedirs(c4a._dir, exist_ok=True)
    with open(c4a._progress_path(), "w", encoding="utf-8") as f:
        json.dump({"book_id": "ck-ch", "bookId": "ck-ch", "voice": voice,
                   "rate": rate_dir_key(200), "total": c4a._total, "done": 1,
                   "completed": [0], "chapters": [0], "state": "paused"}, f)
    c4b = WholeBookCacher(book4, "bid-ch", t4, voice, 200, {1}, cache_key="ck-ch")
    c4b._build_ready.wait(timeout=5)
    check("progress 章节范围不一致时不再复用（chapters 校验）",
          c4b._total == c4a._total and c4b._load_progress() is None,
          "total=%s/%s" % (c4a._total, c4b._total))

    # 5) 断点续传：已有 mp3 跳过，只合成缺失句
    t5 = _make_tmp("resume")
    book5 = make_book("续传测试", [("第一章", "甲。乙。"), ("第二章", "丙。")])
    voice5 = "zh-CN-YunxiNeural"
    ck5 = content_key_of_chapters(book5.title, book5.chapters)
    dir5 = os.path.join(t5, ck5, _voice_cache_dir(voice5, False, ""), rate_dir_key(200))
    os.makedirs(dir5, exist_ok=True)
    tasks5 = build_tts_tasks(book5, voice5, False)
    with open(os.path.join(dir5, "%04d_%08d.mp3" % (tasks5[0][0], tasks5[0][1])), "wb") as f:
        f.write(b"ID3EXIST")
    with open(os.path.join(dir5, "progress.json"), "w", encoding="utf-8") as f:
        json.dump({"book_id": ck5, "bookId": ck5, "voice": voice5,
                   "rate": rate_dir_key(200), "total": len(tasks5), "done": 1,
                   "completed": [0], "chapters": None, "state": "paused",
                   "updated_at": time.time()}, f)
    ctl5 = SpeechController()
    ctl5.set_tts_cache_dir(t5)
    ctl5.set_voice(voice5)
    ctl5.set_cache_workers(2)
    ctl5.set_book_id("bid-resume", ck5)
    _synth_calls.clear()
    st = ctl5.resume_book_cache_task("bid-resume", book5, voice5, 200, None,
                                     is_external=False)
    deadline = time.time() + 8
    while time.time() < deadline:
        cur = ctl5.book_cache_status("bid-resume") or {}
        if cur.get("state") == "done":
            break
        time.sleep(0.05)
    cur = ctl5.book_cache_status("bid-resume") or {}
    check("续传跳过已有句并补齐剩余句",
          cur.get("state") == "done" and len(_synth_calls) == len(tasks5) - 1
          and cur.get("done") == len(tasks5),
          "st=%r cur=%r synth=%d" % (st, cur, len(_synth_calls)))

    # 6) 启动自动续传扫描：跳过 0 进度 / 已完成 / cancelled；有进度未完成才跑
    t6 = _make_tmp("scan")
    key6 = "ck-scan-1"
    d6 = os.path.join(t6, key6, _voice_cache_dir(voice, False, ""), rate_dir_key(200))
    os.makedirs(d6, exist_ok=True)
    with open(os.path.join(d6, "progress.json"), "w", encoding="utf-8") as f:
        json.dump({"book_id": key6, "voice": voice, "rate": rate_dir_key(200),
                   "total": 10, "done": 3, "completed": [0, 1, 2],
                   "chapters": None, "state": "paused", "updated_at": 111.0}, f)
    # 0 进度 / 已完成 / cancelled 三个不应被选中
    for key, stt, done in (("ck-scan-zero", "paused", 0), ("ck-scan-done", "done", 5),
                           ("ck-scan-cancel", "cancelled", 2)):
        dd = os.path.join(t6, key, _voice_cache_dir(voice, False, ""), rate_dir_key(200))
        os.makedirs(dd, exist_ok=True)
        with open(os.path.join(dd, "progress.json"), "w", encoding="utf-8") as f:
            json.dump({"book_id": key, "voice": voice, "rate": rate_dir_key(200),
                       "total": 5, "done": done, "completed": [], "chapters": None,
                       "state": stt, "updated_at": 222.0}, f)

    from novelreader.cache_ui import CacheMixin

    class _Dummy(CacheMixin):
        pass

    d = _Dummy()
    cands = d._auto_resume_scan_progress(t6)
    check("扫描只挑有进度未完成（cancelled 不自动续传）",
          len(cands) == 1 and cands[0]["key"] == key6, str([c["key"] for c in cands]))
    c1 = cands[0]
    check("进度 rate 还原为内部标度",
          rate_from_pct(rate_dir_key(200)) == 200 and c1["voice"] == voice)

    # 7) 设置关闭时启动不扫描/不启动续传
    t7 = _make_tmp("off")
    ctl7 = SpeechController()
    ctl7.set_tts_cache_dir(t7)
    ctl7.set_voice(voice)
    d7 = _Dummy()
    d7.settings = {"tts_auto_resume_cache": False}
    d7.storage = None
    d7.tts = ctl7
    d7.current_bid = "bid-off"
    d7._auto_resume_caches_start()
    time.sleep(0.3)
    check("设置关闭时启动不自动续传",
          getattr(d7, "_auto_resume_thread", None) is None)

    # 8) 启动自动续传：当前书优先 + 还原目录/语音/语速并续跑
    t8 = _make_tmp("auto")
    voice8 = "zh-CN-XiaoxiaoNeural"
    bookA = make_book("当前书", [("第一章", "甲。乙。")])
    bookB = make_book("其它书", [("第一章", "丙。丁。")])
    ckA = content_key_of_chapters(bookA.title, bookA.chapters)
    ckB = content_key_of_chapters(bookB.title, bookB.chapters)
    for ck_, bk_, tm in ((ckA, bookA, 100.0), (ckB, bookB, 200.0)):
        dd = os.path.join(t8, ck_, _voice_cache_dir(voice8, False, ""), rate_dir_key(200))
        os.makedirs(dd, exist_ok=True)
        tasks_ = build_tts_tasks(bk_, voice8, False)
        with open(os.path.join(dd, "%04d_%08d.mp3" % (tasks_[0][0], tasks_[0][1])), "wb") as f:
            f.write(b"ID3EXIST")
        with open(os.path.join(dd, "progress.json"), "w", encoding="utf-8") as f:
            json.dump({"book_id": ck_, "bookId": ck_, "voice": voice8,
                       "rate": rate_dir_key(200), "total": len(tasks_), "done": 1,
                       "completed": [0], "chapters": None, "state": "paused",
                       "updated_at": tm}, f)

    metaA = {"id": "bidA", "content_key": ckA, "title": bookA.title}
    metaB = {"id": "bidB", "content_key": ckB, "title": bookB.title}

    class _St:
        def all_books(self):
            return {"bidA": metaA, "bidB": metaB}

        def read_cache(self, bid, any_version=False):
            return (bookA if bid == "bidA" else bookB).to_dict()

        def get_book(self, bid):
            return metaA if bid == "bidA" else (metaB if bid == "bidB" else None)

    ctl8 = SpeechController()
    ctl8.set_tts_cache_dir(t8)
    ctl8.set_voice(voice8)
    ctl8.set_cache_workers(2)
    _synth_calls.clear()
    calls_order = []
    orig_resume = ctl8.resume_book_cache_task

    def _spy_resume(bid, *a, **k):
        calls_order.append(bid)
        return orig_resume(bid, *a, **k)

    ctl8.resume_book_cache_task = _spy_resume
    d8 = _Dummy()
    d8.settings = {"tts_auto_resume_cache": True}
    d8.storage = _St()
    d8.tts = ctl8
    d8.current_bid = "bidA"
    d8._auto_resume_caches_start()
    deadline = time.time() + 10
    while time.time() < deadline:
        sa = ctl8.book_cache_status("bidA") or {}
        sb = ctl8.book_cache_status("bidB") or {}
        if sa.get("state") == "done" and sb.get("state") == "done":
            break
        time.sleep(0.05)
    sa = ctl8.book_cache_status("bidA") or {}
    sb = ctl8.book_cache_status("bidB") or {}
    check("启动自动续传先跑当前书，再跑其它有进度书",
          len(calls_order) >= 1 and calls_order[0] == "bidA" and
          sa.get("state") == "done" and sb.get("state") == "done",
          "order=%s A=%s B=%s" % (calls_order, sa.get("state"), sb.get("state")))
    check("自动续传跳过已有句（两本各只合成缺失句）",
          len(_synth_calls) == 2, "synth=%s" % (_synth_calls,))

finally:
    tts_engine.synth_audio = _orig_synth
    for d_ in TMP_DIRS:
        try:
            shutil.rmtree(d_, ignore_errors=True)
        except Exception:
            pass

print("RESULT:", "PASS" if not FAIL else "FAIL %d" % len(FAIL))
sys.exit(0 if not FAIL else 1)
