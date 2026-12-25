# -*- coding: utf-8 -*-
"""模块级常量与通用工具（从 gui.py 拆分，供各 Mixin 与基类共用，避免循环导入）。"""
import ctypes
import os
import tkinter as tk

# 统一滚动条样式（全软件一致：扁平黑色滑块 + 浅灰轨道）
SCROLL_WIDTH = 35
SCROLL_THUMB = "#000000"      # 浅色主题滑块
SCROLL_TROUGH = "#d8d8d8"     # 浅色主题轨道
SCROLL_DARK_THUMB = "#1f1f1f"  # 夜间主题滑块（近黑，保证在深色轨道上可见）
SCROLL_DARK_TROUGH = "#4a4a4a"  # 夜间主题轨道


def make_scrollbar(parent, command, orient="vertical", dark=False):
    """创建全软件统一样式的滚动条（与阅读区进度条同款扁平黑色滑块）。

    参数与 tk.Scrollbar 一致；dark=True 时使用夜间主题配色。
    """
    thumb = SCROLL_DARK_THUMB if dark else SCROLL_THUMB
    trough = SCROLL_DARK_TROUGH if dark else SCROLL_TROUGH
    sb = tk.Scrollbar(
        parent, orient=orient, command=command,
        highlightthickness=0, borderwidth=0, width=SCROLL_WIDTH, relief="flat",
        bg=thumb, activebackground=thumb, troughcolor=trough,
    )
    return sb


def style_scrollbar(sb, dark=False):
    """按主题（重新）设置统一滚动条配色。"""
    thumb = SCROLL_DARK_THUMB if dark else SCROLL_THUMB
    trough = SCROLL_DARK_TROUGH if dark else SCROLL_TROUGH
    try:
        sb.configure(bg=thumb, activebackground=thumb, troughcolor=trough)
    except Exception:
        pass
    return sb


THEMES = {
    "白天": {"bg": "#FFFFFF", "fg": "#222222", "hl": "#FFE28A"},
    "护眼": {"bg": "#F6EFE3", "fg": "#4A4A4A", "hl": "#F3C76A"},
    "夜间": {"bg": "#0a0f1e", "fg": "#cdd6f4", "hl": "#25407a"},
    "米黄": {"bg": "#DCD1B5", "fg": "#000000", "hl": "#E8C87A"},
}

# 控件主题：默认「G·风暴夜幕」（深蓝黑 + 亮蓝主按钮 + 圆角控件，配色取自
# 多多风暴）；A-F 保留旧版主题的主色，并按新皮肤补齐面板/卡片/危险色等语义色。
DEFAULT_UI_THEME = "G·风暴夜幕"
UI_THEMES = {
    DEFAULT_UI_THEME: {
        "bg": "#0a0f1e", "panel": "#0d1428", "sidebar": "#0c1226",
        "card": "#101833", "card_alt": "#0c142c",
        "btn": "#182246", "hover": "#22305e", "pressed": "#131c3e",
        "fg": "#e8ecff", "title": "#eef2ff", "muted": "#7f8cb5", "dim": "#7180ad",
        "accent": "#2a7fff", "accent_border": "#4b96ff",
        "accent_hover": "#3d8dff", "accent_pressed": "#1f66d6",
        "border": "#1c2950", "trough": "#1a2447",
        "field": "#111a36", "field_border": "#24325f",
        "selected": "#1b2a57", "tab_bg": "#0d1428", "tab_active": "#1b2a57",
        "slider": "#3f8cff", "slider_active": "#e8ecff",
        "danger_bg": "#2a1626", "danger_border": "#5a2b3c", "danger_fg": "#ffb3c1",
        "danger_hover_bg": "#3d1d30", "danger_hover_fg": "#ff5d7a",
        "link": "#7fb2ff", "success": "#3ddc97", "error": "#ff8fa3", "warning": "#ffc857",
    },
    "A·米黄暖读": {
        "bg": "#FAF3E0", "panel": "#F7EFDC", "sidebar": "#F2E7CF",
        "card": "#FFF9EA", "card_alt": "#F6EDDA",
        "btn": "#F5E6C8", "hover": "#EDD9A8", "pressed": "#E5CC8A",
        "fg": "#5C4A1F", "title": "#3D2F10", "muted": "#7A6343", "dim": "#766446",
        "accent": "#B8860B", "accent_border": "#C99A2E",
        "accent_hover": "#C8951A", "accent_pressed": "#9A6F0A",
        "border": "#D4C4A0", "trough": "#E8DCC0",
        "field": "#FFFBF0", "field_border": "#C9B893",
        "selected": "#EDD9A8", "tab_bg": "#EDE0C4", "tab_active": "#FAF3E0",
        "slider": "#B8860B", "slider_active": "#9A6F0A",
        "danger_bg": "#F8E1DD", "danger_border": "#D69B8C", "danger_fg": "#8A2A1A",
        "danger_hover_bg": "#F2CCC4", "danger_hover_fg": "#B83A24",
        "link": "#8A6507", "success": "#2E7D4F", "error": "#B00020", "warning": "#8A5A00",
    },
    "B·深色夜间": {
        "bg": "#2D2D30", "panel": "#252526", "sidebar": "#232325",
        "card": "#323235", "card_alt": "#28282A",
        "btn": "#3E3E42", "hover": "#4E4E52", "pressed": "#5A5A5E",
        "fg": "#E0E0E0", "title": "#F5F5F5", "muted": "#A8A8A8", "dim": "#8C8C8C",
        "accent": "#007ACC", "accent_border": "#2E97D8",
        "accent_hover": "#1A8AD5", "accent_pressed": "#00629E",
        "border": "#4A4A4E", "trough": "#3A3A3D",
        "field": "#3E3E42", "field_border": "#5A5A5E",
        "selected": "#094771", "tab_bg": "#252526", "tab_active": "#2D2D30",
        "slider": "#007ACC", "slider_active": "#4DA6E0",
        "danger_bg": "#3D2426", "danger_border": "#7A3B40", "danger_fg": "#FFB3B3",
        "danger_hover_bg": "#552D31", "danger_hover_fg": "#FF6B6B",
        "link": "#66BFFF", "success": "#4EC9B0", "error": "#F48771", "warning": "#DCDCAA",
    },
    "C·清爽浅蓝": {
        "bg": "#F0F8FF", "panel": "#EAF4FC", "sidebar": "#E4F0FA",
        "card": "#F8FCFF", "card_alt": "#E8F2FB",
        "btn": "#E8F4FD", "hover": "#D0E8F7", "pressed": "#B8DDF0",
        "fg": "#1A5276", "title": "#103D59", "muted": "#456F8A", "dim": "#54748C",
        "accent": "#2980B9", "accent_border": "#4FA0D0",
        "accent_hover": "#3A93CE", "accent_pressed": "#1A6FA0",
        "border": "#B8D4E8", "trough": "#D0E8F7",
        "field": "#FFFFFF", "field_border": "#A9CBE2",
        "selected": "#D0E8F7", "tab_bg": "#DCEEF8", "tab_active": "#F0F8FF",
        "slider": "#2980B9", "slider_active": "#1A6FA0",
        "danger_bg": "#FBE3E7", "danger_border": "#D98C9C", "danger_fg": "#8A1F35",
        "danger_hover_bg": "#F5CDD5", "danger_hover_fg": "#B0002A",
        "link": "#1B6A9E", "success": "#1E7A4D", "error": "#B00020", "warning": "#8A5A00",
    },
    "D·原生微调": {
        "bg": "#F5F6F8", "panel": "#EFF0F3", "sidebar": "#E9EBEF",
        "card": "#FFFFFF", "card_alt": "#F2F3F5",
        "btn": "#F0F0F0", "hover": "#E5F1FB", "pressed": "#DCEBF7",
        "fg": "#1E1E1E", "title": "#111111", "muted": "#555555", "dim": "#6C6C6C",
        "accent": "#4A90D9", "accent_border": "#6BA8E5",
        "accent_hover": "#3D86D4", "accent_pressed": "#2F6FB8",
        "border": "#D0D0D0", "trough": "#E0E0E0",
        "field": "#FFFFFF", "field_border": "#C4C4C4",
        "selected": "#E5F1FB", "tab_bg": "#E8E8E8", "tab_active": "#FFFFFF",
        "slider": "#888888", "slider_active": "#666666",
        "danger_bg": "#FBE8E8", "danger_border": "#D4A0A0", "danger_fg": "#8A2020",
        "danger_hover_bg": "#F5D4D4", "danger_hover_fg": "#B00020",
        "link": "#2F6FB8", "success": "#1E7A46", "error": "#B00020", "warning": "#8A5A00",
    },
    "E·青绿科技": {
        "bg": "#F0FAF9", "panel": "#E8F6F4", "sidebar": "#E1F2F0",
        "card": "#F9FEFD", "card_alt": "#E5F4F2",
        "btn": "#E0F2F1", "hover": "#B2DFDB", "pressed": "#80CBC4",
        "fg": "#004D40", "title": "#003A30", "muted": "#2F746C", "dim": "#42756F",
        "accent": "#009688", "accent_border": "#2AB0A3",
        "accent_hover": "#12A596", "accent_pressed": "#00796B",
        "border": "#B2DFDB", "trough": "#C8E6C9",
        "field": "#FFFFFF", "field_border": "#9FD1CB",
        "selected": "#B2DFDB", "tab_bg": "#C8E6C9", "tab_active": "#F0FAF9",
        "slider": "#009688", "slider_active": "#00796B",
        "danger_bg": "#FBEAEA", "danger_border": "#D8A0A8", "danger_fg": "#8A2030",
        "danger_hover_bg": "#F5D6D9", "danger_hover_fg": "#B00020",
        "link": "#00796B", "success": "#1E7A46", "error": "#B00020", "warning": "#8A5A00",
    },
    "F·豆沙暖粉": {
        "bg": "#FFF5F8", "panel": "#FEEFF4", "sidebar": "#FDE8EF",
        "card": "#FFFBFD", "card_alt": "#FDEEF4",
        "btn": "#FCE4EC", "hover": "#F8BBD0", "pressed": "#F48FB1",
        "fg": "#880E4F", "title": "#6A083D", "muted": "#B01F56", "dim": "#A85272",
        "accent": "#E91E63", "accent_border": "#F05A8E",
        "accent_hover": "#F0457D", "accent_pressed": "#C2185B",
        "border": "#F8BBD0", "trough": "#FCE4EC",
        "field": "#FFFFFF", "field_border": "#F2B8CC",
        "selected": "#F8BBD0", "tab_bg": "#F8BBD0", "tab_active": "#FFF5F8",
        "slider": "#E91E63", "slider_active": "#C2185B",
        "danger_bg": "#FDE4EA", "danger_border": "#E391A9", "danger_fg": "#8A1B38",
        "danger_hover_bg": "#F9CCD9", "danger_hover_fg": "#B00030",
        "link": "#B01850", "success": "#1E7A46", "error": "#B00020", "warning": "#9A5A00",
    },
}

FILE_TYPES = [
    ("支持的小说格式", "*.txt *.epub *.mobi *.azw3 *.pdf *.docx *.html *.htm *.zip *.chm"),
    ("文本文件", "*.txt"),
    ("电子书", "*.epub *.mobi *.azw3"),
    ("CHM 电子书", "*.chm"),
    ("压缩包", "*.zip"),
    ("PDF 文档", "*.pdf"),
    ("Word 文档", "*.docx"),
    ("网页文件", "*.html *.htm"),
    ("所有文件", "*.*"),
]

_PREFERRED_FONTS = [
    "微软雅黑", "Microsoft YaHei UI", "宋体", "SimSun", "楷体", "KaiTi",
    "仿宋", "FangSong", "黑体", "SimHei", "Arial", "Consolas",
]

CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040


def _copy_files_to_clipboard(paths):
    """把本地文件复制到 Windows 剪贴板（CF_HDROP），支持在资源管理器直接粘贴。

    返回是否成功。失败（如剪贴板被占用）时返回 False，不抛异常。
    """
    try:
        # DROPFILES 头：pFiles=20, pt=8, fNC=4, fWide=4
        header = (
            (20).to_bytes(4, "little")
            + (0).to_bytes(8, "little")
            + (0).to_bytes(4, "little")
            + (1).to_bytes(4, "little")
        )
        listing = ""
        for p in paths:
            listing += os.path.abspath(p) + "\0"
        listing += "\0"
        payload = header + listing.encode("utf-16-le")

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        # 64 位下句柄是指针，必须显式声明 restype/argtypes，否则会被截断
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(payload))
        if not h:
            return False
        try:
            ptr = kernel32.GlobalLock(h)
            ctypes.memmove(ptr, payload, len(payload))
            kernel32.GlobalUnlock(h)
            if not user32.OpenClipboard(None):
                return False
            try:
                user32.EmptyClipboard()
                if not user32.SetClipboardData(CF_HDROP, h):
                    return False
                h = None  # 所有权已移交系统，不再释放
            finally:
                user32.CloseClipboard()
        finally:
            if h:
                kernel32.GlobalFree(h)
        return True
    except Exception:
        return False
