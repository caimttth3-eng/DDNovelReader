# -*- coding: utf-8 -*-
"""全面皮肤引擎：深蓝夜幕配色（参考多多风暴）+ 圆角按钮 + 全局弹窗自动换肤。

- `apply_app_theme(app, name)`：应用 ttk 样式、全局 option、递归给现有控件套皮。
- `install_skin_watcher(app)`：监听窗口 Map 事件并定期扫描，任何新开的弹窗
  （缓存管理、语音引擎、数据同步、统计、更新提示、右键弹框……）都会自动套上
  同一套皮肤，不再出现“点开老窗口还是老样式”。
- `RoundButton`：Canvas 自绘圆角按钮，接口兼容 ttk.Button 的常用调用
  （configure(text=, state=)、cget("text")、bind、pack/grid）。
"""
import hashlib
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from . import dpi as _dpi
from .constants import DEFAULT_UI_THEME, UI_THEMES


# ------------------------- 调色板工具 -------------------------
def _hex_to_colorref(color):
    """#RRGGBB -> Windows COLORREF (0x00BBGGRR)。"""
    try:
        s = str(color).strip()
        if len(s) == 7 and s.startswith("#"):
            r = int(s[1:3], 16)
            g = int(s[3:5], 16)
            b = int(s[5:7], 16)
            return r | (g << 8) | (b << 16)
    except Exception:
        pass
    return 0


def style_window_titlebar(win, c):
    """把 Windows 原生标题栏/边框染成当前主题色，不再露出白条和白边。
    Win11 用 DWMWA_CAPTION_COLOR(35)/TEXT_COLOR(36)/BORDER_COLOR(34)；
    旧系统退化为沉浸式深色标题栏(20/19)。不支持时静默忽略。"""
    try:
        import ctypes
        import sys
        if sys.platform != "win32":
            return
        if not win.winfo_exists():
            return
        hwnd = int(win.winfo_id())
        user32 = ctypes.windll.user32
        try:
            root_hwnd = int(user32.GetAncestor(ctypes.c_void_p(hwnd), 2) or hwnd)
        except Exception:
            root_hwnd = hwnd
        dark = 1 if _is_dark(_parse_color(win, c["bg"])) else 0
        caption = c.get("panel", c["bg"])
        text = c.get("title", c["fg"])
        border = c.get("border", caption)
        sig = (dark, caption, text, border)
        if getattr(win, "_dd_titlebar_sig", None) == sig:
            return
        dwm = ctypes.windll.dwmapi
        def _set(attr, value):
            try:
                v = ctypes.c_int(int(value))
                return int(dwm.DwmSetWindowAttribute(
                    ctypes.c_void_p(root_hwnd), ctypes.c_uint(attr),
                    ctypes.byref(v), ctypes.sizeof(v)))
            except Exception:
                return -1
        _set(20, dark)          # DWMWA_USE_IMMERSIVE_DARK_MODE
        _set(19, dark)          # 旧版 Win10 属性号
        _set(34, _hex_to_colorref(border))
        _set(35, _hex_to_colorref(caption))
        _set(36, _hex_to_colorref(text))
        win._dd_titlebar_sig = sig
    except Exception:
        pass


def resolve_palette(name=None):
    """返回实际使用的调色板（名称失效时回落到默认主题）。"""
    if name in UI_THEMES:
        return name, UI_THEMES[name]
    return DEFAULT_UI_THEME, UI_THEMES[DEFAULT_UI_THEME]


def _parse_color(widget, color):
    """把 Tk 颜色名/十六进制解析成 (r,g,b)，失败返回 None。"""
    if not color:
        return None
    try:
        raw = widget.winfo_rgb(color)
        return raw[0] // 256, raw[1] // 256, raw[2] // 256
    except Exception:
        return None


def _is_dark(rgb):
    if not rgb:
        return False
    r, g, b = rgb
    return (r * 299 + g * 587 + b * 114) / 1000.0 < 128


def _is_accent_color(rgb):
    if not rgb:
        return False
    r, g, b = rgb
    return b > 70 and b > r * 1.25 and b >= g * 1.05


def _is_danger_color(rgb):
    if not rgb:
        return False
    r, g, b = rgb
    return r > 80 and r > g * 1.5 and r > b * 1.2


def _map_fg(widget, color, c):
    """把旧皮肤里的文字颜色映射到新调色板的语义色。"""
    rgb = _parse_color(widget, color)
    if not rgb:
        return c["fg"]
    # 先识别来自任意一套主题的语义色，保证切换主题后同角色文字挑同一槽位
    for _pal in UI_THEMES.values():
        for _key in ("title", "fg", "muted", "dim", "accent", "link",
                     "warning", "error", "success", "danger_fg", "danger_hover_fg"):
            _v = _pal.get(_key)
            if _v and _parse_color(widget, _v) == rgb:
                return c.get(_key, c["fg"])
    r, g, b = rgb
    mx, mn = max(rgb), min(rgb)
    lum = (r * 299 + g * 587 + b * 114) / 1000.0
    if mx - mn < 26:  # 灰度文字
        if lum >= 238:
            return c["title"]
        if lum <= 92:
            return c["fg"]
        if lum <= 170:
            return c["muted"]
        return c["dim"]
    if _is_danger_color(rgb):
        return c["error"]
    if _is_accent_color(rgb):
        return c["link"]
    if r > b * 1.6 and g > b * 1.35 and r >= g:
        return c["warning"]
    if g > r * 1.25 and g > b * 1.05:
        return c["success"]
    return c["fg"]


def _widget_rgb(widget, key):
    try:
        return _parse_color(widget, widget.cget(key))
    except Exception:
        return None


def _parent_bg(parent):
    try:
        return parent.cget("bg")
    except Exception:
        try:
            return parent.cget("background")
        except Exception:
            return UI_THEMES[DEFAULT_UI_THEME]["bg"]


def make_skin_scrollbar(parent, command=None, orient="vertical", style=None):
    """深色皮肤用 ttk 滚动条（tk.Scrollbar 在 Windows 下会被系统主题强制画成浅灰）。"""
    if style is None:
        style = "DD.Horizontal.TScrollbar" if str(orient).startswith("h") else "DD.Vertical.TScrollbar"
    kw = {"orient": orient, "style": style}
    if command is not None:
        kw["command"] = command
    return ttk.Scrollbar(parent, **kw)


# ------------------------- 圆角图片缓存 -------------------------
_TTK_IMG_KEEP = {}
_BTN_IMG_CACHE = {}
_MAX_BTN_IMG_CACHE = 500


def _rounded_photo(master, w, h, fill, outline, bg, radius=None):
    """生成指定尺寸的圆角按钮底图，角部填充父容器底色。"""
    try:
        from PIL import Image, ImageDraw, ImageTk
    except Exception:
        return None
    if w < 4 or h < 4:
        return None
    if radius is None:
        radius = min(max(2, int(round(_dpi.factor(master) * 8))), max(2, h // 2 - 1))
    key = (id(master), w, h, fill, outline, bg, radius)
    ph = _BTN_IMG_CACHE.get(key)
    if ph is not None:
        try:
            if ph.width() == w and ph.height() == h:
                return ph
        except Exception:
            pass
    if len(_BTN_IMG_CACHE) > _MAX_BTN_IMG_CACHE:
        _BTN_IMG_CACHE.clear()
    img = Image.new("RGB", (w, h), bg)
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius,
                         fill=fill, outline=outline, width=1)
    ph = ImageTk.PhotoImage(img, master=master)
    _BTN_IMG_CACHE[key] = ph
    return ph


def _native_btn_set(widget, key):
    d = getattr(widget, "_dd_btn_imgs", None)
    if d and key in d:
        try:
            widget.configure(image=d[key])
        except Exception:
            pass


def _native_btn_enter(event):
    w = event.widget
    try:
        st = str(w.cget("state"))
    except Exception:
        st = "normal"
    _native_btn_set(w, "disabled" if st == "disabled" else "active")


def _native_btn_leave(event):
    w = event.widget
    try:
        st = str(w.cget("state"))
    except Exception:
        st = "normal"
    _native_btn_set(w, "disabled" if st == "disabled" else "normal")


def _native_btn_press(event):
    w = event.widget
    try:
        st = str(w.cget("state"))
    except Exception:
        st = "normal"
    if st != "disabled":
        _native_btn_set(w, "pressed")


def _native_btn_release(event):
    _native_btn_enter(event)


def _on_native_btn_configure(event):
    w = event.widget
    if getattr(w, "_dd_btn_rounding", False):
        return
    try:
        size = (w.winfo_width(), w.winfo_height())
    except Exception:
        return
    if size == getattr(w, "_dd_btn_size", None):
        return
    if size[0] < 4 or size[1] < 4:
        return
    w._dd_btn_rounding = True
    try:
        _apply_round_native_button(w, _ACTIVE_PALETTE, _parent_bg(w.master))
    except Exception:
        pass
    finally:
        try:
            w._dd_btn_rounding = False
        except Exception:
            pass


def _apply_round_native_button(widget, c, container_bg):
    """把普通 tk.Button 变成圆角底图按钮（保留全部原有 geometry/command/引用）。"""
    try:
        if not getattr(widget, "_dd_round_wait", False):
            widget._dd_round_wait = True
            widget.bind("<Configure>", _on_native_btn_configure, add="+")
        if not widget.winfo_ismapped():
            # 弹窗里的按钮常在 Toplevel 映射前就被套皮，按钮自身不一定会再收到
            # <Configure>；安排一次延迟重试，映射并完成布局后再贴圆角底图。
            if not getattr(widget, "_dd_round_retry", False):
                widget._dd_round_retry = True
                if not getattr(widget, "_dd_round_destroy_bind", False):
                    widget._dd_round_destroy_bind = True
                    def _cancel_round_retry(_e=None, w=widget):
                        rid = getattr(w, "_dd_round_retry_id", None)
                        if rid is not None:
                            try:
                                w.after_cancel(rid)
                            except Exception:
                                pass
                            try:
                                w._dd_round_retry_id = None
                            except Exception:
                                pass
                        try:
                            w._dd_round_retry = False
                        except Exception:
                            pass
                    widget.bind("<Destroy>", _cancel_round_retry, add="+")
                def _retry_round():
                    try:
                        widget._dd_round_retry_id = None
                        widget._dd_round_retry = False
                        if widget.winfo_exists():
                            _apply_round_native_button(widget, _ACTIVE_PALETTE,
                                                       _parent_bg(widget.master))
                    except Exception:
                        pass
                try:
                    widget._dd_round_retry_id = widget.after(40, _retry_round)
                except Exception:
                    widget._dd_round_retry = False
            return
        w, h = widget.winfo_width(), widget.winfo_height()
        if w < 4 or h < 4:
            return
        if getattr(widget, "_dd_btn_size", None) == (w, h) and widget.cget("image"):
            return
        master = widget.winfo_toplevel()
        kind = getattr(widget, "_dd_kind", "normal")
        if kind == "primary":
            normal = _rounded_photo(master, w, h, c["accent"], c["accent_border"], container_bg)
            active = _rounded_photo(master, w, h, c["accent_hover"], c["accent_border"], container_bg)
            pressed = _rounded_photo(master, w, h, c["accent_pressed"], c["accent_border"], container_bg)
        elif kind == "danger":
            normal = _rounded_photo(master, w, h, c["danger_bg"], c["danger_border"], container_bg)
            active = _rounded_photo(master, w, h, c["danger_hover_bg"], c["danger_border"], container_bg)
            pressed = active
        else:
            normal = _rounded_photo(master, w, h, c["btn"], c["border"], container_bg)
            active = _rounded_photo(master, w, h, c["hover"], c["accent"], container_bg)
            pressed = _rounded_photo(master, w, h, c["pressed"], c["accent"], container_bg)
        disabled = _rounded_photo(master, w, h, c["btn"], c["border"], container_bg)
        if normal is None:
            return
        widget._dd_btn_imgs = {"normal": normal, "active": active, "pressed": pressed,
                               "disabled": disabled}
        widget._dd_btn_size = (w, h)
        try:
            st = str(widget.cget("state"))
        except Exception:
            st = "normal"
        widget.configure(image=disabled if st == "disabled" else normal,
                         compound="center", relief="flat", bd=0,
                         width=w, height=h, padx=0, pady=0, bg=container_bg,
                         activebackground=container_bg, cursor="hand2")
        if not getattr(widget, "_dd_round_hover", False):
            widget._dd_round_hover = True
            widget.bind("<Enter>", _native_btn_enter, add="+")
            widget.bind("<Leave>", _native_btn_leave, add="+")
            widget.bind("<ButtonPress-1>", _native_btn_press, add="+")
            widget.bind("<ButtonRelease-1>", _native_btn_release, add="+")
    except Exception:
        pass


def _style_ttk_round_button(root, style, c):
    """给全局 ttk.Button 套 9 宫格圆角底图样式。

    ttk 的 image element 创建后不能再改图；每套调色板用独立的 element 名，
    切换主题时重挂 TButton layout，避免旧主题的圆角图片残留。
    """
    try:
        from PIL import Image, ImageDraw, ImageTk
    except Exception:
        return
    try:
        existing = set(style.element_names())
    except Exception:
        existing = set()
    sig = "|".join(str(c.get(k, "")) for k in
                   ("bg", "btn", "border", "hover", "pressed", "accent"))
    token = hashlib.md5(sig.encode("utf-8")).hexdigest()[:10]
    elname = "DD.RoundButton." + token
    if elname not in existing:
        size = 20
        def _mk(fill, outline):
            img = Image.new("RGB", (size, size), c["bg"])
            ImageDraw.Draw(img).rounded_rectangle(
                (0, 0, size - 1, size - 1), radius=8,
                fill=fill, outline=outline, width=1)
            return ImageTk.PhotoImage(img, master=root)
        normal = _mk(c["btn"], c["border"])
        active = _mk(c["hover"], c["accent"])
        pressed = _mk(c["pressed"], c["accent"])
        disabled = _mk(c["btn"], c["border"])
        _TTK_IMG_KEEP[(id(root), elname)] = (normal, active, pressed, disabled)
        try:
            style.element_create(elname, "image", normal,
                                 ("pressed", pressed), ("active", active),
                                 ("disabled", disabled),
                                 border=(8, 8, 8, 8), sticky="nswe")
        except Exception:
            pass
    try:
        style.layout("TButton", [
            (elname, {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [
                    ("Button.label", {"sticky": "nswe"})
                ]})
            ]})
        ])
    except Exception:
        pass


# ------------------------- 圆角按钮 -------------------------
_ACTIVE_PALETTE = dict(UI_THEMES[DEFAULT_UI_THEME])


class RoundButton(tk.Canvas):
    """Canvas 自绘圆角按钮（扁平 + 1px 描边 + hover/pressed 三态）。"""

    def __init__(self, parent, text="", command=None, kind="normal", font=("微软雅黑", 9),
                 padx=11, height=28, min_width=0, stretch=False, **kw):
        self._palette = _ACTIVE_PALETTE
        self._font_spec = font
        self._scale = _dpi.factor(parent)
        self._padx = _dpi.px(parent, padx)
        self._height = _dpi.px(parent, height)
        self._min_w = _dpi.px(parent, min_width)
        self._kind = kind
        self._text = str(text)
        self._state = "normal"
        self._command = command
        self._hover = False
        self._pressed = False
        self._stretch = bool(stretch)
        self._actual_w = 0
        bg = _parent_bg(parent)
        super().__init__(parent, height=self._height, width=max(10, self._min_w),
                         bg=bg, highlightthickness=0, bd=0, cursor="hand2", **kw)
        self._width_px = self._calc_width()
        try:
            super().configure(width=self._width_px)
        except Exception:
            pass
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        if self._stretch:
            self.bind("<Configure>", self._on_configure, add="+")

    # ---- 外部兼容接口 ----
    def configure(self, cnf=None, **kw):
        if cnf and isinstance(cnf, dict):
            kw = dict(cnf, **kw)
        changed_text = False
        for key in list(kw.keys()):
            if key == "text":
                self._text = str(kw.pop(key))
                changed_text = True
            elif key == "state":
                self._state = str(kw.pop(key))
            elif key == "command":
                self._command = kw.pop(key)
            elif key == "kind":
                self._kind = kw.pop(key)
            elif key == "font":
                self._font_spec = kw.pop(key)
                changed_text = True
            elif key == "min_width":
                self._min_w = _dpi.px(self, int(kw.pop(key)))
                changed_text = True
            elif key == "height":
                self._height = _dpi.px(self, int(kw.pop(key)))
                try:
                    super().configure(height=self._height)
                except Exception:
                    pass
                changed_text = True
            elif key == "padx":
                val = kw.pop(key)
                try:
                    self._padx = _dpi.px(self, int(val))
                    changed_text = True
                except Exception:
                    pass
            elif key in ("bg", "background", "fg", "foreground", "activebackground",
                         "activeforeground", "relief", "width", "pady",
                         "anchor", "justify", "wraplength"):
                # 旧代码常把 ttk 按钮选项一起传进来，这里静默兼容
                kw.pop(key)
            else:
                break
        for key in list(kw.keys()):
            try:
                super().configure(**{key: kw.pop(key)})
            except Exception:
                kw.pop(key, None)
        if changed_text:
            self._width_px = self._calc_width()
            try:
                super().configure(width=self._width_px)
            except Exception:
                pass
        self._draw()
        return self

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        try:
            return super().cget(key)
        except Exception:
            return ""

    def invoke(self):
        if self._state != "disabled" and callable(self._command):
            self._command()

    # ---- 内部绘制 ----
    def _font(self):
        try:
            return tkfont.Font(root=self, font=self._font_spec)
        except Exception:
            return tkfont.Font(root=self, font=("微软雅黑", 9))

    def _calc_width(self):
        try:
            txt_w = self._font().measure(self._text or " ")
        except Exception:
            txt_w = len(self._text) * 10
        return max(self._min_w, txt_w + self._padx * 2, _dpi.px(self, 20))

    def _colors(self):
        c = self._palette
        disabled = self._state == "disabled"
        if disabled:
            return c["btn"], c["border"], c["dim"]
        if self._kind == "primary":
            if self._pressed:
                return c["accent_pressed"], c["accent_border"], "#ffffff"
            if self._hover:
                return c["accent_hover"], c["accent_border"], "#ffffff"
            return c["accent"], c["accent_border"], "#ffffff"
        if self._kind == "danger":
            if self._hover or self._pressed:
                return c["danger_hover_bg"], c["danger_border"], c["danger_hover_fg"]
            return c["danger_bg"], c["danger_border"], c["danger_fg"]
        if self._kind == "tab_on":
            if self._hover or self._pressed:
                return c["hover"], c["accent"], c["title"]
            return c["selected"], c["accent"], c["title"]
        if self._kind == "ghost":
            if self._hover or self._pressed:
                return c["hover"], c["border"], c["title"]
            return _parent_bg(self.master), c["border"], c["fg"]
        if self._pressed:
            return c["pressed"], c["accent"], c["fg"]
        if self._hover:
            return c["hover"], c["accent"], c["title"]
        return c["btn"], c["border"], c["fg"]

    def _on_configure(self, event=None):
        try:
            w = int(event.width) if event is not None else int(self.winfo_width())
        except Exception:
            return
        if w > 1 and w != self._actual_w:
            self._actual_w = w
            self._draw()

    def _draw(self):
        try:
            self.delete("all")
            if self._stretch:
                aw = self._actual_w or int(self.winfo_width())
                if aw <= 1:
                    aw = self._width_px
            else:
                aw = self._width_px
            w = max(aw, int(self.winfo_reqwidth()))
            h = self._height
            fill, outline, fg = self._colors()
            r = min(_dpi.px(self, 8), h // 2 - 1)
            x1, y1, x2, y2 = 1, 1, max(w - 2, 2), h - 2
            pts = [
                x1 + r, y1, x2 - r, y1,
                x2, y1, x2, y1 + r,
                x2, y2 - r, x2, y2,
                x2 - r, y2, x1 + r, y2,
                x1, y2, x1, y2 - r,
                x1, y1 + r, x1, y1,
            ]
            self.create_polygon(pts, smooth=True, splinesteps=18,
                                fill=fill, outline=outline, width=1)
            self.create_text(w / 2.0, h / 2.0, text=self._text, fill=fg,
                             font=self._font_spec, anchor="center")
        except Exception:
            pass

    def _on_enter(self, _e=None):
        if self._state == "disabled":
            return
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _e=None):
        if self._state == "disabled":
            return
        self._pressed = True
        self._draw()

    def _on_release(self, event=None):
        if self._state == "disabled":
            return
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed:
            try:
                x = event.x if event is not None else 0
                y = event.y if event is not None else 0
                inside = 0 <= x <= (self._actual_w if self._stretch and self._actual_w > 1 else self._width_px) and 0 <= y <= self._height
            except Exception:
                inside = True
            if inside and callable(self._command):
                self._command()

    def apply_palette(self, c):
        self._palette = c
        try:
            super().configure(bg=_parent_bg(self.master))
        except Exception:
            pass
        self._draw()


def _round_rect_points(x1, y1, x2, y2, r):
    r = max(1, min(int(r), int((x2 - x1) / 2), int((y2 - y1) / 2)))
    return [
        x1 + r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r,
        x1, y1 + r, x1, y1,
    ]


class RoundedEntry(tk.Canvas):
    """圆角输入框：Canvas 画圆角底板，内嵌无边框 tk.Entry。"""

    def __init__(self, parent, textvariable=None, show=None, state="normal",
                 palette=None, height=34, radius=8, font=("微软雅黑", 10), **kw):
        self._palette = palette or _ACTIVE_PALETTE
        self._h = _dpi.px(parent, height)
        self._radius = radius
        self._pad = _dpi.px(parent, 10)
        self._focused = False
        self._outer_bg = _parent_bg(parent)
        super().__init__(parent, height=self._h, width=_dpi.px(parent, 180),
                         bg=self._outer_bg, highlightthickness=0, bd=0, **kw)
        eopts = dict(font=font, relief="flat", bd=0, highlightthickness=0)
        if textvariable is not None:
            eopts["textvariable"] = textvariable
        if show:
            eopts["show"] = show
        self.entry = tk.Entry(self, **eopts)
        self._win = self.create_window(self._pad, self._h // 2,
                                       window=self.entry, anchor="w",
                                       width=max(20, _dpi.px(parent, 160)),
                                       height=max(14, self._h - _dpi.px(parent, 10)))
        c = self._palette
        try:
            self.entry.configure(bg=c["field"], fg=c["fg"], insertbackground=c["fg"],
                                 selectbackground=c["selected"],
                                 selectforeground=c["title"],
                                 disabledbackground=c["bg"],
                                 disabledforeground=c["dim"],
                                 readonlybackground=c["field"])
        except Exception:
            pass
        if state != "normal":
            self.entry.configure(state=state)
        self._state = state
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Button-1>", lambda _e: self.focus_entry())
        self.bind("<Configure>", self._on_canvas)
        self._draw()

    def focus_entry(self):
        if self._state == "normal":
            self.entry.focus_set()

    def get(self):
        return self.entry.get()

    def set(self, value):
        st = self.entry.cget("state")
        if st != "normal":
            self.entry.configure(state="normal")
            self.entry.delete(0, "end")
            self.entry.insert(0, value)
            self.entry.configure(state=st)
        else:
            self.entry.delete(0, "end")
            self.entry.insert(0, value)

    def _on_focus_in(self, _e=None):
        self._focused = True
        self._draw()

    def _on_focus_out(self, _e=None):
        self._focused = False
        self._draw()

    def _on_canvas(self, event=None):
        try:
            w = int(event.width) if event is not None else int(self.winfo_width())
            h = int(event.height) if event is not None else self._h
        except Exception:
            return
        if w <= 1:
            return
        self.itemconfigure(self._win, width=max(10, w - self._pad * 2),
                           height=max(12, (event.height if event else self._h) - _dpi.px(self, 10)))
        self._draw(w, h)

    def _draw(self, w=None, h=None):
        try:
            c = self._palette
            if w is None:
                w = max(int(self.winfo_width()), 20)
            if h is None:
                h = self._h
            self.delete("fieldbg")
            outline = c["accent"] if self._focused else c["field_border"]
            pts = _round_rect_points(1, 1, max(w - 2, 2), max(h - 2, 2),
                                     _dpi.px(self, self._radius))
            self.create_polygon(pts, smooth=True, splinesteps=18,
                                fill=c["field"], outline=outline, width=1,
                                tags="fieldbg")
            self.tag_lower("fieldbg")
        except Exception:
            pass

    def apply_palette(self, c):
        self._palette = c
        try:
            self.configure(bg=_parent_bg(self.master))
            self.entry.configure(bg=c["field"], fg=c["fg"], insertbackground=c["fg"],
                                 selectbackground=c["selected"],
                                 selectforeground=c["title"],
                                 disabledbackground=c["bg"],
                                 disabledforeground=c["dim"])
        except Exception:
            pass
        self._draw()


class RoundCheck(tk.Canvas):
    """圆角自绘勾选框：画布自绘 18px 圆角盒 + 文字，支持 BooleanVar。"""

    def __init__(self, parent, text, variable, palette=None, command=None,
                 font=("微软雅黑", 10), bg=None):
        self._palette = palette or _ACTIVE_PALETTE
        self._var = variable
        self._text = str(text)
        self._command = command
        self._font_spec = font
        self._hover = False
        try:
            self._font = tkfont.Font(root=parent, font=font)
        except Exception:
            self._font = tkfont.Font(root=parent, font=("微软雅黑", 10))
        self._box = _dpi.px(parent, 18)
        self._gap = _dpi.px(parent, 8)
        self._edge = _dpi.px(parent, 4)
        line_h = self._font.metrics("linespace")
        self._h = max(self._box, line_h) + self._edge * 2
        w = self._box + self._gap + self._font.measure(self._text) + _dpi.px(parent, 6)
        self._outer_bg = bg or _parent_bg(parent)
        super().__init__(parent, width=max(40, w), height=self._h,
                         bg=self._outer_bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self._trace_id = None
        try:
            self._trace_id = variable.trace_add("write", lambda *_a: self._draw())
        except Exception:
            pass
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self._draw()

    def _toggle(self, _e=None):
        try:
            self._var.set(not bool(self._var.get()))
        except Exception:
            return
        self._draw()
        if callable(self._command):
            try:
                self._command()
            except Exception:
                pass

    def _on_enter(self, _e=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._draw()

    def _draw(self):
        try:
            c = self._palette
            self.delete("all")
            h = self._h
            box = self._box
            x = _dpi.px(self, 2)
            y = (h - box) / 2.0
            checked = False
            try:
                checked = bool(self._var.get())
            except Exception:
                checked = False
            fill = c["accent"] if checked else c["field"]
            outline = c["accent"] if (checked or self._hover) else c["field_border"]
            pts = _round_rect_points(x, y, x + box, y + box,
                                     _dpi.px(self, 4))
            self.create_polygon(pts, smooth=True, splinesteps=14,
                                fill=fill, outline=outline, width=1)
            if checked:
                lw = max(2, _dpi.px(self, 2))
                self.create_line(
                    x + box * 0.25, y + box * 0.52,
                    x + box * 0.43, y + box * 0.70,
                    x + box * 0.76, y + box * 0.30,
                    fill="#ffffff", width=lw, capstyle="round", joinstyle="round")
            self.create_text(
                x + box + self._gap, h / 2.0, text=self._text,
                fill=c["title"] if self._hover else c["fg"],
                font=self._font_spec, anchor="w")
        except Exception:
            pass

    def apply_palette(self, c):
        self._palette = c
        try:
            self.configure(bg=_parent_bg(self.master))
        except Exception:
            pass
        self._draw()

    def destroy(self):
        try:
            if self._trace_id:
                self._var.trace_remove("write", self._trace_id)
        except Exception:
            pass
        super().destroy()


class RoundedCard(tk.Frame):
    """圆角卡片容器：Canvas 画圆角底板，内容放进 body（普通 Frame）。"""

    def __init__(self, parent, palette=None, fill=None, radius=10,
                 padx=0, pady=0, outer_bg=None):
        self._palette = palette or _ACTIVE_PALETTE
        self._radius = radius
        self._px = _dpi.px(parent, padx)
        self._py = _dpi.px(parent, pady)
        if fill is None:
            self._fill_role = "card"
            self.fill = self._palette["card"]
        elif fill == self._palette["field"]:
            self._fill_role = "field"
            self.fill = fill
        else:
            self._fill_role = None
            self.fill = fill
        self._outer_bg = outer_bg or _parent_bg(parent)
        super().__init__(parent, bg=self._outer_bg, highlightthickness=0, bd=0)
        self.canvas = tk.Canvas(self, bg=self._outer_bg, highlightthickness=0,
                                bd=0, height=1)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=self.fill, bd=0, highlightthickness=0)
        self._win = self.canvas.create_window(self._px, self._py,
                                              window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._sync_height)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.after_idle(self._sync_height)

    def _sync_height(self, _e=None):
        try:
            if not self.winfo_exists():
                return
            want = int(self.body.winfo_reqheight()) + self._py * 2
            if int(self.canvas.cget("height")) != want:
                self.canvas.configure(height=max(want, 2))
        except Exception:
            pass

    def _on_canvas(self, event=None):
        try:
            w = int(event.width) if event is not None else int(self.canvas.winfo_width())
            h = int(event.height) if event is not None else int(self.canvas.winfo_height())
        except Exception:
            return
        if w <= 1:
            return
        self.canvas.itemconfigure(self._win, width=max(10, w - self._px * 2))
        self._draw(w, h)

    def _draw(self, w=None, h=None):
        try:
            if w is None:
                w = int(self.canvas.winfo_width())
            if h is None:
                h = int(self.canvas.winfo_height())
            if w <= 1 or h <= 1:
                return
            c = self._palette
            self.canvas.delete("cardbg")
            pts = _round_rect_points(1, 1, max(w - 2, 2), max(h - 2, 2),
                                     _dpi.px(self, self._radius))
            outline = c.get("field_border" if self._fill_role == "field" else "border",
                            c["border"])
            self.canvas.create_polygon(pts, smooth=True, splinesteps=18,
                                       fill=self.fill, outline=outline, width=1,
                                       tags="cardbg")
            self.canvas.tag_lower("cardbg")
        except Exception:
            pass

    def apply_palette(self, c):
        self._palette = c
        if self._fill_role == "card":
            self.fill = c["card"]
        elif self._fill_role == "field":
            self.fill = c["field"]
        try:
            self.configure(bg=_parent_bg(self.master))
            self.canvas.configure(bg=_parent_bg(self.master))
            self.body.configure(bg=self.fill)
        except Exception:
            pass
        self._draw()


# ------------------------- 全局皮肤引擎 -------------------------
def _excluded_paths(app):
    """阅读区正文、全屏浮层、桌面歌词窗保持各自主题，不参与 UI 换肤。"""
    out = set()
    for attr in ("text", "_overlay", "_text_scrollbar"):
        w = getattr(app, attr, None)
        if w is not None:
            try:
                out.add(str(w))
            except Exception:
                pass
    lyr = getattr(app, "_lyric", None)
    if lyr is not None:
        win = getattr(lyr, "win", None)
        if win is not None:
            try:
                out.add(str(win))
            except Exception:
                pass
    return out


def _in_subtree(path, roots):
    for r in roots:
        if path == r or path.startswith(r + "."):
            return True
    return False


def _style_ttk(root, c):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    df = ("微软雅黑", 9)
    _P = lambda v: _dpi.px(root, v)
    style.configure("TButton", font=df, padding=(_P(12), _P(6)),
                    background=c["btn"], foreground=c["fg"],
                    bordercolor=c["border"], lightcolor=c["btn"], darkcolor=c["btn"],
                    relief="flat", borderwidth=1, focusthickness=0)
    style.map("TButton",
              background=[("disabled", c["btn"]), ("pressed", c["pressed"]), ("active", c["hover"])],
              bordercolor=[("disabled", c["border"]), ("active", c["accent"]),
                           ("pressed", c["accent"])],
              lightcolor=[("pressed", c["pressed"]), ("active", c["hover"])],
              darkcolor=[("pressed", c["pressed"]), ("active", c["hover"])],
              foreground=[("disabled", c["dim"])])
    _style_ttk_round_button(root, style, c)

    style.configure("TCombobox", font=df, fieldbackground=c["field"],
                    background=c["btn"], foreground=c["fg"], arrowcolor=c["muted"],
                    bordercolor=c["field_border"], lightcolor=c["field"],
                    darkcolor=c["field"], padding=(_P(6), _P(4)), arrowsize=_P(13))
    style.map("TCombobox",
              fieldbackground=[("readonly", c["field"]), ("disabled", c["bg"]),
                               ("focus", c["field"])],
              background=[("active", c["hover"]), ("pressed", c["pressed"])],
              foreground=[("readonly", c["fg"]), ("disabled", c["dim"])],
              bordercolor=[("focus", c["accent"]), ("active", c["accent"])],
              arrowcolor=[("active", c["title"])])
    try:
        root.option_add("*TCombobox*Listbox.background", c["field"])
        root.option_add("*TCombobox*Listbox.foreground", c["fg"])
        root.option_add("*TCombobox*Listbox.selectBackground", c["selected"])
        root.option_add("*TCombobox*Listbox.selectForeground", c["title"])
    except Exception:
        pass

    style.configure("TProgressbar", troughcolor=c["trough"], background=c["accent"],
                    bordercolor=c["border"], lightcolor=c["accent"], darkcolor=c["accent"],
                    thickness=_P(12))
    style.configure("Treeview", font=df, rowheight=_P(30),
                    background=c["field"], foreground=c["fg"],
                    fieldbackground=c["field"], bordercolor=c["border"],
                    lightcolor=c["field"], darkcolor=c["field"])
    style.map("Treeview",
              background=[("selected", c["selected"])],
              foreground=[("selected", c["title"])])
    style.configure("Treeview.Heading", font=("微软雅黑", 9, "bold"),
                    background=c["btn"], foreground=c["fg"],
                    bordercolor=c["border"], lightcolor=c["btn"], darkcolor=c["btn"],
                    padding=(_P(8), _P(8)))
    style.map("Treeview.Heading",
              background=[("active", c["hover"])],
              foreground=[("active", c["title"])])

    style.configure("TNotebook", background=c["bg"], bordercolor=c["border"],
                    lightcolor=c["bg"], darkcolor=c["bg"], tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", font=df, padding=(_P(14), _P(8)),
                    background=c["tab_bg"], foreground=c["muted"],
                    lightcolor=c["tab_bg"], darkcolor=c["tab_bg"],
                    bordercolor=c["border"])
    style.map("TNotebook.Tab",
              background=[("selected", c["tab_active"]), ("active", c["hover"])],
              foreground=[("selected", c["title"]), ("active", c["fg"])])

    style.configure("TPanedwindow", background=c["border"], sashwidth=_P(8), sashrelief="flat")
    style.configure("TSeparator", background=c["border"])
    style.configure("Seek.Horizontal.TScale", troughcolor=c["trough"],
                    background=c["slider"], bordercolor=c["border"],
                    lightcolor=c["slider"], darkcolor=c["slider_active"])
    style.map("Seek.Horizontal.TScale", background=[("active", c["slider_active"])])
    style.configure("TScale", troughcolor=c["trough"], background=c["slider"],
                    bordercolor=c["border"], lightcolor=c["slider"], darkcolor=c["slider"],
                    gripcount=0)
    style.map("TScale", background=[("active", c["slider_active"])])
    style.configure("TLabel", font=df, foreground=c["fg"], background=c["bg"])
    style.configure("TFrame", background=c["bg"])
    style.configure("TEntry", font=df, fieldbackground=c["field"], foreground=c["fg"],
                    bordercolor=c["field_border"], lightcolor=c["field"],
                    darkcolor=c["field"], padding=(_P(7), _P(6)))
    style.map("TEntry", bordercolor=[("focus", c["accent"])],
              foreground=[("disabled", c["dim"])])
    style.configure("TCheckbutton", font=df, background=c["bg"], foreground=c["fg"],
                    indicatorcolor=c["field"], indicatorrelief="flat")
    style.map("TCheckbutton",
              background=[("active", c["bg"])],
              foreground=[("active", c["title"])],
              indicatorcolor=[("selected", c["accent"]), ("active", c["hover"])])
    style.configure("TRadiobutton", font=df, background=c["bg"], foreground=c["fg"])
    style.map("TRadiobutton", background=[("active", c["bg"])],
              foreground=[("active", c["title"])])
    style.configure("TScrollbar", troughcolor=c["trough"], background=c["btn"],
                    bordercolor=c["trough"], arrowcolor=c["muted"],
                    lightcolor=c["btn"], darkcolor=c["btn"], gripcount=0,
                    arrowsize=_P(12))
    style.map("TScrollbar", background=[("active", c["hover"])])
    for _orient in ("Vertical", "Horizontal"):
        _st = "DD.%s.TScrollbar" % _orient
        style.configure(_st, troughcolor=c["trough"], background=c["btn"],
                        bordercolor=c["trough"], arrowcolor=c["muted"],
                        lightcolor=c["btn"], darkcolor=c["btn"], gripcount=0,
                        arrowsize=_P(12), relief="flat")
        style.map(_st, background=[("active", c["hover"]), ("pressed", c["pressed"])],
                  arrowcolor=[("active", c["title"])])
    style.configure("Page.Vertical.TScrollbar", troughcolor=c["bg"], background=c["slider"],
                    bordercolor=c["bg"], arrowcolor=c["muted"], lightcolor=c["slider"],
                    darkcolor=c["slider"], gripcount=0, arrowsize=_P(12), relief="flat")
    style.map("Page.Vertical.TScrollbar",
              background=[("active", c["accent_hover"]), ("pressed", c["accent_pressed"])],
              arrowcolor=[("active", c["title"])])
    # 主窗口专用进度条样式与通用样式保持一致
    style.configure("Seek.Horizontal.TScale", troughcolor=c["trough"],
                    background=c["slider"], bordercolor=c["border"],
                    lightcolor=c["slider"], darkcolor=c["slider_active"])


def _install_option_db(root, c):
    df = ("微软雅黑", 9)
    opts = {
        "*Menu.Font": df,
        "*Menu.activeBackground": c["hover"],
        "*Menu.activeForeground": c["title"],
        "*Menu.background": c["field"],
        "*Menu.foreground": c["fg"],
        "*Menu.relief": "flat",
        "*Menu.borderwidth": 1,
        "*Listbox.font": df,
        "*Listbox.selectBackground": c["selected"],
        "*Listbox.selectForeground": c["title"],
        "*Listbox.background": c["field"],
        "*Listbox.foreground": c["fg"],
        "*Entry.background": c["field"],
        "*Entry.foreground": c["fg"],
        "*Entry.insertBackground": c["fg"],
        "*Text.background": c["field"],
        "*Text.foreground": c["fg"],
        "*Text.insertBackground": c["fg"],
        "*Spinbox.background": c["field"],
        "*Spinbox.foreground": c["fg"],
        "*Button.foreground": c["fg"],
        "*Label.foreground": c["fg"],
        "*Checkbutton.font": df,
        "*Checkbutton.background": c["bg"],
        "*Checkbutton.foreground": c["fg"],
        "*Checkbutton.activeBackground": c["bg"],
        "*Checkbutton.activeForeground": c["fg"],
        "*Radiobutton.background": c["bg"],
        "*Radiobutton.foreground": c["fg"],
        "*Radiobutton.activeBackground": c["bg"],
        "*Radiobutton.activeForeground": c["fg"],
        "*Scale.background": c["bg"],
        "*Scale.foreground": c["fg"],
        "*Scrollbar.troughColor": c["trough"],
        "*Scrollbar.background": c["btn"],
        "*Scrollbar.activeBackground": c["hover"],
        "*Frame.background": c["bg"],
        "*Label.background": c["bg"],
        "*Button.background": c["btn"],
        "*Toplevel.background": c["bg"],
    }
    for k, v in opts.items():
        try:
            root.option_add(k, v)
        except Exception:
            pass


def _style_button(widget, c, container_bg):
    rgb = _widget_rgb(widget, "bg")
    try:
        anchor = str(widget.cget("anchor"))
        relief = str(widget.cget("relief"))
    except Exception:
        anchor, relief = "", ""
    # 书架标题那种扁平横条按钮：不要做成凸起按钮
    if anchor == "w" and relief == "flat" and rgb and not _is_dark(rgb):
        try:
            widget.configure(bg=container_bg, fg=c["title"],
                             activebackground=c["hover"], activeforeground=c["title"],
                             relief="flat", bd=0, highlightthickness=0, cursor="hand2")
        except Exception:
            pass
        return
    kind = getattr(widget, "_dd_kind", None)
    if kind not in ("primary", "danger", "normal"):
        if _is_accent_color(rgb):
            kind = "primary"
        elif _is_danger_color(rgb):
            kind = "danger"
        else:
            kind = "normal"
        try:
            widget._dd_kind = kind
        except Exception:
            pass
    if kind == "primary":
        bg, fg, abg, afg, hb = c["accent"], "#ffffff", c["accent_hover"], "#ffffff", c["accent_border"]
    elif kind == "danger":
        bg, fg, abg, afg, hb = c["danger_bg"], c["danger_fg"], c["danger_hover_bg"], c["danger_hover_fg"], c["danger_border"]
    else:
        bg, fg, abg, afg, hb = c["btn"], c["fg"], c["hover"], c["title"], c["border"]
    try:
        widget.configure(bg=bg, fg=fg, activebackground=abg, activeforeground=afg,
                         disabledforeground=c["dim"], relief="flat", bd=0,
                         highlightthickness=0, cursor="hand2")
    except Exception:
        pass
    # 原生 tk.Button 的 padx/pady 不读 option 数据库，且写死像素不会随系统缩放变大；
    # 这里把原有内边距按 DPI 放大（至少保证 5px 高、10px 宽的呼吸空间），按钮高度才会跟着字体一起长。
    try:
        _sc = _dpi.factor(widget)
        _py = int(float(widget.cget("pady") or 0))
        _px = int(float(widget.cget("padx") or 0))
        widget.configure(
            pady=max(_dpi.px(widget, 5), int(round(_py * _sc))),
            padx=max(_dpi.px(widget, 10), int(round(_px * _sc))),
        )
    except Exception:
        pass
    _apply_round_native_button(widget, c, container_bg)


def _style_frame(widget, app, c, container_bg):
    is_card = False
    try:
        if int(widget.cget("highlightthickness") or 0) > 0:
            is_card = True
        if int(widget.cget("bd") or 0) > 0:
            is_card = True
        if str(widget.cget("relief")) in ("solid", "groove", "ridge"):
            is_card = True
    except Exception:
        pass
    bg = c["card"] if is_card else container_bg
    try:
        widget.configure(bg=bg)
        ht = int(widget.cget("highlightthickness") or 0)
        if ht > 0:
            widget.configure(highlightbackground=c["border"], highlightcolor=c["border"])
    except Exception:
        pass
    return bg


def _style_tree_tags(widget, c):
    known = {
        "caching": (c["link"], ""),
        "paused": (c["error"], ""),
        "done": (c["success"], ""),
        "building": (c["warning"], ""),
        "cur": (c["title"], c["selected"]),
    }
    for tag, (fg, bg) in known.items():
        try:
            # ttk.Treeview.tag_configure 必须带 tag 名（无参调用会抛 TypeError），
            # 直接按约定标签名重设颜色即可（不存在的标签建立后也只会闲置）。
            if bg:
                widget.tag_configure(tag, foreground=fg, background=bg)
            else:
                widget.tag_configure(tag, foreground=fg, background="")
        except Exception:
            pass


def style_widget_tree(widget, app, c, container_bg=None, excluded=None, version=None):
    """递归给一个控件树套皮肤；excluded 内的子树跳过。"""
    if getattr(widget, "_dd_skip_skin", False):
        return
    if excluded is None:
        excluded = _excluded_paths(app)
    try:
        path = str(widget)
    except Exception:
        return
    if _in_subtree(path, excluded):
        return
    try:
        exists = bool(widget.winfo_exists())
    except Exception:
        exists = False
    if not exists:
        return

    try:
        cls = widget.winfo_class()
    except Exception:
        return
    if cls == "Toplevel" or widget is getattr(app, "root", None):
        style_window_titlebar(widget, c)
    already = version is not None and getattr(widget, "_dd_skin_ver", None) == version
    if isinstance(widget, RoundButton):
        if not already:
            widget.apply_palette(c)
            try:
                widget._dd_skin_ver = version
            except Exception:
                pass
        return
    if isinstance(widget, (RoundedCard, RoundedEntry, RoundCheck)):
        if not already:
            try:
                widget.apply_palette(c)
            except Exception:
                pass
            try:
                widget._dd_skin_ver = version
            except Exception:
                pass
        return
    container_cls = ("Tk", "Toplevel", "Frame", "Labelframe", "Canvas")
    if already:
        if cls == "Button":
            # 普通 tk.Button 的圆角底图要等布局完成才有真实宽高，首次套皮时
            # 可能尚未映射；已处理过版本后仍需补贴一次。
            try:
                if widget.winfo_ismapped():
                    size = (widget.winfo_width(), widget.winfo_height())
                    if size[0] >= 4 and size[1] >= 4 and (
                            not widget.cget("image")
                            or getattr(widget, "_dd_btn_size", None) != size):
                        _apply_round_native_button(widget, c, _parent_bg(widget.master))
            except Exception:
                pass
            return
        if cls in container_cls:
            child_bg = _parent_bg(widget)
            for child in list(widget.winfo_children()):
                style_widget_tree(child, app, c, child_bg, excluded, version)
        return

    bg_here = container_bg if container_bg is not None else c["bg"]

    if cls == "Toplevel" or widget is getattr(app, "root", None):
        bg_here = c["bg"]
        try:
            widget.configure(bg=bg_here)
        except Exception:
            pass
    elif cls == "Frame":
        if widget is getattr(app, "root", None):
            bg_here = c["bg"]
        elif widget is getattr(app, "_toolbar", None):
            bg_here = c["panel"]
            try:
                widget.configure(bg=bg_here, highlightbackground=c["border"],
                                 highlightcolor=c["border"])
            except Exception:
                pass
        elif widget is getattr(app, "_left", None):
            bg_here = c["sidebar"]
            try:
                widget.configure(bg=bg_here)
            except Exception:
                pass
        elif widget is getattr(app, "root", None):
            bg_here = c["bg"]
        else:
            bg_here = _style_frame(widget, app, c, bg_here)
    elif cls == "Labelframe":
        bg_here = _style_frame(widget, app, c, bg_here)
        try:
            widget.configure(fg=c["fg"], highlightbackground=c["border"])
        except Exception:
            pass
    elif cls == "Label":
        try:
            fg = _map_fg(widget, widget.cget("fg"), c)
            widget.configure(bg=bg_here, fg=fg)
        except Exception:
            pass
    elif cls == "Button":
        _style_button(widget, c, bg_here)
    elif cls in ("Entry", "Spinbox", "TEntry"):
        if cls != "TEntry":
            try:
                widget.configure(bg=c["field"], fg=c["fg"], insertbackground=c["fg"],
                                 selectbackground=c["selected"], selectforeground=c["title"],
                                 relief="flat", bd=0, highlightthickness=1,
                                 highlightbackground=c["field_border"],
                                 highlightcolor=c["accent"],
                                 disabledbackground=c["bg"], disabledforeground=c["dim"])
            except Exception:
                pass
    elif cls == "Listbox":
        try:
            widget.configure(bg=c["field"], fg=c["fg"],
                             selectbackground=c["selected"], selectforeground=c["title"],
                             highlightthickness=1, highlightbackground=c["border"],
                             highlightcolor=c["accent"], relief="flat", bd=0)
        except Exception:
            pass
    elif cls == "Text":
        try:
            widget.configure(bg=c["field"], fg=c["fg"], insertbackground=c["fg"],
                             selectbackground=c["selected"], selectforeground=c["title"],
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=c["field_border"],
                             highlightcolor=c["accent"])
        except Exception:
            pass
    elif cls == "Checkbutton":
        try:
            widget.configure(bg=bg_here, fg=c["fg"], activebackground=bg_here,
                             activeforeground=c["title"], selectcolor=c["field"],
                             disabledforeground=c["dim"],
                             highlightthickness=0, bd=0)
        except Exception:
            pass
    elif cls == "Radiobutton":
        try:
            widget.configure(bg=bg_here, fg=c["fg"], activebackground=bg_here,
                             activeforeground=c["title"], selectcolor=c["field"],
                             disabledforeground=c["dim"], highlightthickness=0, bd=0)
        except Exception:
            pass
    elif cls == "Scale":
        try:
            widget.configure(bg=bg_here, fg=c["fg"], troughcolor=c["trough"],
                             activebackground=c["slider"], highlightthickness=0, bd=0)
        except Exception:
            pass
    elif cls == "Scrollbar":
        try:
            widget.configure(bg=c["btn"], activebackground=c["hover"],
                             troughcolor=c["trough"], highlightthickness=0,
                             relief="flat", bd=0)
        except Exception:
            pass
    elif cls == "Treeview":
        _style_tree_tags(widget, c)
    elif cls == "Canvas":
        # 普通容器画布随父容器；有图表/图片/自绘内容的不动
        pass

    try:
        widget._dd_skin_ver = version
    except Exception:
        pass

    for child in list(widget.winfo_children()):
        style_widget_tree(child, app, c, bg_here, excluded, version)


def reskin_app(app, c=None, version=None):
    if c is None:
        _, c = resolve_palette(getattr(app, "settings", {}).get("ui_theme"))
    if c is None:
        c = UI_THEMES[DEFAULT_UI_THEME]
    excluded = _excluded_paths(app)
    root = getattr(app, "root", None)
    if root is not None:
        style_widget_tree(root, app, c, c["bg"], excluded, version)


def apply_app_theme(app, name=None):
    """应用整套皮肤：ttk 样式 + 全局 option + 当前所有窗口 + 后续新窗口。"""
    global _ACTIVE_PALETTE
    resolved_name, c = resolve_palette(name)
    _ACTIVE_PALETTE = c
    root = app.root
    _style_ttk(root, c)
    _install_option_db(root, c)
    try:
        root.configure(bg=c["bg"])
    except Exception:
        pass
    try:
        app._skin_version = int(getattr(app, "_skin_version", 0)) + 1
    except Exception:
        app._skin_version = 1
    reskin_app(app, c, getattr(app, "_skin_version", 1))
    try:
        app.settings["ui_theme"] = resolved_name
        app.storage.set_setting("ui_theme", resolved_name)
    except Exception:
        pass
    return resolved_name, c


# ------------------------- 新窗口自动换肤监听 -------------------------
class SkinWatcher:
    """自动发现新开的 Toplevel / 动态控件并立刻套皮。"""

    def __init__(self, app):
        self.app = app
        self.root = app.root
        self._pending_tops = set()
        self._after_id = None
        self._map_bound = False
        try:
            self.root.bind_all("<Map>", self._on_map, add="+")
            self._map_bound = True
        except Exception:
            pass
        self._tick()

    def _on_map(self, event):
        try:
            w = event.widget
            top = w.winfo_toplevel()
            self._pending_tops.add(top)
            self.root.after_idle(self._flush_pending)
        except Exception:
            pass

    def _flush_pending(self):
        try:
            tops = list(self._pending_tops)
            self._pending_tops.clear()
            if not tops:
                return
            _, c = resolve_palette(self.app.settings.get("ui_theme"))
            ver = getattr(self.app, "_skin_version", 1)
            excluded = _excluded_paths(self.app)
            for top in tops:
                try:
                    if top.winfo_exists():
                        style_widget_tree(top, self.app, c, c["bg"], excluded, ver)
                except Exception:
                    pass
        except Exception:
            pass

    def _tick(self):
        try:
            self._flush_pending()
            _, c = resolve_palette(self.app.settings.get("ui_theme"))
            ver = getattr(self.app, "_skin_version", 1)
            excluded = _excluded_paths(self.app)
            style_widget_tree(self.root, self.app, c, c["bg"], excluded, ver)
        except Exception:
            pass
        try:
            self._after_id = self.root.after(300, self._tick)
        except Exception:
            self._after_id = None


def install_skin_watcher(app):
    """在主窗口构建完成后调用一次。"""
    watcher = getattr(app, "_skin_watcher", None)
    if watcher is not None:
        return watcher
    app._skin_watcher = SkinWatcher(app)
    return app._skin_watcher