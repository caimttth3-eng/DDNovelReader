# -*- coding: utf-8 -*-
"""v2.4.2 整本缓存容错回归：
1) 单句偶发失败自动重试，不再丢弃；
2) 多次都失败后进入暂停，点继续能真正补跑并完成（不会永久卡在 N-1/N）；
3) 多 worker 收尾时不再短暂误报「已暂停」；
4) 暂停时等待共享线程预算的句子退回队列，继续后不漏句；
5) 写盘失败不记为完成，自动重试补写。
"""
import os
import sys
import time
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from novelreader.book_loader import Chapter
from novelreader import tts_engine
from novelreader.tts_engine import WholeBookCacher, _SynthBudget
from novelreader.tts_ui import TtsMixin

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


class _Book:
    def __init__(self, chapters):
        self.chapters = chapters
        self.title = "v242_cache_stall"


def make_book(n_sent=24):
    paras = ["这是第%d个测试句子，用来验证整本缓存在网络抖动时的重试与续传行为。" % i
             for i in range(1, n_sent + 1)]
    return _Book([Chapter("第1章", "\n".join(paras))])


def wait_until(fn, timeout=8.0, interval=0.005):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(interval)
    return None


class _PatchedSynth:
    def __init__(self, fn):
        self.fn = fn
        self.calls = 0
        self._orig = tts_engine.synth_audio

    def __enter__(self):
        def wrapped(text, voice, rate=200):
            self.calls += 1
            return self.fn(text, voice, rate)
        tts_engine.synth_audio = wrapped
        return self

    def __exit__(self, *exc):
        tts_engine.synth_audio = self._orig


def new_cacher(book, tmp, name, **kw):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    c = WholeBookCacher(book, name, d, "zh-CN-XiaoxiaoNeural", 200,
                        cache_key=name, **kw)
    c.RETRY_BACKOFFS = (0.01, 0.01)  # 测试里缩短短暂退避
    return c


def main():
    tmp = tempfile.mkdtemp(prefix="dd_v242_stall_")
    try:
        # 1) 偶发失败一次：自动重试后直接完成
        bk = make_book(24)
        state = {"failed": False}

        def once_fail(text, voice, rate):
            if not state["failed"] and "第7个" in text:
                state["failed"] = True
                raise RuntimeError("simulated transient network failure")
            time.sleep(0.005)
            return b"ID3" + b"0" * 80, []

        with _PatchedSynth(once_fail) as ps:
            c = new_cacher(bk, tmp, "once", workers=4)
            c.start(resume=False)
            st = wait_until(lambda: (lambda s: s if s["state"] in ("done", "paused") and s["total"] else None)(c.status()))
            check("偶发失败自动重试完成", st is not None and st["state"] == "done"
                  and st["done"] == st["total"] == 24 and ps.calls == 25, "%s calls=%d" % (st, ps.calls))

        # 2) 持续失败：先暂停在 23/24，恢复网络后点继续能补完
        state2 = {"fail": True}

        def keep_fail(text, voice, rate):
            if state2["fail"] and "第7个" in text:
                raise RuntimeError("simulated network down")
            time.sleep(0.005)
            return b"ID3" + b"0" * 80, []

        with _PatchedSynth(keep_fail) as ps:
            c = new_cacher(bk, tmp, "resume", workers=4)
            c.start(resume=False)
            st = wait_until(lambda: (lambda s: s if s["state"] in ("done", "paused") and s["total"] else None)(c.status()))
            check("持续失败后暂停在 23/24", st is not None and st["state"] == "paused"
                  and st["done"] == 23 and st["total"] == 24 and ps.calls >= 26,
                  "%s calls=%d" % (st, ps.calls))
            calls_before = ps.calls
            state2["fail"] = False
            c.resume()
            st2 = wait_until(lambda: (lambda s: s if s["state"] == "done" and s["done"] == 24 else None)(c.status()))
            check("点继续真正补跑失败句并完成", st2 is not None and ps.calls == calls_before + 1,
                  "%s calls_before=%d calls_now=%d" % (c.status(), calls_before, ps.calls))

            # 再点一次继续不应重复下载已完成任务
            c.resume()
            time.sleep(0.15)
            st3 = c.status()
            check("完成后继续不重复下载", st3["state"] == "done" and st3["done"] == 24
                  and ps.calls == calls_before + 1, "%s calls=%d" % (st3, ps.calls))

        # 3) 多 worker 收尾：最后一句未写完前不能出现 paused
        bk8 = make_book(8)
        seen = []

        def mixed_speed(text, voice, rate):
            if "第1个" in text:
                time.sleep(0.35)
            else:
                time.sleep(0.01)
            return b"ID3" + b"0" * 80, []

        with _PatchedSynth(mixed_speed):
            c = new_cacher(bk8, tmp, "tail", workers=4)
            c.start(resume=False)
            while True:
                s = c.status()
                if s["total"] and s["state"] not in seen:
                    seen.append(s["state"])
                if s["state"] in ("done", "paused") and s["total"]:
                    break
                time.sleep(0.004)
            check("收尾阶段不误报已暂停", seen == ["caching", "done"] and s["done"] == 8,
                  "states=%s final=%s" % (seen, s))

        # 4) 共享预算等待中暂停：退回队列，继续后 6 句全补齐
        bk6 = make_book(6)
        calls4 = {"n": 0}

        def slow_ok(text, voice, rate):
            calls4["n"] += 1
            time.sleep(0.12)
            return b"ID3" + b"0" * 80, []

        with _PatchedSynth(slow_ok) as ps:
            budget = _SynthBudget(1)  # 1 个名额：必然有 worker 在 acquire 里等待
            c = new_cacher(bk6, tmp, "budgetpause", workers=3, budget=budget)
            c.start(resume=False)
            wait_until(lambda: c.status()["total"] == 6, timeout=3)
            time.sleep(0.05)
            c.pause()
            wait_until(lambda: c.status()["state"] == "paused", timeout=2)
            time.sleep(0.18)
            mid = c.status()
            check("预算等待中暂停后处于暂停态", mid["state"] == "paused" and mid["done"] < 6, str(mid))
            c.resume()
            st = wait_until(lambda: (lambda s: s if s["state"] == "done" and s["done"] == 6 else None)(c.status()), timeout=5)
            mp3s = [f for f in os.listdir(c._dir) if f.endswith(".mp3")]
            check("暂停继续不漏句", st is not None and len(mp3s) == 6 and calls4["n"] == 6,
                  "final=%s mp3=%d calls=%d" % (c.status(), len(mp3s), calls4["n"]))

        # 5) 写盘失败返回 False，不记完成并重试
        bk4 = make_book(4)
        orig_write = None

        def ok_fast(text, voice, rate):
            time.sleep(0.005)
            return b"ID3" + b"0" * 80, []

        with _PatchedSynth(ok_fast) as ps:
            c = new_cacher(bk4, tmp, "writefail", workers=1)
            orig_write = c._write
            wstate = {"first": True}

            def flaky_write(ci, off, audio, words=None):
                if wstate["first"]:
                    wstate["first"] = False
                    return False
                return orig_write(ci, off, audio, words)

            c._write = flaky_write
            c.start(resume=False)
            st = wait_until(lambda: (lambda s: s if s["state"] in ("done", "paused") and s["total"] else None)(c.status()))
            check("写盘失败自动重试且不虚报完成", st is not None and st["state"] == "done"
                  and st["done"] == 4 and ps.calls == 5, "%s calls=%d" % (st, ps.calls))

        # 6) 状态栏轮询：暂停/完成态不能每 100ms 重写 library.json，只做状态切换时落盘一次
        class _Btn:
            def configure(self, **kw):
                pass

        class _Storage:
            def __init__(self):
                self.saved = []

            def set_book_cache_size(self, bid, total, save=True):
                self.saved.append((bid, total))

        class _Tts:
            def __init__(self, state_box):
                self.state_box = state_box

            def book_cache_status(self, bid):
                return {"state": self.state_box[0], "done": 3, "total": 4}

        class _Dummy(TtsMixin):
            pass

        d = _Dummy()
        d.current_bid = "b1"
        d.tts = _Tts(["paused"])
        d.storage = _Storage()
        d.tts_cache_btn = _Btn()
        d.book_cache_label = _Btn()
        d._shelf_size_cache = {}
        d._book_total_cache_size = lambda bid: 12345
        d._flash_status = lambda *a, **k: None
        for _ in range(30):
            d._update_book_cache_ui()
        paused_saves = len(d.storage.saved)
        d.tts.state_box[0] = "done"
        for _ in range(30):
            d._update_book_cache_ui()
        check("状态栏轮询不再 10 次/秒写盘", paused_saves == 1 and len(d.storage.saved) == 2,
              "paused_saves=%d total_saves=%d" % (paused_saves, len(d.storage.saved)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n==== %d FAIL ====" % len(FAIL))
    for f in FAIL:
        print(f)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()