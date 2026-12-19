# -*- coding: utf-8 -*-
"""朗读期间阻止系统自动熄屏 / 进入睡眠（Windows / macOS / Linux 三平台实现）。

用法：
    from .power_keep import set_awake
    set_awake(True)   # 开始朗读（播放中）时调用
    set_awake(False)  # 暂停 / 停止 / 朗读结束 / 关闭软件时调用

- Windows：SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)，
  必须在 UI 主线程调用（该状态按线程生效，主线程常驻所以持续有效）。
- macOS：起一个 `caffeinate -d -i` 子进程，关闭时 terminate。
- Linux：有 systemd-inhibit 时用它阻止 idle / sleep，关闭时 terminate。
所有调用均吞掉异常，任何平台失败都不能影响朗读本身。
"""
import os
import subprocess
import threading

_lock = threading.Lock()
_state = {"on": False, "proc": None}

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002


def _win_set(enable):
    """Windows：设置 / 清除当前线程的执行状态。返回 SetThreadExecutionState 的结果。"""
    import ctypes
    flags = _ES_CONTINUOUS
    if enable:
        flags |= _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED
    fn = ctypes.windll.kernel32.SetThreadExecutionState
    fn.argtypes = [ctypes.c_uint]
    fn.restype = ctypes.c_uint
    return fn(flags)


def _spawn(cmd):
    """起一个后台抑制进程（macOS caffeinate / Linux systemd-inhibit），失败返回 None。"""
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **kw,
        )
    except Exception:
        return None


def _stop_proc(proc):
    if proc is None:
        return
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=1)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _platform_set(enable, proc_holder):
    """按平台开启 / 关闭防熄屏。开启类平台返回常驻进程对象（Windows 返回 None）。"""
    if os.name == "nt":
        _win_set(enable)
        return None
    if proc_holder.get("proc") is not None:
        _stop_proc(proc_holder.pop("proc"))
    proc_holder["proc"] = None
    if not enable:
        return None
    if _sys_platform() == "darwin":
        proc_holder["proc"] = _spawn(["caffeinate", "-d", "-i"])
    elif _sys_platform().startswith("linux"):
        import shutil
        if shutil.which("systemd-inhibit"):
            proc_holder["proc"] = _spawn([
                "systemd-inhibit", "--what=idle:sleep", "--who=多多朗读",
                "--why=朗读中", "--mode=block", "sleep", "infinity",
            ])
    return proc_holder.get("proc")


def _sys_platform():
    import sys
    return sys.platform


def set_awake(enable):
    """开启 / 关闭防熄屏睡眠。幂等；任何异常都内部吞掉。"""
    enable = bool(enable)
    with _lock:
        if _state["on"] == enable:
            return
        try:
            if os.name == "nt":
                _win_set(enable)
                _state["proc"] = None
            else:
                _platform_set(enable, _state)
        except Exception:
            pass
        _state["on"] = enable


def is_awake():
    return bool(_state["on"])


def reset():
    """强制释放（进程退出前兜底），不抛异常。"""
    try:
        with _lock:
            if os.name == "nt":
                _win_set(False)
            else:
                if _state.get("proc") is not None:
                    _stop_proc(_state.get("proc"))
                _state["proc"] = None
            _state["on"] = False
    except Exception:
        pass