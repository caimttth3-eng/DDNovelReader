# -*- coding: utf-8 -*-
"""整本缓存下载管理器：多书任务列表 / 章节选择 / 暂停继续 / 继续上次 / 自动关机（从 gui.py 拆分的 Mixin 之一）。"""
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

from . import dpi as _dpi
from . import __version__, book_loader
from .content_key import (
    RATE_MIN as _RATE_MIN,
    RATE_MAX as _RATE_MAX,
    format_multiplier as _format_multiplier,
)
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
from .i18n import T as _T
from .skin import make_skin_scrollbar
from .constants import (
    make_scrollbar,
    THEMES,
    UI_THEMES,
    FILE_TYPES,
    _PREFERRED_FONTS,
    CF_HDROP,
    GMEM_MOVEABLE,
    GMEM_ZEROINIT,
    _copy_files_to_clipboard,
)

class DownloadMixin:
    """整本缓存下载管理器：多书任务列表 / 章节选择 / 暂停继续 / 继续上次 / 自动关机"""
    def _ensure_gptsovits_for_cache(self, on_ready=None):
        """GPT-SoVITS 引擎缓存前：目录未填→引导去设置（返回 False）；
        填过但服务没启动→弹动画窗后台启动，就绪后回调 on_ready()（返回 False，表示稍后自动继续）；
        服务已就绪→返回 True 可继续缓存。不阻塞 UI。"""
        try:
            if getattr(self.tts, "is_gptsovits_active", lambda: False)():
                from . import tts_engine
                root = (self.settings or {}).get("gptsovits_root", "")
                if not root or not os.path.isdir(root):
                    if messagebox.askyesno(
                            _T("提示"),
                            _T("使用 GPT-SoVITS 前需要先选择它的根目录（设置→语音引擎→GPT-SoVITS）。现在去设置？"),
                            parent=getattr(self, "_cache_book_dlg", None)):
                        self._show_engines_dialog()
                    return False
                if tts_engine._gptsovits_port_open():
                    return True
                if getattr(self, "_gptsovits_starting", False):
                    return False  # 已在启动中，动画窗还开着
                parent = getattr(self, "_cache_book_dlg", None)

                self._gptsovits_starting = True

                def _done(ok, why):
                    if not ok:
                        msg = {
                            "no_python": _T("在所选 GPT-SoVITS 目录的 runtime 里没找到 Python（需要 GPT-SoVITS 集成包，不是源码解压）"),
                            "launch_error": _T("GPT-SoVITS 服务启动失败，请到语音引擎里点「一键启动」看具体提示"),
                            "timeout": _T("GPT-SoVITS 服务启动超时（60 秒），请到语音引擎里检查目录是否正确"),
                        }.get(why, _T("GPT-SoVITS 服务不可用"))
                        messagebox.showinfo(_T("提示"), msg, parent=parent)
                        return
                    if on_ready:
                        try:
                            on_ready()
                        except Exception:
                            pass

                self._show_gptsovits_starting(_done)
                return False
        except Exception:
            pass
        return True
    def _cache_params_text(self, rate=None):
        """当前缓存参数行文案；rate 不传时取 settings 中的当前请求语速。"""
        voice_name = self.settings.get("tts_voice", "")
        if rate is None:
            rate = self.settings.get("tts_rate", 200)
        rate_val = _format_multiplier(rate)
        gap_val = self.settings.get("tts_sentence_gap", 0.5)
        return _T("当前缓存参数：语音 {v} | 语速 {r} | 停顿 {g}s  ⚠️ 缓存开始后请勿更改，否则新缓存将不命中").format(v=voice_name, r=rate_val, g=gap_val)

    def _refresh_cache_params_label(self):
        """语音/停顿等缓存参数变化时刷新整本缓存窗口的参数行（窗口未打开则静默跳过）。"""
        lbl = getattr(self, "_cache_params_label", None)
        if lbl is None:
            return
        try:
            if lbl.winfo_exists():
                lbl.configure(text=self._cache_params_text())
        except Exception:
            pass

    def _sync_cache_rate_ui(self, rate=None):
        """请求语速变化时同步整本缓存窗口的数值标签与参数行（滑块与工具栏共用 rate_var）。"""
        if rate is None:
            rate = self.settings.get("tts_rate", 200)
        lbl = getattr(self, "_cache_rate_label", None)
        if lbl is not None:
            try:
                if lbl.winfo_exists():
                    lbl.configure(text=_format_multiplier(rate))
            except Exception:
                pass
        plbl = getattr(self, "_cache_params_label", None)
        if plbl is not None:
            try:
                if plbl.winfo_exists():
                    plbl.configure(text=self._cache_params_text(rate))
            except Exception:
                pass

    def _open_cache_dialog(self):
        """整本缓存管理窗口（下载管理器）：列出书架所有书，多本可同时缓存。"""
        if getattr(self, "_cache_dlg", None) and self._cache_dlg.winfo_exists():
            try:
                self._cache_dlg.lift()
            except Exception:
                pass
            return
        self._cache_mgr_target_bid = None
        self._cache_mgr_target_book = None

        win = tk.Toplevel(self.root)
        win.title(_T("整本缓存管理（多书）"))
        _dpi.geometry(win, "880x600")
        _dpi.minsize(win, 720, 460)
        win.transient(self.root)
        self._center_window(win)
        self._cache_dlg = win

        tk.Label(
            win,
            text=_T("整本缓存：每本书一条任务，可多本同时缓存；音频体积较大，请慎用。双击或点「章节选择」进入章节。"),
            fg="#b00020", font=("微软雅黑", 9), anchor="w", wraplength=840,
        ).pack(fill="x", padx=12, pady=(8, 2))

        bar = tk.Frame(win)
        bar.pack(fill="x", padx=12, pady=4)
        tk.Button(bar, text=_T("全部开始/继续"), width=12, command=self._cache_mgr_all_start).pack(side="left")
        tk.Button(bar, text=_T("全部暂停"), width=10, command=self._cache_mgr_all_pause).pack(side="left", padx=4)

        frame = tk.Frame(win)
        frame.pack(fill="both", expand=True, padx=12, pady=2)
        tree = ttk.Treeview(
            frame, columns=("title", "status", "progress", "size"),
            show="headings", selectmode="extended",
        )
        tree.heading("title", text=_T("书名"))
        tree.heading("status", text=_T("状态"))
        tree.heading("progress", text=_T("进度"))
        tree.heading("size", text=_T("缓存大小"))
        tree.column("title", width=250, anchor="w")
        tree.column("status", width=110, anchor="center")
        tree.column("progress", width=275, anchor="center")
        tree.column("size", width=100, anchor="center")

        def _tree_yview(*args):
            tree.yview(*args)
            try:
                self._cache_prog_overlay.schedule()
            except Exception:
                pass

        sb = make_skin_scrollbar(frame, _tree_yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tree.tag_configure("caching", foreground="#1a6bbd")
        tree.tag_configure("paused", foreground="#c0392b")
        tree.tag_configure("done", foreground="#1a7a3a")
        tree.tag_configure("limited", foreground="#1a7a3a")
        tree.tag_configure("building", foreground="#8a6d00")
        tree.tag_configure("cur", background="#e6effb")
        tree.bind("<Double-1>", lambda e: self._cache_mgr_open_selected())
        tree.bind("<Button-3>", self._cache_mgr_menu)
        self._cache_tree = tree
        self._cache_prog_data = {}
        # 进度列：Canvas 叠加绘制圆角渐变胶囊进度条（青→紫）+ 右侧文字
        try:
            from .progress_overlay import TreeProgressOverlay

            def _prog_menu_cb(_iid, ev):
                from types import SimpleNamespace
                ov = getattr(self, "_cache_prog_overlay", None)
                self._cache_mgr_menu(SimpleNamespace(
                    x=ev.x + (ov.col_x if ov is not None else 0),
                    y=ev.y + (ov.offset_y if ov is not None else 0),
                    x_root=ev.x_root, y_root=ev.y_root))

            self._cache_prog_overlay = TreeProgressOverlay(
                self, tree, frame, "progress",
                on_double=lambda _iid: self._cache_mgr_open_selected(),
                on_menu=_prog_menu_cb)
        except Exception:
            self._cache_prog_overlay = None

        ops = tk.Frame(win)
        ops.pack(fill="x", padx=12, pady=6)
        row1 = tk.Frame(ops)
        row1.pack(fill="x")
        self._cache_mgr_play_btn = tk.Button(row1, text=_T("▶ 开始/继续"), width=13, command=self._cache_mgr_start)
        self._cache_mgr_play_btn.pack(side="left")
        self._cache_mgr_stop_btn = tk.Button(row1, text=_T("停止"), width=8, command=self._cache_mgr_stop, state="disabled")
        self._cache_mgr_stop_btn.pack(side="left", padx=(6, 0))
        tk.Button(row1, text=_T("章节选择…"), width=12, command=self._cache_mgr_open_selected).pack(side="left", padx=(6, 0))
        tk.Button(row1, text=_T("验证补全"), width=10, command=self._cache_mgr_verify).pack(side="left", padx=(6, 0))
        row2 = tk.Frame(ops)
        row2.pack(fill="x", pady=(6, 0))
        self._cache_merge_btn = tk.Button(row2, text=_T("合并音频"), width=12, command=self._cache_mgr_merge_choose, state="disabled")
        self._cache_merge_btn.pack(side="left")
        tk.Button(row2, text=_T("删除音频缓存"), width=14, command=self._cache_mgr_delete_audio).pack(side="left", padx=(6, 0))
        tk.Button(row2, text=_T("关闭"), width=8, command=win.destroy).pack(side="right")

        wk = tk.Frame(win)
        wk.pack(fill="x", padx=12, pady=(2, 0))
        tk.Label(wk, text=_T("总线程数："), font=("微软雅黑", 9)).pack(side="left")
        self._cache_workers_var = tk.StringVar(
            value=str(self.storage.get_setting("tts_cache_workers", 6)))
        wbox = ttk.Combobox(
            wk, textvariable=self._cache_workers_var,
            values=("3", "4", "5", "6", "8", "10", "12"),
            width=4, state="readonly", font=("微软雅黑", 9))
        wbox.pack(side="left")
        wbox.bind("<<ComboboxSelected>>", lambda e: self._cache_workers_save())
        tk.Label(
            wk, text=_T("直接朗读预取与整本缓存共用这个总线程数，自动动态分配；超过 6 易被微软限流。"),
            fg="#b00020", font=("微软雅黑", 8),
        ).pack(side="left", padx=8)

        # 请求语速滑块：范围/步进/显示与主工具栏一致，共用 rate_var 双向同步
        rate_row = tk.Frame(win)
        rate_row.pack(fill="x", padx=12, pady=(6, 0))
        tk.Label(rate_row, text=_T("请求语速"), font=("微软雅黑", 9)).pack(side="left")
        self._cache_rate_scale = ttk.Scale(
            rate_row, from_=_RATE_MIN, to=_RATE_MAX,
            variable=self.rate_var, command=self._on_rate_change,
            length=110,
        )
        self._cache_rate_scale.pack(side="left", padx=(6, 4))
        self._cache_rate_scale.bind("<ButtonRelease-1>", self._on_rate_release)
        self._cache_rate_label = tk.Label(
            rate_row, text=_format_multiplier(self.settings.get("tts_rate", 200)),
            width=5, font=("微软雅黑", 10), anchor="w",
        )
        self._cache_rate_label.pack(side="left")

        # 显示当前缓存参数
        self._cache_params_label = tk.Label(
            win,
            text=self._cache_params_text(),
            fg="#8a5a00", font=("微软雅黑", 9), anchor="w", wraplength=840,
        )
        self._cache_params_label.pack(fill="x", padx=12, pady=(4, 2))

        self._cache_mgr_status = tk.Label(win, text="", anchor="w", fg="#666666", font=("微软雅黑", 9))
        self._cache_mgr_status.pack(fill="x", padx=12, pady=(0, 8))

        self._cache_mgr_refresh_rows()
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.after(80, lambda: getattr(self, "_cache_prog_overlay", None) and self._cache_prog_overlay.schedule())
        win.after(400, self._cache_mgr_tick, win)
    @staticmethod
    def _cache_bar_str(pct, width=20):
        """精细进度条：20 格 + 1/8 精度尾块，比粗字符条平滑。"""
        pct = max(0.0, min(100.0, float(pct)))
        filled = pct / 100.0 * width
        full = int(filled)
        s = "█" * full
        rest = width - full
        if rest > 0:
            frac = filled - full
            if frac >= 0.5 / 8:  # 过半 1/8 才画尾块，避免闪动
                idx = min(7, int(frac * 8))
                s += "▏▎▍▌▋▊▉█"[idx]
                rest -= 1
            s += "░" * rest
        return s
    def _cache_book_chapter_counts(self, bid, meta, st):
        """返回 (本批覆盖章数, 全书章数)；无法确定时返回 0。"""
        book_ch = 0
        try:
            book_ch = len((meta or {}).get("chapter_titles") or []) or int((meta or {}).get("chapter_count") or 0)
        except Exception:
            book_ch = 0
        if book_ch <= 0:
            try:
                if bid == getattr(self, "current_bid", None) and getattr(self, "book", None) is not None:
                    book_ch = len(getattr(self.book, "chapters", []) or [])
            except Exception:
                book_ch = 0
        cov_ch = 0
        try:
            cov_ch = int((st or {}).get("chapters_covered") or 0)
        except Exception:
            cov_ch = 0
        if book_ch > 0 and cov_ch > book_ch:
            cov_ch = book_ch
        return max(0, cov_ch), max(0, book_ch)
    def _cache_mgr_state_of(self, bid, meta=None):
        try:
            st = self.tts.book_cache_status(bid)
        except Exception:
            st = None
        if not st:
            # 无正在运行的任务：读历史进度索引（重启/已结束后也能显示进度）
            try:
                st = self.tts.book_cache_history(bid)
            except Exception:
                st = None
        state = st["state"] if st else None
        if state == "caching":
            return _T(_T("● 下载中")), "caching", st
        if state == "building":
            return _T(_T("⏳ 准备中…")), "building", st
        if state == "paused":
            return _T(_T("⏸ 已暂停")), "paused", st
        if state == "done":
            return _T("✔ 已完成"), "done", st
        if state == "auto_limited":
            cov_ch, _book_ch = self._cache_book_chapter_counts(bid, meta or {}, st)
            if cov_ch > 0:
                return _T("✔ 自动缓存 {n} 章").format(n=cov_ch), "limited", st
            return _T("✔ 自动缓存完成"), "limited", st
        if state == "cancelled":
            return _T("已取消"), "", st
        return _T("未开始"), "", st
    def _cache_mgr_row_values(self, bid, meta):
        stat_s, tag, st = self._cache_mgr_state_of(bid, meta)
        if st and st.get("total"):
            d, t = st["done"], st["total"]
            batch_pct = (d / t * 100) if t else 0
            cov_ch, book_ch = self._cache_book_chapter_counts(bid, meta, st)
            partial_ch = cov_ch > 0 and book_ch > 0 and cov_ch < book_ch
            if partial_ch:
                # 自动限章/手动只选了部分章节：进度按全书章节覆盖比例显示，
                # 不能把“本批 100 章下完”显示成全书 100%。
                if st.get("state") in ("auto_limited", "done"):
                    pct = cov_ch / book_ch * 100
                else:
                    pct = batch_pct * cov_ch / book_ch
                prog_s = ""  # 进度列由叠加 Canvas 绘制（胶囊进度条 + 文字）
                prog_payload = (
                    pct,
                    _T("{pct}% · {done}/{total} 章").format(
                        pct=f"{pct:.0f}", done=cov_ch, total=book_ch),
                )
            else:
                pct = batch_pct
                prog_s = ""  # 进度列由叠加 Canvas 绘制（胶囊进度条 + 文字）
                prog_payload = (pct, f"{pct:.0f}% · {d}/{t}")
        else:
            size0 = self.tts.tts_cache_size(bid)
            txt = _T("已缓存 {size}").format(size=self._format_bytes(size0)) if size0 else "-"
            prog_s = ""
            prog_payload = (None, txt)
        try:
            if not hasattr(self, "_cache_prog_data"):
                self._cache_prog_data = {}
            self._cache_prog_data[bid] = prog_payload
        except Exception:
            pass
        size = self.tts.tts_cache_size(bid)
        size_s = self._format_bytes(size) if size else "-"
        title = meta.get("title") or os.path.basename(meta.get("path", ""))
        if bid == self.current_bid:
            tag = (tag + " cur").strip()
        return (title, stat_s, prog_s, size_s), tag
    def _cache_mgr_refresh_rows(self):
        tree = self._cache_tree
        tree.delete(*tree.get_children())
        for bid, meta in self.storage.all_books().items():
            vals, tag = self._cache_mgr_row_values(bid, meta)
            tree.insert("", "end", iid=bid, values=vals, tags=(tag,))
        self._cache_mgr_update_status()
        try:
            ov = getattr(self, "_cache_prog_overlay", None)
            if ov is not None:
                ov.set_data(getattr(self, "_cache_prog_data", {}))
        except Exception:
            pass
    def _cache_mgr_update_status(self):
        try:
            books = self.storage.all_books()
            caching = sum(1 for b in books if self._is_caching(b))
            total = self.tts.tts_cache_size()
            sel = len(self._cache_tree.selection()) if hasattr(self, "_cache_tree") else 0
            self._cache_mgr_status.configure(
                text=_T("已选 {sel} 本 · 缓存中 {caching} 本 · 音频缓存总大小 {size}").format(sel=sel, caching=caching, size=self._format_bytes(total))
            )
        except Exception:
            pass
    def _is_caching(self, bid):
        try:
            st = self.tts.book_cache_status(bid)
            return st and st["state"] in ("caching", "building")
        except Exception:
            return False
    def _cache_mgr_tick(self, win):
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        try:
            tree = self._cache_tree
            for bid, meta in self.storage.all_books().items():
                if not tree.exists(bid):
                    continue
                vals, tag = self._cache_mgr_row_values(bid, meta)
                tree.item(bid, values=vals, tags=(tag,))
            self._cache_mgr_update_status()
            self._cache_mgr_update_ops_btn()
            ov = getattr(self, "_cache_prog_overlay", None)
            if ov is not None:
                ov.set_data(getattr(self, "_cache_prog_data", {}))
        except Exception:
            pass
        try:
            if win.winfo_exists():
                win.after(400, self._cache_mgr_tick, win)
        except Exception:
            pass
    def _cache_mgr_selected_bids(self):
        try:
            return list(self._cache_tree.selection())
        except Exception:
            return []
    def _cache_mgr_start_one(self, bid, chapter_indices=None):
        """开始/继续：暂停中→恢复；缓存中→跳过；其余→从历史进度续传（已缓存自动跳过）。"""
        meta = self.storage.get_book(bid)
        if not meta:
            return

        def worker():
            try:
                if bid == self.current_bid and self.book is not None:
                    book = self.book
                elif bid in self._cache:
                    book = self._cache[bid]
                else:
                    book = self._load_book(meta["path"])
                try:
                    st = self.tts.book_cache_status(bid)
                except Exception:
                    st = None
                if st and st["state"] == "paused":
                    self.tts.resume_book_cache(bid)
                    return
                if st and st["state"] in ("caching", "building"):
                    return  # 已在下载，无需重复开始
                st = self.tts.start_book_cache(book, bid, chapter_indices, resume=True)
                if st and st.get("state") == "unsupported":
                    self.root.after(0, lambda: messagebox.showinfo(
                        _T("提示"), _T("整本缓存仅支持 Edge 神经语音（如晓晓/云希等）。\n请在「语音」下拉框选择 Edge 音色后再试。")))
            except Exception as e:
                self.root.after(0, lambda e=e: messagebox.showinfo(_T("提示"), _T("缓存失败：{e}").format(e=e)))
        threading.Thread(target=worker, daemon=True).start()
    def _cache_mgr_start(self):
        bids = self._cache_mgr_selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先在列表中选择至少一本书"), parent=self._cache_dlg)
            return
        for bid in bids:
            self._cache_mgr_start_one(bid)
    def _cache_mgr_all_start(self):
        for bid in list(self.storage.all_books().keys()):
            self._cache_mgr_start_one(bid)
        self._cache_mgr_refresh_rows()
    def _cache_mgr_pause(self):
        for bid in self._cache_mgr_selected_bids():
            self.tts.pause_book_cache(bid)
    def _cache_mgr_all_pause(self):
        for bid in list(self.storage.all_books().keys()):
            self.tts.pause_book_cache(bid)
    def _cache_mgr_stop(self):
        """停止选中书的缓存任务（终止线程，已缓存文件保留，进度保存可续传）。"""
        for bid in self._cache_mgr_selected_bids():
            self.tts.cancel_book_cache(bid)
    def _cache_mgr_is_paused(self, bid):
        try:
            st = self.tts.book_cache_status(bid)
            return bool(st and st["state"] == "paused")
        except Exception:
            return False
    def _cache_mgr_is_done(self, bid):
        try:
            st = self.tts.book_cache_status(bid)
            return bool(st and st["state"] == "done")
        except Exception:
            return False
    def _cache_mgr_is_fully_cached(self, bid):
        """整本缓存是否 100% 完成（运行中状态或重启后的历史进度都算）。"""
        try:
            st = self.tts.book_cache_status(bid) or self.tts.book_cache_history(bid)
            if not st:
                return False
            total = int(st.get("total", 0) or 0)
            done = int(st.get("done", 0) or 0)
            if not (total > 0 and done >= total
                    and st.get("state") in ("done", "paused")
                    and not bool(st.get("auto_limited"))):
                return False
            cov_ch = int(st.get("chapters_covered") or 0)
            if cov_ch > 0:
                total_ch = 0
                try:
                    meta = self.storage.get_book(bid) if hasattr(self, "storage") else None
                    total_ch = len((meta or {}).get("chapter_titles") or []) or int((meta or {}).get("chapter_count") or 0)
                except Exception:
                    total_ch = 0
                if total_ch > 0 and cov_ch < total_ch:
                    return False
            return True
        except Exception:
            return False
    def _cache_mgr_update_ops_btn(self):
        """智能播放键 + 停止键 + 章节音频按钮状态刷新（自动检测选中任务状态）。"""
        try:
            bids = self._cache_mgr_selected_bids()
            play = self._cache_mgr_play_btn
            stop = self._cache_mgr_stop_btn
            mbtn = getattr(self, "_cache_merge_btn", None)
            if mbtn is not None:
                mbtn.configure(state="normal" if (len(bids) == 1 and self._cache_mgr_is_fully_cached(bids[0])) else "disabled")
            if not bids:
                play.configure(text=_T("▶ 开始/继续"), command=self._cache_mgr_start, state="disabled")
                stop.configure(state="disabled")
                return
            has_active = any(self._is_caching(b) for b in bids)
            has_paused = any(self._cache_mgr_is_paused(b) for b in bids)
            all_done = all(self._cache_mgr_is_done(b) for b in bids)
            if has_active:
                play.configure(text=_T("⏸ 暂停"), command=self._cache_mgr_pause, state="normal")
            else:
                play.configure(text=_T("▶ 开始/继续"), command=self._cache_mgr_start, state="normal")
            if all_done:
                play.configure(text=_T(_T("✔ 已完成")), command=None, state="disabled")
                stop.configure(state="disabled")
            else:
                stop.configure(state="normal" if (has_active or has_paused) else "disabled")
        except Exception:
            pass
    def _cache_mgr_verify(self):
        """验证选中书的整本语音缓存：重建任务列表，扫描磁盘，报告缺失并支持一键补全。"""
        bids = self._cache_mgr_selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先在列表中选择至少一本书"), parent=self._cache_dlg)
            return
        wait = tk.Toplevel(self.root)
        wait.title(_T("验证中"))
        wait.transient(self.root)
        wait.attributes("-topmost", True)
        self._center_window(wait)
        tk.Label(wait, text=_T("正在验证缓存完整性，请稍候…\n（百万字书需数秒）"),
                 font=("微软雅黑", 10), padx=30, pady=20).pack()
        wait.update()

        def worker():
            results = []
            for bid in bids:
                try:
                    meta = self.storage.get_book(bid) or {}
                    if bid == self.current_bid and self.book is not None:
                        book = self.book
                    elif bid in self._cache:
                        book = self._cache[bid]
                    else:
                        book = self._load_book(meta.get("path", ""))
                    r = self.tts.verify_book_cache(book, bid)
                    results.append((bid, meta, r))
                except Exception as e:
                    results.append((bid, {}, {"error": str(e)}))
            self.root.after(0, lambda: self._cache_mgr_verify_done(wait, results))

        threading.Thread(target=worker, daemon=True).start()

    def _cache_mgr_verify_done(self, wait, results):
        try:
            wait.destroy()
        except Exception:
            pass
        win = tk.Toplevel(self.root)
        win.title(_T("缓存验证结果"))
        _dpi.geometry(win, "660x500")
        _dpi.minsize(win, 580, 360)
        win.transient(self.root)
        self._center_window(win)
        tk.Label(win, text=_T("整本语音缓存验证结果（按当前分章 / 音色 / 语速重建任务列表，与磁盘逐句比对）"),
                 fg="#555555", font=("微软雅黑", 9), anchor="w", wraplength=620).pack(fill="x", padx=12, pady=(8, 2))
        frm = tk.Frame(win)
        frm.pack(fill="both", expand=True, padx=12, pady=4)
        for bid, meta, r in results:
            title = meta.get("title") or os.path.basename(meta.get("path", ""))
            card = tk.Frame(frm, bd=1, relief="groove")
            card.pack(fill="x", pady=4)
            if "error" in r:
                tk.Label(card, text=_T("《%s》 验证失败：%s") % (title, r["error"]), fg="#b00020",
                         font=("微软雅黑", 9), anchor="w", wraplength=600).pack(padx=8, pady=4)
                continue
            total = r.get("total", 0)
            miss = r.get("missing_count", 0)
            if r.get("complete"):
                tk.Label(card, text=_T("《%s》 ✔ 完整：%d 句全部存在，无缺失。") % (title, total),
                         fg="#1a7a3a", font=("微软雅黑", 10), anchor="w").pack(padx=8, pady=(6, 6))
            else:
                chs = sorted((r.get("chapters") or {}).items())
                ch_txt = "、".join(_T("第 {n} 章").format(n=c + 1) for c, _ in chs[:12])
                if len(chs) > 12:
                    ch_txt += " " + _T("等 {n} 章").format(n=len(chs))
                tk.Label(card, text=_T("《%s》 共 %d 句，缺失 %d 句（分布在 %d 章）：%s")
                         % (title, total, miss, len(chs), ch_txt),
                         fg="#b00020", font=("微软雅黑", 10), anchor="w", wraplength=580).pack(padx=8, pady=(6, 2))
                tk.Button(card, text=_T("立即补全缺失"), width=14,
                          command=lambda bid=bid, r=r, w=win: self._cache_mgr_fill(bid, r, w)
                          ).pack(anchor="w", padx=8, pady=(0, 6))
        tk.Button(win, text=_T("关闭"), width=10, command=win.destroy).pack(pady=8)

    def _cache_mgr_fill(self, bid, r, result_win=None):
        """对验证结果中的缺失任务启动补全下载（只下载缺失句子）。启动后关闭验证结果窗。"""
        missing = r.get("missing") or []
        if not missing:
            messagebox.showinfo(_T("提示"), _T("没有需要补全的任务"), parent=result_win or self.root)
            return

        def worker():
            try:
                meta = self.storage.get_book(bid) or {}
                if bid == self.current_bid and self.book is not None:
                    book = self.book
                elif bid in self._cache:
                    book = self._cache[bid]
                else:
                    book = self._load_book(meta.get("path", ""))
                self.tts.fill_missing_cache(book, bid, missing)
            except Exception as e:
                self.root.after(0, lambda e=e: messagebox.showinfo(_T("提示"), _T("补全失败：{e}").format(e=e), parent=self.root))

        threading.Thread(target=worker, daemon=True).start()
        try:
            if result_win is not None:
                result_win.destroy()
        except Exception:
            pass
        messagebox.showinfo(_T("提示"), _T("补全任务已启动（仅下载缺失句），可在下载管理器中查看进度。"), parent=self.root)
        try:
            self._cache_mgr_refresh_rows()
        except Exception:
            pass

    def _cache_mgr_merge_choose(self):
        """点击「合并音频」后先选择：单张合并 / 整本合并。"""
        bids = self._cache_mgr_selected_bids()
        if len(bids) != 1:
            messagebox.showinfo(_T("提示"), _T("请先选择一本整本缓存 100% 完成的书"), parent=self._cache_dlg)
            return
        if not self._cache_mgr_is_fully_cached(bids[0]):
            messagebox.showinfo(_T("提示"), _T("只有整本缓存 100% 完成的书才能生成章节音频"), parent=self._cache_dlg)
            return
        dlg = tk.Toplevel(self._cache_dlg)
        dlg.title(_T("合并音频"))
        _dpi.geometry(dlg, "320x150")
        dlg.resizable(False, False)
        dlg.transient(self._cache_dlg)
        self._center_window(dlg)
        tk.Label(dlg, text=_T("请选择合并方式"), font=("微软雅黑", 10)).pack(pady=(18, 12))
        row = tk.Frame(dlg)
        row.pack()
        def pick(mode):
            try:
                dlg.destroy()
            except Exception:
                pass
            self._cache_mgr_merge_open(mode)
        tk.Button(row, text=_T("单张合并"), width=12, command=lambda: pick("chapters")).pack(side="left", padx=8)
        tk.Button(row, text=_T("整本合并"), width=12, command=lambda: pick("whole")).pack(side="left", padx=8)
        tk.Button(dlg, text=_T("取消"), width=10, command=dlg.destroy).pack(pady=(14, 8))

    # ---------- 章节音频合并（把已 100% 缓存的逐句 mp3 按章合并） ----------
    def _cache_mgr_merge_open(self, mode="chapters"):
        mode = "whole" if str(mode).lower() == "whole" else "chapters"
        bids = self._cache_mgr_selected_bids()
        if len(bids) != 1:
            messagebox.showinfo(_T("提示"), _T("请先选择一本整本缓存 100% 完成的书"), parent=self._cache_dlg)
            return
        bid = bids[0]
        if not self._cache_mgr_is_fully_cached(bid):
            messagebox.showinfo(_T("提示"), _T("只有整本缓存 100% 完成的书才能生成章节音频"), parent=self._cache_dlg)
            return
        meta = self.storage.get_book(bid) or {}
        default_title = meta.get("title") or ""
        if bid == self.current_bid and self.book is not None:
            default_title = default_title or self.book.title
        if not default_title:
            default_title = os.path.splitext(os.path.basename(meta.get("path", "") or ""))[0]
        default_out = self.storage.get_setting("merge_output_dir", "") or os.path.join(
            os.path.expanduser("~"), "DDNovelReader", "merged")

        win = tk.Toplevel(self.root)
        win.title(_T("整本合并") if mode == "whole" else _T("单张合并"))
        _dpi.geometry(win, "640x360")
        win.resizable(False, False)
        win.transient(self.root)
        self._center_window(win)

        desc = _T("把已缓存好的语音全书合并为一个 mp3 文件。") if mode == "whole" else _T("把已缓存好的语音按章节合并为每章一个 mp3 文件。")
        tk.Label(win, text=desc, anchor="w", font=("微软雅黑", 9)).pack(fill="x", padx=14, pady=(12, 6))

        row1 = tk.Frame(win)
        row1.pack(fill="x", padx=14, pady=4)
        tk.Label(row1, text=_T("输出目录："), width=10, anchor="w").pack(side="left")
        out_var = tk.StringVar(value=default_out)
        tk.Entry(row1, textvariable=out_var).pack(side="left", fill="x", expand=True)

        def browse():
            d = filedialog.askdirectory(initialdir=out_var.get() or os.path.expanduser("~"), parent=win)
            if d:
                out_var.set(d)

        tk.Button(row1, text=_T("浏览…"), width=7, command=browse).pack(side="left", padx=(6, 0))

        row2 = tk.Frame(win)
        row2.pack(fill="x", padx=14, pady=4)
        tk.Label(row2, text=_T("文件名前缀："), width=10, anchor="w").pack(side="left")
        prefix_var = tk.StringVar(value=default_title)
        tk.Entry(row2, textvariable=prefix_var).pack(side="left", fill="x", expand=True)

        hint = _T("默认使用书名，可自行修改；输出文件名为「前缀.mp3」。") if mode == "whole" else _T("默认使用书名，可自行修改；输出文件名为「前缀_章号.mp3」。")
        tk.Label(win, text=hint, anchor="w", fg="#666666", font=("微软雅黑", 8)).pack(fill="x", padx=14)

        status_var = tk.StringVar(value=_T("尚未开始"))
        tk.Label(win, textvariable=status_var, anchor="w", justify="left", wraplength=600,
                 fg="#1a6bbd", font=("微软雅黑", 9)).pack(fill="x", padx=14, pady=(10, 2))
        bar = ttk.Progressbar(win, maximum=100, value=0)
        bar.pack(fill="x", padx=14, pady=4)

        btns = tk.Frame(win)
        btns.pack(fill="x", padx=14, pady=(10, 12))
        start_btn = tk.Button(btns, text=_T("开始合并"), width=12)
        pause_btn = tk.Button(btns, text=_T("暂停"), width=10, state="disabled")
        close_btn = tk.Button(btns, text=_T("关闭"), width=8)
        start_btn.pack(side="left", padx=(0, 6))
        pause_btn.pack(side="left", padx=6)
        close_btn.pack(side="right")

        def on_start():
            out_dir = out_var.get().strip()
            prefix = prefix_var.get().strip() or default_title
            if not out_dir:
                messagebox.showinfo(_T("提示"), _T("请先选择输出目录"), parent=win)
                return
            if not prefix:
                messagebox.showinfo(_T("提示"), _T("请填写文件名前缀"), parent=win)
                return
            self.storage.set_setting("merge_output_dir", out_dir)
            start_btn.configure(state="disabled")
            status_var.set(_T("准备中…"))

            def worker():
                try:
                    if bid == self.current_bid and self.book is not None:
                        book = self.book
                    elif bid in self._cache:
                        book = self._cache[bid]
                    else:
                        book = self._load_book(meta.get("path", ""))
                    self.tts.start_chapter_merge(book, bid, out_dir, prefix, mode=mode)
                except Exception as e:
                    self.root.after(0, lambda e=e: status_var.set(_T("启动失败：{e}").format(e=e)))
                    self.root.after(0, lambda: start_btn.configure(state="normal"))

            threading.Thread(target=worker, daemon=True).start()

        def on_pause():
            self.tts.pause_chapter_merge(bid)

        def on_close():
            try:
                win.destroy()
            except Exception:
                pass

        start_btn.configure(command=on_start)
        pause_btn.configure(command=on_pause)
        close_btn.configure(command=on_close)

        def tick():
            if not win.winfo_exists():
                return
            st = self.tts.chapter_merge_status(bid)
            if st:
                state = st.get("state", "idle")
                done = int(st.get("done", 0) or 0)
                total = int(st.get("total", 0) or 0)
                cur = int(st.get("current", -1) or -1)
                bar.configure(value=(100.0 * done / total) if total else 0)
                if state in ("preparing", "idle"):
                    status_var.set(_T("准备中…"))
                    start_btn.configure(state="disabled")
                    pause_btn.configure(state="disabled")
                elif state == "merging":
                    unit = _T("句") if mode == "whole" else _T("章")
                    txt = _T("合并中：{done}/{total} ").format(done=done, total=total) + unit
                    if cur >= 0:
                        txt += _T("（当前第 {n} 章）").format(n=cur + 1)
                    status_var.set(txt)
                    start_btn.configure(state="disabled")
                    pause_btn.configure(state="normal")
                elif state == "paused":
                    unit = _T("句") if mode == "whole" else _T("章")
                    status_var.set(_T("已暂停：{done}/{total} ").format(done=done, total=total) + unit + _T("，可点「继续合并」或关闭后下次继续"))
                    start_btn.configure(text=_T("继续合并"), state="normal")
                    pause_btn.configure(state="disabled")
                elif state == "done":
                    if mode == "whole":
                        status_var.set(_T("已完成：输出文件：{d}").format(d=st.get("out_path", "")))
                    else:
                        status_var.set(_T("已完成：共 {total} 章，输出目录：{d}").format(total=total, d=st.get("out_dir", "")))
                    start_btn.configure(text=_T("已完成"), state="disabled")
                    pause_btn.configure(state="disabled")
                elif state == "incomplete":
                    status_var.set(st.get("message") or _T("缓存不完整，请先补全缺失章节"))
                    start_btn.configure(state="normal")
                    pause_btn.configure(state="disabled")
                elif state == "error":
                    status_var.set(_T("合并失败：{m}").format(m=st.get("message", "")))
                    start_btn.configure(state="normal")
                    pause_btn.configure(state="disabled")
                elif state == "cancelled":
                    status_var.set(_T("已取消"))
                    start_btn.configure(state="normal")
                    pause_btn.configure(state="disabled")
            win.after(400, tick)

        tick()

    def _cache_mgr_delete_audio(self):
        bids = self._cache_mgr_selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先选择要删除音频缓存的书"), parent=self._cache_dlg)
            return
        if not messagebox.askyesno(
            _T("删除音频缓存"),
            _T("确定删除选中的 {n} 本书的音频缓存？\n（朗读需重新联网合成）").format(n=len(bids)),
            parent=self._cache_dlg,
        ):
            return
        for bid in bids:
            self._delete_audio_cache(bid)
        self._cache_mgr_refresh_rows()
    def _cache_mgr_open_selected(self):
        bids = self._cache_mgr_selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先选择一本书"), parent=self._cache_dlg)
            return
        self._open_book_cache_dialog(bids[0])
    def _cache_mgr_menu(self, event):
        try:
            iid = self._cache_tree.identify_row(event.y)
            if iid and iid not in self._cache_tree.selection():
                self._cache_tree.selection_set(iid)
        except Exception:
            pass
        m = tk.Menu(self._cache_dlg, tearoff=0)
        m.add_command(label=_T("▶ 开始/继续"), command=self._cache_mgr_start)
        m.add_command(label=_T("停止"), command=self._cache_mgr_stop)
        m.add_command(label=_T("章节选择…"), command=self._cache_mgr_open_selected)
        m.add_command(label=_T("验证补全"), command=self._cache_mgr_verify)
        m.add_command(label=_T("合并音频"), command=self._cache_mgr_merge_choose)
        m.add_command(label=_T("删除音频缓存"), command=self._cache_mgr_delete_audio)
        m.add_separator()
        m.add_command(label=_T("关闭"), command=self._cache_dlg.destroy)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
    def _open_book_cache_dialog(self, bid):
        meta = self.storage.get_book(bid)
        if not meta:
            return
        if bid == self.current_bid and self.book is not None:
            book = self.book
        else:
            try:
                book = self._load_book(meta["path"])
            except Exception:
                cached = self.storage.read_cache(bid)
                if cached:
                    book = book_loader.BookContent.from_dict(cached)
                else:
                    messagebox.showerror(_T("无法打开"), _T("无法读取书籍文件：\n{path}").format(path=meta["path"]))
                    return
        self._cache_mgr_target_bid = bid
        self._cache_mgr_target_book = book

        win = tk.Toplevel(self.root)
        win.title(_T("整本语音缓存 - 章节选择"))
        _dpi.geometry(win, "660x740")
        _dpi.minsize(win, 600, 620)
        win.transient(self.root)
        self._center_window(win)
        self._cache_book_dlg = win
        self._cache_sel = {}
        self._cache_busy = True

        info = _T("书籍：{title}    章节：{n}").format(title=book.title, n=len(book.chapters))
        tk.Label(win, text=info, anchor="w", font=("微软雅黑", 10, "bold")).pack(
            fill="x", padx=12, pady=(10, 2)
        )
        self._cache_info2 = tk.Label(win, text="", anchor="w", fg="#666666", font=("微软雅黑", 9))
        self._cache_info2.pack(fill="x", padx=12)

        tk.Label(
            win,
            text=_T("整本缓存功能用于网络不稳定时提前缓存减少卡顿；缓存音频体积较大，请慎用。"),
            fg="#b00020", font=("微软雅黑", 9), anchor="w", justify="left", wraplength=600,
        ).pack(fill="x", padx=12, pady=(8, 0))
        self._cache_bar = ttk.Progressbar(win, maximum=100, value=0)
        self._cache_bar.pack(fill="x", padx=12, pady=(6, 4))
        self._cache_prog = tk.Label(win, text=_T("尚未开始"), anchor="w", font=("微软雅黑", 9))
        self._cache_prog.pack(fill="x", padx=12)
        self._cache_disk = tk.Label(win, text=_T("缓存已占容量：0 MB"), anchor="w", fg="#1a6bbd", font=("微软雅黑", 9))
        self._cache_disk.pack(fill="x", padx=12, pady=(2, 4))

        tk.Label(win, text=_T("选择要缓存的章节（Ctrl/Shift 可多选）："), anchor="w").pack(
            fill="x", padx=12, pady=(8, 2)
        )
        sel_frame = tk.Frame(win)
        sel_frame.pack(fill="both", expand=True, padx=12)
        lb = tk.Listbox(sel_frame, selectmode="extended", activestyle="dotbox", font=("微软雅黑", 9))
        sb = make_skin_scrollbar(sel_frame, lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for ch in book.chapters:
            lb.insert("end", ch.title)
        self._cache_lb = lb
        lb.bind("<<ListboxSelect>>", self._cache_on_lb_select, add="+")

        btns = tk.Frame(win)
        btns.pack(fill="x", padx=12, pady=6)
        cur = self.chapter_idx if bid == self.current_bid else 0
        self._cache_from_anchor = cur
        tk.Button(btns, text=_T("全选"), width=8, command=lambda: self._cache_select_all()).pack(side="left")
        tk.Button(btns, text=_T("反选"), width=8, command=lambda: self._cache_select_invert()).pack(side="left", padx=4)
        tk.Button(btns, text=_T("从本章起"), width=9, command=self._cache_select_from_anchor).pack(side="left", padx=4)
        tk.Label(btns, text=_T("续传：已缓存过的句子自动跳过，无需重复下载"), fg="#888888", font=("微软雅黑", 8)).pack(side="right")

        self._cache_shutdown_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            win,
            text=_T("缓存完成后自动关机（60 秒倒计时，可运行 shutdown /a 取消）"),
            variable=self._cache_shutdown_var,
            command=self._cache_sync_shutdown,
        ).pack(anchor="w", padx=12, pady=(2, 2))

        ops = tk.Frame(win)
        ops.pack(fill="x", padx=12, pady=(6, 10))
        self._cache_play_btn = tk.Button(ops, text=_T("▶ 开始缓存"), width=14, command=self._cache_start)
        self._cache_play_btn.pack(side="left")
        self._cache_stop_btn = tk.Button(ops, text=_T("停止"), width=8, command=self._cache_stop, state="disabled")
        self._cache_stop_btn.pack(side="left", padx=6)
        tk.Button(ops, text=_T("关闭"), width=8, command=win.destroy).pack(side="right")

        self._cache_select_all()
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.after(300, self._cache_tick, win)
        self._cache_sync_state()
    def _cache_selected(self):
        book = self._cache_mgr_target_book
        if book is None:
            return None
        n = len(book.chapters)
        try:
            sel = set(map(int, self._cache_lb.curselection()))
        except Exception:
            sel = set()
        if len(sel) >= n:
            return None
        return sel
    def _cache_select_all(self):
        self._cache_lb.selection_clear(0, "end")
        self._cache_lb.selection_set(0, "end")
    def _cache_select_none(self):
        self._cache_lb.selection_clear(0, "end")
    def _cache_select_invert(self):
        n = self._cache_lb.size()
        cur = set(self._cache_lb.curselection())
        self._cache_lb.selection_clear(0, "end")
        for i in range(n):
            if i not in cur:
                self._cache_lb.selection_set(i)
    def _cache_on_lb_select(self, event=None):
        """记录用户在章节列表里点选的起始章节，供「从本章起」使用。"""
        try:
            sel = self._cache_lb.curselection()
            if sel:
                self._cache_from_anchor = min(int(i) for i in sel)
        except Exception:
            pass
    def _cache_select_from_anchor(self):
        ci = getattr(self, "_cache_from_anchor", 0)
        self._cache_select_from(ci)
    def _cache_select_from(self, ci):
        try:
            ci = max(0, int(ci))
        except Exception:
            ci = 0
        self._cache_from_anchor = ci
        self._cache_lb.selection_clear(0, "end")
        if ci < self._cache_lb.size():
            self._cache_lb.selection_set(ci, "end")
    def _cache_workers_save(self):
        """保存合成总线程数设置并立即生效（直读预取与整本缓存动态共用）。"""
        try:
            v = int(self._cache_workers_var.get())
        except Exception:
            v = 6
        self.storage.set_setting("tts_cache_workers", v)
        self.tts.set_cache_workers(v)

    def _cache_sync_shutdown(self):
        try:
            self.tts.set_book_cache_auto_shutdown(self._cache_shutdown_var.get(), self._cache_mgr_target_bid)
        except Exception:
            pass
    def _cache_start(self):
        book = self._cache_mgr_target_book
        bid = self._cache_mgr_target_bid
        if not book or not bid:
            return
        idx = self._cache_selected()
        if idx == set() or (idx is not None and len(idx) == 0):
            messagebox.showinfo(_T("提示"), _T("请先选择至少一个要缓存的章节"), parent=self._cache_book_dlg)
            return
        # GPT-SoVITS：缓存前先确保本地服务可用；未启动时弹动画窗后台启动，就绪后自动继续
        if not self._ensure_gptsovits_for_cache(lambda: self._cache_start_impl(book, bid, idx)):
            return
        self._cache_start_impl(book, bid, idx)

    def _cache_start_impl(self, book, bid, idx):
        st = self.tts.start_book_cache(book, bid, idx)
        if st is None:
            return
        if st["state"] == "unsupported":
            messagebox.showinfo(
                _T("提示"),
                _T("整本缓存仅支持 Edge 神经语音（如晓晓/云希等）。\n请在「语音」下拉框选择一个 Edge 音色后再试。"),
                parent=self._cache_book_dlg,
            )
            return
        if st["state"] == "unavailable":
            messagebox.showinfo(_T("提示"), _T("当前书籍暂无可缓存的章节"), parent=self._cache_book_dlg)
            return
        self._book_cache_done_flashed = False
        self._cache_sync_shutdown()
        self._cache_sync_state()
    def _cache_pause(self):
        self.tts.pause_book_cache(self._cache_mgr_target_bid)
        self._cache_sync_state()
    def _cache_resume(self):
        self.tts.resume_book_cache(self._cache_mgr_target_bid)
        self._cache_sync_state()
    def _cache_stop(self):
        """停止缓存（终止任务线程，已缓存文件保留，进度保存可下次续传）。"""
        self.tts.cancel_book_cache(self._cache_mgr_target_bid)
        self._cache_sync_state()
    def _cache_continue(self):
        """继续上次下载：若有暂停中的任务则恢复；否则从持久化进度精确续传。"""
        bid = self._cache_mgr_target_bid
        book = self._cache_mgr_target_book
        if not bid or not book:
            return
        try:
            st = self.tts.book_cache_status(bid)
        except Exception:
            st = None
        if st and st["state"] == "paused":
            self._cache_resume()
            self._cache_sync_state()
            return
        self._cache_select_all()
        if not self._ensure_gptsovits_for_cache(lambda: self._cache_continue_impl(book, bid)):
            return
        self._cache_continue_impl(book, bid)

    def _cache_continue_impl(self, book, bid):
        st = self.tts.start_book_cache(book, bid, None, resume=True)
        if st is None:
            return
        if st.get("state") == "unsupported":
            messagebox.showinfo(
                _T("提示"),
                _T("整本缓存仅支持 Edge 神经语音（如晓晓/云希等）。\n请在「语音」下拉框选择一个 Edge 音色后再试。"),
                parent=self._cache_book_dlg,
            )
            return
        if st.get("state") == "unavailable":
            messagebox.showinfo(_T("提示"), _T("当前书籍暂无可缓存的章节"), parent=self._cache_book_dlg)
            return
        if st.get("state") == "done":
            messagebox.showinfo(_T("提示"), _T("所有章节均已缓存完成。"), parent=self._cache_book_dlg)
            return
        self._book_cache_done_flashed = False
        self._cache_sync_shutdown()
        self._cache_sync_state()
    def _cache_sync_state(self):
        """智能播放键 + 停止键：自动检测缓存状态切换 开始 / 暂停 / 继续。"""
        try:
            st = self.tts.book_cache_status(self._cache_mgr_target_bid)
        except Exception:
            st = None
        state = st["state"] if st else None
        play = getattr(self, "_cache_play_btn", None)
        stop = getattr(self, "_cache_stop_btn", None)
        if play is None or stop is None:
            return
        if state in ("caching", "building"):
            play.configure(text=_T("⏸ 暂停"), command=self._cache_pause, state="normal")
            stop.configure(state="normal")
        elif state == "paused":
            play.configure(text=_T("▶ 继续"), command=self._cache_continue, state="normal")
            stop.configure(state="normal")
        elif state == "done":
            play.configure(text=_T(_T("✔ 已完成")), command=None, state="disabled")
            stop.configure(state="disabled")
        else:
            play.configure(text=_T("▶ 开始缓存"), command=self._cache_start, state="normal")
            stop.configure(state="disabled")
    def _cache_tick(self, win):
        """单书缓存窗口周期刷新进度/容量/按钮状态。"""
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        try:
            st = self.tts.book_cache_status(self._cache_mgr_target_bid)
        except Exception:
            st = None
        if st:
            state, done, total = st["state"], st["done"], st["total"]
            try:
                meta_t = (self.storage.get_book(self._cache_mgr_target_bid) or {}) if hasattr(self, "storage") else {}
            except Exception:
                meta_t = {}
            cov_ch, book_ch = self._cache_book_chapter_counts(
                self._cache_mgr_target_bid, meta_t, st)
            partial_ch = cov_ch > 0 and book_ch > 0 and cov_ch < book_ch
            if state == "building" or total == 0:
                self._cache_bar.configure(value=0)
                self._cache_prog.configure(text=_T("正在准备缓存任务…"))
            else:
                pct = done / total * 100
                if partial_ch:
                    pct = pct * cov_ch / book_ch
                if state == "caching":
                    self._cache_bar.configure(value=pct)
                    if partial_ch:
                        self._cache_prog.configure(
                            text=_T("正在缓存本批 {done}/{total} 句（全书 {pct}%）…").format(
                                done=done, total=total, pct=f"{pct:.0f}"))
                    else:
                        self._cache_prog.configure(text=_T("正在缓存 {done}/{total}（{pct}%）…").format(done=done, total=total, pct=f"{pct:.1f}"))
                elif state == "paused":
                    self._cache_bar.configure(value=pct)
                    if partial_ch:
                        self._cache_prog.configure(
                            text=_T("已暂停：本批 {done}/{total} 句（全书 {pct}%）").format(
                                done=done, total=total, pct=f"{pct:.0f}"))
                    else:
                        self._cache_prog.configure(text=_T("已暂停 {done}/{total}（{pct}%）").format(done=done, total=total, pct=f"{pct:.1f}"))
                elif state == "done":
                    if partial_ch:
                        self._cache_bar.configure(value=cov_ch / book_ch * 100)
                        self._cache_prog.configure(
                            text=_T("已缓存 {done}/{total} 章").format(done=cov_ch, total=book_ch))
                    else:
                        self._cache_bar.configure(value=pct)
                        self._cache_prog.configure(text=_T("全部完成：共 {done}/{total} 句").format(done=done, total=total))
                elif state == "auto_limited":
                    if partial_ch:
                        self._cache_bar.configure(value=cov_ch / book_ch * 100)
                        self._cache_prog.configure(
                            text=_T("自动缓存完成 {done}/{total} 章").format(done=cov_ch, total=book_ch))
                    else:
                        self._cache_bar.configure(value=pct)
                        self._cache_prog.configure(text=_T("自动缓存完成 {done}/{total} 句").format(done=done, total=total))
                elif state == "cancelled":
                    self._cache_bar.configure(value=pct)
                    self._cache_prog.configure(text=_T(_T("已取消")))
                else:
                    self._cache_bar.configure(value=pct)
                    self._cache_prog.configure(text=_T("已就绪（现有 {done}/{total} 句，可续传）").format(done=done, total=total))
            disk = self.tts.book_cache_disk_used(self._cache_mgr_target_bid)
            self._cache_disk.configure(text=_T("缓存已占容量：{mb} MB").format(mb=f"{disk / 1048576:.1f}"))
        else:
            self._cache_prog.configure(text=_T("尚未开始"))
        self._cache_sync_state()
        try:
            if win.winfo_exists():
                win.after(300, self._cache_tick, win)
        except Exception:
            pass
