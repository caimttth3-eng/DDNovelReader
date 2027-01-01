# -*- coding: utf-8 -*-
"""本地播放语速（1.0×~2.0×）。

只在播放端做时间拉伸（WSOLA，保持音高），不改 TTS 合成参数、不改缓存目录：
- 合成语速（tts_rate）仍由 Edge/外部引擎决定；
- 本地语速（tts_local_speed）只作用于已经生成/缓存的音频，可以随时实时调整；
- 输出临时 WAV 交给现有多平台播放器（pygame.mixer.music）播放。

纯 Python + array，不引入 numpy 等重依赖（避免打包体积暴涨）。
"""
import array
import math
import operator
import os
import tempfile
import wave

LOCAL_SPEED_MIN = 100      # 1.0×
LOCAL_SPEED_MAX = 200      # 2.0×
LOCAL_SPEED_STEP = 10      # 0.1×，一档
DEFAULT_LOCAL_SPEED = 100


def clamp_local_speed(value):
    """设置值（百分整数 100~200）吸附到 0.1× 档位。"""
    try:
        n = int(round(float(value)))
    except Exception:
        n = DEFAULT_LOCAL_SPEED
    n = int(round(n / float(LOCAL_SPEED_STEP))) * LOCAL_SPEED_STEP
    return max(LOCAL_SPEED_MIN, min(LOCAL_SPEED_MAX, n))


def local_speed_multiplier(value):
    return clamp_local_speed(value) / 100.0


def format_local_speed(value):
    return "%.1f×" % local_speed_multiplier(value)


# ---------- 解码 ----------

def _downmix_to_mono(arr, channels):
    """把 array('h') 按声道数混成单声道 list。"""
    if channels <= 1:
        return list(arr)
    if channels == 2:
        n = (len(arr) // 2) * 2
        return [(arr[i] + arr[i + 1]) >> 1 for i in range(0, n, 2)]
    n = (len(arr) // channels) * channels
    out = []
    for i in range(0, n, channels):
        s = 0
        for c in range(channels):
            s += arr[i + c]
        out.append(int(s / channels))
    return out


def _decode_wav(path):
    with wave.open(path, "rb") as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        sr = w.getframerate()
        frames = w.getnframes()
        raw = w.readframes(frames)
    if width == 2:
        arr = array.array("h")
        arr.frombytes(raw[:len(raw) // 2 * 2])
        return _downmix_to_mono(arr, channels), sr
    if width == 1:
        # 8-bit PCM 无符号 → 16-bit 有符号
        if channels > 1:
            vals = []
            n = (len(raw) // channels) * channels
            for i in range(0, n, channels):
                s = 0
                for c in range(channels):
                    s += raw[i + c] - 128
                vals.append(int(s / channels) * 256)
            return vals, sr
        return [(b - 128) * 256 for b in raw], sr
    raise ValueError("unsupported wav sample width: %d" % width)


def _decode_via_pygame(path):
    """用 pygame.mixer.Sound 解码 MP3 等格式，返回 (mono_list, sample_rate)。"""
    import pygame
    if not pygame.mixer.get_init():
        pygame.mixer.init(frequency=24000, channels=2, size=-16)
    freq, size, channels = pygame.mixer.get_init()[:3]
    snd = pygame.mixer.Sound(path)
    raw = snd.get_raw()
    if size != -16:
        raise ValueError("unsupported pygame mixer size: %r" % (size,))
    arr = array.array("h")
    arr.frombytes(raw[:len(raw) // 2 * 2])
    return _downmix_to_mono(arr, channels), int(freq)


def decode_to_mono(path):
    """解码音频文件为单声道 16-bit PCM 样本 list 与采样率。"""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except Exception:
        head = b""
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        try:
            return _decode_wav(path)
        except Exception:
            pass
    return _decode_via_pygame(path)


# ---------- WSOLA 时间拉伸（保持音高） ----------
_N = 384          # 帧长 ~16ms @24k
_HS = _N // 2     # 合成跳距（50% 重叠）
_TOL = 96         # 搜索窗口 ±4ms @24k
_STRIDE = 8       # 粗搜索步长
_SUB = 4          # 相关度抽样间隔（兼顾速度与对齐精度）
_WIN = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (_N - 1)) for i in range(_N)]


def wsola_stretch(samples, speed):
    """把单声道样本按 speed（1.0~2.0）加速，保持音高。返回 array('h')。"""
    try:
        speed = float(speed)
    except Exception:
        speed = 1.0
    speed = max(1.0, min(2.0, speed))
    n = len(samples)
    if n <= 0:
        return array.array("h")
    if speed <= 1.0001:
        return array.array("h", samples)
    # 极短音频退化为普通重采样（几乎不会遇到）
    if n < _N + 2 * _TOL:
        out_n = max(1, int(n / speed))
        return array.array("h", (samples[min(n - 1, int(i * speed))] for i in range(out_n)))

    out_len = max(1, int(round(n / speed)))
    total = out_len + _N + _HS
    out = [0.0] * total
    # 前后留零，避免搜索越界
    xpad = [0] * (_TOL + n + _TOL)
    xpad[_TOL:_TOL + n] = samples
    max_start = n - _N
    prev_frame = None
    outpos = 0
    mul = operator.mul
    while outpos < out_len:
        ideal = int(round(outpos * speed))
        if ideal > max_start:
            ideal = max_start
        if prev_frame is None:
            best = max(0, ideal)
        else:
            target = prev_frame[_HS:]
            tgs = target[::_SUB]
            lo = max(-_TOL, -ideal)
            hi = min(_TOL, max_start - ideal)
            best = max(0, min(max_start, ideal))
            bestscore = None
            xp = xpad
            hs = _HS
            st = _STRIDE
            sub = _SUB

            def score(d):
                seg = ideal + d + _TOL
                xs = xp[seg:seg + hs:sub]
                return sum(map(mul, xs, tgs))

            # 粗搜索
            d = lo
            while d <= hi:
                s = score(d)
                if bestscore is None or s > bestscore:
                    bestscore = s
                    best = ideal + d
                d += st
            # 在粗搜索结果附近细化（逐样本搜索）
            c0 = best - ideal
            d = max(lo, c0 - st + 1)
            d_end = min(hi, c0 + st - 1)
            while d <= d_end:
                s = score(d)
                if s > bestscore:
                    bestscore = s
                    best = ideal + d
                d += 1
        frame = xpad[best + _TOL: best + _TOL + _N]
        win = _WIN
        # 50% 重叠 Hann 窗相加（逐点累加）
        i = 0
        while i < _N:
            out[outpos + i] += frame[i] * win[i]
            i += 1
        prev_frame = frame
        outpos += _HS

    res = array.array("h")
    res.fromlist([max(-32768, min(32767, int(round(v)))) for v in out[:out_len]])
    return res


# ---------- 生成临时 WAV ----------

def write_wav_mono(path, samples, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(samples.tobytes())


def make_local_speed_wav(src_path, speed):
    """读取音频文件，按本地倍率生成临时单声道 WAV，返回临时文件绝对路径。

    调用方负责播放结束后删除该临时文件。
    """
    mult = max(1.0, min(2.0, float(speed)))
    samples, sr = decode_to_mono(src_path)
    out = wsola_stretch(samples, mult)
    fd, tmp = tempfile.mkstemp(prefix="dd_local_speed_", suffix=".wav")
    os.close(fd)
    try:
        write_wav_mono(tmp, out, sr)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise
    return tmp
