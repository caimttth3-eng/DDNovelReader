# -*- coding: utf-8 -*-
"""v2.4.6：本地播放语速（1.0×~2.0× 十级，实时调整，不影响合成与缓存）。"""
import array
import math
import os
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novelreader import local_speed as ls
from novelreader import tts_engine
from novelreader.audio_bus import AudioBus
from novelreader.storage import DEFAULT_SETTINGS

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


def make_wav(path, seconds=2.0, sr=24000, stereo=False, freq=330.0):
    n = int(sr * seconds)
    if stereo:
        samples = array.array("h")
        for i in range(n):
            v = int(7000 * math.sin(2 * math.pi * freq * i / sr))
            samples.append(v)
            samples.append(v // 2)
        ch = 2
    else:
        samples = array.array("h", [int(7000 * math.sin(2 * math.pi * freq * i / sr)) for i in range(n)])
        ch = 1
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(samples.tobytes())
    return seconds


def wait_until(fn, timeout=3.0, step=0.01):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(step)
    return bool(fn())


try:
    print("[1] 档位与格式化")
    check("默认 1.0×", ls.DEFAULT_LOCAL_SPEED == 100 and ls.format_local_speed(100) == "1.0×")
    check("范围 100~200 步进 10",
          ls.clamp_local_speed(99) == 100 and ls.clamp_local_speed(260) == 200
          and ls.clamp_local_speed(154) == 150 and ls.clamp_local_speed(156) == 160
          and ls.clamp_local_speed("bad") == 100)
    check("十级档位格式", ls.format_local_speed(200) == "2.0×" and ls.format_local_speed(120) == "1.2×")
    check("设置默认值 tts_local_speed=100", DEFAULT_SETTINGS.get("tts_local_speed") == 100)

    print("[2] WSOLA 时间拉伸与解码")
    sr = 24000
    samples = [int(7000 * math.sin(2 * math.pi * 330 * i / sr)) for i in range(sr * 3)]
    for mult, expect in ((1.0, 3.0), (1.25, 2.4), (1.5, 2.0), (2.0, 1.5)):
        out = ls.wsola_stretch(samples, mult)
        dur = len(out) / float(sr)
        check("时长 %.2f× → %.2fs" % (mult, expect), abs(dur - expect) < 0.03, dur)
        # 变速后仍保持幅度（Hann 窗重叠完整）
        rms = math.sqrt(sum(x * x for x in out[400:-400]) / max(1, len(out) - 800))
        check("%.2f× 输出非静音且幅度正常" % mult, 3500 < rms < 6500, rms)
    tmp = tempfile.mkdtemp(prefix="dd_ls_test_")
    wav_m = os.path.join(tmp, "m.wav")
    wav_s = os.path.join(tmp, "s.wav")
    make_wav(wav_m, 2.0, sr=sr, stereo=False)
    make_wav(wav_s, 2.0, sr=sr, stereo=True)
    mono_s, sr1 = ls.decode_to_mono(wav_m)
    stereo_s, sr2 = ls.decode_to_mono(wav_s)
    check("WAV 单声道解码", sr1 == 24000 and len(mono_s) == 48000)
    check("WAV 双声道下混单声道", sr2 == 24000 and len(stereo_s) == 48000 and abs(stereo_s[10]) < 6000)
    out_path = ls.make_local_speed_wav(wav_m, 1.5)
    try:
        check("生成临时变速 WAV", os.path.isfile(out_path) and out_path != wav_m)
        with wave.open(out_path, "rb") as w:
            d = w.getnframes() / float(w.getframerate())
        check("临时 WAV 时长 1.33s（2s÷1.5）", abs(d - 2.0 / 1.5) < 0.03, d)
    finally:
        for p in (out_path,):
            try:
                os.unlink(p)
            except Exception:
                pass

    print("[3] AudioBus 起始偏移透传")
    calls = []

    class B:
        def __init__(self):
            self._token = 1
        def accept(self, t):
            self._token = t

    bus = AudioBus(
        open_fn=lambda p: calls.append(("open", p)),
        play_fn=lambda start_sec=0.0: calls.append(("play", start_sec)),
        pause_fn=lambda: None, resume_fn=lambda: None,
        stop_fn=lambda: None, close_fn=lambda: None,
        playing_fn=lambda: False, volume_fn=lambda v: None,
    )
    bus.accept(7)
    ok = bus.play("x.wav", 7, 100, start_sec=1.25)
    check("AudioBus.play 传入 start_sec", ok and ("play", 1.25) in calls, calls)
    old_calls = []

    class OldPlay:
        def __call__(self):
            old_calls.append("old")
    bus2 = AudioBus(
        open_fn=lambda p: None, play_fn=OldPlay(),
        pause_fn=lambda: None, resume_fn=lambda: None,
        stop_fn=lambda: None, close_fn=lambda: None,
        playing_fn=lambda: False, volume_fn=lambda v: None,
    )
    bus2.accept(3)
    ok2 = bus2.play("y.mp3", 3, 100, start_sec=0.5)
    check("兼容旧无参播放器回调", ok2 and old_calls == ["old"])

    print("[4] SpeechController 本地语速状态与源时间轴")
    ctl = tts_engine.SpeechController()
    check("默认本地语速 100", ctl.get_local_speed() == 100)
    check("设置吸附档位", ctl.set_local_speed(157) == 160 and ctl.get_local_speed() == 160)
    check("上下限", ctl.set_local_speed(10) == 100 and ctl.set_local_speed(999) == 200)
    orig_pos = tts_engine._pp_pos
    try:
        tts_engine._pp_pos = lambda: 500
        ctl._set_play_meta(active=True, speed=1.5, base_ms=250)
        check("播放位置按倍率换算源时间轴", ctl.playback_position_ms() == 1000,
              ctl.playback_position_ms())
        ctl._set_play_meta(active=False)
        check("未播放返回播放器原始值", ctl.playback_position_ms() == 500)
    finally:
        tts_engine._pp_pos = orig_pos

    print("[5] 播放中实时变速 / 暂停中改速 / 临时文件清理")
    state = {"start": 0.0, "last": -1, "active": False}

    class FakeBus:
        def __init__(self):
            self.calls = []
            self.flag = True
            self.paused = False
        def play(self, path, token, volume=None, start_sec=0.0):
            self.calls.append((path, float(start_sec)))
            state["start"] = time.monotonic()
            state["active"] = True
            self.flag = True
            self.paused = False
            return True
        def playing(self):
            return self.flag or self.paused
        def pause(self):
            self.paused = True
            if state["active"]:
                state["last"] = int((time.monotonic() - state["start"]) * 1000)
                state["active"] = False
        def resume(self):
            self.paused = False
            state["start"] = time.monotonic() - max(0, state["last"]) / 1000.0
            state["active"] = True
        def stop_now(self):
            if state["active"]:
                state["last"] = int((time.monotonic() - state["start"]) * 1000)
            state["active"] = False
            self.flag = False
            self.paused = False

    def fake_pos():
        if state["active"]:
            return int((time.monotonic() - state["start"]) * 1000)
        return state["last"]

    wav_long = os.path.join(tmp, "long.wav")
    make_wav(wav_long, 6.0, sr=sr)
    old_pp = tts_engine._pp_pos
    tts_engine._pp_pos = fake_pos
    try:
        c2 = tts_engine.SpeechController()
        fb = FakeBus()
        c2._bus = fb
        gen = c2._clock.next()
        with c2._cv:
            c2._gen = gen
            c2._book = object()
            c2._state = "playing"
        c2.set_local_speed(150)
        res = {}

        def run_play():
            res["ok"] = c2._play_audio_file(wav_long, gen)

        th = threading.Thread(target=run_play, daemon=True)
        th.start()
        check("首次按 1.5× 渲染并开播", wait_until(lambda: len(fb.calls) >= 1, 3.0),
              len(fb.calls))
        first_path = fb.calls[0][0]
        check("播放的是临时变速文件（非源文件）", first_path != wav_long and os.path.isfile(first_path))
        time.sleep(0.22)
        c2.set_local_speed(200)
        check("播放中拖动到 2.0× 触发实时切换", wait_until(lambda: len(fb.calls) >= 2, 3.0),
              len(fb.calls))
        second_path, second_start = fb.calls[1]
        check("切换后按当前源位置续播（start_sec > 0）", second_start > 0.05, second_start)
        check("切换后旧临时文件已清理", not os.path.exists(first_path))
        # 暂停中改速，恢复时应用新倍率
        with c2._cv:
            c2._state = "paused"
            c2._cv.notify_all()
        time.sleep(0.12)
        c2.set_local_speed(120)
        with c2._cv:
            c2._state = "playing"
            c2._cv.notify_all()
        check("暂停中改速在恢复时应用", wait_until(lambda: len(fb.calls) >= 3, 3.0),
              len(fb.calls))
        check("恢复后倍率 1.2×", abs(c2._current_play_speed() - 1.2) < 0.001,
              c2._current_play_speed())
        third_path, third_start = fb.calls[2]
        check("恢复位置延续", third_start > 0.05, third_start)
        check("第二次切换旧临时文件已清理", not os.path.exists(second_path))
        with c2._cv:
            c2._state = "idle"
            c2._cv.notify_all()
        th.join(3.0)
        check("停止后播放线程退出且清理临时文件",
              (not th.is_alive()) and res.get("ok") is True and not os.path.exists(third_path))
    finally:
        tts_engine._pp_pos = old_pp

    print("[6] 五语言词条")
    import novelreader.i18n as i18n
    for lang in ("en", "ja", "ko", "zh_tw"):
        i18n.set_lang(lang)
        val = i18n.T("本地语速")
        check("语言 %s 有「本地语速」翻译" % lang, val and val != "本地语速", val)
        rval = i18n.T("请求语速")
        check("语言 %s 有「请求语速」翻译" % lang, rval and rval != "请求语速", rval)
    i18n.set_lang("zh")

    print("[7] 主界面滑条接线")
    os.environ["DOUBAO_NOVEL_DATA"] = tmp
    import tkinter as tk
    from novelreader.gui import NovelReaderApp
    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.update_idletasks()
    try:
        check("工具栏存在本地语速滑条与标签",
              hasattr(app, "local_speed_scale") and hasattr(app, "local_speed_label"))
        check("滑条范围 100~200",
              float(app.local_speed_scale.cget("from")) == 100.0
              and float(app.local_speed_scale.cget("to")) == 200.0)
        check("初始标签 1.0× 且控制器为 100",
              app.local_speed_label.cget("text") == "1.0×"
              and app.tts.get_local_speed() == 100)
        app._on_local_speed_change(154)
        check("拖动按 0.1× 十级吸附显示 1.5×",
              app.local_speed_label.cget("text") == "1.5×"
              and app.tts.get_local_speed() == 150
              and int(app.settings.get("tts_local_speed")) == 150)
        app.local_speed_var.set(154)
        orig_has_cache = app._has_any_book_cache

        def _boom():
            raise AssertionError("本地语速不应检查缓存不命中")
        app._has_any_book_cache = _boom
        try:
            app._on_local_speed_release()
            release_ok = True
        except Exception:
            release_ok = False
        finally:
            app._has_any_book_cache = orig_has_cache
        check("松手吸附并落盘（不检查缓存不命中）",
              release_ok and int(app.local_speed_var.get()) == 150
              and int(app.storage.get_setting("tts_local_speed", 0)) == 150)
        check("滑条在默认窗口宽度内完整显示",
              app.local_speed_scale.winfo_rootx() + app.local_speed_scale.winfo_width()
              <= root.winfo_rootx() + root.winfo_width() + 2)
    finally:
        root.destroy()
finally:
    try:
        import shutil
        shutil.rmtree(tmp)
    except Exception:
        pass

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)
