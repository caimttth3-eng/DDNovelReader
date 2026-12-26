# -*- coding: utf-8 -*-
"""新书架界面 Mixin：封面网格 + 列表双视图、搜索/状态筛选、虚拟渲染与编辑入口。"""
import os
import time
import tkinter as tk
from tkinter import messagebox

from . import dpi as _dpi
from .i18n import T as _T
from .shelf_meta import (
    book_matches, cover_cache_path, ensure_cover, normalize_tags,
    normalize_status, sort_books, status_label,
)
from .skin import resolve_palette, _round_rect_points


def _clip_text(text, limit):
    s = str(text or "").strip()
    return s if len(s) <= limit else s[:max(1, limit - 1)] + "…"


class NewShelfMixin:
    # ------------------------------------------------------------ 刷新/筛选/排序
    def _shelf_filter_values(self):
        q = ""
        try:
            q = self.shelf_search_var.get()
        except Exception:
            pass
        return (q, getattr(self, "_shelf_status_filter", "all"),
                getattr(self, "_shelf_tag_filter", ""),
                getattr(self, "_shelf_series_filter", ""))

    def _on_shelf_filter_changed(self, event=None):
        try:
            if getattr(self, "_shelf_filter_job", None):
                self.root.after_cancel(self._shelf_filter_job)
        except Exception:
            pass
        try:
            self._shelf_filter_job = self.root.after(120, self._refresh_bookshelf)
        except Exception:
            self._refresh_bookshelf()

    def _set_shelf_status_filter(self, code):
        self._shelf_status_filter = code or "all"
        for c, btn in getattr(self, "_shelf_filter_btns", {}).items():
            try:
                btn.configure(kind="tab_on" if c == self._shelf_status_filter else "normal")
            except Exception:
                pass
        self._refresh_bookshelf()

    def _toggle_shelf_view_mode(self):
        self._shelf_view = "list" if getattr(self, "_shelf_view", "grid") == "grid" else "grid"
        try:
            if self._shelf_view == "grid":
                # 从列表切回网格时沿用列表选中
                try:
                    self._shelf_selected = [s for s in self.shelf_tree.selection() if s != "__empty__"]
                except Exception:
                    pass
            if self._shelf_view == "list":
                self.shelf_grid.pack_forget()
                self._shelf_grid_sb.pack_forget()
                self._shelf_list_frame.pack(side="left", fill="both", expand=True)
                self._shelf_view_btn.configure(text=_T("封面"))
            else:
                self._shelf_list_frame.pack_forget()
                self.shelf_grid.pack(side="left", fill="both", expand=True)
                self._shelf_grid_sb.pack(side="right", fill="y")
                self._shelf_view_btn.configure(text=_T("列表"))
                self.root.after(30, self._draw_shelf_grid)
        except Exception:
            pass

    def _refresh_bookshelf(self):
        self._init_shelf_size_cache()
        self._shelf_drag_reset()
        if not hasattr(self, "shelf_tree"):
            return
        sel_bids = set(getattr(self, "_shelf_selected", []))
        try:
            for iid in self.shelf_tree.selection():
                if iid != "__empty__":
                    sel_bids.add(iid)
        except Exception:
            pass
        try:
            self.shelf_tree.delete(*self.shelf_tree.get_children())
        except Exception:
            return

        q, status, tag, series = self._shelf_filter_values()
        books = self.storage.all_books()
        rows = []
        for b in books.values():
            prog = b.get("progress") or {}
            pct = prog.get("percent", 0) or 0
            bid_i = b["id"]
            csize = self._shelf_size_cache.get(bid_i)
            if csize is None:
                csize = self.storage.book_cache_size(bid_i)
            if csize is None:
                csize = 0
                size_s = "…"
            else:
                size_s = self._format_bytes(csize) if csize else "-"
            ts = b.get("added_at", b.get("last_read_at", 0)) or 0
            try:
                time_s = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else "-"
            except Exception:
                time_s = "-"
            row = {
                "id": bid_i, "meta": b,
                "progress": float(pct),
                "title": b.get("title", _T("未命名")) or _T("未命名"),
                "author": str(b.get("author") or "").strip(),
                "series": str(b.get("series") or "").strip(),
                "series_index": b.get("series_index") or 0,
                "tags": normalize_tags(b.get("tags")),
                "rating": b.get("rating") or 0,
                "status": b.get("status") or "",
                "size": csize, "size_s": size_s,
                "time": ts, "time_s": time_s,
            }
            if book_matches(b, q, status, tag, series):
                rows.append(row)
        # 排序
        col = getattr(self, "_shelf_sort_col", "time")
        rev = getattr(self, "_shelf_sort_rev", True)
        rows = sort_books(rows, col, rev)
        arrows = {"progress": _T("进度"), "title": _T("书名"), "size": _T("大小"), "time": _T("时间")}
        for c, label in arrows.items():
            txt = label
            if c == col:
                txt = ("▼ " if rev else "▲ ") + label
            try:
                self.shelf_tree.heading(c, text=txt)
            except Exception:
                pass
        for r in rows:
            try:
                self.shelf_tree.insert("", "end", iid=r["id"],
                                       values=(f"{r['progress']:.0f}%", r["title"],
                                               r["size_s"], r["time_s"]))
            except Exception:
                pass
        try:
            keep = tuple(b for b in sel_bids if self.shelf_tree.exists(b))
            if keep:
                self.shelf_tree.selection_set(keep)
        except Exception:
            pass
        if not rows:
            msg = _T("（没有匹配的书籍）") if (q or status != "all" or tag or series) else _T("（书架为空，点击『添加书籍』导入）")
            try:
                self.shelf_tree.insert("", "end", iid="__empty__", values=("", msg, "", ""))
            except Exception:
                pass
        self._shelf_rows_data = {r["id"]: r for r in rows}
        self._shelf_visible_bids = [r["id"] for r in rows]
        vis = set(self._shelf_visible_bids)
        self._shelf_selected = [b for b in getattr(self, "_shelf_selected", []) if b in vis]
        if not getattr(self, "_shelf_grid_ready", False):
            try:
                self._shelf_grid_sb.configure(command=self._shelf_grid_yview)
                self._shelf_grid_ready = True
            except Exception:
                pass
        self._draw_shelf_grid()
        try:
            self._refresh_shelf_sizes_async()
        except Exception:
            pass

    def _shelf_sort(self, col):
        if getattr(self, "_shelf_sort_col", "") == col:
            self._shelf_sort_rev = not getattr(self, "_shelf_sort_rev", True)
        else:
            self._shelf_sort_col = col
            self._shelf_sort_rev = (col == "time")
        self._refresh_bookshelf()

    # ------------------------------------------------------------ 选择/旧接口兼容
    def _shelf_sync_tree_selection(self, bids):
        try:
            self.shelf_tree.selection_remove(*self.shelf_tree.selection())
            keep = [b for b in bids if self.shelf_tree.exists(b)]
            if keep:
                self.shelf_tree.selection_set(keep)
        except Exception:
            pass

    def _selected_bids(self):
        if getattr(self, "_shelf_view", "grid") == "grid":
            vis = set(getattr(self, "_shelf_visible_bids", []))
            sel = [b for b in getattr(self, "_shelf_selected", []) if b in vis]
            if sel:
                return sel
            try:
                return [s for s in self.shelf_tree.selection() if s in vis]
            except Exception:
                return []
        try:
            sel = list(self.shelf_tree.selection())
        except Exception:
            return []
        return [s for s in sel if s != "__empty__"]

    def _selected_bid(self):
        bids = self._selected_bids()
        return bids[0] if bids else None

    def _shelf_rows(self):
        if getattr(self, "_shelf_view", "grid") == "grid":
            return list(getattr(self, "_shelf_visible_bids", []))
        try:
            return [iid for iid in self.shelf_tree.get_children() if iid != "__empty__"]
        except Exception:
            return []

    def _shelf_row_index_at(self, x, y):
        if getattr(self, "_shelf_view", "grid") == "grid":
            return None
        rows = self._shelf_rows()
        if not rows:
            return None
        try:
            if self.shelf_tree.identify_region(x, y) in ("heading", "separator"):
                return None
        except Exception:
            pass
        iid = ""
        try:
            iid = self.shelf_tree.identify_row(y)
        except Exception:
            pass
        if iid:
            try:
                return rows.index(iid)
            except ValueError:
                return None
        for idx, rid in enumerate(rows):
            try:
                bb = self.shelf_tree.bbox(rid)
            except Exception:
                bb = None
            if not bb:
                continue
            if y < bb[1] + bb[3] / 2:
                return idx
        return len(rows)

    def _shelf_drag_begin(self, event):
        if getattr(self, "_shelf_view", "grid") == "grid":
            return
        super()._shelf_drag_begin(event)

    def _shelf_drag_motion(self, event):
        if getattr(self, "_shelf_view", "grid") == "grid":
            return None
        return super()._shelf_drag_motion(event)

    def _shelf_select_all(self, event=None):
        if getattr(self, "_shelf_view", "grid") == "grid":
            self._shelf_selected = list(getattr(self, "_shelf_visible_bids", []))
            self._shelf_sync_tree_selection(self._shelf_selected)
            self._draw_shelf_grid()
            return "break"
        return super()._shelf_select_all(event)

    def _open_shelf_row(self, event):
        if getattr(self, "_shelf_view", "grid") == "grid":
            return
        try:
            iid = self.shelf_tree.identify_row(event.y)
        except Exception:
            iid = ""
        if iid and iid != "__empty__":
            self.open_book(iid)

    # ------------------------------------------------------------ 封面网格绘制
    def _shelf_grid_yview(self, *args):
        try:
            self.shelf_grid.yview(*args)
        except Exception:
            pass
        self._draw_shelf_grid()

    def _shelf_grid_mousewheel(self, event):
        if getattr(self, "_shelf_view", "grid") != "grid":
            return None
        try:
            delta = -1 if getattr(event, "delta", 0) > 0 else 1
            self.shelf_grid.yview_scroll(delta * 3, "units")
            self._draw_shelf_grid()
        except Exception:
            pass
        return "break"

    def _invalidate_shelf_cover(self, bid):
        cache = getattr(self, "_shelf_cover_cache", None)
        if not isinstance(cache, dict):
            return
        for k in [k for k in cache if k == bid or str(k).startswith(str(bid) + ":")]:
            try:
                del cache[k]
            except Exception:
                pass

    def _shelf_photo_for(self, bid, row, cw, ch):
        cache = getattr(self, "_shelf_cover_cache", None)
        if cache is None:
            cache = {}
            self._shelf_cover_cache = cache
        key = "%s:%dx%d" % (bid, cw, ch)
        if key in cache:
            return cache[key]
        try:
            path = cover_cache_path(bid, self.settings.get("cache_dir", ""))
            if not os.path.exists(path):
                path = ensure_cover(bid, row.get("meta") or {},
                                    self.settings.get("cache_dir", ""), storage=self.storage)
            if not path or not os.path.exists(path):
                return None
            from PIL import Image, ImageTk
            im = Image.open(path).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
            ph = ImageTk.PhotoImage(im, master=self.shelf_grid)
            if len(cache) > 240:
                cache.clear()
            cache[key] = ph
            return ph
        except Exception:
            return None

    def _shelf_grid_metrics(self):
        P = lambda v: _dpi.px(self.shelf_grid, v)
        try:
            w = int(self.shelf_grid.winfo_width())
        except Exception:
            w = 280
        if w <= 1:
            w = _dpi.px(self.root, 280)
        margin = P(7)
        gap = P(7)
        if w < P(330):
            cols = 2
        elif w < P(520):
            cols = 3
        else:
            cols = 4
        tile_w = max(P(70), (w - margin * 2 - gap * (cols - 1)) // cols)
        cover_w = max(P(54), tile_w - P(8))
        cover_h = int(cover_w * 1.42)
        tile_h = cover_h + P(40)
        return w, margin, gap, cols, tile_w, tile_h, cover_w, cover_h

    def _draw_shelf_grid(self):
        if not hasattr(self, "shelf_grid") or getattr(self, "_shelf_view", "grid") != "grid":
            return
        canvas = self.shelf_grid
        try:
            w, margin, gap, cols, tile_w, tile_h, cover_w, cover_h = self._shelf_grid_metrics()
            _, pal = resolve_palette(self.settings.get("ui_theme", ""))
            canvas.configure(bg=pal["bg"])
            canvas.delete("all")
            self._shelf_grid_prog_items = {}
            self._shelf_grid_cards = []
            rows = getattr(self, "_shelf_rows_data", {})
            bids = list(getattr(self, "_shelf_visible_bids", []))
            if not bids:
                canvas.configure(scrollregion=(0, 0, w, max(1, canvas.winfo_height())))
                empty = _T("（没有匹配的书籍）") if (self.shelf_search_var.get().strip()
                                              or getattr(self, "_shelf_status_filter", "all") != "all") else _T("（书架为空，点击『添加书籍』导入）")
                canvas.create_text(w // 2, _dpi.px(canvas, 70), text=empty, fill=pal["muted"],
                                   font=("微软雅黑", 10), width=max(80, w - 30), justify="center")
                return
            n = len(bids)
            nrows = (n + cols - 1) // cols
            total_h = margin + nrows * tile_h + (nrows - 1) * gap + margin
            canvas.configure(scrollregion=(0, 0, w, total_h))
            top = max(0, int(canvas.canvasy(0)))
            view_h = max(1, int(canvas.winfo_height()))
            first_row = max(0, (top - margin) // (tile_h + gap) - 1)
            last_row = min(nrows - 1, (top + view_h - margin) // (tile_h + gap) + 1)
            selected = set(getattr(self, "_shelf_selected", []))
            P = lambda v: _dpi.px(canvas, v)
            for ridx in range(first_row, last_row + 1):
                for c in range(cols):
                    idx = ridx * cols + c
                    if idx >= n:
                        break
                    bid = bids[idx]
                    row = rows.get(bid)
                    if not row:
                        continue
                    x = margin + c * (tile_w + gap)
                    y = margin + ridx * (tile_h + gap)
                    self._shelf_grid_cards.append((bid, x, y, tile_w, tile_h))
                    is_sel = bid in selected
                    tags = ("shelf_card", "bid:%s" % bid)
                    fill = pal["selected"] if is_sel else pal["card"]
                    outline = pal["accent"] if is_sel else pal["border"]
                    pts = _round_rect_points(x, y, x + tile_w, y + tile_h, P(8))
                    canvas.create_polygon(pts, smooth=True, splinesteps=14, fill=fill,
                                          outline=outline, width=2 if is_sel else 1, tags=tags)
                    cx = x + (tile_w - cover_w) // 2
                    cy = y + P(4)
                    ph = self._shelf_photo_for(bid, row, cover_w, cover_h)
                    if ph is not None:
                        canvas.create_image(cx, cy, anchor="nw", image=ph, tags=tags)
                    else:
                        canvas.create_rectangle(cx, cy, cx + cover_w, cy + cover_h,
                                                fill=pal["card_alt"], outline=pal["border"], tags=tags)
                        canvas.create_text(cx + cover_w // 2, cy + cover_h // 2,
                                           text=(row.get("title") or "?")[:1],
                                           fill=pal["muted"], font=("微软雅黑", 18, "bold"), tags=tags)
                    # 系列角标
                    if row.get("series"):
                        si = row.get("series_index") or 0
                        badge = row["series"] + ((" #%g" % si) if si else "")
                        badge = _clip_text(badge, 12)
                        badge_font = ("微软雅黑", 7)
                        try:
                            bw = int(canvas.tk.call("font", "measure", badge_font, badge)) + P(8)
                        except Exception:
                            bw = len(badge) * 8 + P(8)
                        bx2 = cx + cover_w
                        canvas.create_rectangle(bx2 - bw, cy, bx2, cy + P(16),
                                                fill=pal["tab_active"], outline="", tags=tags)
                        canvas.create_text(bx2 - bw // 2, cy + P(8), text=badge, fill=pal["title"],
                                           font=badge_font, tags=tags)
                    ty = cy + cover_h + P(2)
                    title = _clip_text(row.get("title") or _T("未命名"), 10 if tile_w < P(130) else 16)
                    canvas.create_text(x + tile_w // 2, ty, text=title, fill=pal["title"],
                                       font=("微软雅黑", 8, "bold"), width=tile_w - P(4),
                                       justify="center", anchor="n", tags=tags)
                    author = _clip_text(row.get("author") or _T("未知作者"), 9 if tile_w < P(130) else 12)
                    canvas.create_text(x + tile_w // 2, ty + P(15), text=author,
                                       fill=pal["muted"], font=("微软雅黑", 7),
                                       width=tile_w - P(4), anchor="n", tags=tags)
                    # 进度条
                    bx = x + P(6)
                    bw = tile_w - P(12)
                    by = y + tile_h - P(6)
                    canvas.create_rectangle(bx, by, bx + bw, by + P(3),
                                            fill=pal["trough"], outline="", tags=tags)
                    pct = max(0.0, min(100.0, float(row.get("progress") or 0)))
                    fill_w = int(bw * pct / 100.0)
                    prog_item = canvas.create_rectangle(bx, by, bx + fill_w, by + P(3),
                                                        fill=pal["accent"], outline="", tags=tags)
                    txt_item = canvas.create_text(x + tile_w - P(5), ty + P(26),
                                                  text="%d%%" % int(pct), fill=pal["muted"],
                                                  font=("微软雅黑", 7), anchor="e", tags=tags)
                    self._shelf_grid_prog_items[bid] = (prog_item, txt_item, bx, bw, by, P(3))
        except Exception:
            pass

    def _shelf_card_at(self, x, y):
        try:
            cx = self.shelf_grid.canvasx(x)
            cy = self.shelf_grid.canvasy(y)
            for bid, card_x, card_y, card_w, card_h in getattr(self, "_shelf_grid_cards", []):
                if card_x <= cx <= card_x + card_w and card_y <= cy <= card_y + card_h:
                    return bid
        except Exception:
            pass
        return None

    def _shelf_grid_click(self, event):
        bid = self._shelf_card_at(event.x, event.y)
        state = getattr(event, "state", 0)
        mod = bool(state & 0x0004)
        if bid:
            if mod:
                if bid in self._shelf_selected:
                    self._shelf_selected.remove(bid)
                else:
                    self._shelf_selected.append(bid)
            else:
                self._shelf_selected = [bid]
        else:
            if not mod:
                self._shelf_selected = []
        self._shelf_sync_tree_selection(self._shelf_selected)
        self._draw_shelf_grid()
        return "break"

    def _shelf_grid_double(self, event):
        bid = self._shelf_card_at(event.x, event.y)
        if bid:
            self._shelf_selected = [bid]
            try:
                self.open_book(bid)
            except Exception:
                pass
        return "break"

    def _update_shelf_progress(self, bid, pct):
        # 1) 列表视图单元格
        try:
            if self.shelf_tree.exists(bid):
                vals = list(self.shelf_tree.item(bid, "values"))
                if vals:
                    cells = f"{float(pct):.0f}%"
                    if vals[0] != cells:
                        vals[0] = cells
                        self.shelf_tree.item(bid, values=vals)
        except Exception:
            pass
        # 2) 封面网格中可见卡片的进度条只更新 item，不重绘整页
        try:
            row = (getattr(self, "_shelf_rows_data", {}) or {}).get(bid)
            if row is not None:
                row["progress"] = float(pct)
            info = (getattr(self, "_shelf_grid_prog_items", {}) or {}).get(bid)
            if info:
                prog_item, txt_item, bx, bw, by, bh = info
                w = int(bw * max(0.0, min(100.0, float(pct))) / 100.0)
                self.shelf_grid.coords(prog_item, bx, by, bx + w, by + bh)
                self.shelf_grid.itemconfigure(txt_item, text="%d%%" % int(float(pct)))
        except Exception:
            pass

    # ------------------------------------------------------------ 右键/编辑入口
    def _shelf_menu_set(self, label, state):
        try:
            end = self.shelf_menu.index("end")
            for i in range(int(end) + 1):
                try:
                    if self.shelf_menu.type(i) == "command" and self.shelf_menu.entrycget(i, "label") == label:
                        self.shelf_menu.entryconfigure(i, state=state)
                except Exception:
                    continue
        except Exception:
            pass

    def _popup_shelf_menu(self, event):
        view = getattr(self, "_shelf_view", "grid")
        bid = None
        if getattr(self, "_shelf_view", "grid") == "grid":
            bid = self._shelf_card_at(event.x, event.y)
            if bid and bid not in getattr(self, "_shelf_selected", []):
                self._shelf_selected = [bid]
                self._shelf_sync_tree_selection(self._shelf_selected)
                self._draw_shelf_grid()
        else:
            try:
                bid = self.shelf_tree.identify_row(event.y)
            except Exception:
                bid = ""
            if bid == "__empty__":
                bid = ""
            if bid:
                if bid not in self.shelf_tree.selection():
                    self.shelf_tree.selection_set(bid)
        sel = self._selected_bids()
        multi = len(sel) > 1
        single = len(sel) == 1
        # 单选/多选菜单禁用状态
        self._shelf_menu_set(_T("打开书籍"), "normal" if single else "disabled")
        self._shelf_menu_set(_T("编辑书籍信息"), "normal" if single else "disabled")
        self._shelf_menu_set(_T("批量编辑"), "normal" if len(sel) >= 2 else "disabled")
        self._shelf_menu_set(_T("导出已校对小说"), "normal" if single else "disabled")
        self._shelf_menu_set(_T("复制书名"), "normal" if single else "disabled")
        src_ok = False
        if single:
            smeta = self.storage.get_book(sel[0]) or {}
            sp = smeta.get("path", "")
            sbak = smeta.get("source_bak", "")
            src_ok = (sp and os.path.exists(sp)) or (sbak and os.path.exists(sbak))
        self._shelf_menu_set(_T("复制原文件"), "normal" if (single and src_ok) else "disabled")
        self._shelf_menu_set(_T("删除（保留缓存）"), "normal" if sel else "disabled")
        self._shelf_menu_set(_T("删除文件（清空缓存）"), "normal" if sel else "disabled")
        try:
            n = len(sel)
            if multi:
                self.shelf_menu.entryconfigure(
                    self._shelf_del_keep_idx,
                    label=_T("删除选中的 {n} 本（保留缓存）").format(n=n))
                self.shelf_menu.entryconfigure(
                    self._shelf_del_clear_idx,
                    label=_T("删除选中的 {n} 本文件（清空缓存）").format(n=n))
            else:
                self.shelf_menu.entryconfigure(self._shelf_del_keep_idx, label=_T("删除（保留缓存）"))
                self.shelf_menu.entryconfigure(self._shelf_del_clear_idx, label=_T("删除文件（清空缓存）"))
        except Exception:
            pass
        try:
            self._mv_refresh_menu_state()
        except Exception:
            pass
        try:
            self.shelf_menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                self.shelf_menu.grab_release()
            except Exception:
                pass

    def _edit_selected_book_meta(self):
        bids = self._selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先选择一本书"), parent=self.root)
            return
        if len(bids) == 1:
            self._open_book_meta_dialog(bids[0])
        else:
            self._open_batch_meta_dialog(bids)

    def _batch_edit_selected_meta(self):
        bids = self._selected_bids()
        if not bids:
            messagebox.showinfo(_T("提示"), _T("请先选择书籍"), parent=self.root)
            return
        self._open_batch_meta_dialog(bids)