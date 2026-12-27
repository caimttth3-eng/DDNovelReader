# -*- coding: utf-8 -*-
"""回归：Edge 合成卡死时共享线程预算不能泄漏/永久阻塞，直读超时可回退。"""
import asyncio
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from novelreader import tts_engine
from novelreader.tts_engine import SpeechController, _EdgePrefetch, _SynthBudget, synth_audio

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


# 1) 预算 acquire 支持超时与会话取消，不再无限等待
b = _SynthBudget(1)
check("预算可正常占用", b.acquire(high=True))
t0 = time.time()
got = b.acquire(high=True, timeout=0.25)
dt = time.time() - t0
check("预算占满时 acquire 超时返回 False", got is False and dt < 1.0, "got=%r %.2fs" % (got, dt))
t0 = time.time()
got2 = b.acquire(high=True, timeout=5.0, cancel_cb=lambda: True)
dt = time.time() - t0
check("预算 acquire 响应会话取消", got2 is False and dt < 0.8, "got=%r %.2fs" % (got2, dt))
b.release()


# 2) synth_audio 网络卡死会硬超时，不再永不返回
class _FakeComm:
    def __init__(self, *a, **k):
        pass

    async def stream(self):
        await asyncio.sleep(30)
        yield {"type": "audio", "data": b"x"}


fake_mod = type("FakeEdgeTTS", (), {"Communicate": _FakeComm})
_orig_load = tts_engine._load_edge_tts
_orig_timeout = tts_engine.EDGE_SYNTH_TIMEOUT
tts_engine._load_edge_tts = lambda: fake_mod
tts_engine.EDGE_SYNTH_TIMEOUT = 0.2
t0 = time.time()
timed_out = False
try:
    synth_audio("测试卡死。", "zh-CN-XiaoxiaoNeural", 200)
except Exception:
    timed_out = True
dt = time.time() - t0
check("synth_audio 卡死时在超时内抛错返回", timed_out and dt < 2.0, "timed_out=%r %.2fs" % (timed_out, dt))


# 3) 预取遇到卡死合成后，预算名额要释放出来
class _Ch:
    content = "第一句。第二句。第三句。"

    def tts_content(self):
        return self.content, list(range(len(self.content) + 1))


b2 = _SynthBudget(1)


def hanging_synth(text):
    return synth_audio(text, "zh-CN-XiaoxiaoNeural", 200)


pf = _EdgePrefetch(hanging_synth, [_Ch()], 0, _Ch.content, 0, 2, budget=b2)
time.sleep(1.2)
t0 = time.time()
got3 = b2.acquire(high=True, timeout=2.5)
dt = time.time() - t0
if got3:
    b2.release()
pf.close()
tts_engine._load_edge_tts = _orig_load
tts_engine.EDGE_SYNTH_TIMEOUT = _orig_timeout
check("预取合成卡死后预算名额恢复可用", got3 is True and dt < 2.0, "got=%r %.2fs active=%s" % (got3, dt, b2._active))


# 4) 预取线程自然结束可被识别，队列取空后 exhausted 立即为真
pf2 = _EdgePrefetch(lambda text: (b"A", []), [_Ch()], 0, "只有一句。", 0, 5)
t0 = time.time()
while not pf2.finished() and time.time() - t0 < 3:
    time.sleep(0.02)
check("预取线程结束会标记 finished", pf2.finished(), "%.2fs" % (time.time() - t0))
item = pf2.get(timeout=1.0)
check("预取结束前已入队的结果仍可取到", item is not None)
check("队列取空后 exhausted 为真", pf2.exhausted() is True)
pf2.close()


# 5) 直读现场合成等预算超时后回退系统语音，不永久阻塞
tts = SpeechController()
tts.set_voice("zh-CN-XiaoxiaoNeural")
tts.set_cache_workers(1)
tts._cached_audio = lambda ci, off: None
tts._speak_edge_play = lambda *a, **k: True
edge_calls = []
tts._edge_synthesize = lambda text: (edge_calls.append(text), (b"EDGE", []))[1]
fallback = []
tts._speak_sapi = lambda *a, **k: (fallback.append(1), True)[1]
with tts._cv:
    tts._state = "playing"
    tts._book = object()
held = tts._synth_budget.acquire(high=True)
_orig_acq_timeout = tts_engine.EDGE_ACQUIRE_TIMEOUT
tts_engine.EDGE_ACQUIRE_TIMEOUT = 0.3
gen = tts._clock.current
t0 = time.time()
ret = tts._speak_edge("测试句子。", gen, 4, 0, _Ch.content, 6, [_Ch()])
dt = time.time() - t0
tts_engine.EDGE_ACQUIRE_TIMEOUT = _orig_acq_timeout
if held:
    tts._synth_budget.release()
check("直读等预算超时后回退系统语音", ret is True and len(fallback) == 1 and len(edge_calls) == 0 and dt < 1.5,
      "ret=%r fallback=%d edge=%d %.2fs" % (ret, len(fallback), len(edge_calls), dt))

print("RESULT:", "PASS" if not FAIL else "FAIL %d" % len(FAIL))
sys.exit(0 if not FAIL else 1)