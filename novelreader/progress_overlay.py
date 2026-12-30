# -*- coding: utf-8 -*-
"""ttk.Treeview 进度列的圆角渐变胶囊进度条叠加层（v2.4.5）。

Treeview 单元格本身不支持绘制圆角图形/渐变，这里用一块覆盖「进度」列的 Canvas
叠加在 Treeview 上方：逐行画行底色 + 圆角胶囊进度条（青→紫渐变）+ 右侧文字，
并接管进度列里的点击/双击/右键/滚轮事件，其余列仍由 Treeview 自己绘制。

要点：
- 渐变胶囊图由 Pillow 生成（3 倍超采样抗锯齿），按 (宽, 高, 进度整数, 底色) 缓存；
- 行坐标每次都用 tree.bbox(iid, column) 实时测量，滚动/缩放/选中变化后自动重绘；
- 只覆盖进度列区域（从表头下方开始），不会挡住表头与其他列。
"""
import tkinter as tk
import tkinter.font as tkfont
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageTk

from . import dpi as _dpi
from .constants import DEFAULT_UI_THEME, UI_THEMES
from .skin import resolve_palette

# 参考「风暴夜幕」配色的青→紫渐变
GRAD_START = (53, 217, 255)    # #35d9ff
GRAD_END = (124, 108, 255)     # #7c6cff


def _hex_rgb(s):
    try:
        s = str(s).strip()
        if len(s) == 7 and s.startswith("#"):
            return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
        return (40, 50, 80)
    except Exception:
        return (40, 50, 80)


class TreeProgressOverlay:
    def __init__(self, app, tree, parent, column="progress",
                 on_double=None, on_menu=None):
        self.app = app
        self.tree = tree
        self.parent = parent
        self.column = column
        self._on_double_cb = on_double
        self._on_menu_cb = on_menu
        self._rows = {}       # iid -> (pct or None, text)
        self._spans = {}      # iid -> (y0 in canvas, height)
        self._img_cache = OrderedDict()
        self._active_imgs = []
        self._pending = False
        self._heading_h = None
        self._col_x = 0
        self._col_w = 0
        self._font = tkfont.Font(family="微软雅黑", size=8)
        self._font_bold = tkfont.Font(family="微软雅黑", size=8, weight="bold")
        self.canvas = tk.Canvas(parent, highlightthickness=0, bd=0,
                                bg=self._pal()["field"])
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self.canvas.bind("<Button-3>", self._on_right)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        for ev in ("<Configure>", "<ButtonRelease-1>", "<<TreeviewSelect>>",
                   "<MouseWheel>", "<KeyRelease>"):
            try:
                self.tree.bind(ev, self._on_tree_event, add="+")
            except Exception:
                pass

    # ---------- 公共 ----------
    @property
    def offset_y(self):
        return int(self._heading_h or 0)

    @property
    def col_x(self):
        return int(self._col_x or 0)

    def _pal(self):
        try:
            name = self.app.settings.get("ui_theme", DEFAULT_UI_THEME)
            return resolve_palette(name)[1]
        except Exception:
            return UI_THEMES[DEFAULT_UI_THEME]

    def set_data(self, mapping):
        """mapping: {iid: (pct_or_None, text)}"""
        self._rows = dict(mapping or {})
        self.schedule()

    def schedule(self):
        if self._pending:
            return
        self._pending = True
        try:
            self.parent.after(15, self._do_redraw)
        except Exception:
            self._pending = False

    def _do_redraw(self):
        self._pending = False
        self.redraw()

    def destroy(self):
        try:
            self.canvas.destroy()
        except Exception:
            pass

    # ---------- 事件 ----------
    def _on_tree_event(self, _event=None):
        self.schedule()

    def _row_at(self, y):
        for iid, (cy, ch) in self._spans.items():
            if cy <= y < cy + ch:
                return iid
        return None

    def _on_click(self, event):
        iid = self._row_at(event.y)
        if not iid:
            return
        try:
            if getattr(event, "state", 0) & 0x0004:  # Ctrl
                sel = set(self.tree.selection())
                if iid in sel:
                    sel.discard(iid)
                else:
                    sel.add(iid)
                self.tree.selection_set(tuple(sel))
            else:
                self.tree.selection_set(iid)
            self.tree.focus(iid)
        except Exception:
            pass
        self.schedule()

    def _on_double(self, event):
        iid = self._row_at(event.y)
        if not iid:
            return
        try:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        except Exception:
            pass
        if self._on_double_cb is not None:
            try:
                self._on_double_cb(iid)
            except Exception:
                pass
        self.schedule()

    def _on_right(self, event):
        iid = self._row_at(event.y)
        if not iid:
            return
        try:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
        except Exception:
            pass
        if self._on_menu_cb is not None:
            try:
                self._on_menu_cb(iid, event)
            except Exception:
                pass
        self.schedule()

    def _on_wheel(self, event):
        try:
            delta = getattr(event, "delta", 0) or 0
            steps = int(-delta / 120) if delta else 0
            if steps == 0 and delta:
                steps = -1 if delta > 0 else 1
            self.tree.yview_scroll(steps, "units")
        except Exception:
            pass
        self.schedule()

    # ---------- 绘制 ----------
    def _pill_image(self, w, h, pct, pal):
        w = max(8, int(w))
        h = max(4, int(h))
        pct = max(0.0, min(100.0, float(pct)))
        q = round(pct * 2) / 2.0  # 半格缓存：0.5% 粒度
        key = (w, h, q, str(pal.get("trough", "")))
        img = self._img_cache.get(key)
        if img is not None:
            try:
                self._img_cache.move_to_end(key)
            except Exception:
                pass
            return img

        scale = 3
        W = max(4, w * scale)
        H = max(4, h * scale)
        radius = H // 2
        base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(base)
        trough = _hex_rgb(pal.get("trough", "#1a2447"))
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius,
                            fill=trough + (255,))
        if pct > 0:
            fw = int(round(W * pct / 100.0))
            fw = max(fw, min(W, H))  # 小进度至少画成一个圆点
            # 横向渐变（整条宽度取样，再按 fw 裁切）
            grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            gp = grad.load()
            for x in range(W):
                t = x / float(max(1, W - 1))
                r = int(GRAD_START[0] + (GRAD_END[0] - GRAD_START[0]) * t)
                g = int(GRAD_START[1] + (GRAD_END[1] - GRAD_START[1]) * t)
                b = int(GRAD_START[2] + (GRAD_END[2] - GRAD_START[2]) * t)
                c = (r, g, b, 255)
                for y in range(H):
                    gp[x, y] = c
            mask = Image.new("L", (W, H), 0)
            md = ImageDraw.Draw(mask)
            md.rounded_rectangle([0, 0, fw - 1, H - 1], radius=radius, fill=255)
            base.paste(grad, (0, 0), mask)
        out = base.resize((w, h), Image.LANCZOS)
        photo = ImageTk.PhotoImage(out, master=self.canvas)
        self._img_cache[key] = photo
        if len(self._img_cache) > 256:
            try:
                self._img_cache.popitem(last=False)
            except Exception:
                pass
        return photo

    @staticmethod
    def _row_fg(tags, pal):
        tags = tuple(tags or ())
        if "done" in tags:
            return pal.get("success", pal["fg"])
        if "paused" in tags:
            return pal.get("error", pal["fg"])
        if "caching" in tags:
            return pal.get("link", pal["fg"])
        if "building" in tags:
            return pal.get("warning", pal["fg"])
        return pal["fg"]

    def redraw(self):
        try:
            if not self.canvas.winfo_exists() or not self.tree.winfo_exists():
                return
            if not self.tree.winfo_ismapped():
                return
            children = self.tree.get_children()
            if not children:
                self.canvas.place_forget()
                return
            # 表头高度：第一行可见时 bbox 顶边即表头高度（只在顶部未滚动时更新）
            try:
                bb0 = self.tree.bbox(children[0], self.column)
            except Exception:
                bb0 = None
            if bb0:
                self._heading_h = int(bb0[1])
            if self._heading_h is None:
                # 还没量到表头高度（窗口刚建）：先找任一可见行上方的表头近似
                for iid in children:
                    bb = self.tree.bbox(iid, self.column)
                    if bb:
                        self._heading_h = int(bb[1]) - 1  # 近似：紧贴表头下
                        break
            if self._heading_h is None:
                return
            # 列位置/宽度：取任一可见行的进度列 bbox
            col_bb = None
            for iid in children:
                bb = self.tree.bbox(iid, self.column)
                if bb:
                    col_bb = bb
                    break
            if not col_bb:
                self.canvas.place_forget()
                return
            x, _y, w, _h = col_bb
            self._col_x = int(x)
            self._col_w = int(w)
            tree_h = int(self.tree.winfo_height())
            top = int(self._heading_h)
            ch_total = max(1, tree_h - top)
            self.canvas.place(x=self._col_x, y=top, width=self._col_w, height=ch_total)
            self.canvas.configure(bg=self._pal()["field"])
            self.canvas.delete("all")
            self._spans = {}
            self._active_imgs = []

            pal = self._pal()
            cw = self._col_w
            padx = _dpi.px(self.tree, 8)
            bar_h = _dpi.px(self.tree, 10)
            for iid in children:
                try:
                    bb = self.tree.bbox(iid, self.column)
                except Exception:
                    bb = None
                if not bb:
                    continue
                cy = int(bb[1]) - top
                chh = int(bb[3])
                if chh <= 0 or cy + chh < 0 or cy > ch_total:
                    continue
                pct, text = self._rows.get(iid, (None, ""))
                try:
                    sel = iid in self.tree.selection()
                    tags = self.tree.item(iid, "tags") or ()
                except Exception:
                    sel, tags = False, ()
                bg = pal["selected"] if (sel or "cur" in tuple(tags)) else pal["field"]
                self.canvas.create_rectangle(0, cy, cw, cy + chh, fill=bg, outline="")
                fg = pal["title"] if sel else self._row_fg(tags, pal)
                self._spans[iid] = (cy, chh)
                mid_y = cy + chh / 2.0
                if pct is None:
                    if text:
                        self.canvas.create_text(padx, mid_y, text=str(text),
                                                anchor="w", fill=fg, font=self._font)
                    continue
                text = str(text or ("%d%%" % int(round(float(pct)))))
                tw = self._font.measure(text)
                avail = cw - padx * 2 - tw - _dpi.px(self.tree, 8)
                bar_w = max(_dpi.px(self.tree, 36), min(_dpi.px(self.tree, 150), avail))
                bx = padx
                by = int(round(mid_y - bar_h / 2.0))
                img = self._pill_image(bar_w, bar_h, pct, pal)
                self._active_imgs.append(img)
                self.canvas.create_image(bx, by, anchor="nw", image=img)
                self.canvas.create_text(bx + bar_w + padx, mid_y, text=text,
                                        anchor="w", fill=fg, font=self._font)
        except Exception:
            pass
