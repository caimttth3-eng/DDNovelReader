# -*- coding: utf-8 -*-
"""主界面基类：启动加载 + UI 构建 + 公共工具（从 gui.py 拆分的 Mixin 之一）。"""
import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import webbrowser
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

from . import __version__, book_loader
from . import dpi as _dpi
from .storage import (
    Storage,
    cache_dir,
    tts_cache_dir,
    resolve_tts_cache_dir,
    resolve_cache_dir,
    dir_size,
    audio_cache_dirs,
)
from .tts_engine import SpeechController
from .content_key import (
    RATE_MIN as _RATE_MIN,
    RATE_MAX as _RATE_MAX,
    RATE_STEP as _RATE_STEP,
    format_multiplier as _format_multiplier,
    rate_of_multiplier as _rate_of_multiplier,
)
from .local_speed import (
    LOCAL_SPEED_MIN as _LOCAL_SPEED_MIN,
    LOCAL_SPEED_MAX as _LOCAL_SPEED_MAX,
    LOCAL_SPEED_STEP as _LOCAL_SPEED_STEP,
    DEFAULT_LOCAL_SPEED as _DEFAULT_LOCAL_SPEED,
    clamp_local_speed as _clamp_local_speed,
    format_local_speed as _format_local_speed,
)
from .constants import (
    THEMES,
    UI_THEMES,
    DEFAULT_UI_THEME,
    FILE_TYPES,
    _PREFERRED_FONTS,
    CF_HDROP,
    GMEM_MOVEABLE,
    GMEM_ZEROINIT,
    _copy_files_to_clipboard,
)
from .skin import (RoundButton, apply_app_theme, install_skin_watcher,
                   make_skin_scrollbar, resolve_palette)


def apply_window_icon(root, ico_path):
    """Windows：按窗口 DPI 用精确尺寸设置窗口大/小图标，修掉任务栏与标题栏图标发虚。

    原因：Tk 的 wm iconbitmap 只向系统提交**一个** HICON（通常是 32px），Windows 再把
    它缩成标题栏需要的 24px（150% 缩放）或放大成任务栏需要的 48px，两次重采样都在
    图标边缘产生糊边。这里直接 LoadImageW 从 .ico 里取该尺寸的现成位图（ico 内已含
    16/20/24/28/32/40/48/56/64/72/96/128/256 各档，按 LANCZOS 单独渲染），再 WM_SETICON。
    非 Windows 或调用失败时静默返回 False，由调用方回落到 iconbitmap。
    """
    if not sys.platform.startswith("win"):
        return False
    try:
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        root.update_idletasks()
        win_id = root.winfo_id()
        hwnd = u32.GetAncestor(win_id, 2)  # GA_ROOT：Tk 的子窗口 → 真正的顶层窗口
        if not hwnd:
            hwnd = win_id
        try:
            dpi = u32.GetDpiForWindow(hwnd) or 96
        except Exception:
            dpi = 96
        scale = dpi / 96.0
        # 标题栏小图标 / 任务栏大图标：Windows 就是按 16 与 32 逻辑像素再乘缩放比取值
        targets = ((0, max(8, int(round(16 * scale)))),    # ICON_SMALL
                   (1, max(16, int(round(32 * scale)))))   # ICON_BIG
        ok = False
        for index, px in targets:
            h = u32.LoadImageW(None, ico_path, 1, px, px, 0x0010)  # IMAGE_ICON | LR_LOADFROMFILE
            if not h:
                continue
            u32.SendMessageW(hwnd, 0x0080, index, h)  # WM_SETICON
            ok = True
        return ok
    except Exception:
        return False


class NovelReaderBase:
    """基类：启动加载、UI 构建、公共缓存统计与工具方法。"""
    def __init__(self, root):
        self.root = root
        self.storage = Storage()
        self.tts = SpeechController()
        self.tts.set_tts_cache_dir(self._effective_tts_cache_root())
        self.tts.set_cache_workers(self.storage.get_setting("tts_cache_workers", 6))
        # 已算过指纹的书直接注册，避免每次按书统计/清理时重算首章
        try:
            self.tts.set_book_cache_keys({
                m.get("id"): m.get("content_key")
                for m in self.storage.all_books().values()
                if m.get("id") and m.get("content_key")
            })
        except Exception:
            pass

        self.current_bid = None
        self.book = None          # BookContent
        self.chapter_idx = 0
        self.char_offset = 0
        self._title_char_len = 0       # 章节标题+换行的字符数，用于位置换算
        self._body_start_line = 1      # 正文在显示文本中的起始行号
        self.settings = dict(self.storage.settings())
        # v2.4.1 全新深蓝夜幕皮肤：老用户升级后一次性切到新皮肤 + 夜间书页
        if not self.settings.get("ui_skin_v241"):
            self.settings["ui_theme"] = DEFAULT_UI_THEME
            self.settings["theme"] = "夜间"
            self.settings["ui_skin_v241"] = True
            try:
                self.storage.set_setting("ui_theme", DEFAULT_UI_THEME)
                self.storage.set_setting("theme", "夜间")
                self.storage.set_setting("ui_skin_v241", True)
            except Exception:
                pass
        from .i18n import set_lang as _set_lang, detect_system_lang as _detect_lang
        if "ui_lang" not in self.settings:
            # 首次启动：读取系统默认语言（zh/en/ja/ko，其他系统默认英语），并持久化
            _det = _detect_lang()
            self.settings["ui_lang"] = _det
            try:
                self.storage.set_setting("ui_lang", _det)
            except Exception:
                pass
        _set_lang(self.settings.get("ui_lang", "zh"))
        # 朗读纠音规则 provider：全局词典 / 本书词典 / 按句规则
        try:
            self.tts.set_pronunciation_provider(self._pron_rules_for_bid)
        except Exception:
            pass
        self._save_timer = None
        self._cache = {}
        self._chapter_sel_busy = False
        self._scrollbars = []
        self._highlight_index = None
        self._resize_timer = None
        self._pending_seek_pct = None
        self._status_scroll_timer = None

        self._build_ui()
        install_skin_watcher(self)
        self._apply_settings_to_ui()
        self._refresh_bookshelf()
        self._bind_shortcuts()
        # MCP 接口：主线程派发队列 + 延迟启动本地 HTTP 服务（供 AI 客户端调用）
        try:
            self._mcp_init()
        except Exception:
            pass

        # 定时轮询 TTS 事件（工作线程 → UI）
        self.root.after(100, self._poll_tts)
        # 全屏悬浮条每秒刷新
        self.root.after(1000, self._tick_overlay)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        # 蓝牙耳机 / 键盘多媒体键（播放/暂停、停止）→ 朗读控制（仅 Windows）
        self._install_media_keys()
        # 主窗口边框拉伸：拖动期间冻结重渲染，松手后一次性布局（仅 Windows）
        self._install_winresize_freeze()
        # WebDAV 数据同步：开了自动同步时，窗口稳定后台跑一次并挂定时器
        self.root.after(2500, self._sync_auto_start)
        # 局域网本地同步（v2.2.9）：开了就随软件启动内嵌服务，关闭软件即停止
        try:
            self._lan_defaults()      # 首次启动即生成默认账号密码，配对信息随时可看
        except Exception:
            pass
        self.root.after(2600, self._lan_auto_start)
        # 阅读统计：朗读时长 / 软件开启时长心跳（字数在保存阅读位置时累加）
        self._stats_init()

        # 先让窗口显示：阅读区放加载占位并立即布局。若在窗口未映射时调用
        # Text.see() 会触发全量布局重算（实测可达 9-11 秒），造成启动白屏卡顿；
        # 窗口先显示、再加载，see() 即恢复正常（毫秒级），从根本上解决启动慢。
        self._show_loading_placeholder()
        try:
            self.root.update_idletasks()
            self.root.update()
        except Exception:
            pass

        # 异步启动加载：窗口已显示（Text 已布局）后再打开上次书/刷新书架，秒开不白屏
        self._loading_done = False
        self.root.after(30, self._startup_load)
    def _show_loading_placeholder(self):
        """阅读区显示加载占位文字（启动动画底稿），窗口先显示不白屏。"""
        try:
            self.text.tag_configure("loading_text",
                                    font=("微软雅黑", 20, "bold"),
                                    foreground="#9a9a9a", justify="center")
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", "\n\n\n\n\n" + _T("正在加载书籍"), "loading_text")
            self.text.configure(state="disabled")
        except Exception:
            pass
    def _animate_loading(self, n=0):
        """启动加载动画：省略号循环刷新阅读区占位文字。"""
        if getattr(self, "_loading_done", False):
            return
        try:
            if not self.text.winfo_exists():
                return
            dots = "." * (n % 4)
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", f"\n\n\n\n\n{_T('正在加载书籍')}{dots}", "loading_text")
            self.text.configure(state="disabled")
        except Exception:
            pass
        self.root.after(180, lambda: self._animate_loading(n + 1))
    def _startup_load(self):
        """窗口显示后的后台启动加载：打开上次书 + 刷新书架（Text 已布局，see() 快）。"""
        try:
            self._animate_loading()
            if self.settings.get("auto_open_last", True):
                last = self.storage.get_setting("last_book")
                if last and last in self.storage.all_books():
                    self.open_book(last)   # 内部会 _refresh_bookshelf
            else:
                self.root.title(f"{_T('多多朗读')} v{__version__}")
                self._refresh_bookshelf()
        finally:
            self._loading_done = True
        # 启动后台：一次性迁移旧音频缓存目录结构 + 校准大小索引（不阻塞 UI）
        self._migrate_tts_cache_bg()
        # 启动后台：自动续传有进度的整本缓存（设置「启动自动续传缓存」默认开；延迟几秒不拖慢启动）
        try:
            self.root.after(4000, self._auto_resume_caches_start)
        except Exception:
            pass
    def _icon_path(self):
        """解析程序图标路径（优先用户自定义皮肤图标，其次默认 app.ico）。"""
        try:
            # 用户自定义图标（exe 模式下可写）
            custom = os.path.join(os.environ.get("APPDATA", ""), "DDNovelReader", "custom.ico")
            if os.path.exists(custom):
                return custom
            if getattr(sys, "frozen", False):
                base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            else:
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            p = os.path.join(base, "assets", "app.ico")
            return p if os.path.exists(p) else None
        except Exception:
            return None
    def _skins_dir(self):
        """皮肤图标目录（源码 / exe 打包两种模式）。"""
        try:
            if getattr(sys, "frozen", False):
                base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            else:
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            d = os.path.join(base, "assets", "skins")
            return d if os.path.isdir(d) else None
        except Exception:
            return None
    def _current_skin_png(self):
        """当前图标对应的 PNG 路径（用于关于界面显示）。"""
        d = self._skins_dir()
        if d:
            p = os.path.join(d, "icon5_1.png")
            if os.path.exists(p):
                return p
        return None
    def _default_geometry(self):
        """默认窗口 1280x720（按系统 DPI 缩放）并居中显示。"""
        try:
            w = _dpi.px(self.root, 1280)
            h = _dpi.px(self.root, 720)
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            w = min(w, max(640, sw - 40))
            h = min(h, max(420, sh - 80))
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
            return f"{w}x{h}+{x}+{y}"
        except Exception:
            return "1280x720+0+0"
    def _remember_enabled(self):
        """「记住窗口」是否开启（默认关）。"""
        try:
            return bool(self.settings.get("remember_windows", False))
        except Exception:
            return False
    def _startup_geometry(self):
        """启动时的主窗口几何：开了窗口记忆就还原上次的，否则固定 1280×720 居中。

        存下来的值可能是未映射窗口时的 1x1、也可能是换显示器后落在屏幕外的坐标，
        统一经 winpos.fit 校验；不可信或没存过就回落到默认居中。
        """
        if not self._remember_enabled():
            return self._default_geometry()
        try:
            from .winpos import fit as _fit_geo
            geo = _fit_geo(self.settings.get("window_geometry", ""),
                           _dpi.px(self.root, 800), _dpi.px(self.root, 500),
                           self.root.winfo_screenwidth(), self.root.winfo_screenheight(), "")
        except Exception:
            geo = ""
        return geo or self._default_geometry()
    def _remember_main_geometry(self):
        """把主窗口当前的尺寸/位置写回设置（最大化时只记「已最大化」，保留还原尺寸）。"""
        try:
            if not self._remember_enabled():
                return
            zoomed = False
            try:
                zoomed = self.root.state() == "zoomed"
            except Exception:
                zoomed = False
            if not zoomed:
                from .winpos import fit as _fit_geo, current as _cur_geo
                self.root.update_idletasks()
                raw = _cur_geo(self.root) or self.root.geometry()
                geo = _fit_geo(raw, _dpi.px(self.root, 800), _dpi.px(self.root, 500),
                               self.root.winfo_screenwidth(), self.root.winfo_screenheight(), "")
                if geo:
                    self.settings["window_geometry"] = geo
                    self.storage.set_setting("window_geometry", geo)
            self.settings["window_zoomed"] = bool(zoomed)
            self.storage.set_setting("window_zoomed", bool(zoomed))
        except Exception:
            pass
    def restore_default_windows(self):
        """主窗口回到 1280×720 居中，并让桌面模式窗口回到默认位置（托盘菜单入口）。"""
        try:
            self.root.deiconify()
        except Exception:
            pass
        try:
            if getattr(self, "_fullscreen", False):
                self._exit_fullscreen()
        except Exception:
            pass
        try:
            self.root.state("normal")
        except Exception:
            pass
        geo = self._default_geometry()
        try:
            self.root.geometry(geo)
            self.root.update_idletasks()
        except Exception:
            pass
        try:
            self.settings["window_zoomed"] = False
            self.storage.set_setting("window_zoomed", False)
            if self._remember_enabled():
                self.settings["window_geometry"] = geo
                self.storage.set_setting("window_geometry", geo)
        except Exception:
            pass
        try:
            lyr = getattr(self, "_lyric", None)
            if lyr is not None and lyr.win.winfo_exists():
                lyr.reset_geometry()
        except Exception:
            pass
        try:
            self.restore_window()
        except Exception:
            pass
        try:
            self._flash_status(_T("窗口已恢复默认位置"))
        except Exception:
            pass
    def _effective_tts_cache_root(self):
        """当前生效的整本语音缓存根目录（优先自定义，空则默认）。

        直接读 storage 设置，避免依赖 self.settings 的初始化顺序。
        """
        custom = self.storage.get_setting("tts_cache_dir") or ""
        return resolve_tts_cache_dir(custom)
    def _audio_cache_size(self, bid):
        """某本书的音频缓存总字节数（跨语音/语速目录）。

        读大小索引，不遍历数万细碎 mp3 文件。
        """
        try:
            return self.tts.tts_cache_size(bid)
        except Exception:
            return 0
    def _book_total_cache_size(self, bid):
        """文本解析缓存 + 音频缓存的总字节数（书架显示用）。"""
        try:
            total = 0
            cp = self.storage.cache_path(bid)
            if cp and os.path.exists(cp):
                total += os.path.getsize(cp)
            total += self._audio_cache_size(bid)
            return total
        except Exception:
            return 0
    def _init_shelf_size_cache(self):
        if not hasattr(self, "_shelf_size_cache"):
            self._shelf_size_cache = {}  # bid -> size_bytes
            self._shelf_size_worker = None
            self._shelf_size_stop = threading.Event()
            self._shelf_size_wake = threading.Event()  # 唤醒常驻大小线程
            self._shelf_size_queue = queue.Queue()     # worker -> 主线程的结果队列
            self._shelf_poll_id = None                 # 主线程轮询 after id
    def _migrate_tts_cache_bg(self):
        """启动后台一次性任务：迁移旧音频缓存目录结构 + 校准大小索引。

        旧结构 `tts_cache/<语音>/<语速>/<book_id>/` → 新结构 `tts_cache/<book_id>/<语音>/<语速>/`。

        仅当大小索引文件（.tts_sizes.json）不存在时才执行迁移 + 校准；索引文件已存在
        说明结构与索引均已就位（缓存中由增量 bump / invalidate 维护），直接跳过，
        避免每次启动遍历数万细碎 mp3 造成硬盘持续读取。
        """
        def worker():
            try:
                from .storage import tts_size_index_path, migrate_old_tts_layout
                root = self._effective_tts_cache_root()
                if os.path.isfile(tts_size_index_path(root)):
                    return  # 索引已就位，无需迁移 / 校准
                moved = migrate_old_tts_layout(root)
                if moved:
                    self.root.after(0, lambda: self._flash_status(
                        _T("音频缓存目录已迁移 {moved} 个到新版（按书分目录）结构").format(moved=moved)))
                self.tts.tts_cache_calibrate()
                # 校准完成后刷新书架大小列（读索引，快）
                self.root.after(0, lambda: self._refresh_shelf_sizes_async())
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()
    def _refresh_shelf_sizes_async(self):
        """请求后台刷新书架里各书的缓存大小（不阻塞主线程）。

        旧实现每次刷新都「置停止标志 + join(timeout=0.05) + 新建线程」：
        主线程实测被 join 吃掉 50~60ms，且新旧线程同时全量重写 library.json
        会互相打断（走 0.12s 重试）。现改为单个常驻 worker + 唤醒事件：
        刷新请求只 set 事件立即返回，worker 扫完一轮后在后台批量落盘一次；
        UI 更新一律经队列由主线程轮询执行（跨线程直接调 root.after 会卡住 Tcl）。
        """
        self._init_shelf_size_cache()
        if getattr(self, "_shelf_size_worker", None) is None or not self._shelf_size_worker.is_alive():
            self._shelf_size_stop.clear()
            self._shelf_size_worker = threading.Thread(target=self._shelf_size_loop, daemon=True)
            self._shelf_size_worker.start()
        if getattr(self, "_shelf_poll_id", None) is None:
            self._shelf_poll_id = self.root.after(300, self._poll_shelf_sizes)
        self._shelf_size_wake.set()

    def _poll_shelf_sizes(self):
        """主线程轮询队列：把 worker 算好的大小写进单元格，然后重新挂起自己。"""
        self._shelf_poll_id = None
        try:
            got = False
            while True:
                bid, sz = self._shelf_size_queue.get_nowait()
                self._shelf_size_cache[bid] = sz
                self._update_shelf_size_cell(bid, sz)
                got = True
        except queue.Empty:
            pass
        except Exception:
            pass
        if not self._shelf_size_stop.is_set():
            try:
                self._shelf_poll_id = self.root.after(200 if not got else 0, self._poll_shelf_sizes)
            except Exception:
                self._shelf_poll_id = None

    def _shelf_size_loop(self):
        """常驻线程：等唤醒 → 逐本算大小 → 结果入队 → 批量落盘一次。"""
        while True:
            self._shelf_size_wake.wait()
            self._shelf_size_wake.clear()
            if self._shelf_size_stop.is_set():
                return
            try:
                bids = list(self.storage.all_books().keys())
                if not bids:
                    continue
                changed = False
                for bid in bids:
                    if self._shelf_size_stop.is_set():
                        return
                    try:
                        sz = self._book_total_cache_size(bid)
                    except Exception:
                        continue
                    try:
                        cur = int(self.storage.data["books"][bid].get("cache_size", -1))
                    except Exception:
                        cur = -1
                    # 只写内存数据 + 入队，不碰 Tk，也不逐本落盘
                    self.storage.set_book_cache_size(bid, sz, save=False)
                    self._shelf_size_queue.put((bid, sz))
                    if cur != int(sz):
                        changed = True
                if changed:
                    try:
                        self.storage.save()
                    except Exception:
                        pass
            except Exception:
                pass
    def _update_shelf_size_cell(self, bid, size):
        """更新 Treeview 中某本书的大小列。"""
        try:
            if not self.shelf_tree.exists(bid):
                return
            vals = list(self.shelf_tree.item(bid, "values"))
            if len(vals) >= 3:
                vals[2] = self._format_bytes(size) if size else "-"
                self.shelf_tree.item(bid, values=vals)
        except Exception:
            pass
    def _apply_ui_theme(self, name=None):
        """应用全新深蓝夜幕皮肤（G·风暴夜幕），并让所有已开/新开窗口统一换肤。"""
        apply_app_theme(self, name or self.settings.get("ui_theme", DEFAULT_UI_THEME))
        try:
            if hasattr(self, "shelf_grid"):
                self._draw_shelf_grid()
        except Exception:
            pass
    def restore_window(self):
        """单实例激活：把已有主窗口还原并置前（取消最小化 / 拉回前台）。"""
        try:
            self.root.deiconify()
            self.root.lift()
            try:
                self.root.attributes("-topmost", True)
                self.root.update_idletasks()
                self.root.attributes("-topmost", False)
            except Exception:
                pass
            try:
                self.root.focus_force()
            except Exception:
                pass
        except Exception:
            pass
    def _center_window(self, win):
        """按内容适配后把弹窗居中（只放大不缩小，避免裁掉底部按钮）。"""
        try:
            _dpi.fit_window(win, center=True, grow_only=True, grow_w=False)
            # 动态卡片/换行文本常在 after_idle 后才最终定高，补两次兜底适配
            for delay in (60, 180):
                win.after(delay, lambda w=win: self._refit_popup(w))
        except Exception:
            pass

    def _refit_popup(self, win):
        try:
            if win.winfo_exists():
                _dpi.fit_window(win, center=True, grow_only=True, grow_w=False)
        except Exception:
            pass
    def _build_ui(self):
        self.root.title(f"{_T('多多朗读')} v{__version__}")
        # 开了「记住窗口」就还原上次的尺寸/位置，否则固定 1280x720 居中
        self.root.geometry(self._startup_geometry())
        if self._remember_enabled() and bool(self.settings.get("window_zoomed", False)):
            try:
                if sys.platform.startswith("win"):
                    self.root.state("zoomed")
                else:
                    self.root.attributes("-zoomed", True)
            except Exception:
                pass
        icon = self._icon_path()
        if icon:
            try:
                # default= 让后续弹出的 Toplevel（关于/设置/书架等）也继承同一图标
                self.root.iconbitmap(default=icon)
            except Exception:
                try:
                    self.root.iconbitmap(icon)
                except Exception:
                    pass
            # Windows：再用精确尺寸 HICON 覆盖，任务栏/标题栏不再被系统二次重采样
            try:
                apply_window_icon(self.root, icon)
                # DPI 可能在建窗后才稳定下来，稍后再设一次
                self.root.after(400, lambda: apply_window_icon(self.root, icon))
            except Exception:
                pass
        self._apply_ui_theme(self.settings.get("ui_theme", DEFAULT_UI_THEME))

        # ---- 主体直接占满（书架下移到内层 PanedWindow，与目录/阅读区同层，避免挤占工具条） ----
        main = tk.Frame(self.root)
        main.pack(fill="both", expand=True, padx=6, pady=6)
        # 用 grid 布局：工具条(0,0) / 阅读+书架+目录(1,0) / 状态栏(2,0)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)
        self._main = main

        # 工具条
        self._build_toolbar(main)

        # 阅读区 + 书架 + 目录 用内层 PanedWindow（可拖拽调节宽度）
        self._inner_paned = ttk.Panedwindow(main, orient="horizontal")
        self._inner_paned.grid(row=1, column=0, sticky="nsew", pady=(6, 2))
        self._sash_drag_idx = None
        self._sash_guide = None
        self._install_sash_drag()

        # 左侧：书架（新书架：封面网格/列表，搜索、状态筛选、书籍信息与书源入口）
        left = tk.Frame(self._inner_paned, width=280)
        self._left = left
        _, _sh_pal = resolve_palette(self.settings.get("ui_theme", ""))

        shelf_header = tk.Button(left, text=_T("📚 我的书架"), font=("微软雅黑", 11, "bold"),
                                  relief="flat", cursor="hand2", anchor="w",
                                  command=self._open_cache_folder)
        shelf_header.pack(fill="x")

        self._shelf_view = "list"          # 默认列表视图（v2.4.5），可一键切到封面网格
        self._shelf_status_filter = "all"
        self._shelf_tag_filter = ""
        self._shelf_series_filter = ""
        self._shelf_cover_cache = {}
        self._shelf_selected = []
        self._shelf_visible_bids = []
        view_row = tk.Frame(left, bg=_sh_pal["bg"])
        view_row.pack(fill="x", pady=(0, _dpi.px(left, 3)))
        self._shelf_filter_btns = {}
        for code, text in (("all", _T("全部")), ("reading", _T("在读")),
                           ("unread", _T("未读")), ("done", _T("读完"))):
            b = RoundButton(view_row, text=text, height=26, padx=7, font=("微软雅黑", 8),
                            command=lambda c=code: self._set_shelf_status_filter(c))
            b.pack(side="left", padx=(0, _dpi.px(left, 3)))
            self._shelf_filter_btns[code] = b
        toggle_row = tk.Frame(left, bg=_sh_pal["bg"])
        toggle_row.pack(fill="x", pady=(0, _dpi.px(left, 4)))
        self._shelf_view_btn = RoundButton(toggle_row, text=_T("封面"), height=26, padx=10,
                                           font=("微软雅黑", 8),
                                           command=self._toggle_shelf_view_mode)
        self._shelf_view_btn.pack(side="left")
        RoundButton(toggle_row, text=_T("编辑信息"), height=26, padx=10, font=("微软雅黑", 8),
                    command=self._edit_selected_book_meta).pack(side="left", padx=(_dpi.px(left, 4), 0))
        RoundButton(toggle_row, text=_T("书源搜索"), height=26, padx=10, font=("微软雅黑", 8),
                    command=self._open_book_source_search).pack(side="left", padx=(_dpi.px(left, 4), 0))

        shelf_body = tk.Frame(left, bg=_sh_pal["bg"])
        self._shelf_body = shelf_body

        # 封面网格（Canvas 虚拟渲染，只画可见卡片）
        self.shelf_grid = tk.Canvas(shelf_body, highlightthickness=0, bd=0,
                                    bg=_sh_pal["bg"], yscrollincrement=_dpi.px(left, 24))
        self._shelf_grid_sb = self._make_scrollbar(shelf_body, self.shelf_grid.yview)
        self.shelf_grid.configure(yscrollcommand=self._shelf_grid_sb.set)
        self.shelf_grid.bind("<Configure>", lambda e: self._draw_shelf_grid())
        self.shelf_grid.bind("<MouseWheel>", self._shelf_grid_mousewheel)
        self.shelf_grid.bind("<Button-1>", self._shelf_grid_click)
        self.shelf_grid.bind("<Double-Button-1>", self._shelf_grid_double)
        self.shelf_grid.bind("<Button-3>", self._popup_shelf_menu)
        self.shelf_grid.bind("<Control-a>", self._shelf_select_all)
        self.shelf_grid.bind("<Control-A>", self._shelf_select_all)

        shelf_frame = tk.Frame(shelf_body)
        self._shelf_list_frame = shelf_frame
        # 书架用 Treeview（详细信息视图，保持旧接口/旧测试兼容）
        cols = ("progress", "title", "size", "time")
        self.shelf_tree = ttk.Treeview(shelf_frame, columns=cols, show="headings", selectmode="extended")
        self.shelf_tree.heading("progress", text=_T("进度"), command=lambda: self._shelf_sort("progress"))
        self.shelf_tree.heading("title", text=_T("书名"), command=lambda: self._shelf_sort("title"))
        self.shelf_tree.heading("size", text=_T("大小"), command=lambda: self._shelf_sort("size"))
        self.shelf_tree.heading("time", text=_T("时间"), command=lambda: self._shelf_sort("time"))
        self.shelf_tree.column("progress", width=_dpi.px(left, 55), anchor="center", stretch=False)
        self.shelf_tree.column("title", width=_dpi.px(left, 160), anchor="w", stretch=True)
        self.shelf_tree.column("size", width=_dpi.px(left, 65), anchor="e", stretch=False)
        self.shelf_tree.column("time", width=_dpi.px(left, 80), anchor="center", stretch=False)
        sb = self._make_scrollbar(shelf_frame, self.shelf_tree.yview)
        self.shelf_tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.shelf_tree.pack(side="left", fill="both", expand=True)
        # 双击打开鼠标所在行；拖拽框选连续多选；Ctrl+A 全选
        self.shelf_tree.bind("<Double-Button-1>", self._open_shelf_row)
        self.shelf_tree.bind("<ButtonPress-1>", self._shelf_drag_begin)
        self.shelf_tree.bind("<B1-Motion>", self._shelf_drag_motion)
        self.shelf_tree.bind("<ButtonRelease-1>", self._shelf_drag_end)
        self.shelf_tree.bind("<Control-a>", self._shelf_select_all)
        self.shelf_tree.bind("<Control-A>", self._shelf_select_all)
        self.shelf_tree.bind("<Return>", lambda e: self._open_selected())
        self.shelf_tree.bind("<Button-3>", self._popup_shelf_menu)
        # 拖拽导入：拖文件到书架区或主窗口任意位置即可导入
        self._setup_drag_drop()
        self._shelf_sort_col = "time"
        self._shelf_sort_rev = True

        # 书架右键菜单
        self.shelf_menu = tk.Menu(self.root, tearoff=0)
        self.shelf_menu.add_command(label=_T("打开书籍"), command=self._open_selected)
        self.shelf_menu.add_separator()
        self.shelf_menu.add_command(label=_T("添加书籍"), command=self._add_book)
        self.shelf_menu.add_command(label=_T("书源搜索"), command=self._open_book_source_search)
        self.shelf_menu.add_command(label=_T("书源管理"), command=self._open_book_source_manager)
        self.shelf_menu.add_separator()
        self.shelf_menu.add_command(label=_T("编辑书籍信息"), command=self._edit_selected_book_meta)
        self.shelf_menu.add_command(label=_T("批量编辑"), command=self._batch_edit_selected_meta)
        self.shelf_menu.add_separator()
        self.shelf_menu.add_command(label=_T("复制原文件"), command=self._copy_book_file)
        self.shelf_menu.add_command(label=_T("复制书名"), command=self._copy_book_title)
        self.shelf_menu.add_command(label=_T("导出已校对小说"), command=self._export_proofread_txt)
        self.shelf_menu.add_separator()
        self.shelf_menu.add_command(label=_T("删除（保留缓存）"), command=lambda: self._remove_book(False))
        self._shelf_del_keep_idx = self.shelf_menu.index("end")
        self.shelf_menu.add_command(label=_T("删除文件（清空缓存）"), command=lambda: self._remove_book(True))
        self._shelf_del_clear_idx = self.shelf_menu.index("end")

        # 底部按钮区先占位（side=bottom），保证按钮不会被书架列表挤掉
        bottom = tk.Frame(left)
        bottom.pack(side="bottom", fill="x")
        btn_row = tk.Frame(bottom)
        btn_row.pack(fill="x")
        RoundButton(btn_row, text=_T("＋ 添加书籍"), command=self._add_book,
                    stretch=True, height=30, padx=8).pack(fill="x", pady=2)
        # 同步拆两个方向（v2.3.2）：保存到云端 / 从云端读取；局域网优先、其次云端，共用串行队列
        sync_row = tk.Frame(bottom)
        sync_row.pack(fill="x")
        self.btn_shelf_push = RoundButton(sync_row, text=_T("保存到云端"),
                                          command=lambda: self._sync_shelf_now("push"),
                                          stretch=True, height=30, padx=8)
        self.btn_shelf_push.pack(side="left", fill="x", expand=True, pady=2, padx=(0, 2))
        self.btn_shelf_pull = RoundButton(sync_row, text=_T("从云端读取"),
                                          command=lambda: self._sync_shelf_now("pull"),
                                          stretch=True, height=30, padx=8)
        self.btn_shelf_pull.pack(side="left", fill="x", expand=True, pady=2, padx=(2, 0))
        back_row = tk.Frame(bottom)
        back_row.pack(fill="x")
        RoundButton(back_row, text=_T("备份书架"), command=self._backup_library,
                    stretch=True, height=30, padx=8).pack(
            side="left", fill="x", expand=True, pady=2, padx=(0, 2))
        RoundButton(back_row, text=_T("还原书架"), command=self._restore_library,
                    stretch=True, height=30, padx=8).pack(
            side="left", fill="x", expand=True, pady=2, padx=(2, 2))
        shelf_body.pack(fill="both", expand=True, pady=(0, 4))
        if getattr(self, "_shelf_view", "list") == "list":
            self._shelf_list_frame.pack(side="left", fill="both", expand=True)
        else:
            self.shelf_grid.pack(side="left", fill="both", expand=True)
            self._shelf_grid_sb.pack(side="right", fill="y")
        self._shelf_visible = False

        read_frame = tk.Frame(self._inner_paned)
        self._inner_paned.add(read_frame, weight=1)

        # 校对模式内嵌查找替换栏（默认隐藏，Ctrl+F / Ctrl+H 打开）
        self.find_var = tk.StringVar()
        self.replace_var = tk.StringVar()
        self.find_case_var = tk.BooleanVar(value=False)
        self.find_bar = ttk.Frame(read_frame, padding=(8, 4))
        ttk.Label(self.find_bar, text=_T("查找")).pack(side="left")
        self.find_entry = ttk.Entry(self.find_bar, textvariable=self.find_var, width=18)
        self.find_entry.pack(side="left", padx=(4, 8))
        ttk.Label(self.find_bar, text=_T("替换为")).pack(side="left")
        self.replace_entry = ttk.Entry(self.find_bar, textvariable=self.replace_var, width=18)
        self.replace_entry.pack(side="left", padx=(4, 8))
        self.find_status_label = ttk.Label(self.find_bar, text="0/0", width=8, anchor="w")
        self.find_status_label.pack(side="left", padx=(0, 6))
        ttk.Button(self.find_bar, text=_T("上一个"), command=lambda: self._proofread_find_step(-1)).pack(side="left", padx=2)
        ttk.Button(self.find_bar, text=_T("下一个"), command=lambda: self._proofread_find_step(1)).pack(side="left", padx=2)
        ttk.Button(self.find_bar, text=_T("替换"), command=self._proofread_find_replace_one).pack(side="left", padx=2)
        ttk.Button(self.find_bar, text=_T("全部替换"), command=self._proofread_find_replace_all).pack(side="left", padx=2)
        ttk.Checkbutton(self.find_bar, text=_T("区分大小写"), variable=self.find_case_var,
                        command=self._proofread_find_query_changed).pack(side="left", padx=(6, 2))
        ttk.Button(self.find_bar, text=_T("关闭"), command=self._close_proofread_find_bar).pack(side="right", padx=2)
        self.find_entry.bind("<KeyRelease>", lambda e: self._proofread_find_query_changed())
        self.find_entry.bind("<Return>", lambda e: self._proofread_find_step(1))
        self.find_entry.bind("<Shift-Return>", lambda e: self._proofread_find_step(-1))
        self.find_entry.bind("<Escape>", self._close_proofread_find_bar)
        self.replace_entry.bind("<Return>", self._proofread_find_replace_one)
        self.replace_entry.bind("<Escape>", self._close_proofread_find_bar)

        self.text = tk.Text(
            read_frame,
            wrap="word",
            undo=False,
            padx=30,
            pady=24,
            relief="flat",
            cursor="arrow",
        )
        tscroll = make_skin_scrollbar(read_frame, self._on_text_scrollbar,
                                      style="Page.Vertical.TScrollbar")
        self._text_scrollbar = tscroll
        self.text.configure(yscrollcommand=tscroll.set)
        tscroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.configure(state="disabled")
        self.text.tag_configure("tts", background="#F3C76A", foreground="#000000")
        # 逐词高亮：叠在句子底色之上（与安卓 1.3.0 同色 #9BC5DD）。
        # tag 在 "tts" 之后创建 → Tk 里优先级更高，所以词色会盖住句子色。
        self.text.tag_configure("tts_word", background="#9BC5DD", foreground="#000000")
        self.text.tag_configure("bm", background="#C8E6C9", foreground="#000000")
        # 校对模式：中文以外的字符 + 全角标点 + 中文数字 用浅红底高亮
        self.text.tag_configure("proof_alert", background="#FFD6D6", foreground="#B00020")
        # 校对模式查找替换高亮：其余匹配弱高亮，当前匹配橙色
        self.text.tag_configure("find_all", background="#FFE69A", foreground="#000000")
        self.text.tag_configure("find_cur", background="#FF9F43", foreground="#000000")

        self.text.bind("<MouseWheel>", self._on_wheel)
        self.text.bind("<ButtonRelease-1>", self._on_scroll)
        self.text.bind("<KeyRelease>", self._on_scroll)
        self.text.bind("<KeyRelease>", lambda e: (self._proofread_highlight() if getattr(self, "_proofread_active", False) else None), add="+")
        self.text.bind("<Control-z>", self._proofread_undo)
        self.text.bind("<Configure>", self._on_text_resize)
        self.text.bind("<Button-4>", self._on_wheel)   # 部分滚轮
        self.text.bind("<Button-5>", self._on_wheel)
        self.text.bind("<Button-3>", self._popup_text_menu)

        # 阅读区右键菜单
        self.text_menu = tk.Menu(self.root, tearoff=0)
        self.text_menu.add_command(label=_T("从该段开始朗读"), command=self._read_from_paragraph)
        self.text_menu.add_command(label=_T("复制"), command=self._copy_selection)
        self.text_menu.add_command(label=_T("🔖 添加书签/划线"), command=self._add_bookmark_from_selection)
        self.text_menu.add_command(label=_T("进入校对模式"), command=self._toggle_proofread)
        self._proofread_menu_idx = self.text_menu.index("end")
        self.text_menu.add_command(label=_T("朗读纠音"), command=self._open_pron_dialog)
        self.text_menu.add_command(label=_T("刷新TTS"), command=self._refresh_tts_menu)
        self.text_menu.add_command(label=_T("上一章"), command=lambda: self._goto_chapter(self.chapter_idx - 1))
        self.text_menu.add_command(label=_T("下一章"), command=lambda: self._goto_chapter(self.chapter_idx + 1))
        self.text_menu.add_separator()
        self.text_menu.add_command(label=_T("百度搜索"), command=lambda: self._search_selection("baidu"))
        self.text_menu.add_command(label=_T("谷歌搜索"), command=lambda: self._search_selection("google"))
        self.text_menu.add_command(label=_T("必应搜索"), command=lambda: self._search_selection("bing"))
        self.text_menu.add_command(label=_T("B站搜索"), command=lambda: self._search_selection("bilibili"))
        self.text_menu.add_command(label=_T("抖音搜索"), command=lambda: self._search_selection("douyin"))
        self.text_menu.add_command(label=_T("百度翻译"), command=lambda: self._search_selection("baidu_translate"))
        self.text_menu.add_command(label=_T("谷歌翻译"), command=lambda: self._search_selection("google_translate"))
        self.text_menu.add_command(label=_T("搜狗翻译"), command=lambda: self._search_selection("sogou_translate"))
        self.text_menu.add_command(label=_T("全屏阅读"), command=self._toggle_fullscreen)
        self._fullscreen_menu_index = self.text_menu.index("end")

        # 目录（内层 PanedWindow 的第二个窗格，可开关）
        self.chapter_panel = tk.Frame(self._inner_paned, width=220)
        # 顶部：目录 / 书签 切换按钮（与目录共用同一面板区域）
        panel_bar = tk.Frame(self.chapter_panel)
        panel_bar.pack(fill="x")
        self._panel_toc_btn = tk.Button(panel_bar, text=_T("目录"), relief="sunken",
                                        command=lambda: self._set_panel_mode("toc"))
        self._panel_toc_btn.pack(side="left", fill="x", expand=True)
        self._panel_bm_btn = tk.Button(panel_bar, text=_T("书签"), relief="raised",
                                       command=lambda: self._set_panel_mode("bookmark"))
        self._panel_bm_btn.pack(side="left", fill="x", expand=True)
        self._panel_mode = "toc"
        self.chapter_list = tk.Listbox(self.chapter_panel, font=("微软雅黑", 10))
        csb = self._make_scrollbar(self.chapter_panel, self.chapter_list.yview)
        self.chapter_list.configure(yscrollcommand=csb.set)
        csb.pack(side="right", fill="y")
        self.chapter_list.pack(side="left", fill="both", expand=True)
        self.chapter_list.bind("<<ListboxSelect>>", self._on_panel_select)
        self.chapter_list.bind("<Button-3>", self._popup_bookmark_menu)
        self._chapter_panel_visible = False
        # 目录默认不加入 PanedWindow（隐藏），由 _toggle_toc 控制 add/remove

        # 底部状态栏：可拖动进度滑块（跳转）+ 百分比 + 章节位置 + 总字数
        status = tk.Frame(main)
        status.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self._seek_style = "Seek.Horizontal.TScale"
        self._ttk_style = ttk.Style(self.root)
        _sc = UI_THEMES.get(self.settings.get("ui_theme", DEFAULT_UI_THEME),
                            UI_THEMES[DEFAULT_UI_THEME])
        self._ttk_style.configure(self._seek_style, troughcolor=_sc["trough"],
                                  background=_sc["slider"])
        self.progress_var = tk.DoubleVar(value=0)
        self._seeking = False
        self.progress_scale = ttk.Scale(
            status, from_=0, to=100, variable=self.progress_var,
            command=self._on_seek, style=self._seek_style,
        )
        self.progress_scale.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.progress_scale.bind("<ButtonPress-1>", self._on_seek_press)
        self.progress_scale.bind("<ButtonRelease-1>", self._on_seek_release)
        self.percent_label = tk.Label(status, text="0.0%", width=8, cursor="hand2")
        self.percent_label.pack(side="left")
        self.percent_label.bind("<Button-1>", lambda e: self._open_percent_dialog())
        self.pos_label = tk.Label(status, text="", width=20, anchor="e")
        self.pos_label.pack(side="left", padx=(6, 0))
        # 右下角：TTS 语音缓存进度（如 30/30）
        self.tts_cache_label = tk.Label(status, text="", fg="#3366aa", font=("微软雅黑", 9))
        self.tts_cache_label.pack(side="right", padx=(0, 12))
        # 右下角：整本语音缓存进度（如 整本缓存 120/500，可点击暂停/继续）
        self.book_cache_label = tk.Label(status, text="", fg="#ffc857", font=("微软雅黑", 9), cursor="hand2")
        self.book_cache_label.pack(side="right", padx=(0, 12))
        self.book_cache_label.bind("<Button-1>", self._on_status_cache_click)
        self.total_label = tk.Label(status, text="", anchor="e")
        self.total_label.pack(side="right")

        # ---- 全屏模式顶部信息条（占用工具条那一行，正文从下方开始，不与文字重叠） ----
        self._fullscreen = False
        self._read_seconds = 0
        # 阅读时间改为按「本次软件启动」后台累计（每次开启软件从 0 开始）
        self._app_start = time.time()
        self._last_second = int(time.time())
        # 定时停止朗读（分钟）
        self._timer_minutes = 0
        self._timer_deadline = None
        self._timer_running = False
        self._overlay = tk.Frame(main, bg="#202124", highlightthickness=1, highlightbackground="#444444")
        self._ov_chap = tk.Label(self._overlay, text="", fg="#d0d0d0", bg="#202124",
                                 font=("微软雅黑", 10))
        self._ov_chap.pack(side="left", padx=14, pady=6)
        self._ov_prog = tk.Label(self._overlay, text="", fg="#f0c36d", bg="#202124",
                                 font=("微软雅黑", 10, "bold"))
        self._ov_prog.pack(side="right", padx=14, pady=6)
        self._ov_read = tk.Label(self._overlay, text="", fg="#9fc5ff", bg="#202124",
                                 font=("微软雅黑", 10))
        self._ov_read.pack(side="right", padx=(0, 14), pady=6)
        self._ov_time = tk.Label(self._overlay, text="", fg="#e8e8e8", bg="#202124",
                                 font=("微软雅黑", 10, "bold"))
        self._ov_time.pack(side="right", padx=(0, 8), pady=6)
        # 全屏时工具栏是隐藏的：这里放一个退出按钮，避免只能靠 F11/Esc/菜单出去
        self._ov_exit = ttk.Button(self._overlay, text=_T("退出全屏"), width=9,
                                   command=self._exit_fullscreen)
        self._ov_exit.pack(side="right", padx=(0, 10), pady=4)
    def _build_toolbar(self, parent):
        c = UI_THEMES.get(self.settings.get("ui_theme", DEFAULT_UI_THEME),
                          UI_THEMES[DEFAULT_UI_THEME])
        panel = c["panel"]
        bar = tk.Frame(parent, bg=panel, highlightbackground=c["border"],
                       highlightthickness=1)
        bar.grid(row=0, column=0, sticky="ew")
        self._toolbar = bar
        btn_h = 33

        def _lbl(owner, text, fg=None, font=None):
            lb = tk.Label(owner, text=_T(text), bg=panel,
                          fg=fg or c["muted"], font=font or ("微软雅黑", 9))
            lb.pack(side="left")
            return lb

        def _vsep(owner, padx=6, pady=4):
            sp = ttk.Separator(owner, orient="vertical")
            sp.pack(side="left", fill="y", padx=padx, pady=pady)
            return sp

        # ---- 第 1 行：书名 ----
        row1 = tk.Frame(bar, bg=panel)
        row1.pack(fill="x", padx=6, pady=(4, 1))
        self.title_label = tk.Label(row1, text=_T("未打开书籍"), bg=panel,
                                    fg=c["title"], font=("微软雅黑", 13, "bold"))
        self.title_label.pack(side="left", padx=(0, 4))

        # ---- 第 2 行：章节导航 + 全屏/书架/目录/设置 ----
        row1b = tk.Frame(bar, bg=panel)
        row1b.pack(fill="x", padx=6, pady=2)
        RoundButton(row1b, text=_T("◀ 上一章"), min_width=82, height=btn_h,
                    command=lambda: self._goto_chapter(self.chapter_idx - 1)).pack(side="left", padx=1)
        self.chapter_cb = ttk.Combobox(row1b, state="readonly", width=24)
        self.chapter_cb.pack(side="left", padx=1)
        self.chapter_cb.bind("<<ComboboxSelected>>", self._on_chapter_cb)
        RoundButton(row1b, text=_T("下一章 ▶"), min_width=82, height=btn_h,
                    command=lambda: self._goto_chapter(self.chapter_idx + 1)).pack(side="left", padx=1)

        right1 = tk.Frame(row1b, bg=panel)
        right1.pack(side="right")
        self.fullscreen_btn = RoundButton(right1, text=_T("全屏"), min_width=66, height=btn_h,
                                          command=self._toggle_fullscreen)
        self.fullscreen_btn.pack(side="left", padx=2)
        _vsep(right1, padx=3, pady=4)
        RoundButton(right1, text=_T("书架"), min_width=78, height=btn_h,
                    command=self._toggle_shelf).pack(side="left", padx=2)
        self.toc_btn = RoundButton(right1, text=_T("目录"), min_width=78, height=btn_h,
                                   command=self._toggle_toc)
        self.toc_btn.pack(side="left", padx=2)
        _vsep(right1, padx=3, pady=4)
        settings_btn = RoundButton(right1, text=_T("设置"), min_width=78, height=btn_h,
                                   command=lambda: self._open_settings_menu())
        settings_btn.pack(side="left", padx=2)

        # ---- 第 3 行：排版外观 ----
        row2 = tk.Frame(bar, bg=panel)
        row2.pack(fill="x", padx=6, pady=2)
        _lbl(row2, "排版", fg=c["dim"])
        _vsep(row2)
        _lbl(row2, "字体")
        self.font_cb = ttk.Combobox(row2, state="readonly", width=14)
        self.font_cb.pack(side="left", padx=(2, 4))
        self.font_cb.bind("<<ComboboxSelected>>", self._on_font_change)
        self.font_bold_var = tk.BooleanVar(value=bool(self.settings.get("font_bold", False)))
        self.font_bold_chk = tk.Checkbutton(
            row2, text=_T("粗体"), variable=self.font_bold_var,
            command=self._on_font_bold_toggle, font=("微软雅黑", 9),
            bg=panel, fg=c["fg"], activebackground=panel, activeforeground=c["fg"],
            selectcolor=c["field"], highlightthickness=0, bd=0,
        )
        self.font_bold_chk.pack(side="left", padx=(0, 8))

        _lbl(row2, "字号")
        RoundButton(row2, text="－", min_width=36, height=btn_h, padx=6,
                    command=lambda: self._change_font_size(-1)).pack(side="left", padx=1)
        self.size_label = tk.Label(row2, text="17", width=3, bg=panel,
                                   fg=c["fg"], font=("微软雅黑", 10))
        self.size_label.pack(side="left")
        RoundButton(row2, text="＋", min_width=36, height=btn_h, padx=6,
                    command=lambda: self._change_font_size(1)).pack(side="left", padx=(1, 8))

        _lbl(row2, "行距")
        RoundButton(row2, text="－", min_width=36, height=btn_h, padx=6,
                    command=lambda: self._change_line_spacing(-0.1)).pack(side="left", padx=1)
        self.spacing_label = tk.Label(row2, text="1.5", width=3, bg=panel,
                                      fg=c["fg"], font=("微软雅黑", 10))
        self.spacing_label.pack(side="left")
        RoundButton(row2, text="＋", min_width=36, height=btn_h, padx=6,
                    command=lambda: self._change_line_spacing(0.1)).pack(side="left", padx=(1, 8))

        _lbl(row2, "空行")
        self.paragraph_cb = ttk.Combobox(
            row2, state="readonly", width=9,
            values=[_T("不压缩"), _T("合并为一行"), _T("清理所有行")],
        )
        self.paragraph_cb.pack(side="left", padx=(2, 8))
        self.paragraph_cb.bind("<<ComboboxSelected>>", self._on_paragraph_mode)

        _lbl(row2, "书页")
        self.theme_cb = ttk.Combobox(row2, state="readonly", width=6,
                                     values=[_T(k) for k in THEMES])
        self.theme_cb.pack(side="left", padx=(2, 0))
        self.theme_cb.bind("<<ComboboxSelected>>", self._on_theme_change)
        RoundButton(row2, text=_T("搜索"), min_width=74, height=btn_h,
                    command=self._open_search_dialog).pack(side="left", padx=(8, 0))

        # ---- 第 4 行：阅读模式（分页 / 正文简繁）----
        row2b = tk.Frame(bar, bg=panel)
        row2b.pack(fill="x", padx=6, pady=2)
        _lbl(row2b, "阅读", fg=c["dim"])
        _vsep(row2b)

        _lbl(row2b, "翻页")
        self.page_cb = ttk.Combobox(
            row2b, state="readonly", width=12,
            values=[_T("滚动"), _T("翻页-无动画"), _T("翻页-滑动"), _T("翻页-覆盖")],
        )
        self.page_cb.pack(side="left", padx=(2, 8))
        self.page_cb.bind("<<ComboboxSelected>>", self._on_page_mode_change)

        _lbl(row2b, "简繁")
        self.convert_cb = ttk.Combobox(
            row2b, state="readonly", width=12,
            values=[_T("不转换"), _T("简体→繁体"), _T("繁体→简体")],
        )
        self.convert_cb.pack(side="left", padx=(2, 8))
        self.convert_cb.bind("<<ComboboxSelected>>", self._on_text_convert_change)

        self.tap_turn_var = tk.BooleanVar(value=bool(self.settings.get("page_tap_turn", True)))
        self.tap_turn_chk = tk.Checkbutton(
            row2b, text=_T("点击翻页"), variable=self.tap_turn_var,
            command=self._on_tap_turn_toggle, font=("微软雅黑", 9),
            bg=panel, fg=c["fg"], activebackground=panel, activeforeground=c["fg"],
            selectcolor=c["field"], highlightthickness=0, bd=0,
        )
        self.tap_turn_chk.pack(side="left", padx=(0, 6))

        _vsep(row2b, padx=8)
        _lbl(row2b, "章节停顿")
        self.chapter_gap_var = tk.DoubleVar(value=0.80)
        self.chapter_gap_scale = ttk.Scale(
            row2b, from_=0, to=2.0, variable=self.chapter_gap_var,
            command=self._on_chapter_gap_change, length=90,
        )
        self.chapter_gap_scale.pack(side="left", padx=(2, 4))
        self.chapter_gap_scale.bind("<ButtonRelease-1>", self._on_chapter_gap_release)
        self.chapter_gap_label = tk.Label(row2b, text="0.8s", width=5, bg=panel,
                                          fg=c["fg"], font=("微软雅黑", 10))
        self.chapter_gap_label.pack(side="left")

        # ---- 第 5 行：朗读控制 ----
        row3 = tk.Frame(bar, bg=panel)
        row3.pack(fill="x", padx=6, pady=2)
        _lbl(row3, "朗读", fg=c["dim"])
        _vsep(row3)
        self.tts_toggle_btn = RoundButton(row3, text=_T("▶ 开始朗读"), kind="primary",
                                          min_width=104, height=btn_h, command=self._tts_toggle)
        self.tts_toggle_btn.pack(side="left")
        self.tts_stop_btn = RoundButton(row3, text=_T("⏹ 结束"), kind="danger",
                                        min_width=78, height=btn_h, command=self._tts_stop)
        self.tts_stop_btn.configure(state="disabled")
        self.tts_stop_btn.pack(side="left", padx=4)
        self.tts_lyric_btn = RoundButton(row3, text=_T("桌面模式"), min_width=88,
                                         height=btn_h, command=self._toggle_lyric)
        self.tts_lyric_btn.pack(side="left", padx=(0, 4))
        self.tts_status_label = tk.Label(row3, text="", bg=panel, fg=c["error"],
                                         font=("微软雅黑", 9), anchor="w")
        self.tts_status_label.pack(side="left", padx=(6, 0))
        self._status_timer = None

        _vsep(row3, padx=8)
        _lbl(row3, "请求语速")
        self.rate_var = tk.DoubleVar(value=200)
        # 语速用真实倍数标注（0.50×~2.00×）：Edge 实测倍数 ≈ rate/200，上限就是 +100%(2.00×)
        self.rate_scale = ttk.Scale(row3, from_=_RATE_MIN, to=_RATE_MAX,
                                    variable=self.rate_var, command=self._on_rate_change,
                                    length=110)
        self.rate_scale.pack(side="left", padx=(2, 4))
        self.rate_scale.bind("<ButtonRelease-1>", self._on_rate_release)
        self.rate_label = tk.Label(row3, text="1.00×", width=5, bg=panel,
                                   fg=c["fg"], font=("微软雅黑", 10))
        self.rate_label.pack(side="left", padx=(0, 8))

        _lbl(row3, "本地语速")
        self.local_speed_var = tk.DoubleVar(value=_DEFAULT_LOCAL_SPEED)
        # 本地播放语速：1.0×~2.0× 十级（0.1× 步进），只变速播放，不影响合成与缓存
        self.local_speed_scale = ttk.Scale(
            row3, from_=_LOCAL_SPEED_MIN, to=_LOCAL_SPEED_MAX,
            variable=self.local_speed_var, command=self._on_local_speed_change,
            length=85,
        )
        self.local_speed_scale.pack(side="left", padx=(2, 4))
        self.local_speed_scale.bind("<ButtonRelease-1>", self._on_local_speed_release)
        self.local_speed_label = tk.Label(row3, text="1.0×", width=5, bg=panel,
                                          fg=c["fg"], font=("微软雅黑", 10))
        self.local_speed_label.pack(side="left", padx=(0, 8))

        _lbl(row3, "停顿")
        self.gap_var = tk.DoubleVar(value=0.10)
        self.gap_scale = ttk.Scale(row3, from_=0, to=1.0, variable=self.gap_var,
                                   command=self._on_gap_change, length=80)
        self.gap_scale.pack(side="left", padx=(2, 4))
        self.gap_scale.bind("<ButtonRelease-1>", self._on_gap_release)
        self.gap_label = tk.Label(row3, text="0.10", width=4, bg=panel,
                                  fg=c["fg"], font=("微软雅黑", 10))
        self.gap_label.pack(side="left", padx=(0, 8))

        # ---- 第 6 行：音量/语音/缓存/定时 ----
        row4 = tk.Frame(bar, bg=panel)
        row4.pack(fill="x", padx=6, pady=(2, 5))
        _lbl(row4, "音量")
        self.volume_var = tk.DoubleVar(value=100)
        self.volume_scale = ttk.Scale(row4, from_=0, to=100, variable=self.volume_var,
                                       command=self._on_volume_change, length=110)
        self.volume_scale.pack(side="left", padx=(2, 4))
        self.volume_scale.bind("<ButtonRelease-1>", self._on_volume_release)
        self.volume_label = tk.Label(row4, text="100", width=4, bg=panel,
                                     fg=c["fg"], font=("微软雅黑", 10))
        self.volume_label.pack(side="left", padx=(0, 8))

        _lbl(row4, "语音")
        self.voice_cb = ttk.Combobox(row4, state="readonly", width=34)
        self.voice_cb.pack(side="left", padx=(2, 0))
        self.voice_cb.bind("<<ComboboxSelected>>", self._on_voice_change)
        self.voice_cb["values"] = self._friendly_voices()

        # 整本语音缓存（Edge 神经语音）
        self.tts_cache_btn = RoundButton(row4, text=_T("整本缓存"), min_width=88,
                                         height=btn_h, command=self._open_cache_dialog)
        self.tts_cache_btn.pack(side="left", padx=(10, 0))

        # 定时停止朗读（分钟）
        self.timer_btn = RoundButton(row4, text=_T("定时"), min_width=76,
                                     height=btn_h, command=self._open_timer_dialog)
        self.timer_btn.pack(side="left", padx=(4, 0))

        # 工具条与阅读区之间的分隔线
        ttk.Separator(bar, orient="horizontal").pack(fill="x", pady=(1, 0))
    def _apply_settings_to_ui(self):
        self.font_cb["values"] = self._sorted_fonts()
        fam = self.settings.get("font_family")
        if fam not in self.font_cb["values"]:
            fam = "微软雅黑" if "微软雅黑" in self.font_cb["values"] else self.font_cb["values"][0]
        self.font_cb.set(fam)
        self.settings["font_family"] = fam
        try:
            self.font_bold_var.set(bool(self.settings.get("font_bold", False)))
        except Exception:
            pass
        self.size_label.configure(text=str(self.settings.get("font_size", 17)))
        self.spacing_label.configure(text=f"{self.settings.get('line_spacing', 1.5):.1f}")
        theme = self.settings.get("theme", "夜间")
        if theme not in THEMES:
            theme = "夜间"
        self.theme_cb.set(_T(theme))
        self.rate_var.set(int(self.settings.get("tts_rate", 200)))
        self.rate_label.configure(text=_format_multiplier(self.settings.get("tts_rate", 200)))
        self.tts.set_rate(self.settings.get("tts_rate", 200))
        _ls = _clamp_local_speed(self.settings.get("tts_local_speed", _DEFAULT_LOCAL_SPEED))
        self.settings["tts_local_speed"] = _ls
        self.local_speed_var.set(_ls)
        self.local_speed_label.configure(text=_format_local_speed(_ls))
        self.tts.set_local_speed(_ls)
        self.tts.set_sentence_gap(self.settings.get("tts_sentence_gap", 0.10))
        self.tts.set_read_chapter_title(bool(self.settings.get("tts_read_title", True)))
        _cg = float(self.settings.get("tts_chapter_gap", 0.80))
        self.tts.set_chapter_gap(_cg)
        self.chapter_gap_var.set(_cg)
        self.chapter_gap_label.configure(text=f"{_cg:.1f}s")
        self.gap_var.set(float(self.settings.get("tts_sentence_gap", 0.10)))
        self.gap_label.configure(text=f"{float(self.settings.get('tts_sentence_gap', 0.10)):.2f}")
        _vol = int(self.settings.get("volume", 100))
        self.volume_var.set(_vol)
        self.volume_label.configure(text=str(_vol))
        self.tts.set_volume(_vol)
        pm = int(self.settings.get("paragraph_mode", 1))
        if 1 <= pm <= 3:
            self.paragraph_cb.current(pm - 1)
        # 分页模式 / 正文简繁 / 点击翻页
        try:
            page_keys = ("scroll", "page", "slide", "cover")
            pmode = str(self.settings.get("page_mode", "scroll") or "scroll")
            self.page_cb.current(page_keys.index(pmode) if pmode in page_keys else 0)
            conv_keys = ("none", "s2t", "t2s")
            cmode = str(self.settings.get("text_convert", "none") or "none")
            self.convert_cb.current(conv_keys.index(cmode) if cmode in conv_keys else 0)
            self.tap_turn_var.set(bool(self.settings.get("page_tap_turn", True)))
        except Exception:
            pass
        voice = self.settings.get("tts_voice")
        voices = list(self.voice_cb["values"])
        idx = -1
        if voice and getattr(self, "_voice_ids", None):
            try:
                idx = self._voice_ids.index(voice)
            except ValueError:
                idx = -1
        if idx >= 0:
            self.voice_cb.current(idx)
            self.tts.set_voice(self._voice_ids[idx])
        elif voices:
            # 非中文界面默认本语言第一个音色；简体/繁体中文界面默认第一个本地（系统）语音
            if self.settings.get("ui_lang") not in ("zh", "zh_tw"):
                idx = 0
            else:
                idx = getattr(self, "_first_sapi_idx", 0)
            if idx >= len(voices):
                # no local voices -> rollback to first item
                idx = 0
            self.voice_cb.current(idx)
            self.tts.set_voice(self._voice_ids[idx])
        self._apply_theme(theme)
    def _sorted_fonts(self):
        fams = list(tkfont.families(self.root))
        ordered = [f for f in _PREFERRED_FONTS if f in fams]
        rest = [f for f in fams if f not in _PREFERRED_FONTS]
        return ordered + rest
    def _friendly_voices(self):
        # 默认本地（系统语音，离线可用）；Edge 语音作为可选（需联网）
        # 只显示当前界面语言的音色
        from .tts_engine import (
            EDGE_VOICES,
            EDGE_VOICES_EN,
            EDGE_VOICES_JA,
            EDGE_VOICES_KO,
        )
        _lang_voices = {
            "zh": EDGE_VOICES,
            "en": EDGE_VOICES_EN,
            "ja": EDGE_VOICES_JA,
            "ko": EDGE_VOICES_KO,
        }
        edge = list(_lang_voices.get(self.settings.get("ui_lang", "zh"), EDGE_VOICES))
        sapi = SpeechController.list_voices()
        self._voice_ids = []
        names = []
        for short, label in edge:
            self._voice_ids.append(short)
            names.append(f"Edge·{label} | {short}")
        self._first_sapi_idx = len(self._voice_ids)
        for v in sapi:
            self._voice_ids.append(v)
            name = v.split("\\")[-1] if "\\" in v else v
            names.append(f"{_T('本地')}·{name} | {v}")
        ext_cfg = self.settings.get("tts_engine_cfg") or {}
        if ext_cfg.get("enabled") and ext_cfg.get("voice_id"):
            self._voice_ids.insert(0, ext_cfg["voice_id"])
            names.insert(0, f"{_T('外部')}·{ext_cfg.get('label', 'TTS')}")
        return names
    def _apply_theme(self, theme):
        t = THEMES[theme]
        self.text.configure(bg=t["bg"], fg=t["fg"], insertbackground=t["fg"])
        self.text.tag_configure("tts", background=t["hl"])
        self._apply_scrollbar_theme(theme)
        self._apply_font()
    def _pane_min_width(self, path):
        try:
            if path == str(self._left):
                return 140
            if path == str(getattr(self, "chapter_panel", None)):
                return 150
        except Exception:
            pass
        return 320

    def _install_sash_drag(self):
        """分隔条改为先拖引导线，松开后再一次性调整布局（不在拖动中重绘）。"""
        p = self._inner_paned
        p.bind("<ButtonPress-1>", self._sash_press, add="+")
        p.bind("<B1-Motion>", self._sash_motion, add="+")
        p.bind("<ButtonRelease-1>", self._sash_release, add="+")

    def _sash_idx_at(self, x):
        try:
            panes = list(self._inner_paned.panes())
            for i in range(len(panes) - 1):
                pos = int(self._inner_paned.tk.call(str(self._inner_paned), "sashpos", i))
                if pos - 3 <= x <= pos + 8:
                    return i
        except Exception:
            pass
        return None

    def _sash_bounds(self, idx):
        p = self._inner_paned
        panes = [str(x) for x in p.panes()]
        if idx < 0 or idx >= len(panes) - 1:
            return 0, 0
        total = max(p.winfo_width(), 1)
        sw = 5
        left_bound = 0 if idx == 0 else int(p.tk.call(str(p), "sashpos", idx - 1)) + sw
        right_bound = total if idx == len(panes) - 2 else int(p.tk.call(str(p), "sashpos", idx + 1))
        lo = left_bound + self._pane_min_width(panes[idx])
        hi = right_bound - sw - self._pane_min_width(panes[idx + 1])
        if lo > hi:
            lo = hi = max(left_bound, min(right_bound - sw, (left_bound + right_bound - sw) // 2))
        return lo, hi

    def _sash_press(self, event):
        idx = self._sash_idx_at(event.x)
        if idx is None:
            return None
        lo, hi = self._sash_bounds(idx)
        self._sash_drag_idx = idx
        self._sash_drag_bounds = (lo, hi)
        self._sash_guide = tk.Frame(self._inner_paned, width=2, bd=0, highlightthickness=0,
                                    bg=UI_THEMES.get(self.settings.get("ui_theme", DEFAULT_UI_THEME),
                                                     UI_THEMES[DEFAULT_UI_THEME]).get("accent", "#4da3ff"))
        gx = max(lo, min(hi, event.x))
        self._sash_guide.place(x=gx, y=0, relheight=1)
        try:
            self._sash_guide.lift()
        except Exception:
            pass
        self._inner_paned.configure(cursor="sb_h_double_arrow")
        return "break"

    def _sash_motion(self, event):
        if self._sash_drag_idx is None or self._sash_guide is None:
            return None
        lo, hi = getattr(self, "_sash_drag_bounds", (0, 0))
        try:
            gx = event.x
        except Exception:
            gx = 0
        gx = max(lo, min(hi, gx))
        self._sash_guide.place_configure(x=gx, y=0, relheight=1)
        return "break"

    def _sash_release(self, event):
        if self._sash_drag_idx is None:
            return None
        idx = self._sash_drag_idx
        lo, hi = getattr(self, "_sash_drag_bounds", (0, 0))
        g = self._sash_guide
        self._sash_drag_idx = None
        self._sash_guide = None
        try:
            if g is not None:
                gx = int(g.place_info().get("x", event.x))
            else:
                gx = event.x
        except Exception:
            gx = event.x
        try:
            if g is not None:
                g.destroy()
        except Exception:
            pass
        try:
            self._inner_paned.configure(cursor="")
            target = max(lo, min(hi, gx))
            self._inner_paned.tk.call(str(self._inner_paned), "sashpos", idx, target)
        except Exception:
            pass
        return "break"

    def _clamp_inner_sashes(self):
        p = getattr(self, "_inner_paned", None)
        if p is None:
            return
        try:
            if not p.winfo_exists():
                return
            panes = [str(x) for x in p.panes()]
            n = len(panes) - 1
            total = p.winfo_width()
            if n <= 0 or total < 700:
                return
            sw = 5
            cur = []
            for i in range(n):
                cur.append(int(p.tk.call(str(p), "sashpos", i)))
            valid = all(0 < x < total for x in cur) and all(cur[i] < cur[i + 1] for i in range(n - 1))
            # 新加窗格时 ttk 尚未完成布局，sashpos 可能为 0 或重叠：恢复默认宽度
            if not valid:
                widths = []
                for path in panes:
                    if path == str(self._left):
                        widths.append(375)
                    elif path == str(getattr(self, "chapter_panel", None)):
                        widths.append(253)
                    else:
                        widths.append(0)
                rest = total - sw * n - sum(widths)
                if rest < 320 * widths.count(0):
                    for i, path in enumerate(panes):
                        if widths[i] == 375:
                            widths[i] = 260
                        elif widths[i] == 253:
                            widths[i] = 220
                    rest = total - sw * n - sum(widths)
                read_cnt = max(1, widths.count(0))
                widths = [max(200, rest // read_cnt) if w == 0 else w for w in widths]
                pos = 0
                for i in range(n):
                    pos += widths[i] + sw
                    try:
                        p.tk.call(str(p), "sashpos", i, pos)
                    except Exception:
                        pass
                return
            mins = [self._pane_min_width(path) for path in panes]
            total_min = sum(mins) + sw * n
            if total < total_min:
                scale = max(1, total - sw * n) / max(1, sum(mins))
                mins = [max(40, int(m * scale)) for m in mins]
            left = 0
            for i in range(n):
                right_min = sum(mins[i + 1:]) + sw * (n - i - 1)
                lo = left + mins[i]
                hi = total - right_min - sw
                if lo > hi:
                    lo = hi = max(left, min(total - sw, (left + total - sw) // 2))
                x = max(lo, min(hi, cur[i]))
                try:
                    p.tk.call(str(p), "sashpos", i, x)
                except Exception:
                    pass
                left = x + sw
        except Exception:
            pass

    def _make_scrollbar(self, parent, command, orient="vertical"):
        sb = make_skin_scrollbar(parent, command, orient)
        self._scrollbars.append(sb)
        return sb
    def _apply_scrollbar_theme(self, theme):
        """阅读区正文滚动条跟随书页配色（侧栏/弹窗滚动条跟随 UI 皮肤）。"""
        dark = theme == "夜间"
        _c = UI_THEMES.get(self.settings.get("ui_theme", DEFAULT_UI_THEME),
                           UI_THEMES[DEFAULT_UI_THEME])
        thumb = _c["slider"] if dark else "#000000"
        trough = _c["bg"] if dark else "#d8d8d8"
        arrow = _c["muted"] if dark else "#666666"
        try:
            st = ttk.Style(self.root)
            st.configure("Page.Vertical.TScrollbar", troughcolor=trough,
                         background=thumb, bordercolor=trough,
                         lightcolor=thumb, darkcolor=thumb, arrowcolor=arrow,
                         gripcount=0, arrowsize=10, relief="flat")
            st.map("Page.Vertical.TScrollbar",
                   background=[("active", _c["accent_hover"] if dark else "#333333")],
                   arrowcolor=[("active", _c["title"] if dark else "#000000")])
        except Exception:
            pass
    def _apply_font(self):
        fam = self.settings.get("font_family", "微软雅黑")
        size = int(self.settings.get("font_size", 17))
        ls = float(self.settings.get("line_spacing", 1.5))
        indent = round(size * 2.0) if self.settings.get("first_line_indent", True) else 0
        weight = "bold" if bool(self.settings.get("font_bold", False)) else "normal"
        self.text.configure(font=(fam, size, weight))
        self.text.tag_configure(
            "body",
            spacing1=0,
            spacing2=max(2, round(size * 0.32)),
            spacing3=max(3, round(size * 0.45 * ls)),
            lmargin1=indent,
            lmargin2=0,
        )
        # 章节标题样式：比正文大4号、加粗、居中、段后间距大
        self.text.tag_configure(
            "chapter_title",
            font=(fam, size + 4, "bold"),
            justify="center",
            spacing1=round(size * 0.5),
            spacing3=round(size * 1.2),
            lmargin1=0,
            lmargin2=0,
        )
        self._tag_body()
        self._repin_reading()
        # 分页模式：字号/行距/字体变化会改变每页能放多少显示行，必须重算页边界
        try:
            self._page_after_font()
        except Exception:
            pass
    def _apply_paragraph_mode(self, content):
        """压缩空行：1 不压缩（每段一行）/ 2 合并为一行（段间一个空行）/ 3 清理所有行（全文一行）。"""
        mode = int(self.settings.get("paragraph_mode", 1))
        if mode == 3:
            return content.replace("\n", "")
        paras = content.split("\n")
        if mode == 2:
            return "\n\n".join(paras)
        return content
    def _tag_body(self):
        try:
            # 只给正文部分加 body 标签，标题保留 chapter_title 样式
            body_start = f"{self._body_start_line}.0"
            self.text.tag_remove("body", "1.0", "end")
            self.text.tag_add("body", body_start, "end")
        except Exception:
            pass
    def _format_bytes(self, n):
        if n < 1024:
            return f"{n} B"
        if n < 1024 * 1024:
            return f"{n / 1024:.1f} KB"
        return f"{n / 1024 / 1024:.2f} MB"
    def _on_close(self):
        self.tts.stop()
        try:
            from .power_keep import reset as _power_reset
            _power_reset()
        except Exception:
            pass
        try:
            # 关闭时自动暂停所有书的音频缓存：保留进度，下次可「继续上次下载」，避免无用功
            self.tts.pause_all_book_cache()
        except Exception:
            pass
        # 关闭正在进行的批量导入
        try:
            self._import_worker_stop.set()
        except Exception:
            pass
        try:
            if self._fullscreen:
                self._exit_fullscreen()
        except Exception:
            pass
        try:
            self._save_now()
        except Exception:
            pass
        try:
            self._remember_main_geometry()
        except Exception:
            pass
        # 卸载多媒体键子类化，避免窗口销毁后残留回调
        try:
            self._on_media_keys_destroy()
        except Exception:
            pass
        try:
            self._on_winresize_destroy()
        except Exception:
            pass
        # 让常驻大小线程退出（daemon，唤醒一次即可自行返回），并停掉主线程轮询
        try:
            self._shelf_size_stop.set()
            self._shelf_size_wake.set()
            if getattr(self, "_shelf_poll_id", None):
                self.root.after_cancel(self._shelf_poll_id)
                self._shelf_poll_id = None
        except Exception:
            pass
        # 停掉 WebDAV 自动同步定时器
        try:
            if getattr(self, "_sync_timer_id", None):
                self.root.after_cancel(self._sync_timer_id)
                self._sync_timer_id = None
        except Exception:
            pass
        # 阅读统计收尾：停心跳、补尾段、落盘
        try:
            self._stats_close()
        except Exception:
            pass
        # 局域网同步服务收尾：关软件即关服务器（释放端口与线程），并停掉脏标记看门狗
        try:
            if getattr(self, "_lan_watch_id", None):
                self.root.after_cancel(self._lan_watch_id)
                self._lan_watch_id = None
        except Exception:
            pass
        try:
            self._lan_stop()
        except Exception:
            pass
        try:
            self._mcp_stop()
        except Exception:
            pass
        self.root.destroy()

# ============ Mixin 组装 ============
from .shelf_ui import ShelfMixin
from .new_shelf_ui import NewShelfMixin
from .book_meta_ui import BookMetaMixin
from .book_source_ui import BookSourceMixin
from .import_ui import ImportMixin
from .reader_ui import ReaderMixin
from .theme_ui import ThemeMixin
from .tts_ui import TtsMixin
from .dialog_ui import DialogMixin
from .cache_ui import CacheMixin
from .download_ui import DownloadMixin
from .shortcuts_ui import ShortcutsMixin
from .bookmark_ui import BookmarkMixin
from .search_ui import SearchMixin
from .media_keys import MediaKeysMixin
from .winresize_freeze import WinResizeFreezeMixin
from .engine_ui import EngineMixin
from .sync_ui import SyncMixin
from .stats_ui import StatsMixin
from .pronunciation_ui import PronunciationMixin
from .mcp_ui import McpMixin
from .i18n import T as _T


class NovelReaderApp(
    NovelReaderBase,
    NewShelfMixin,
    BookMetaMixin,
    BookSourceMixin,
    ShelfMixin,
    ImportMixin,
    ReaderMixin,
    ThemeMixin,
    TtsMixin,
    DialogMixin,
    CacheMixin,
    DownloadMixin,
    ShortcutsMixin,
    BookmarkMixin,
    SearchMixin,
    MediaKeysMixin,
    WinResizeFreezeMixin,
    EngineMixin,
    SyncMixin,
    StatsMixin,
    PronunciationMixin,
    McpMixin,
):
    """多多朗读主应用（由基类 + 各功能 Mixin 组装，行为与原单文件一致）。"""
    pass

