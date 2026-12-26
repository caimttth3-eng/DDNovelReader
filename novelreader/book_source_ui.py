# -*- coding: utf-8 -*-
"""书源界面：书源管理、书源搜索、详情抓取整本 TXT 入书架（对齐移动端 1.4.0）。"""
import os
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import book_loader, dpi as _dpi
from .book_source import (
    BookSource, BookSourceEngine, BookSourceStore, SourceBookInfo,
)
from .i18n import T as _T
from .skin import RoundedCard, RoundedEntry, RoundButton, resolve_palette
from .storage import data_dir, art_dir, resolve_cache_dir


class BookSourceMixin:
    # ------------------------------------------------------------ 管理弹窗
    def _bs_store(self):
        return BookSourceStore.instance()

    def _bs_poll(self, win, q, handler, interval=60):
        """主线程轮询工作线程队列：打包后线程里 root.after 不执行，改用队列+after 轮询。"""
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                item = q.get_nowait()
                try:
                    handler(item)
                except Exception:
                    pass
        except queue.Empty:
            pass
        try:
            win.after(interval, lambda: self._bs_poll(win, q, handler, interval))
        except Exception:
            pass

    def _open_book_source_manager(self, parent=None):
        store = self._bs_store()
        store.load(force=True)
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("书源管理"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "760x500")
        top.minsize(_dpi.minsize(top, 600, 400))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(14), pady=P(12))
        tip = tk.Label(outer, text=_T("导入 Legado（阅读）书源 JSON 文件或剪贴板文本；含 JS 或需登录的书源会标记为不支持。"),
                       bg=bg, fg=pal["muted"], font=("微软雅黑", 9), anchor="w")
        tip.pack(fill="x", pady=(0, P(8)))

        card = RoundedCard(outer, palette=pal, padx=10, pady=10)
        card.pack(fill="both", expand=True)
        body = card.body
        cols = ("state", "name", "group", "url", "note")
        tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="extended", height=12)
        for c, text, w, anchor in (
            ("state", _T("状态"), 70, "center"),
            ("name", _T("名称"), 150, "w"),
            ("group", _T("分组"), 90, "w"),
            ("url", _T("地址"), 230, "w"),
            ("note", _T("说明"), 150, "w"),
        ):
            tree.heading(c, text=text)
            tree.column(c, width=_dpi.px(top, w), anchor=anchor, stretch=(c == "url"))
        sb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        count_var = tk.StringVar(value="")
        status_lbl = tk.Label(outer, textvariable=count_var, bg=bg, fg=pal["muted"],
                              font=("微软雅黑", 9), anchor="w")
        status_lbl.pack(fill="x", pady=(P(6), 0))

        def refresh():
            tree.delete(*tree.get_children())
            for s in store.sources:
                state = _T("启用") if s.enabled else _T("停用")
                note = _T("可用") if s.supported else s.unsupported_reason
                tree.insert("", "end", iid=str(s.id),
                            values=(state, s.name, s.group, s.url, note))
            avail = sum(1 for s in store.sources if s.supported)
            count_var.set(_T("共 {n} 个书源，可用 {m} 个").format(n=len(store.sources), m=avail))

        def import_text(text, source_label=""):
            n = store.import_text(text)
            refresh()
            if n:
                messagebox.showinfo(_T("提示"), _T("已导入 {n} 个书源").format(n=n), parent=top)
            elif BookSource.parse_list(text):
                messagebox.showinfo(_T("提示"), _T("书源已存在，未新增"), parent=top)
            else:
                messagebox.showwarning(_T("提示"), _T("没有识别到有效的书源 JSON"), parent=top)

        def import_file():
            path = filedialog.askopenfilename(
                parent=top, title=_T("选择书源 JSON 文件"),
                filetypes=[("JSON", "*.json"), ("JSON/TXT", "*.json *.txt"), (_T("所有文件"), "*.*")],
            )
            if not path:
                return
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    text = f.read()
            except Exception:
                try:
                    with open(path, "r", encoding="gb18030") as f:
                        text = f.read()
                except Exception as e:
                    messagebox.showerror(_T("错误"), _T("读取文件失败：{e}").format(e=e), parent=top)
                    return
            import_text(text)

        def import_clipboard():
            try:
                text = self.root.clipboard_get()
            except Exception:
                text = ""
            if not text.strip():
                messagebox.showinfo(_T("提示"), _T("剪贴板为空"), parent=top)
                return
            import_text(text)

        def toggle_selected():
            ids = list(tree.selection())
            if not ids:
                return
            want = None
            for sid in ids:
                for s in store.sources:
                    if str(s.id) == sid:
                        state = want if want is not None else (not s.enabled)
                        store.set_enabled(s.id, state)
                        break
            refresh()

        def remove_selected():
            ids = list(tree.selection())
            if not ids:
                return
            if not messagebox.askyesno(_T("确认删除"), _T("删除选中的 {n} 个书源？").format(n=len(ids)), parent=top):
                return
            for sid in ids:
                store.remove(int(sid))
            refresh()

        bar = tk.Frame(outer, bg=bg)
        bar.pack(fill="x", pady=(P(8), 0))
        RoundButton(bar, text=_T("导入文件"), command=import_file, height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left")
        RoundButton(bar, text=_T("从剪贴板导入"), command=import_clipboard, height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
        RoundButton(bar, text=_T("启用/停用"), command=toggle_selected, height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
        RoundButton(bar, text=_T("删除"), command=remove_selected, kind="danger", height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
        RoundButton(bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")
        refresh()
        try:
            self._center_window(top)
        except Exception:
            pass
        return top

    # ------------------------------------------------------------ 搜索弹窗
    def _open_book_source_search(self, parent=None):
        store = self._bs_store()
        store.load(force=True)
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("书源搜索"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "880x620")
        top.minsize(_dpi.minsize(top, 680, 460))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(14), pady=P(12))
        search_row = tk.Frame(outer, bg=bg)
        search_row.pack(fill="x", pady=(0, P(8)))
        key_var = tk.StringVar()
        ent = RoundedEntry(search_row, textvariable=key_var, palette=pal, height=36,
                           font=("微软雅黑", 11))
        ent.pack(side="left", fill="x", expand=True)
        info_var = tk.StringVar()
        status_lbl = tk.Label(outer, textvariable=info_var, bg=bg, fg=pal["muted"],
                              font=("微软雅黑", 9), anchor="w")
        status_lbl.pack(fill="x", pady=(0, P(4)))

        card = RoundedCard(outer, palette=pal, padx=10, pady=10)
        card.pack(fill="both", expand=True)
        body = card.body
        cols = ("name", "author", "source", "last", "kind")
        tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse", height=14)
        for c, text, w, anchor in (
            ("name", _T("书名"), 170, "w"),
            ("author", _T("作者"), 110, "w"),
            ("source", _T("书源"), 130, "w"),
            ("last", _T("最新章节"), 180, "w"),
            ("kind", _T("分类/状态"), 100, "w"),
        ):
            tree.heading(c, text=text)
            tree.column(c, width=_dpi.px(top, w), anchor=anchor, stretch=(c == "name"))
        sb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        state = {"results": [], "searching": False, "token": 0}

        def update_source_info():
            enabled = store.enabled_sources
            total = len(store.sources)
            info_var.set(_T("已启用可用书源 {n} / {total}").format(n=len(enabled), total=total))
            return enabled

        def do_search():
            if state["searching"]:
                return
            key = key_var.get().strip()
            if not key:
                messagebox.showinfo(_T("提示"), _T("请输入书名或作者"), parent=top)
                return
            enabled = update_source_info()
            if not enabled:
                state["results"] = []
                tree.delete(*tree.get_children())
                info_var.set(_T("没有已启用且可用的书源，请先在「书源管理」中导入并启用书源"))
                return
            state["searching"] = True
            state["token"] += 1
            tok = state["token"]
            tree.delete(*tree.get_children())
            info_var.set(_T("正在搜索 {n} 个书源…").format(n=len(enabled)))
            engine = BookSourceEngine()
            results_box = {}
            q = queue.Queue()

            def work():
                try:
                    results_box["res"] = engine.search_many(enabled, key, timeout=25)
                except Exception as e:
                    results_box["err"] = str(e)
                q.put(("done", tok, results_box))

            def finish(t, box):
                if t != state["token"] or not top.winfo_exists():
                    return
                state["searching"] = False
                results, failed = box.get("res", ([], 0))
                state["results"] = results
                for i, r in enumerate(results):
                    sub = [r.author, r.kind, r.source_name]
                    tree.insert("", "end", iid="r%d" % i,
                                values=(r.name, r.author, r.source_name, r.last_chapter,
                                        " · ".join(x for x in sub if x)))
                if results:
                    msg = _T("找到 {m} 本（{n} 个书源）").format(m=len(results), n=len(enabled))
                elif box.get("err"):
                    msg = _T("搜索失败：{e}").format(e=str(box["err"])[:80])
                else:
                    msg = _T("没有搜到结果")
                if failed:
                    msg += "  " + _T("（{n} 个书源失败）").format(n=failed)
                info_var.set(msg)

            def on_search_item(item):
                _, t, box = item
                finish(t, box)

            threading.Thread(target=work, daemon=True).start()
            self._bs_poll(top, q, on_search_item)

        def open_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("请先选择一本书"), parent=top)
                return
            try:
                idx = int(sel[0][1:])
                res = state["results"][idx]
            except Exception:
                return
            src = next((s for s in store.sources if s.id == res.source_id), None)
            if not src:
                messagebox.showinfo(_T("提示"), _T("找不到对应书源"), parent=top)
                return
            self._bs_open_detail(top, src, res, pal)

        RoundButton(search_row, text=_T("搜索"), command=do_search, kind="primary",
                    height=36, padx=18, font=("微软雅黑", 10, "bold")).pack(side="left", padx=(P(8), 0))
        btn_bar = tk.Frame(outer, bg=bg)
        btn_bar.pack(fill="x", pady=(P(8), 0))
        RoundButton(btn_bar, text=_T("查看详情/抓取"), command=open_selected, height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left")
        RoundButton(btn_bar, text=_T("书源管理"),
                    command=lambda: (self._open_book_source_manager(top), top.after(200, update_source_info)),
                    height=32, padx=14, font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
        RoundButton(btn_bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")

        ent.entry.bind("<Return>", lambda e: do_search())
        tree.bind("<Double-Button-1>", lambda e: open_selected())
        update_source_info()
        try:
            self._center_window(top)
            ent.focus_entry()
        except Exception:
            pass
        return top

    # ------------------------------------------------------------ 详情与抓取
    def _bs_open_detail(self, parent, source, res, pal=None):
        if pal is None:
            _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent)
        top.title(_T("书源详情"))
        top.configure(bg=bg)
        try:
            top.transient(parent)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "620x470")

        outer = tk.Frame(top, bg=bg, padx=0, pady=0)
        outer.pack(fill="both", expand=True, padx=P(14), pady=P(12))
        info_var = tk.StringVar(value=_T("正在读取详情…"))
        info_lbl = tk.Label(outer, textvariable=info_var, bg=bg, fg=pal["fg"], justify="left",
                            anchor="nw", font=("微软雅黑", 10), wraplength=_dpi.px(top, 560))
        info_lbl.pack(fill="both", expand=True, padx=P(4), pady=(0, P(8)))

        state = {"info": SourceBookInfo(name=res.name, author=res.author, intro=res.intro,
                                        kind=res.kind, last_chapter=res.last_chapter,
                                        cover_url=res.cover_url), "loading": True}
        engine = BookSourceEngine()

        def show_info(info):
            lines = [
                (_T("书名：") + (info.name or res.name)),
                (_T("作者：") + (info.author or "-")),
                (_T("分类：") + (info.kind or "-")),
                (_T("书源：") + source.name),
                (_T("最新章节：") + (info.last_chapter or "-")),
                "",
                (_T("简介：") + (info.intro or _T("暂无简介"))),
            ]
            info_var.set("\n".join(lines))

        q = queue.Queue()

        def fetch_detail():
            try:
                info = engine.book_info(source, res.book_url, fallback=res)
            except Exception:
                info = state["info"]
            state["info"] = info
            state["loading"] = False
            q.put(("info", info))

        show_info(state["info"])
        threading.Thread(target=fetch_detail, daemon=True).start()

        def on_detail_item(item):
            kind, payload = item
            if kind == "info" and top.winfo_exists():
                show_info(payload)

        self._bs_poll(top, q, on_detail_item)

        bar = tk.Frame(outer, bg=bg)
        bar.pack(fill="x", pady=(P(8), 0))

        def start_download():
            info = state["info"]
            top.destroy()
            self._bs_download_and_add(parent, source, res, info, pal)

        RoundButton(bar, text=_T("抓取整本加入书架"), command=start_download, kind="primary",
                    height=34, padx=16, font=("微软雅黑", 10, "bold")).pack(side="right")
        RoundButton(bar, text=_T("取消"), command=top.destroy, height=34, padx=16,
                    font=("微软雅黑", 10)).pack(side="right", padx=(0, P(8)))
        try:
            self._center_window(top)
        except Exception:
            pass
        return top

    def _bs_download_and_add(self, parent, source, res, info, pal=None):
        if pal is None:
            _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        win = tk.Toplevel(parent)
        win.title(_T("抓取整本"))
        win.configure(bg=bg)
        try:
            win.transient(parent)
        except Exception:
            pass
        P = lambda v: _dpi.px(win, v)
        _dpi.geometry(win, "480x190")
        win.resizable(False, False)
        outer = tk.Frame(win, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(16), pady=P(14))
        msg_var = tk.StringVar(value=_T("正在获取目录…"))
        tk.Label(outer, textvariable=msg_var, bg=bg, fg=pal["fg"], anchor="w", justify="left",
                 wraplength=_dpi.px(win, 430), font=("微软雅黑", 10)).pack(fill="x", pady=(0, P(10)))
        cancel_flag = {"v": False}
        progress = ttk.Progressbar(outer, mode="indeterminate")
        progress.pack(fill="x", pady=(0, P(10)))
        try:
            progress.start(12)
        except Exception:
            pass

        def cancel():
            cancel_flag["v"] = True
            msg_var.set(_T("正在取消…"))

        RoundButton(outer, text=_T("取消"), command=cancel, height=30, padx=14,
                    font=("微软雅黑", 9)).pack(side="right")

        engine = BookSourceEngine()
        result = {"done": False, "text": "", "err": "", "meta": info}
        q = queue.Queue()

        def progress_cb(done, total, name):
            q.put(("progress", _T("正在抓取 {done}/{total}：{name}").format(
                done=done, total=total, name=name)))

        def work():
            try:
                # 如果详情还在取，先再取一次补全目录地址
                if not getattr(info, "toc_url", ""):
                    info2 = engine.book_info(source, res.book_url, fallback=res)
                    result["meta"] = info2
                text = engine.download_book(
                    source, result["meta"], res.book_url,
                    on_progress=progress_cb,
                    is_cancelled=lambda: cancel_flag["v"],
                )
                result["text"] = text
            except Exception as e:
                result["err"] = str(e)
            result["done"] = True
            q.put(("done", None))

        def finish():
            if not win.winfo_exists():
                return
            try:
                progress.stop()
            except Exception:
                pass
            win.destroy()
            if cancel_flag["v"]:
                messagebox.showinfo(_T("提示"), _T("已取消"), parent=parent)
                return
            if result["err"]:
                messagebox.showerror(_T("抓取失败"), result["err"][:200], parent=parent)
                return
            try:
                bid = self._bs_save_downloaded(res, result["meta"], result["text"])
            except Exception as e:
                messagebox.showerror(_T("保存失败"), str(e)[:200], parent=parent)
                return
            messagebox.showinfo(_T("已加入书架"), _T("已抓取整本并加入书架。"), parent=parent)
            try:
                self._refresh_bookshelf()
            except Exception:
                pass
            try:
                self._flash_status(_T("已从书源加入书架：{t}").format(t=result["meta"].name or res.name))
            except Exception:
                pass

        def on_download_item(item):
            kind, payload = item
            if kind == "progress":
                try:
                    if win.winfo_exists():
                        msg_var.set(payload)
                except Exception:
                    pass
            elif kind == "done":
                finish()

        threading.Thread(target=work, daemon=True).start()
        self._bs_poll(win, q, on_download_item)

    def _bs_save_downloaded(self, res, info, text):
        title = (info.name or res.name or "未命名").strip()
        author = (info.author or "").strip()
        safe = re.sub(r'[\\/:*?"<>|]+', "_", title).strip(" .") or "book"
        book_dir = os.path.join(data_dir(), "books")
        os.makedirs(book_dir, exist_ok=True)
        path = os.path.join(book_dir, "%s_%s.txt" % (safe[:60], time.strftime("%Y%m%d_%H%M%S")))
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(text or "")
        content = book_loader.parse_book(path, art_dir=art_dir(self.settings.get("cache_dir", "")))
        if author and not content.author:
            content.author = author
        bid = self._save_import(content, path)
        meta = self.storage.get_book(bid)
        if meta:
            meta["author"] = meta.get("author") or author
            meta["source_url"] = getattr(res, "book_url", "")
            meta["source_name"] = getattr(res, "source_name", "")
            meta["source_id"] = getattr(res, "source_id", 0)
            try:
                meta["tags"] = list(dict.fromkeys((meta.get("tags") or []) + ["书源"]))
            except Exception:
                pass
            # 封面：详情页给了就下载，失败则由书架生成默认封面
            cover_url = getattr(info, "cover_url", "") or getattr(res, "cover_url", "")
            if cover_url:
                try:
                    import requests
                    r = requests.get(cover_url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
                    if r.ok and r.content:
                        cdir = os.path.join(resolve_cache_dir(self.settings.get("cache_dir", "")), "covers")
                        os.makedirs(cdir, exist_ok=True)
                        cp = os.path.join(cdir, "%s_src.img" % bid)
                        with open(cp, "wb") as f:
                            f.write(r.content)
                        meta["cover"] = cp
                except Exception:
                    pass
            self.storage.update_book_meta(bid, {
                "author": meta.get("author") or author,
                "tags": meta.get("tags") or [],
                "status": meta.get("status") or "unread",
            })
            try:
                self.storage.save()
            except Exception:
                pass
        return bid