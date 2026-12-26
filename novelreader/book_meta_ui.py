# -*- coding: utf-8 -*-
"""书架元数据编辑弹窗：单本编辑、批量编辑、选择封面。"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox

from . import dpi as _dpi
from .i18n import T as _T
from .shelf_meta import (
    clamp_rating, cover_cache_path, ensure_cover, make_cover_from_image,
    normalize_status, normalize_tags, status_candidates, tags_text, covers_dir,
)
from .skin import RoundedCard, RoundedEntry, RoundButton, resolve_palette


class BookMetaMixin:
    def _meta_palette(self):
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        return pal

    def _open_book_meta_dialog(self, bid, parent=None):
        meta = self.storage.get_book(bid)
        if not meta:
            messagebox.showinfo(_T("提示"), _T("请选择一本书"), parent=parent or self.root)
            return None
        pal = self._meta_palette()
        bg, card_bg = pal["bg"], pal["card"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("编辑书籍信息"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "560x600")
        top.minsize(_dpi.minsize(top, 480, 480))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(16), pady=P(12))
        card = RoundedCard(outer, palette=pal, padx=14, pady=12)
        card.pack(fill="both", expand=True)
        body = card.body
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        def add_field(row, col, label, value, span=1):
            holder = tk.Frame(body, bg=card_bg)
            holder.grid(row=row, column=col, columnspan=span, sticky="ew",
                        padx=(0 if col == 0 else P(10), 0), pady=(0, P(8)))
            tk.Label(holder, text=label, bg=card_bg, fg=pal["muted"],
                     font=("微软雅黑", 9), anchor="w").pack(fill="x")
            var = tk.StringVar(value=str(value if value is not None else ""))
            ent = RoundedEntry(holder, textvariable=var, palette=pal, height=34,
                               font=("微软雅黑", 10))
            ent.pack(fill="x", pady=(P(3), 0))
            return var, ent

        v_title, e_title = add_field(0, 0, _T("书名"), meta.get("title", ""))
        v_author, e_author = add_field(0, 1, _T("作者"), meta.get("author", ""))
        v_series, e_series = add_field(1, 0, _T("系列"), meta.get("series", ""))
        idx = meta.get("series_index") or 0
        idx_s = (str(int(idx)) if float(idx).is_integer() else str(idx)) if idx else ""
        v_idx, e_idx = add_field(1, 1, _T("系列序号"), idx_s)
        v_tags, e_tags = add_field(2, 0, _T("标签（逗号分隔）"), tags_text(meta.get("tags")))
        v_rating, e_rating = add_field(2, 1, _T("评分（0~5）"), meta.get("rating") or "")
        v_pub, e_pub = add_field(3, 0, _T("出版社"), meta.get("publisher", ""))
        v_pubdate, e_pubdate = add_field(3, 1, _T("出版日期"), meta.get("pubdate", ""))
        v_isbn, e_isbn = add_field(4, 0, _T("ISBN"), meta.get("isbn", ""))
        v_lang, e_lang = add_field(4, 1, _T("语言"), meta.get("language", ""))

        # 阅读状态
        st_row = tk.Frame(body, bg=card_bg)
        st_row.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, P(8)))
        tk.Label(st_row, text=_T("阅读状态"), bg=card_bg, fg=pal["muted"],
                 font=("微软雅黑", 9)).pack(anchor="w")
        cur_status = normalize_status(meta.get("status") or
                                      ("reading" if (meta.get("progress") or {}).get("percent", 0) else "unread"))
        v_status = tk.StringVar(value=cur_status)
        radrow = tk.Frame(st_row, bg=card_bg)
        radrow.pack(fill="x", pady=(P(3), 0))
        for code, text in status_candidates():
            tk.Radiobutton(radrow, text=_T(text), variable=v_status, value=code,
                           bg=card_bg, fg=pal["fg"], selectcolor=pal["card"],
                           activebackground=bg, activeforeground=pal["fg"],
                           highlightthickness=0, bd=0, font=("微软雅黑", 10)).pack(
                side="left", padx=(0, P(14)))

        # 封面
        cv_row = tk.Frame(body, bg=card_bg)
        cv_row.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(0, P(4)))
        cv_var = tk.StringVar(value=_T("当前封面：") + (os.path.basename(meta.get("cover") or "")
                                                       or _T("自动生成")))
        tk.Label(cv_row, textvariable=cv_var, bg=card_bg, fg=pal["muted"],
                 font=("微软雅黑", 9)).pack(side="left")
        chosen = {"src": meta.get("cover", "")}

        def choose_cover():
            path = filedialog.askopenfilename(
                parent=top, title=_T("选择封面图片"),
                filetypes=[(_T("图片"), "*.jpg *.jpeg *.png *.webp *.bmp"), (_T("所有文件"), "*.*")],
            )
            if not path:
                return
            ok = False
            try:
                from PIL import Image
                with Image.open(path) as im:
                    im.verify()
                ok = True
            except Exception:
                ok = False
            if ok:
                chosen["src"] = path
                cv_var.set(_T("当前封面：") + os.path.basename(path))
            else:
                messagebox.showerror(_T("错误"), _T("无法读取这张图片"), parent=top)

        RoundButton(cv_row, text=_T("选择封面"), command=choose_cover, height=28, padx=12,
                    font=("微软雅黑", 9)).pack(side="right")

        def save():
            title = v_title.get().strip()
            if not title:
                messagebox.showinfo(_T("提示"), _T("书名不能为空"), parent=top)
                e_title.focus_entry()
                return
            try:
                sidx = float(v_idx.get().strip() or 0)
            except Exception:
                sidx = 0.0
            try:
                rating = clamp_rating(v_rating.get())
            except Exception:
                rating = 0.0
            fields = {
                "title": title,
                "author": v_author.get().strip(),
                "series": v_series.get().strip(),
                "series_index": sidx,
                "tags": normalize_tags(v_tags.get()),
                "rating": rating,
                "status": normalize_status(v_status.get()),
                "publisher": v_pub.get().strip(),
                "pubdate": v_pubdate.get().strip(),
                "isbn": v_isbn.get().strip(),
                "language": v_lang.get().strip(),
            }
            if chosen["src"]:
                fields["cover"] = chosen["src"]
            self.storage.update_book_meta(bid, fields)
            # 若换了封面，强制重建缓存缩略图
            if chosen["src"] and chosen["src"] != meta.get("cover"):
                try:
                    ensure_cover(bid, self.storage.get_book(bid) or meta,
                                 self.settings.get("cache_dir", ""), regenerate=True,
                                 storage=self.storage)
                except Exception:
                    pass
            try:
                self._invalidate_shelf_cover(bid)
            except Exception:
                pass
            top.destroy()
            try:
                self._refresh_bookshelf()
            except Exception:
                pass

        top.bind("<Escape>", lambda e: top.destroy())
        btn_row = tk.Frame(outer, bg=bg)
        btn_row.pack(fill="x", pady=(P(10), 0))
        RoundButton(btn_row, text=_T("保存"), command=save, kind="primary", height=32, padx=18,
                    font=("微软雅黑", 10, "bold")).pack(side="right")
        RoundButton(btn_row, text=_T("取消"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right", padx=(0, P(8)))
        try:
            self._center_window(top)
        except Exception:
            pass
        try:
            top.grab_set()
        except Exception:
            pass
        try:
            top.wait_window()
        except Exception:
            pass
        return top

    def _open_batch_meta_dialog(self, bids, parent=None):
        bids = [b for b in bids if self.storage.get_book(b)]
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先选择书籍"), parent=parent or self.root)
            return None
        pal = self._meta_palette()
        bg, card_bg = pal["bg"], pal["card"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("批量编辑 {n} 本").format(n=len(bids)))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "480x400")
        top.resizable(False, False)
        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(16), pady=P(12))
        card = RoundedCard(outer, palette=pal, padx=14, pady=12)
        card.pack(fill="both", expand=True)
        body = card.body
        tk.Label(body, text=_T("留空的字段不修改；标签为追加，不覆盖原有标签。"),
                 bg=card_bg, fg=pal["muted"], font=("微软雅黑", 9), anchor="w").pack(fill="x", pady=(0, P(8)))

        def field(label):
            tk.Label(body, text=label, bg=card_bg, fg=pal["muted"],
                     font=("微软雅黑", 9), anchor="w").pack(fill="x", pady=(P(2), 0))
            var = tk.StringVar()
            RoundedEntry(body, textvariable=var, palette=pal, height=34,
                         font=("微软雅黑", 10)).pack(fill="x", pady=(P(3), P(6)))
            return var

        v_tags = field(_T("追加标签（逗号分隔）"))
        v_series = field(_T("系列（留空不改）"))
        v_author = field(_T("作者（留空不改）"))
        tk.Label(body, text=_T("阅读状态（留空不改）"), bg=card_bg, fg=pal["muted"],
                 font=("微软雅黑", 9), anchor="w").pack(fill="x", pady=(P(2), 0))
        v_status = tk.StringVar(value="")
        strow = tk.Frame(body, bg=card_bg)
        strow.pack(fill="x", pady=(P(3), P(4)))
        for code, text in (("", _T("不改")), ("unread", _T("未读")),
                           ("reading", _T("在读")), ("done", _T("读完"))):
            tk.Radiobutton(strow, text=text, variable=v_status, value=code,
                           bg=card_bg, fg=pal["fg"], selectcolor=pal["card"],
                           activebackground=bg, activeforeground=pal["fg"],
                           highlightthickness=0, bd=0, font=("微软雅黑", 9)).pack(
                side="left", padx=(0, P(10)))

        def save():
            add_tags = normalize_tags(v_tags.get())
            series = v_series.get().strip()
            author = v_author.get().strip()
            st = v_status.get().strip()
            for bid in bids:
                m = self.storage.get_book(bid) or {}
                fields = {}
                if add_tags:
                    fields["tags"] = normalize_tags((m.get("tags") or []) + add_tags)
                if series:
                    fields["series"] = series
                if author:
                    fields["author"] = author
                if st:
                    fields["status"] = normalize_status(st)
                if fields:
                    self.storage.update_book_meta(bid, fields)
            top.destroy()
            try:
                self._refresh_bookshelf()
            except Exception:
                pass

        btn_row = tk.Frame(outer, bg=bg)
        btn_row.pack(fill="x", pady=(P(10), 0))
        RoundButton(btn_row, text=_T("保存"), command=save, kind="primary", height=32, padx=18,
                    font=("微软雅黑", 10, "bold")).pack(side="right")
        RoundButton(btn_row, text=_T("取消"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right", padx=(0, P(8)))
        top.bind("<Escape>", lambda e: top.destroy())
        try:
            self._center_window(top)
        except Exception:
            pass
        return top