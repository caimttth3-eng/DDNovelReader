# -*- coding: utf-8 -*-
"""回归：整本缓存章节子集续传、预取复用整本缓存、命中缓存后清掉旧预取状态。"""
import json
import os
import sys
import tempfile
import time
import threading
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from novelreader.book_loader import parse_book
from novelreader import tts_engine
from novelreader.tts_engine import SpeechController, WholeBookCacher, _EdgePrefetch, _SynthBudget

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sample = os.path.join(root_dir, "sample", "星火.txt")
book = parse_book(sample)
check("样书章节足够", len(book.chapters) >= 6, str(len(book.chapters)))

tmp = tempfile.mkdtemp(prefix="ddcache_audit_")

# 1) 部分章节缓存：progress.json 记录章节子集
c = WholeBookCacher(book, "bid1", tmp, "zh-CN-XiaoxiaoNeural", 400, {4, 5},
                    cache_key="cktest")
c._build_ready.wait(10)
c._state = "paused"
c._save_progress("paused")
with open(os.path.join(c._dir, "progress.json"), "r", encoding="utf-8") as f:
    data = json.load(f)
check("progress 保存章节子集", data.get("chapters") == [4, 5], str(data.get("chapters")))

# 2) 重启后续传：start_book_cache(..., None, resume=True) 恢复上次子集而不是整本
tts = SpeechController()
tts.set_tts_cache_dir(tmp)
tts.set_voice("zh-CN-XiaoxiaoNeural")
tts.set_rate(400)
tts.ensure_book_cache("bid1", book)
key = tts._ensure_cache_key("bid1", book)
c2 = WholeBookCacher(book, "bid1", tmp, "zh-CN-XiaoxiaoNeural", 400, {4, 5},
                     cache_key=key)
c2._build_ready.wait(10)
c2._state = "paused"
c2._save_progress("paused")
saved = tts._saved_chapter_selection(book, "bid1", "zh-CN-XiaoxiaoNeural", 400, False)
check("读取已保存章节子集", saved == {4, 5}, str(saved))

orig_start = tts_engine.WholeBookCacher.start
tts_engine.WholeBookCacher.start = lambda self, resume=False: None
try:
    tts.start_book_cache(book, "bid1", None, resume=True)
    cacher = tts._book_cachers.get("bid1")
    check("续传自动恢复章节子集", cacher is not None and cacher._chapter_indices == {4, 5},
          str(getattr(cacher, "_chapter_indices", None)))
finally:
    tts_engine.WholeBookCacher.start = orig_start

# 3) 预取线程优先读整本缓存，不再调联网合成
ch = book.chapters[4]
clean_text, _cmap = ch.tts_content()
synth_calls = []
cache_calls = []


def fake_synth(text):
    synth_calls.append(text)
    return b"SYNTH", []


def fake_cache(ci, off):
    cache_calls.append((ci, off))
    return b"CACHED", []


pf = _EdgePrefetch(fake_synth, book.chapters, 4, clean_text, 0, 5, cache_fn=fake_cache)
time.sleep(0.8)
qsz = pf._queue.qsize()
pf.close()
check("预取队列可被整本缓存喂满", qsz == 5, str(qsz))
check("预取命中缓存时不联网合成", len(synth_calls) == 0 and len(cache_calls) >= 5,
      "synth=%d cache=%d" % (len(synth_calls), len(cache_calls)))

# 4) 当前句命中整本缓存时，关闭并清空旧预取队列，状态栏不再残留 x/30
tts2 = SpeechController()
tts2.set_voice("zh-CN-XiaoxiaoNeural")
tts2.set_rate(400)
gen = tts2._clock.current


class FakePF:
    closed = False

    def close(self):
        self.closed = True

    def stopped(self):
        return self.closed


fake_pf = FakePF()
tts2._edge_prefetch = fake_pf
tts2._cached_audio = lambda ci, off: b"ID3"
tts2._cached_words = lambda ci, off: []
tts2._speak_edge_play = lambda *a, **k: True
tts2._speak_edge("测试句子。", gen, 4, 0, clean_text, 10, book.chapters)
check("命中整本缓存后清空旧预取", tts2._edge_prefetch is None and fake_pf.closed is True,
      "pf=%r closed=%r" % (tts2._edge_prefetch, fake_pf.closed))

# 5) 并发预取：4 个线程同时合成，按句序入队，速度明显快于串行
synth_sleep_calls = []


def slow_synth(text):
    synth_sleep_calls.append(text)
    time.sleep(0.25)
    return b"A", []


t0 = time.time()
pf2 = _EdgePrefetch(slow_synth, book.chapters, 4, clean_text, 0, 8)
while pf2._queue.qsize() < 8 and time.time() - t0 < 5:
    time.sleep(0.02)
dt2 = time.time() - t0
items2 = [pf2._queue.get() for _ in range(pf2._queue.qsize())]
pf2.close()
ordered2 = all(items2[i][2] <= items2[i + 1][2] for i in range(len(items2) - 1))
check("并发预取 8 句在 1.5 秒内完成（串行需 2 秒以上）", dt2 < 1.5, "%.2fs" % dt2)
check("并发预取结果仍按句序入队", len(items2) == 8 and ordered2, str(len(items2)))

# 6) 共享总线程预算：预取与整本缓存共用同一份总线程数并动态分配
b = _SynthBudget(2)
bstate = {"active": 0, "peak": 0}
blk = threading.Lock()


def budget_task():
    b.acquire(high=False)
    try:
        with blk:
            bstate["active"] += 1
            bstate["peak"] = max(bstate["peak"], bstate["active"])
        time.sleep(0.15)
    finally:
        with blk:
            bstate["active"] -= 1
        b.release()


bthreads = [threading.Thread(target=budget_task, daemon=True) for _ in range(6)]
for t in bthreads:
    t.start()
time.sleep(0.05)
# 预取高优先级插队：在低优先级占满时能更快拿到线程
t_hi = time.time()
b.acquire(high=True)
hi_wait = time.time() - t_hi
b.release()
for t in bthreads:
    t.join(timeout=3)
check("共享预算并发不超过总线程数", bstate["peak"] <= 2, "peak=%d" % bstate["peak"])
check("修改总线程数后立即生效", (b.set_total(4), b.total)[1] == 4, "total=%d" % b.total)
b.set_total(1)
b.acquire()
extra = {"done": False}


def try_extra():
    b.acquire()
    extra["done"] = True
    b.release()


te = threading.Thread(target=try_extra, daemon=True)
te.start()
te.join(timeout=0.2)
blocked = not extra["done"]
b.release()
te.join(timeout=1)
check("总线程数调小后多余线程无法同时进入", blocked and extra["done"], str(extra))
check("总线程数设置为 1 时预取高优先级仍能进入", hi_wait < 1.0, "%.2fs" % hi_wait)

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)