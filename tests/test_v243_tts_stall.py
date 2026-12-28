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


# 6) 预取不能把总预算占满：必须给当前朗读句留至少 1 个名额
b3 = _SynthBudget(2)
gate = threading.Event()
entered = []


def gate_synth(text):
    entered.append(text)
    gate.wait(5)
    return b"A", []


pf3 = _EdgePrefetch(gate_synth, [_Ch()], 0, _Ch.content, 0, 5, budget=b3)
time.sleep(0.4)
got4 = b3.acquire(high=True, timeout=0.5)
if got4:
    b3.release()
pf3.close()
gate.set()
time.sleep(0.05)
check("预取不全占预算（当前句始终有可用名额）",
      got4 is True and len(entered) <= 1,
      "got=%r entered=%d active=%s" % (got4, len(entered), b3._active))


# 7) 超时前收到的半截音频必须丢弃，不能当成功音频返回（截断 MP3 会播放失败）
class _PartialComm:
    def __init__(self, *a, **k):
        pass

    async def stream(self):
        yield {"type": "audio", "data": b"ID3PARTIAL"}
        await asyncio.sleep(30)


fake_partial = type("FakeEdgeTTSPartial", (), {"Communicate": _PartialComm})
_orig_load = tts_engine._load_edge_tts
_orig_timeout = tts_engine.EDGE_SYNTH_TIMEOUT
tts_engine._load_edge_tts = lambda: fake_partial
tts_engine.EDGE_SYNTH_TIMEOUT = 0.2
res = None
raised = False
t0 = time.time()
try:
    res = synth_audio("半截音频。", "zh-CN-XiaoxiaoNeural", 200)
except Exception:
    raised = True
dt = time.time() - t0
tts_engine._load_edge_tts = _orig_load
tts_engine.EDGE_SYNTH_TIMEOUT = _orig_timeout
check("合成超时丢弃半截音频并抛错",
      raised and res is None and dt < 1.5,
      "raised=%r res=%r %.2fs" % (raised, res, dt))


# 8) 合成/播放失败后会话状态必须归位 idle，不能停在 playing（否则重选段落无效）
tts2 = SpeechController()
tts2.set_voice("zh-CN-XiaoxiaoNeural")
tts2.set_cache_workers(1)
tts2.set_read_chapter_title(False)
tts2._cached_audio = lambda ci, off: None
tts2._edge_synthesize = lambda text: (b"", [])
sapi_calls = []
tts2._speak_sapi = lambda *a, **k: (sapi_calls.append(1), False)[1]


class _Book:
    title = "测试书"
    chapters = [_Ch()]


tts2.start(_Book(), 0, 0)
deadline = time.time() + 3.0
while time.time() < deadline and tts2.is_active():
    time.sleep(0.05)
evts = tts2.drain()
types = [e.get("type") for e in evts]
check("合成失败后会话状态归位为 idle（不卡在 playing）",
      not tts2.is_active() and tts2._state == "idle" and "stopped" in types,
      "state=%s types=%s sapi=%d" % (tts2._state, types, len(sapi_calls)))


# 9) 归位之后重新开始朗读能真正进入新会话（能读到内容）
played = []
tts2._edge_synthesize = lambda text: (b"EDGE", [])
tts2._speak_edge_play = lambda *a, **k: (played.append(1), True)[1]
tts2.start(_Book(), 0, 0)
deadline = time.time() + 3.0
while time.time() < deadline and not played:
    time.sleep(0.05)
check("失败归位后重新开始朗读能进入新会话", len(played) >= 1, "played=%d" % len(played))
try:
    tts2.stop()
except Exception:
    pass

print("RESULT:", "PASS" if not FAIL else "FAIL %d" % len(FAIL))
sys.exit(0 if not FAIL else 1)