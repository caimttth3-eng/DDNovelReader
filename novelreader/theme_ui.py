# -*- coding: utf-8 -*-
"""外观设置：主题 / 书页配色 / 字号 / 行距 / 空行模式 / 停顿间隔（从 gui.py 拆分的 Mixin 之一）。"""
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
from .content_key import (
    RATE_MIN as _RATE_MIN,
    RATE_MAX as _RATE_MAX,
    RATE_STEP as _RATE_STEP,
    format_multiplier as _format_multiplier,
)
from .local_speed import (
    DEFAULT_LOCAL_SPEED as _DEFAULT_LOCAL_SPEED,
    clamp_local_speed as _clamp_local_speed,
    format_local_speed as _format_local_speed,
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
from .constants import (
    THEMES,
    UI_THEMES,
    FILE_TYPES,
    _PREFERRED_FONTS,
    CF_HDROP,
    GMEM_MOVEABLE,
    GMEM_ZEROINIT,
    _copy_files_to_clipboard,
)

class ThemeMixin:
    """外观设置：主题 / 书页配色 / 字号 / 行距 / 空行模式 / 停顿间隔"""
    def _on_font_change(self, event):
        self.settings["font_family"] = self.font_cb.get()
        self._apply_font()
        self.storage.set_setting("font_family", self.settings["font_family"])
    def _on_font_bold_toggle(self):
        """正文粗体开关：即时生效并落盘。"""
        val = bool(self.font_bold_var.get())
        self.settings["font_bold"] = val
        self._apply_font()
        self.storage.set_setting("font_bold", val)
    def _change_font_size(self, delta):
        size = int(self.settings.get("font_size", 17)) + delta
        size = max(10, min(48, size))
        self.settings["font_size"] = size
        self.size_label.configure(text=str(size))
        self._apply_font()
        self.storage.set_setting("font_size", size)
    def _change_line_spacing(self, delta):
        ls = round(float(self.settings.get("line_spacing", 1.5)) + delta, 1)
        ls = max(1.0, min(3.0, ls))
        self.settings["line_spacing"] = ls
        self.spacing_label.configure(text=f"{ls:.1f}")
        self._apply_font()
        self.storage.set_setting("line_spacing", ls)
    def _on_paragraph_mode(self, event=None):
        idx = self.paragraph_cb.current()
        if idx < 0:
            return
        mode = idx + 1
        self.settings["paragraph_mode"] = mode
        self.storage.set_setting("paragraph_mode", mode)
        self._render_chapter()
    def _change_sentence_gap(self, delta):
        gap = round(float(self.settings.get("tts_sentence_gap", 0.10)) + delta, 2)
        gap = max(0.0, min(1.0, gap))
        self.settings["tts_sentence_gap"] = gap
        self.gap_label.configure(text=f"{gap:.2f}")
        self.tts.set_sentence_gap(gap)
        self.storage.set_setting("tts_sentence_gap", gap)
    def _on_volume_change(self, val):
        v = int(float(val))
        self.volume_label.configure(text=str(v))
        self.settings["volume"] = v
        # 音频会话设置（Core Audio）和写配置都不便宜：
        # 拖动过程中只更新数字，最多约 16 次/秒异步应用音量；落盘延后，
        # 松手时立刻应用最终值并保存，避免拖动卡顿。
        if getattr(self, "_vol_apply_job", None) is None:
            try:
                self._vol_apply_job = self.root.after(60, self._apply_volume_live)
            except Exception:
                self._vol_apply_job = None
        if getattr(self, "_vol_save_job", None) is not None:
            try:
                self.root.after_cancel(self._vol_save_job)
            except Exception:
                pass
        try:
            self._vol_save_job = self.root.after(450, self._save_volume_setting)
        except Exception:
            self._vol_save_job = None

    def _apply_volume_live(self):
        self._vol_apply_job = None
        try:
            self.tts.set_volume(int(self.settings.get("volume", 100)))
        except Exception:
            pass

    def _save_volume_setting(self):
        self._vol_save_job = None
        try:
            self.storage.set_setting("volume", int(self.settings.get("volume", 100)))
        except Exception:
            pass

    def _save_setting_debounced(self, key, delay=350):
        """滑块拖动中不反复写整份配置，静置片刻再落盘。"""
        jobs = getattr(self, "_setting_save_jobs", None)
        if jobs is None:
            jobs = {}
            self._setting_save_jobs = jobs
        old = jobs.get(key)
        if old is not None:
            try:
                self.root.after_cancel(old)
            except Exception:
                pass
        def _do_save(k=key):
            jobs.pop(k, None)
            try:
                self.storage.set_setting(k, self.settings.get(k))
            except Exception:
                pass
        try:
            jobs[key] = self.root.after(delay, _do_save)
        except Exception:
            jobs[key] = None

    def _flush_setting_save(self, key):
        jobs = getattr(self, "_setting_save_jobs", None) or {}
        job = jobs.pop(key, None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        try:
            self.storage.set_setting(key, self.settings.get(key))
        except Exception:
            pass

    def _on_volume_release(self, event=None):
        for attr in ("_vol_apply_job", "_vol_save_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        try:
            v = int(round(float(self.volume_var.get())))
        except Exception:
            v = int(self.settings.get("volume", 100))
        v = max(0, min(100, v))
        self.settings["volume"] = v
        try:
            self.volume_var.set(v)
        except Exception:
            pass
        self.volume_label.configure(text=str(v))
        try:
            self.tts.set_volume(v)
        except Exception:
            pass
        try:
            self.storage.set_setting("volume", v)
        except Exception:
            pass
    def _apply_rate_display(self, rate):
        """把请求语速同步到主工具栏与已打开的整本缓存窗口标签。"""
        try:
            rate = max(_RATE_MIN, min(_RATE_MAX, int(round(float(rate)))))
        except Exception:
            rate = 200
        text = _format_multiplier(rate)
        try:
            self.rate_label.configure(text=text)
        except Exception:
            pass
        sync = getattr(self, "_sync_cache_rate_ui", None)
        if callable(sync):
            try:
                sync(rate)
            except Exception:
                pass
    def _on_rate_change(self, val):
        # 语速按真实倍数走：内部仍存 100~400 整数标度（缓存目录按 pct 分），界面显示 0.50×~2.00×
        try:
            rate = int(round(float(val) / _RATE_STEP) * _RATE_STEP)
        except Exception:
            rate = 200
        rate = max(_RATE_MIN, min(_RATE_MAX, rate))
        self._apply_rate_display(rate)
        self.tts.set_rate(rate)
        self.settings["tts_rate"] = rate
        self._save_setting_debounced("tts_rate")
    def _on_rate_release(self, event):
        """松开语速滑块时落盘并检查缓存不匹配。"""
        self._flush_setting_save("tts_rate")
        try:
            if self._has_any_book_cache():
                from tkinter import messagebox
                kw = {}
                try:
                    dlg = getattr(self, "_cache_dlg", None)
                    if dlg is not None and dlg.winfo_exists():
                        kw["parent"] = dlg
                except Exception:
                    pass
                messagebox.showinfo("提示", "语速已更改，已有的整本缓存将不命中，需要重新缓存。", **kw)
        except Exception:
            pass
    def _on_local_speed_change(self, val):
        """本地播放语速（1.0×~2.0× 十级）：只改播放端，不参与合成/缓存，实时生效。"""
        speed = _clamp_local_speed(val)
        try:
            self.local_speed_label.configure(text=_format_local_speed(speed))
        except Exception:
            pass
        try:
            self.tts.set_local_speed(speed)
        except Exception:
            pass
        self.settings["tts_local_speed"] = speed
        self._save_setting_debounced("tts_local_speed")
    def _on_local_speed_release(self, event=None):
        """松开本地语速滑块：吸附到 0.1× 档位并落盘（不提示缓存不命中）。"""
        try:
            speed = _clamp_local_speed(self.local_speed_var.get())
        except Exception:
            speed = _DEFAULT_LOCAL_SPEED
        try:
            self.local_speed_var.set(speed)
        except Exception:
            pass
        try:
            self.local_speed_label.configure(text=_format_local_speed(speed))
        except Exception:
            pass
        try:
            self.tts.set_local_speed(speed)
        except Exception:
            pass
        self.settings["tts_local_speed"] = speed
        self._flush_setting_save("tts_local_speed")
    def _on_gap_change(self, val):
        v = round(float(val), 2)
        self.gap_label.configure(text=f"{v:.2f}")
        self.tts.set_sentence_gap(v)
        self.settings["tts_sentence_gap"] = v
        self._save_setting_debounced("tts_sentence_gap")
        try:
            self._refresh_cache_params_label()
        except Exception:
            pass
    def _on_gap_release(self, event):
        """松开停顿滑块时落盘并检查缓存不匹配。"""
        self._flush_setting_save("tts_sentence_gap")
        try:
            if self._has_any_book_cache():
                from tkinter import messagebox
                messagebox.showinfo("提示", "停顿已更改，已有的整本缓存将不命中，需要重新缓存。")
        except Exception:
            pass
    def _on_chapter_gap_change(self, val):
        """工具栏「阅读」行：章节停顿滑块（0~2.0 秒，界面按 0.1 秒取整）。"""
        try:
            v = max(0.0, min(2.0, round(float(val), 1)))
        except Exception:
            v = 0.80
        self.chapter_gap_label.configure(text=f"{v:.1f}s")
        try:
            self.tts.set_chapter_gap(v)
        except Exception:
            pass
    def _on_chapter_gap_release(self, event=None):
        """松开章节停顿滑块：吸附到 0.1 秒并落盘。"""
        try:
            v = max(0.0, min(2.0, round(float(self.chapter_gap_var.get()), 1)))
        except Exception:
            v = 0.80
        self.chapter_gap_var.set(v)
        self.chapter_gap_label.configure(text=f"{v:.1f}s")
        self.settings["tts_chapter_gap"] = v
        self.storage.set_setting("tts_chapter_gap", v)
    def _on_theme_change(self, event):
        _rev = {_T(k): k for k in THEMES}
        theme = _rev.get(self.theme_cb.get(), self.theme_cb.get())
        self.settings["theme"] = theme
        self._apply_theme(theme)
        self.storage.set_setting("theme", theme)
    def _reset_font(self):
        size = 17
        self.settings["font_size"] = size
        self.size_label.configure(text=str(size))
        self._apply_font()
        self.storage.set_setting("font_size", size)
    def _set_theme(self, theme):
        self.settings["theme"] = theme
        self._apply_theme(theme)
        self.storage.set_setting("theme", theme)
        try:
            self.theme_cb.set(_T(theme))
        except Exception:
            pass
    def _on_page_mode_change(self, event=None):
        """分页模式：滚动 / 翻页-无动画 / 翻页-滑动 / 翻页-覆盖（即时生效）。"""
        keys = ("scroll", "page", "slide", "cover")
        idx = self.page_cb.current()
        if idx < 0 or idx >= len(keys):
            return
        mode = keys[idx]
        self.settings["page_mode"] = mode
        self.storage.set_setting("page_mode", mode)
        self._page_mode_changed()

    def _on_text_convert_change(self, event=None):
        """正文简繁：不转换 / 简体→繁体 / 繁体→简体（显示层 1:1 转换，即时生效）。"""
        keys = ("none", "s2t", "t2s")
        idx = self.convert_cb.current()
        if idx < 0 or idx >= len(keys):
            return
        mode = keys[idx]
        self.settings["text_convert"] = mode
        self.storage.set_setting("text_convert", mode)
        if self.book:
            self._render_chapter()

    def _on_tap_turn_toggle(self):
        """分页模式下点屏幕左/右 1/3 翻页：开 / 关。"""
        val = bool(self.tap_turn_var.get())
        self.settings["page_tap_turn"] = val
        self.storage.set_setting("page_tap_turn", val)

    def _cycle_paragraph_mode(self):
        """循环切换空行压缩模式：不压缩→合并为一行→清理所有行→不压缩。"""
        try:
            if self.paragraph_cb is None:
                return
            cur = int(self.settings.get("paragraph_mode", 1))
            nxt = (cur % 3) + 1
            self.paragraph_cb.current(nxt - 1)
            self.settings["paragraph_mode"] = nxt
            self.storage.set_setting("paragraph_mode", nxt)
            self._render_chapter()
        except Exception:
            pass
