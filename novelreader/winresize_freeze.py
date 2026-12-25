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
import time
import tkinter as tk

try:
    import ctypes.wintypes as wt
    _WIN = sys.platform.startswith("win")
except Exception:  # pragma: no cover
    _WIN = False

_WM_SIZE = 0x0005
_WM_ENTERSIZEMOVE = 0x0231
_WM_EXITSIZEMOVE = 0x0232
_SIZE_RESTORED = 0
_SIZE_MINIMIZED = 1
_SIZE_MAXIMIZED = 2
_SW_HIDE = 0
_SW_SHOW = 5
_SUBCLASS_ID = 0x5752  # 'WR'
_POLL_MS = 8
# 最大化/还原后停留多少秒再显示主体：等 Tk 把新尺寸的布局和绘制全部排完
_SYS_SHOW_DELAY = 0.09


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
        # 最大化/还原时：在 Tk 收到 WM_SIZE 之前先原生隐藏主体 HWND，
        # 只露出 root 的主题底色，等 Tk 排完布局并绘制完成再一次性显示。
        self._wr_sys_hidden = False
        self._wr_sys_show_at = 0.0
        self._wr_was_maximized = False
        self._wr_main_hwnd = 0
        self._wr_top_hwnd = 0
        try:
            main = getattr(self, "_main", None)
            if main is not None:
                self._wr_main_hwnd = int(main.winfo_id())
        except Exception:
            self._wr_main_hwnd = 0
        if _WIN:
            try:
                u32 = ctypes.windll.user32
                u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
                u32.GetAncestor.restype = wt.HWND
                u32.IsZoomed.argtypes = [wt.HWND]
                u32.IsZoomed.restype = wt.BOOL
                rid = int(self.root.winfo_id())
                top = int(u32.GetAncestor(rid, 2) or rid)  # GA_ROOT
                self._wr_top_hwnd = top
                self._wr_was_maximized = bool(u32.IsZoomed(top))
            except Exception:
                self._wr_top_hwnd = 0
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
                    wp_int = int(wp or 0)
                    is_zoomed = self._wr_is_zoomed()
                    if self._wr_size_move:
                        self._wr_pending_freeze = True
                        self._wr_was_maximized = is_zoomed
                    elif wp_int != _SIZE_MINIMIZED:
                        # 真实最大化按钮 wParam=2；Tk state('zoomed') 的 WM_SIZE
                        # wParam 可能是 0，所以统一用 IsZoomed 判断状态翻转。
                        if is_zoomed != self._wr_was_maximized:
                            if not self._wr_frozen:
                                self._wr_hide_main_native()
                        elif is_zoomed:
                            # 已最大化状态再次收到 WM_SIZE：继续压住主体，延后显示
                            self._wr_sys_show_at = time.monotonic() + _SYS_SHOW_DELAY
                        self._wr_was_maximized = is_zoomed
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
        # 两个窗口都要挂：WM_ENTERSIZEMOVE / WM_EXITSIZEMOVE 只发给顶层
        # TkTopLevel，而 Tk 调尺寸时 WM_SIZE 发给客户区 TkChild（root.winfo_id()）。
        # 只挂 child 收不到进入/退出拖动，只挂 top 收不到 WM_SIZE。
        child = int(self.root.winfo_id())
        top = getattr(self, "_wr_top_hwnd", 0) or child
        hwnds = [top]
        if child != top:
            hwnds.append(child)
        comctl32.SetWindowSubclass.argtypes = [wt.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
        comctl32.SetWindowSubclass.restype = wt.BOOL
        installed = []
        for h in hwnds:
            if comctl32.SetWindowSubclass(h, self._wr_subclass_proc, _SUBCLASS_ID, 0):
                installed.append(h)
        if not installed:
            raise OSError("SetWindowSubclass failed")
        self._wr_subclass_hwnd = top
        self._wr_subclass_child_hwnd = child
        self._wr_subclass_hwnds = installed
        self._wr_subclass = True

    def _wr_is_zoomed(self):
        hwnd = getattr(self, "_wr_top_hwnd", 0)
        if not hwnd:
            return False
        try:
            return bool(ctypes.windll.user32.IsZoomed(hwnd))
        except Exception:
            return False

    def _wr_hide_main_native(self):
        """原生隐藏主体子窗口（不碰 Tk API），此刻窗口里只剩 root 的主题底色。"""
        hwnd = getattr(self, "_wr_main_hwnd", 0)
        if not hwnd:
            return False
        try:
            user32 = ctypes.windll.user32
            user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
            user32.ShowWindow.restype = wt.BOOL
            user32.ShowWindow(hwnd, _SW_HIDE)
            self._wr_sys_hidden = True
            self._wr_sys_show_at = time.monotonic() + _SYS_SHOW_DELAY
            return True
        except Exception:
            return False

    def _wr_show_main_native(self):
        """布局绘制完成后一次性显示主体，避免最大化瞬间露出黑色未绘制控件。"""
        hwnd = getattr(self, "_wr_main_hwnd", 0)
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        if hwnd:
            try:
                user32 = ctypes.windll.user32
                user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
                user32.ShowWindow.restype = wt.BOOL
                user32.ShowWindow(hwnd, _SW_SHOW)
            except Exception:
                pass
        self._wr_sys_hidden = False
        try:
            self.root.update()
        except Exception:
            pass
        try:
            self.root.after(30, self._clamp_inner_sashes)
        except Exception:
            pass

    def _wr_poll(self):
        if not getattr(self, "_wr_polling", False):
            return
        try:
            if self._wr_sys_hidden and time.monotonic() >= self._wr_sys_show_at:
                self._wr_show_main_native()
            elif self._wr_pending_unfreeze:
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
        if getattr(self, "_wr_sys_hidden", False):
            self._wr_show_main_native()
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
            hwnds = getattr(self, "_wr_subclass_hwnds", None) or [self._wr_subclass_hwnd]
            for h in hwnds:
                comctl32.RemoveWindowSubclass(h, proc_addr, _SUBCLASS_ID)
        except Exception:
            pass
        self._wr_subclass = None