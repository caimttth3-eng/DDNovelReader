# -*- coding: utf-8 -*-
"""朗读纠音 UI：阅读区右键改音、设置里的词典管理、全局/本书/按句规则保存。"""
import tkinter as tk
from tkinter import messagebox

from . import dpi as _dpi
from .i18n import T as _T
from .pronunciation import (
    add_rule,
    normalize_rules,
    normalize_sentence_rules,
    remove_rule,
    remove_sentence_rule,
    upsert_sentence_rule,
)
from .skin import RoundButton, RoundedCard, RoundedEntry, resolve_palette
from .textproc import clean_to_orig, orig_to_clean
from .tts_engine import split_sentences


class PronunciationMixin:
    # ---------- 规则读写 ----------
    def _pron_rules_for_bid(self, bid):
        """SpeechController 的 provider：返回 (全局词典, 本书词典, 按句规则)。"""
        meta = None
        try:
            meta = self.storage.get_book(str(bid))
        except Exception:
            meta = None
        meta = meta or {}
        return (self.settings.get("tts_pron_dict") or [],
                meta.get("tts_pron_dict") or [],
                meta.get("tts_pron_sentences") or [])

    def _pron_book_data(self, bid):
        meta = self.storage.get_book(str(bid)) if bid else None
        meta = meta or {}
        return (normalize_rules(meta.get("tts_pron_dict") or []),
                normalize_sentence_rules(meta.get("tts_pron_sentences") or []))

    def _pron_save_global(self, rules):
        rules = normalize_rules(rules)
        self.settings["tts_pron_dict"] = rules
        self.storage.set_setting("tts_pron_dict", rules)

    def _pron_save_book(self, bid, dict_rules=None, sentence_rules=None):
        meta = self.storage.get_book(str(bid)) if bid else None
        if not meta:
            return False
        if dict_rules is not None:
            meta["tts_pron_dict"] = normalize_rules(dict_rules)
        if sentence_rules is not None:
            meta["tts_pron_sentences"] = normalize_sentence_rules(sentence_rules)
        self.storage.save()
        return True

    def _pron_after_change(self, bid=None, global_change=False):
        """规则变化后：清规则缓存、停正在朗读的会话、取消旧规则下的整本缓存器。"""
        bid = str(bid or self.current_bid or "")
        try:
            if global_change:
                self.tts.invalidate_pronunciation(None)
            elif bid:
                self.tts.invalidate_pronunciation(bid)
        except Exception:
            pass
        try:
            if self.tts.is_active():
                self.tts.stop()
        except Exception:
            pass
        if bid:
            try:
                self.tts.reset_book_cache_for_edit(bid)
            except Exception:
                pass
        try:
            self._flash_status(_T("已保存纠音，下次朗读将使用新读音"))
        except Exception:
            pass

    # ---------- 阅读区定位当前句 / 选中词 ----------
    def _pron_sentence_context(self):
        """根据阅读区选区或右键位置，定位当前句与要替换的原文片段。"""
        if not self.book or not self.book.chapters:
            return None
        try:
            ci = int(self.chapter_idx)
            ch = self.book.chapters[ci]
        except Exception:
            return None
        raw = ch.content or ""
        try:
            clean, cmap = ch.tts_content()
        except Exception:
            return None
        if not clean:
            return None
        raw_start = raw_end = None
        try:
            if self.text.tag_ranges("sel"):
                raw_start = self._idx_to_raw_offset(self.text.index("sel.first"))
                raw_end = self._idx_to_raw_offset(self.text.index("sel.last"))
            elif getattr(self, "_ctx_index", None):
                raw_start = raw_end = self._idx_to_raw_offset(self._ctx_index)
        except Exception:
            raw_start = raw_end = None
        if raw_start is None:
            raw_start = raw_end = int(getattr(self, "char_offset", 0) or 0)
        raw_start = max(0, min(int(raw_start), len(raw)))
        raw_end = max(raw_start, min(int(raw_end), len(raw)))
        c_pos = orig_to_clean(cmap, raw_start)
        spans = []
        pos = 0
        for sent in split_sentences(clean):
            st = clean.find(sent, pos)
            if st < 0:
                st = pos
            en = st + len(sent)
            spans.append((st, en, sent))
            pos = en
        if not spans:
            return None
        pick = None
        for sp in spans:
            if sp[0] <= c_pos < sp[1]:
                pick = sp
                break
        if pick is None:
            prior = [sp for sp in spans if sp[0] <= c_pos]
            pick = prior[-1] if prior else spans[0]
        st, en, sent = pick
        orig_off = clean_to_orig(cmap, st, len(raw))
        frm = ""
        if raw_end > raw_start:
            try:
                cs = orig_to_clean(cmap, raw_start)
                ce = orig_to_clean(cmap, max(raw_start, raw_end - 1)) + 1
                piece = clean[max(st, cs):min(en, ce)]
                piece = piece.strip(" \t\r\n，。！？、；：,.!?;:\"'“”‘’（）()《》【】[]")
                if piece and piece in sent:
                    frm = piece
            except Exception:
                frm = ""
        return {"ci": ci, "off": int(orig_off), "source": sent, "from": frm}

    # ---------- 小弹窗：填写原文 / 朗读为 / 范围 ----------
    def _pron_rule_dialog(self, title, frm0="", to0="", scope0="book",
                          allow_scope=True, on_save=None):
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg, card_bg = pal["bg"], pal["card"]
        top = tk.Toplevel(self.root)
        top.title(title)
        top.transient(self.root)
        top.configure(bg=bg)
        top.resizable(False, False)
        P = lambda v: _dpi.px(top, v)

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(18), pady=P(16))
        tk.Label(outer, text=_T("仅修改朗读发音，不改书中原文。"), fg=pal["muted"], bg=bg,
                 font=("微软雅黑", 9)).pack(anchor="w", pady=(0, P(8)))

        card = RoundedCard(outer, palette=pal, padx=14, pady=12)
        card.pack(fill="x")
        body = card.body

        tk.Label(body, text=_T("原文（书里显示的文字）"), fg=pal["fg"], bg=card_bg,
                 font=("微软雅黑", 10)).pack(anchor="w")
        v_frm = tk.StringVar(value=frm0 or "")
        ent_frm = RoundedEntry(body, textvariable=v_frm, palette=pal, height=36,
                               font=("微软雅黑", 11))
        ent_frm.pack(fill="x", pady=(P(4), P(10)))

        tk.Label(body, text=_T("朗读为（用同音字或替换文本）"), fg=pal["fg"], bg=card_bg,
                 font=("微软雅黑", 10)).pack(anchor="w")
        v_to = tk.StringVar(value=to0 or "")
        ent_to = RoundedEntry(body, textvariable=v_to, palette=pal, height=36,
                              font=("微软雅黑", 11))
        ent_to.pack(fill="x", pady=(P(4), P(10)))

        v_scope = tk.StringVar(value=scope0 or "book")
        if allow_scope:
            tk.Label(body, text=_T("范围"), fg=pal["fg"], bg=card_bg,
                     font=("微软雅黑", 10)).pack(anchor="w")
            scope_row = tk.Frame(body, bg=card_bg)
            scope_row.pack(fill="x", pady=(P(4), 0))
            for code, text in (("global", _T("全部书籍")),
                               ("book", _T("仅当前书")),
                               ("sentence", _T("仅本句"))):
                tk.Radiobutton(scope_row, text=text, variable=v_scope, value=code,
                               bg=card_bg, fg=pal["fg"], selectcolor=pal["card"],
                               activebackground=bg, activeforeground=pal["fg"],
                               highlightthickness=0, bd=0,
                               font=("微软雅黑", 10)).pack(side="left", padx=(0, P(12)))

        def _save():
            frm = v_frm.get().strip()
            to = v_to.get().strip()
            if not frm:
                messagebox.showinfo(_T("提示"), _T("请填写原文"), parent=top)
                ent_frm.entry.focus_set()
                return
            if not to:
                messagebox.showinfo(_T("提示"), _T("请填写朗读文本"), parent=top)
                ent_to.entry.focus_set()
                return
            err = None
            if on_save is not None:
                try:
                    err = on_save(frm, to, v_scope.get())
                except Exception as exc:
                    err = str(exc)
            if err:
                messagebox.showinfo(_T("提示"), str(err), parent=top)
                return
            top.destroy()

        btn_row = tk.Frame(outer, bg=bg)
        btn_row.pack(fill="x", pady=(P(12), 0))
        RoundButton(btn_row, text=_T("保存"), command=_save, kind="primary",
                    height=32, padx=18, font=("微软雅黑", 10, "bold")).pack(side="right")
        RoundButton(btn_row, text=_T("取消"), command=top.destroy,
                    height=32, padx=16, font=("微软雅黑", 10)).pack(side="right", padx=(0, P(8)))

        top.bind("<Return>", lambda e: _save())
        top.bind("<Escape>", lambda e: top.destroy())
        self._center_window(top)
        try:
            top.grab_set()
        except Exception:
            pass
        if not frm0:
            ent_frm.entry.focus_set()
        else:
            ent_to.entry.focus_set()
        try:
            top.wait_window()
        except Exception:
            pass

    # ---------- 阅读区右键入口：给当前句/选中词改音 ----------
    def _open_pron_dialog(self, event=None):
        if not self.book:
            messagebox.showinfo(_T("提示"), _T("请先从书架打开一本书"))
            return
        ctx = self._pron_sentence_context()
        if not ctx:
            messagebox.showinfo(_T("提示"),
                                _T("当前句定位失败，请把光标放到正文里再试"))
            return
        bid = str(self.current_bid or "")
        if not bid:
            messagebox.showinfo(_T("提示"), _T("请先从书架打开一本书"))
            return
        if not ctx.get("from"):
            # 没有选中词：提示用户先在正文选中要改音的词；仍允许直接手填
            pass

        def _on_save(frm, to, scope):
            if frm not in ctx["source"]:
                return _T("当前句中找不到要替换的原文：{text}").format(text=frm)
            if scope == "global":
                self._pron_save_global(add_rule(self.settings.get("tts_pron_dict") or [], frm, to))
                self._pron_after_change(bid, global_change=True)
            elif scope == "sentence":
                _dr, sents = self._pron_book_data(bid)
                sents = upsert_sentence_rule(sents, ctx["ci"], ctx["off"],
                                             ctx["source"], frm, to)
                self._pron_save_book(bid, sentence_rules=sents)
                self._pron_after_change(bid)
            else:
                dr, _sents = self._pron_book_data(bid)
                self._pron_save_book(bid, dict_rules=add_rule(dr, frm, to))
                self._pron_after_change(bid)
            return None

        self._pron_rule_dialog(
            _T("朗读纠音"), frm0=ctx.get("from") or "", to0="",
            scope0=("book" if bid else "global"), allow_scope=True, on_save=_on_save)

    # ---------- 设置入口：纠音词典管理 ----------
    def _show_pronunciation_dialog(self):
        _, pal = resolve_palette(self.settings.get("ui_theme", ""))
        bg, card_bg = pal["bg"], pal["card"]
        top = tk.Toplevel(self.root)
        top.title(_T("朗读纠音管理"))
        top.transient(self.root)
        top.configure(bg=bg)
        P = lambda v: _dpi.px(top, v)

        outer = tk.Frame(top, bg=bg)
        outer.pack(fill="both", expand=True, padx=P(18), pady=(P(16), P(14)))
        tk.Label(outer, text=_T("仅修改朗读发音，不改书中原文。"), fg=pal["muted"], bg=bg,
                 font=("微软雅黑", 9)).pack(anchor="w", pady=(0, P(8)))

        bid = str(self.current_bid or "")
        book_title = ""
        if bid:
            try:
                book_title = (self.storage.get_book(bid) or {}).get("title", "")
            except Exception:
                book_title = ""

        def _make_list(parent, height):
            wrap = tk.Frame(parent, bg=card_bg)
            wrap.pack(fill="both", expand=True)
            lb = tk.Listbox(wrap, height=height, font=("微软雅黑", 10),
                            bg=card_bg, fg=pal["fg"], selectbackground=pal["link"],
                            selectforeground="#ffffff", activestyle="none",
                            highlightthickness=0, bd=0, relief="flat")
            sb = self._make_scrollbar(wrap, lb.yview)
            lb.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            lb.pack(side="left", fill="both", expand=True)
            return lb

        # 全局词典
        g_card = RoundedCard(outer, palette=pal, padx=14, pady=12)
        g_card.pack(fill="x")
        tk.Label(g_card.body, text=_T("全局纠音"), fg=pal["title"], bg=card_bg,
                 font=("微软雅黑", 11, "bold")).pack(anchor="w", pady=(0, P(6)))
        g_list = _make_list(g_card.body, 7)
        g_btn = tk.Frame(g_card.body, bg=card_bg)
        g_btn.pack(fill="x", pady=(P(8), 0))

        # 当前书：本书词典 + 按句改音
        b_card = RoundedCard(outer, palette=pal, padx=14, pady=12)
        b_card.pack(fill="x", pady=(P(10), 0))
        _bt = (_T("当前书纠音") + (f" · {book_title}" if book_title else ""))
        tk.Label(b_card.body, text=_bt, fg=pal["title"], bg=card_bg,
                 font=("微软雅黑", 11, "bold")).pack(anchor="w", pady=(0, P(6)))
        b_list = _make_list(b_card.body, 9)
        b_btn = tk.Frame(b_card.body, bg=card_bg)
        b_btn.pack(fill="x", pady=(P(8), 0))

        book_rows = []

        def _refresh():
            g_list.delete(0, "end")
            for r in normalize_rules(self.settings.get("tts_pron_dict") or []):
                g_list.insert("end", f"{r['from']}  →  {r['to']}")
            b_list.delete(0, "end")
            book_rows.clear()
            if bid:
                dr, sents = self._pron_book_data(bid)
                for r in dr:
                    book_rows.append(("book", r["from"]))
                    b_list.insert("end", f"[{_T('本书')}] {r['from']}  →  {r['to']}")
                for si, entry in enumerate(sents):
                    for r in entry["rules"]:
                        book_rows.append(("sent", si, r["from"]))
                        src = entry["source"]
                        if len(src) > 16:
                            src = src[:16] + "…"
                        b_list.insert("end", f"[{_T('按句')}] {src}：{r['from']}  →  {r['to']}")

        def _global_add():
            def _ok(frm, to, _scope):
                self._pron_save_global(add_rule(self.settings.get("tts_pron_dict") or [], frm, to))
                self._pron_after_change(bid, global_change=True)
                _refresh()
                return None
            self._pron_rule_dialog(_T("添加词条"), allow_scope=False, scope0="global", on_save=_ok)

        def _global_edit():
            sel = g_list.curselection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("选择要编辑的纠音词条"), parent=top)
                return
            rules = normalize_rules(self.settings.get("tts_pron_dict") or [])
            if sel[0] >= len(rules):
                return
            old = rules[sel[0]]

            def _ok(frm, to, _scope):
                rules2 = remove_rule(rules, old["from"])
                self._pron_save_global(add_rule(rules2, frm, to))
                self._pron_after_change(bid, global_change=True)
                _refresh()
                return None
            self._pron_rule_dialog(_T("编辑"), frm0=old["from"], to0=old["to"],
                                   allow_scope=False, scope0="global", on_save=_ok)

        def _global_del():
            sel = g_list.curselection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("选择要删除的纠音词条"), parent=top)
                return
            rules = normalize_rules(self.settings.get("tts_pron_dict") or [])
            if sel[0] >= len(rules):
                return
            if not messagebox.askyesno(_T("提示"), _T("确定删除这条纠音？"), parent=top):
                return
            self._pron_save_global(remove_rule(rules, rules[sel[0]]["from"]))
            self._pron_after_change(bid, global_change=True)
            _refresh()

        def _book_add():
            if not bid:
                return
            def _ok(frm, to, _scope):
                dr, _s = self._pron_book_data(bid)
                self._pron_save_book(bid, dict_rules=add_rule(dr, frm, to))
                self._pron_after_change(bid)
                _refresh()
                return None
            self._pron_rule_dialog(_T("添加词条"), allow_scope=False, scope0="book", on_save=_ok)

        def _book_edit():
            if not bid:
                return
            sel = b_list.curselection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("选择要编辑的纠音词条"), parent=top)
                return
            idx = sel[0]
            if idx >= len(book_rows):
                return
            row = book_rows[idx]
            dr, sents = self._pron_book_data(bid)
            if row[0] == "book":
                old = next((r for r in dr if r["from"] == row[1]), None)
                if not old:
                    return
                def _ok(frm, to, _scope):
                    dr2 = remove_rule(dr, old["from"])
                    self._pron_save_book(bid, dict_rules=add_rule(dr2, frm, to))
                    self._pron_after_change(bid)
                    _refresh()
                    return None
                self._pron_rule_dialog(_T("编辑"), frm0=old["from"], to0=old["to"],
                                       allow_scope=False, scope0="book", on_save=_ok)
            else:
                if row[1] >= len(sents):
                    return
                entry = sents[row[1]]
                old = next((r for r in entry["rules"] if r["from"] == row[2]), None)
                if not old:
                    return
                def _ok(frm, to, _scope):
                    sents2 = remove_sentence_rule(sents, entry["ci"], entry["off"],
                                                  entry["source"], old["from"])
                    sents2 = upsert_sentence_rule(sents2, entry["ci"], entry["off"],
                                                  entry["source"], frm, to)
                    self._pron_save_book(bid, sentence_rules=sents2)
                    self._pron_after_change(bid)
                    _refresh()
                    return None
                self._pron_rule_dialog(_T("编辑"), frm0=old["from"], to0=old["to"],
                                       allow_scope=False, scope0="sentence", on_save=_ok)

        def _book_del():
            if not bid:
                return
            sel = b_list.curselection()
            if not sel:
                messagebox.showinfo(_T("提示"), _T("选择要删除的纠音词条"), parent=top)
                return
            idx = sel[0]
            if idx >= len(book_rows):
                return
            if not messagebox.askyesno(_T("提示"), _T("确定删除这条纠音？"), parent=top):
                return
            row = book_rows[idx]
            dr, sents = self._pron_book_data(bid)
            if row[0] == "book":
                self._pron_save_book(bid, dict_rules=remove_rule(dr, row[1]))
            else:
                if row[1] >= len(sents):
                    return
                entry = sents[row[1]]
                sents2 = remove_sentence_rule(sents, entry["ci"], entry["off"],
                                              entry["source"], row[2])
                self._pron_save_book(bid, sentence_rules=sents2)
            self._pron_after_change(bid)
            _refresh()

        for txt, cmd in ((_T("添加词条"), _global_add), (_T("编辑"), _global_edit),
                         (_T("删除"), _global_del)):
            RoundButton(g_btn, text=txt, command=cmd, height=30, padx=12,
                        font=("微软雅黑", 9)).pack(side="left", padx=(0, P(6)))
        for txt, cmd in ((_T("添加词条"), _book_add), (_T("编辑"), _book_edit),
                         (_T("删除"), _book_del)):
            RoundButton(b_btn, text=txt, command=cmd, height=30, padx=12,
                        font=("微软雅黑", 9)).pack(side="left", padx=(0, P(6)))
        if not bid:
            tk.Label(b_card.body, text=_T("请先打开一本书"), fg=pal["muted"], bg=card_bg,
                     font=("微软雅黑", 9)).pack(anchor="w")

        foot = tk.Frame(outer, bg=bg)
        foot.pack(fill="x", pady=(P(12), 0))
        RoundButton(foot, text=_T("关闭"), command=top.destroy,
                    height=32, padx=18, font=("微软雅黑", 10)).pack(side="right")

        _refresh()
        top.update_idletasks()
        try:
            w = max(P(620), top.winfo_reqwidth())
            h = max(P(520), top.winfo_reqheight())
            top.geometry(f"{int(w)}x{int(h)}")
        except Exception:
            pass
        self._center_window(top)
        top.bind("<Escape>", lambda e: top.destroy())