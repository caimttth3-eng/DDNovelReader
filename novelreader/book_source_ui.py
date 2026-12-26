# -*- coding: utf-8 -*-
"""书源界面：书源管理、书源搜索、详情抓取整本 TXT 入书架（对齐移动端 1.4.0）。"""
import os
import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import book_loader, dpi as _dpi
from .book_source import (
    BookSource, BookSourceEngine, BookSourceStore, SourceBookInfo,
)
from .i18n import T as _T
from .skin import RoundedCard, RoundedEntry, RoundButton, resolve_palette
from .storage import data_dir, art_dir, resolve_cache_dir


def _clean_book_title(raw, fallback="未命名"):
    """搜索结果/详情可能把整段信息塞进 name：只取首行并去掉文件名非法字符。"""
    text = str(raw or "")
    for line in text.splitlines():
        if line.strip():
            text = line.strip()
            break
    text = re.sub(r'[\x00-\x1f\\/:*?"<>|]+', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text or fallback


def _build_ai_book_source_prompt(url):
    """生成给 AI 的书源制作提示词：用户填网站，复制给 AI 产出可导入的 Legado JSON。"""
    u = (url or "").strip()
    if u and "://" not in u:
        u = "https://" + u
    return (
        "你是一个熟悉 Legado（阅读）书源规则的前端工程师。请分析下面这个小说网站，"
        "并生成一份可直接导入「多多朗读」的书源 JSON：\n\n"
        "网站地址：" + (u or "（请填写网站地址）") + "\n\n"
        "要求：\n"
        "1. 只输出 JSON 数组，不要解释、不要 Markdown 代码块；每个元素是一本书源。\n"
        "2. 每个书源必须包含：bookSourceName、bookSourceUrl、bookSourceGroup、"
        "bookSourceType（0 表示文本）、enabled（true）、searchUrl、"
        "ruleSearch（bookList/name/author/bookUrl/coverUrl/intro/kind/lastChapter）、"
        "ruleBookInfo（name/author/coverUrl/intro/tocUrl）、"
        "ruleToc（chapterList/chapterName/chapterUrl）、ruleContent（content）。\n"
        "3. searchUrl 用 {{key}} 表示搜索词、{{page}} 表示页码；按网站实际的 GET 或 POST 形式填写。\n"
        "4. 规则只能使用本程序支持的写法：默认 Legado 语法、@css:、@xpath:、@json:、"
        "&&（拼接）、||（取第一个非空）、%%（拼接）、##正则##替换。"
        "禁止使用 <js>、@js:、webView、需要登录或 Cookie 的接口。\n"
        "5. 请先确认网站搜索、详情、目录、正文的真实请求和 HTML/JSON 结构，不要凭空编造。"
        "如果目录或正文依赖 JS 解密，请说明在浏览器开发者工具（F12 → Network）中查看哪些 JS 文件、"
        "接口和参数，如何提取其中的解密逻辑，并尽量改写为普通 HTTP 请求 + 正则/JSON 规则；"
        "确实无法改写时，不要输出带 JS 的书源，改为单独说明缺少的接口、参数和解密步骤。\n"
        "6. 输出前校验 JSON 语法与字段名，确保能被桌面端直接解析导入。\n"
    )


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
        _dpi.geometry(top, "840x580")
        top.minsize(_dpi.minsize(top, 620, 420))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(14), pady=P(12))
        tip_text = _T(
            "已内置 11 个可用书源，可直接点「书源搜索」或「书源发现」使用。导入步骤：1. 取得 Legado（阅读）书源 JSON 文件、JSON 文本或分享链接；"
            "2. 点「导入文件」「从网址导入」或复制 JSON 后点「从剪贴板导入」；"
            "3. 选中书源点「启用/停用」，或点「检测可用」验证搜索链路；4. 点「书源搜索」输入书名或作者，"
            "「书源发现」可按书源分类浏览。含 JS 或需登录的书源不支持。"
        )
        tip = tk.Label(outer, text=tip_text, bg=bg, fg=pal["muted"], font=("微软雅黑", 9),
                       anchor="w", justify="left", wraplength=P(800))
        tip.pack(fill="x", pady=(0, P(8)))

        count_var = tk.StringVar(value="")
        status_lbl = tk.Label(outer, textvariable=count_var, bg=bg, fg=pal["muted"],
                              font=("微软雅黑", 9), anchor="w")
        status_lbl.pack(side="bottom", fill="x", pady=(P(6), 0))

        bar = tk.Frame(outer, bg=bg)
        bar.pack(side="bottom", fill="x", pady=(P(6), 0))
        bar2 = tk.Frame(outer, bg=bg)
        bar2.pack(side="bottom", fill="x", pady=(P(6), 0))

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

        health = {}

        def refresh():
            tree.delete(*tree.get_children())
            for s in store.sources:
                state = _T("启用") if s.enabled else _T("停用")
                note = health.get(s.id)
                if note is None:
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

        def import_url():
            dlg = tk.Toplevel(top)
            dlg.title(_T("从网址导入书源"))
            dlg.configure(bg=bg)
            try:
                dlg.transient(top)
            except Exception:
                pass
            _dpi.geometry(dlg, "560x170")
            box = tk.Frame(dlg, bg=bg)
            box.pack(fill="both", expand=True, padx=P(14), pady=P(12))
            tk.Label(box, text=_T("粘贴 Legado 书源 JSON 的网址（支持 raw.githubusercontent.com、网盘直链等）"),
                     bg=bg, fg=pal["muted"], font=("微软雅黑", 9), anchor="w",
                     justify="left", wraplength=P(520)).pack(fill="x", pady=(0, P(8)))
            uvar = tk.StringVar()
            uent = RoundedEntry(box, textvariable=uvar, palette=pal, height=34,
                                font=("微软雅黑", 10))
            uent.pack(fill="x")
            svar = tk.StringVar(value="")
            tk.Label(box, textvariable=svar, bg=bg, fg=pal["muted"],
                     font=("微软雅黑", 9), anchor="w").pack(fill="x", pady=(P(6), 0))
            row = tk.Frame(box, bg=bg)
            row.pack(fill="x", pady=(P(8), 0))

            def start():
                url = uvar.get().strip()
                if not url:
                    messagebox.showinfo(_T("提示"), _T("请输入书源 JSON 网址"), parent=dlg)
                    return
                if "://" not in url:
                    url = "https://" + url
                svar.set(_T("正在下载…"))
                q = queue.Queue()

                def work():
                    try:
                        resp = BookSourceEngine().http.fetch(url, timeout=20)
                        if not resp.ok:
                            q.put(("err", _T("HTTP {s}").format(s=resp.status)))
                        else:
                            q.put(("ok", resp.text))
                    except Exception as e:
                        q.put(("err", str(e)[:100]))

                def done(item):
                    kind, payload = item
                    if not dlg.winfo_exists():
                        return
                    if kind == "err":
                        svar.set(_T("下载失败：{e}").format(e=payload))
                        return
                    dlg.destroy()
                    import_text(payload)

                threading.Thread(target=work, daemon=True).start()
                self._bs_poll(dlg, q, done)

            RoundButton(row, text=_T("导入"), command=start, kind="primary", height=32,
                        padx=18, font=("微软雅黑", 10)).pack(side="left")
            RoundButton(row, text=_T("取消"), command=dlg.destroy, height=32,
                        padx=16, font=("微软雅黑", 10)).pack(side="right")
            uent.entry.bind("<Return>", lambda e: start())
            try:
                self._center_window(dlg)
                uent.focus_entry()
            except Exception:
                pass

        def check_sources():
            sel_ids = {int(x) for x in tree.selection() if str(x).isdigit()}
            targets = [s for s in store.sources if (s.id in sel_ids if sel_ids else (s.enabled and s.supported))]
            if not targets:
                messagebox.showinfo(_T("提示"), _T("请先选择书源，或启用至少一个可用书源"), parent=top)
                return
            for s in targets:
                health[s.id] = _T("检测中…")
            refresh()
            count_var.set(_T("正在检测 {n} 个书源…").format(n=len(targets)))
            q = queue.Queue()

            def check_one(s):
                ok, cnt, msg = BookSourceEngine().check_source(s, timeout=8)
                q.put(("health", s.id, ok, cnt, msg))

            def work():
                with ThreadPoolExecutor(max_workers=4) as ex:
                    futs = [ex.submit(check_one, s) for s in targets]
                    for fut in as_completed(futs):
                        try:
                            fut.result()
                        except Exception:
                            pass
                q.put(("done", len(targets)))

            def done_item(item):
                if item[0] == "health":
                    _, sid, ok, cnt, msg = item
                    if ok:
                        health[sid] = _T("可用({n})").format(n=cnt)
                    else:
                        health[sid] = _T("不可用：{m}").format(m=msg or "搜索无结果")
                    refresh()
                elif item[0] == "done":
                    okn = sum(1 for s in targets if str(health.get(s.id, "")).startswith(_T("可用")))
                    count_var.set(_T("检测完成：{ok} 个可用 / 共 {n} 个").format(ok=okn, n=len(targets)))

            threading.Thread(target=work, daemon=True).start()
            self._bs_poll(top, q, done_item)

        bar2.pack(side="bottom", fill="x", pady=(P(6), 0))
        RoundButton(bar, text=_T("导入文件"), command=import_file, height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left")
        RoundButton(bar, text=_T("从网址导入"), command=import_url, height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar, text=_T("从剪贴板导入"), command=import_clipboard, height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar, text=_T("检测可用"), command=check_sources, height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")
        RoundButton(bar2, text=_T("启用/停用"), command=toggle_selected, height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left")
        RoundButton(bar2, text=_T("删除"), command=remove_selected, kind="danger", height=32, padx=12,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar2, text=_T("导入教程"), command=lambda: self._open_book_source_tutorial(top),
                    height=32, padx=12, font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar2, text=_T("AI 生成书源"), command=lambda: self._open_book_source_ai(top),
                    height=32, padx=12, font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        RoundButton(bar2, text=_T("书源搜索"), command=lambda: self._open_book_source_search(top),
                    height=32, padx=12, font=("微软雅黑", 10)).pack(side="left", padx=(P(6), 0))
        refresh()
        try:
            self._center_window(top)
        except Exception:
            pass
        return top

    # ------------------------------------------------------------ 导入教程
    def _open_book_source_tutorial(self, parent=None):
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("书源导入教程"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "700x600")
        top.minsize(_dpi.minsize(top, 560, 420))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(16), pady=P(14))
        text = _T(
            "零、直接使用内置书源\n"
            "程序首次运行已自带 11 个可用书源并默认启用，无需导入；"
            "直接打开「书源搜索」，输入书名或作者搜索即可。\n\n"
            "一、导入现成书源\n"
            "1. 准备 Legado（阅读）书源 JSON：可以是书源分享页下载的 .json 文件，"
            "也可以复制网页里以 [ 开头的 JSON 文本。\n"
            "2. 打开「书源管理」，点「导入文件」选择 .json；"
            "若已复制 JSON，直接点「从剪贴板导入」。\n"
            "3. 导入后在列表选中书源，点「启用/停用」将其设为启用。\n"
            "4. 回到「书源搜索」，输入书名或作者，点「搜索」；"
            "选中结果后点「查看详情/抓取」，再点「抓取整本加入书架」。\n\n"
            "二、没有现成书源：用 AI 生成\n"
            "1. 点「AI 生成书源」，填写小说网站地址，点「生成提示词」。\n"
            "2. 点「复制提示词」，发给支持联网/分析网页的 AI。\n"
            "3. 把 AI 返回的 JSON（只保留 [ 到 ] 的部分）复制回来，"
            "在「书源管理」点「从剪贴板导入」；也可先保存为 .json 再导入。\n\n"
            "三、支持范围\n"
            "支持默认 Legado 规则、@css:、@xpath:、@json:、&&、||、%%、##替换；"
            "含 <js>、@js:、webView 或需要登录/Cookie 的书源会标记为「不支持」，"
            "搜索和抓取时会跳过。"
        )
        lbl = tk.Label(outer, text=text, bg=bg, fg=pal["fg"], justify="left", anchor="nw",
                       font=("微软雅黑", 10), wraplength=P(650))
        lbl.pack(fill="both", expand=True)

        bar = tk.Frame(outer, bg=bg)
        bar.pack(fill="x", pady=(P(10), 0))
        RoundButton(bar, text=_T("AI 生成书源"),
                    command=lambda: self._open_book_source_ai(top),
                    kind="primary", height=32, padx=16, font=("微软雅黑", 10, "bold")).pack(side="left")
        RoundButton(bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")
        try:
            self._center_window(top)
        except Exception:
            pass
        return top

    # ------------------------------------------------------------ AI 生成书源
    def _open_book_source_ai(self, parent=None):
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("AI 生成书源"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "720x600")
        top.minsize(_dpi.minsize(top, 560, 440))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(16), pady=P(14))
        tk.Label(outer, text=_T("填写小说网站地址，生成提示词后复制给 AI："),
                 bg=bg, fg=pal["fg"], anchor="w", font=("微软雅黑", 10)).pack(fill="x")
        row = tk.Frame(outer, bg=bg)
        row.pack(fill="x", pady=(P(6), P(8)))
        url_var = tk.StringVar()
        ent = RoundedEntry(row, textvariable=url_var, palette=pal, height=36,
                           font=("微软雅黑", 10))
        ent.pack(side="left", fill="x", expand=True)

        text_wrap = tk.Frame(outer, bg=bg)
        text_wrap.pack(fill="both", expand=True, pady=(0, P(8)))
        prompt_box = tk.Text(
            text_wrap, wrap="word", font=("微软雅黑", 10), bg=pal["field"], fg=pal["fg"],
            insertbackground=pal["fg"], relief="solid", bd=1,
            highlightthickness=1, highlightbackground=pal["field_border"],
            highlightcolor=pal["accent"], padx=P(8), pady=P(8), height=18,
        )
        psb = ttk.Scrollbar(text_wrap, orient="vertical", command=prompt_box.yview)
        prompt_box.configure(yscrollcommand=psb.set)
        psb.pack(side="right", fill="y")
        prompt_box.pack(side="left", fill="both", expand=True)

        def generate():
            url = url_var.get().strip()
            if not url:
                messagebox.showinfo(_T("提示"), _T("请先填写网站地址"), parent=top)
                return
            text = _build_ai_book_source_prompt(url)
            prompt_box.configure(state="normal")
            prompt_box.delete("1.0", "end")
            prompt_box.insert("1.0", text)
            prompt_box.configure(state="disabled")
            try:
                ent.focus_entry()
            except Exception:
                pass

        def copy_prompt():
            text = prompt_box.get("1.0", "end").strip()
            if not text:
                messagebox.showinfo(_T("提示"), _T("请先生成提示词"), parent=top)
                return
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.root.update_idletasks()
                messagebox.showinfo(_T("提示"), _T("提示词已复制，发给 AI 后把返回的 JSON 导入书源即可"), parent=top)
            except Exception as e:
                messagebox.showerror(_T("错误"), _T("复制失败：{e}").format(e=e), parent=top)

        RoundButton(row, text=_T("生成提示词"), command=generate, kind="primary",
                    height=36, padx=16, font=("微软雅黑", 10, "bold")).pack(side="left", padx=(P(8), 0))
        bar = tk.Frame(outer, bg=bg)
        bar.pack(fill="x")
        RoundButton(bar, text=_T("复制提示词"), command=copy_prompt, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="left")
        RoundButton(bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")
        ent.entry.bind("<Return>", lambda e: generate())
        try:
            self._center_window(top)
            ent.focus_entry()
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
        RoundButton(btn_bar, text=_T("书源发现"),
                    command=lambda: self._open_book_source_explore(top),
                    height=32, padx=14, font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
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

    # ------------------------------------------------------------ 发现页 / 分类浏览
    def _open_book_source_explore(self, parent=None):
        store = self._bs_store()
        store.load(force=True)
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg = pal["bg"]
        top = tk.Toplevel(parent or self.root)
        top.title(_T("书源发现"))
        top.configure(bg=bg)
        try:
            top.transient(parent or self.root)
        except Exception:
            pass
        P = lambda v: _dpi.px(top, v)
        _dpi.geometry(top, "920x620")
        top.minsize(_dpi.minsize(top, 720, 460))

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(14), pady=P(12))
        info_var = tk.StringVar(value="")
        info_lbl = tk.Label(outer, textvariable=info_var, bg=bg, fg=pal["muted"],
                            font=("微软雅黑", 9), anchor="w")
        info_lbl.pack(side="bottom", fill="x", pady=(P(6), 0))
        btn_bar = tk.Frame(outer, bg=bg)
        btn_bar.pack(side="bottom", fill="x", pady=(P(8), 0))

        main = tk.Frame(outer, bg=bg)
        main.pack(fill="both", expand=True)

        left_card = RoundedCard(main, palette=pal, padx=8, pady=8)
        left_card.pack(side="left", fill="y")
        cat_tree = ttk.Treeview(left_card.body, show="tree", selectmode="browse", height=18)
        cat_sb = ttk.Scrollbar(left_card.body, orient="vertical", command=cat_tree.yview)
        cat_tree.configure(yscrollcommand=cat_sb.set)
        cat_sb.pack(side="right", fill="y")
        cat_tree.pack(side="left", fill="both", expand=True)
        try:
            cat_tree.column("#0", width=_dpi.px(top, 220), minwidth=_dpi.px(top, 160))
        except Exception:
            pass

        right_card = RoundedCard(main, palette=pal, padx=8, pady=8)
        right_card.pack(side="left", fill="both", expand=True, padx=(P(10), 0))
        cols = ("name", "author", "last", "kind")
        tree = ttk.Treeview(right_card.body, columns=cols, show="headings", selectmode="browse", height=18)
        for c, text, w, anchor in (
            ("name", _T("书名"), 190, "w"),
            ("author", _T("作者"), 110, "w"),
            ("last", _T("最新章节"), 200, "w"),
            ("kind", _T("分类/状态"), 100, "w"),
        ):
            tree.heading(c, text=text)
            tree.column(c, width=_dpi.px(top, w), anchor=anchor, stretch=(c == "name"))
        rsb = ttk.Scrollbar(right_card.body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=rsb.set)
        rsb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        state = {"results": [], "searching": False, "token": 0}
        cat_map = {}
        source_count = 0
        for s in store.enabled_sources:
            if not s.supported:
                continue
            try:
                cats = s.explore_categories()
            except Exception:
                cats = []
            if not cats:
                continue
            source_count += 1
            pid = "s%d" % s.id
            cat_tree.insert("", "end", iid=pid, text=s.name, open=False)
            for idx, (cname, curl) in enumerate(cats):
                cid = "%s|c%d" % (pid, idx)
                cat_tree.insert(pid, "end", iid=cid, text=cname)
                cat_map[cid] = (s, curl)

        def update_info(msg=None):
            if msg:
                info_var.set(msg)
            else:
                info_var.set(_T("已加载 {n} 个支持分类浏览的书源").format(n=source_count))

        def browse():
            if state["searching"]:
                return
            sel = cat_tree.selection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("请先选择左侧的书源分类"), parent=top)
                return
            cid = sel[0]
            if cid not in cat_map:
                children = cat_tree.get_children(cid)
                if not children:
                    messagebox.showinfo(_T("提示"), _T("请选择具体分类"), parent=top)
                    return
                cid = children[0]
                cat_tree.selection_set(cid)
            source, curl = cat_map[cid]
            state["searching"] = True
            state["token"] += 1
            tok = state["token"]
            tree.delete(*tree.get_children())
            update_info(_T("正在加载「{s}」分类内容…").format(s=source.name))
            q = queue.Queue()

            def work():
                try:
                    res = BookSourceEngine().explore(source, curl)
                    q.put(("done", tok, res, ""))
                except Exception as e:
                    q.put(("done", tok, [], str(e)[:100]))

            def on_item(item):
                _, t, results, err = item
                if t != state["token"] or not top.winfo_exists():
                    return
                state["searching"] = False
                state["results"] = results
                for i, r in enumerate(results):
                    tree.insert("", "end", iid="r%d" % i,
                                values=(r.name, r.author, r.last_chapter, r.kind))
                if results:
                    update_info(_T("分类浏览：找到 {m} 本").format(m=len(results)))
                elif err:
                    update_info(_T("加载失败：{e}").format(e=err))
                else:
                    update_info(_T("该分类没有解析到书籍"))

            threading.Thread(target=work, daemon=True).start()
            self._bs_poll(top, q, on_item)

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

        RoundButton(btn_bar, text=_T("浏览选中分类"), command=browse, kind="primary", height=32,
                    padx=14, font=("微软雅黑", 10)).pack(side="left")
        RoundButton(btn_bar, text=_T("查看详情/抓取"), command=open_selected, height=32, padx=14,
                    font=("微软雅黑", 10)).pack(side="left", padx=(P(8), 0))
        RoundButton(btn_bar, text=_T("关闭"), command=top.destroy, height=32, padx=16,
                    font=("微软雅黑", 10)).pack(side="right")
        cat_tree.bind("<Double-Button-1>", lambda e: browse())
        tree.bind("<Double-Button-1>", lambda e: open_selected())
        update_info()
        if source_count == 0:
            update_info(_T("没有可静态解析的发现页书源（分类由 JS 生成或未配置）"))
        try:
            self._center_window(top)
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
        title = _clean_book_title(info.name or res.name)
        author = _clean_book_title(info.author or "", fallback="").strip()
        safe = title[:60].strip(" .") or "book"
        book_dir = os.path.join(data_dir(), "books")
        os.makedirs(book_dir, exist_ok=True)
        path = os.path.join(book_dir, "%s_%s.txt" % (safe, time.strftime("%Y%m%d_%H%M%S")))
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