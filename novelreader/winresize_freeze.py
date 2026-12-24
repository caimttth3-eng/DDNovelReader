# -*- coding: utf-8 -*-
"""主窗口边框拉伸/移动：拖动期间冻结正文与工具栏，松开鼠标后一次性渲染。

为什么需要：
- Tk 在用户拖动窗口边框时每帧都会整窗重排/重绘；本软件工具栏有 6 行、30+ 个自绘
  RoundButton(Canvas)、Combobox、Scale，加上正文 Text 重排，实测每帧 60~95ms。
- 只优化某个控件无法解决整窗暴露重绘；和分隔条一样采用“先拖到位、松手再渲染”：
  WM_ENTERSIZEMOVE 后检测到窗口尺寸真的变化，就临时隐藏主体（pack_forget）只留
  一个纯色 Frame；拖动期间每帧仅 3~5ms。WM_EXITSIZEMOVE 松手后恢复主体并完整
  渲染一次（约 60~100ms）。

实现方式：
- comctl32.SetWindowSubclass 链式子类化（与 media_keys 同套方案），只捕获
  WM_ENTERSIZEMOVE / WM_SIZE / WM_EXITSIZEMOVE 并置标志位，回调内不碰 tkinter；
- 主线程 after 轮询消费标志位，安全地 pack_forget / 恢复主体；
- 非 Windows 自动跳过，不影响其他平台。
"""
import ctypes
import sys
import tkinter as tk

try:
    import ctypes.wintypes as wt
    _WIN = sys.platform.startswith("win")
except Exception:  # pragma: no cover
    _WIN = False

_WM_SIZE = 0x0005
_WM_ENTERSIZEMOVE = 0x0231
_WM_EXITSIZEMOVE = 0x0232
_SUBCLASS_ID = 0x5752  # 'WR'
_POLL_MS = 8


class WinResizeFreezeMixin:
    """窗口边框拖动期间延迟渲染，松手后一次性重排。"""

    def _install_winresize_freeze(self):
        self._wr_polling = True
        self._wr_size_move = False
        self._wr_pending_freeze = False
        self._wr_pending_unfreeze = False
        self._wr_frozen = False
        self._wr_cover = None
        self._wr_main_pack = None
        self._wr_subclass = None
        if _WIN:
            try:
                self._wr_subclass_init()
            except Exception:
                self._wr_subclass = None
        self.root.after(_POLL_MS, self._wr_poll)

    def _wr_subclass_init(self):
        comctl32 = ctypes.WinDLL("comctl32.dll", use_last_error=False)
        SUBCLASSPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
            ctypes.c_size_t, ctypes.c_size_t)
        DEFSUBCLASSPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        def_addr = ctypes.cast(comctl32.DefSubclassProc, ctypes.c_void_p).value

        def _def(hwnd, msg, wp, lp, _addr=def_addr):
            return DEFSUBCLASSPROC(_addr)(hwnd, msg, wp, lp)

        def _subclass_proc(hwnd, msg, wp, lp, uid, refdata):
            try:
                if msg == _WM_ENTERSIZEMOVE:
                    self._wr_size_move = True
                elif msg == _WM_SIZE:
                    if self._wr_size_move:
                        self._wr_pending_freeze = True
                elif msg == _WM_EXITSIZEMOVE:
                    self._wr_size_move = False
                    self._wr_pending_unfreeze = True
            except Exception:
                pass
            try:
                return _def(hwnd, msg, wp, lp)
            except Exception:
                return 0

        self._wr_subclass_proc = SUBCLASSPROC(_subclass_proc)
        hwnd = self.root.winfo_id()
        comctl32.SetWindowSubclass.argtypes = [wt.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
        comctl32.SetWindowSubclass.restype = wt.BOOL
        ok = comctl32.SetWindowSubclass(hwnd, self._wr_subclass_proc, _SUBCLASS_ID, 0)
        if not ok:
            raise OSError("SetWindowSubclass failed")
        self._wr_subclass_hwnd = hwnd
        self._wr_subclass = True

    def _wr_poll(self):
        if not getattr(self, "_wr_polling", False):
            return
        try:
            if self._wr_pending_unfreeze:
                self._wr_pending_unfreeze = False
                self._wr_pending_freeze = False
                if self._wr_frozen:
                    self._winresize_unfreeze()
            elif self._wr_pending_freeze and not self._wr_frozen:
                self._wr_pending_freeze = False
                self._winresize_freeze()
        except Exception:
            pass
        try:
            self.root.after(_POLL_MS, self._wr_poll)
        except Exception:
            self._wr_polling = False

    # ---------- 冻结 / 恢复 ----------
    def _winresize_freeze(self):
        main = getattr(self, "_main", None)
        if main is None or not main.winfo_exists():
            return
        try:
            mgr = str(main.winfo_manager())
            if mgr == "pack":
                info = main.pack_info()
                self._wr_main_pack = {
                    "fill": info.get("fill", "both"),
                    "expand": info.get("expand", 1),
                    "padx": info.get("padx", 6),
                    "pady": info.get("pady", 6),
                }
                main.pack_forget()
            elif mgr == "grid":
                self._wr_main_pack = None
                main.grid_remove()
            else:
                return
            bg = ""
            try:
                bg = self.root.cget("bg")
            except Exception:
                pass
            cover = tk.Frame(self.root, bg=bg or "#111827", bd=0, highlightthickness=0)
            cover.pack(fill="both", expand=True)
            self._wr_cover = cover
            self._wr_frozen = True
        except Exception:
            self._wr_frozen = False

    def _winresize_unfreeze(self):
        cover = getattr(self, "_wr_cover", None)
        self._wr_cover = None
        if cover is not None:
            try:
                cover.destroy()
            except Exception:
                pass
        main = getattr(self, "_main", None)
        if main is not None:
            try:
                if main.winfo_exists():
                    info = self._wr_main_pack
                    if info:
                        main.pack(**info)
                    else:
                        main.grid()
            except Exception:
                pass
        self._wr_frozen = False
        try:
            self.root.update_idletasks()
            self.root.update()
        except Exception:
            pass
        # 窗口最终尺寸稳定后，校正内层窗格分隔条，避免窗口缩小时越界
        try:
            self.root.after(30, self._clamp_inner_sashes)
        except Exception:
            pass

    def _on_winresize_destroy(self, event=None):
        """窗口销毁：卸载子类化，避免窗口销毁后残留回调。"""
        self._wr_polling = False
        if not _WIN or not getattr(self, "_wr_subclass", None):
            return
        try:
            comctl32 = ctypes.WinDLL("comctl32.dll", use_last_error=False)
            comctl32.RemoveWindowSubclass.argtypes = [wt.HWND, ctypes.c_void_p, ctypes.c_size_t]
            comctl32.RemoveWindowSubclass.restype = wt.BOOL
            proc_addr = ctypes.cast(self._wr_subclass_proc, ctypes.c_void_p).value
            comctl32.RemoveWindowSubclass(self._wr_subclass_hwnd, proc_addr, _SUBCLASS_ID)
        except Exception:
            pass
        self._wr_subclass = None