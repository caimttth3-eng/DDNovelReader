# -*- coding: utf-8 -*-
"""v2.4.2 朗读纠音 GUI 冒烟：右键入口、定位句子、保存后规则/版本生效、管理弹窗。"""
import ctypes
import os
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

TMP = tempfile.mkdtemp(prefix="ddnr_pron_ui_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

from novelreader.storage import Storage  # noqa: E402
Storage(path=os.path.join(TMP, "library.json")).set_setting("ui_lang", "zh")

import tkinter as tk  # noqa: E402
from novelreader import book_loader, skin  # noqa: E402
from novelreader.gui import NovelReaderApp  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name +
          ((" | " + str(detail)) if detail != "" and not cond else ""))
    if not cond:
        FAIL.append(name)


def walk(w):
    yield w
    try:
        kids = list(w.winfo_children())
    except Exception:
        kids = []
    for child in kids:
        yield from walk(child)


def find_button(top, text):
    for w in walk(top):
        if isinstance(w, skin.RoundButton) and getattr(w, "_text", "") == text:
            return w
    return None


def find_toplevel(root, title):
    for w in root.winfo_children():
        try:
            if isinstance(w, tk.Toplevel) and w.title() == title:
                return w
        except Exception:
            pass
    return None


def settle(root, sec=0.08):
    root.update_idletasks()
    root.update()
    time.sleep(sec)
    root.update_idletasks()
    root.update()


def main():
    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.deiconify()
    root.geometry("900x620+30+30")
    settle(root, 0.15)

    txt = os.path.join(TMP, "测试小说.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write("第一章 测试\n我在重庆长大。\n今天天气不错。\n")
    content = book_loader.parse_book(txt)
    bid = app._save_import(content, txt)
    app.open_book(bid)
    settle(root, 0.2)

    # 菜单入口
    labels = []
    try:
        end = app.text_menu.index("end")
        for i in range(end + 1):
            try:
                labels.append(app.text_menu.entrycget(i, "label"))
            except Exception:
                pass
    except Exception:
        pass
    check("阅读区右键菜单有「朗读纠音」", "朗读纠音" in labels, labels)

    # 选中「重庆」定位当前句
    idx = app.text.search("重庆", "1.0", "end")
    check("正文中能找到 重庆", bool(idx), idx)
    app._ctx_index = idx
    app.text.tag_add("sel", idx, f"{idx}+2c")
    ctx = app._pron_sentence_context()
    settle(root)
    check("右键能定位当前句", bool(ctx) and "我在重庆长大" in (ctx or {}).get("source", ""), ctx)
    check("选区能带出要替换的原文", (ctx or {}).get("from") == "重庆", ctx)

    # 通过右键弹窗保存（仅当前书）
    def drive_dialog():
        top = find_toplevel(root, "朗读纠音")
        if top is None:
            root.after(100, drive_dialog)
            return
        entries = [w for w in walk(top) if isinstance(w, tk.Entry)]
        if len(entries) < 2:
            top.destroy()
            return
        entries[1].delete(0, "end")
        entries[1].insert(0, "崇庆")
        btn = find_button(top, "保存")
        if btn is not None:
            btn._command()

    root.after(150, drive_dialog)
    app._open_pron_dialog()
    settle(root, 0.15)
    meta = app.storage.get_book(bid) or {}
    rules = meta.get("tts_pron_dict") or []
    check("弹窗保存写入本书词典", rules == [{"from": "重庆", "to": "崇庆"}], rules)
    check("书中显示原文未被改动",
          "在重庆长大" in app.book.chapters[0].content,
          app.book.chapters[0].content)
    ctx2 = app.tts._pron_context(bid)[0]
    check("朗读文本被替换为崇庆",
          "崇庆" in ctx2.apply("我在重庆长大。", 0, 0).speech,
          ctx2.apply("我在重庆长大。", 0, 0).speech)
    check("生效后语音目录带纠音版本",
          "~p" in app.tts._voice_dir_for("zh-CN-XiaoxiaoNeural", False, bid),
          app.tts._voice_dir_for("zh-CN-XiaoxiaoNeural", False, bid))

    # 管理弹窗
    app._show_pronunciation_dialog()
    settle(root, 0.12)
    mgr = find_toplevel(root, "朗读纠音管理")
    check("设置入口打开纠音管理弹窗", mgr is not None)
    if mgr is not None:
        cls = [w.winfo_class() for w in walk(mgr)]
        check("管理弹窗使用圆角卡片/按钮",
              any(isinstance(w, skin.RoundedCard) for w in walk(mgr))
              and find_button(mgr, "添加词条") is not None
              and find_button(mgr, "关闭") is not None)
        check("管理弹窗无旧式 TButton", "TButton" not in cls)
        win_h = mgr.winfo_height()
        add_btns = [w for w in walk(mgr)
                    if isinstance(w, skin.RoundButton) and getattr(w, "_text", "") == "添加词条"]
        close_btn = find_button(mgr, "关闭")
        check("管理弹窗底部词条按钮与关闭按钮完整可见",
              len(add_btns) == 2 and close_btn is not None
              and all(b.winfo_ismapped() and (b.winfo_rooty() - mgr.winfo_rooty() + b.winfo_height()) <= win_h
                      for b in add_btns + [close_btn]),
              "win_h=%s btns=%s" % (win_h, [(b.winfo_rooty() - mgr.winfo_rooty(), b.winfo_height(), b.winfo_ismapped()) for b in add_btns + ([close_btn] if close_btn else [])]))
        boxes = [w for w in walk(mgr) if isinstance(w, tk.Listbox)]
        texts = []
        for lb in boxes:
            texts.extend(lb.get(0, "end"))
        check("管理弹窗列出本书词条",
              any("重庆" in t and "崇庆" in t for t in texts), texts)
        mgr.destroy()
    settle(root, 0.08)

    # 清理
    try:
        app.tts.stop()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass

    print()
    if FAIL:
        print("FAILED %d: %s" % (len(FAIL), ", ".join(FAIL)))
        raise SystemExit(1)
    print("ALL PASS")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)