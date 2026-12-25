# -*- coding: utf-8 -*-
"""v2.4.2 补：关于弹窗（及定时/跳转进度小弹窗）新皮肤、标题栏染色、高度贴合回归。"""
import ctypes
import os
import shutil
import sys
import tempfile
import time
import types

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

TMP = tempfile.mkdtemp(prefix="novel_about_skin_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

from novelreader.storage import Storage          # noqa: E402
Storage(path=os.path.join(TMP, "library.json")).set_setting("ui_lang", "zh")

import tkinter as tk                              # noqa: E402
from novelreader import constants, skin           # noqa: E402
from novelreader.gui import NovelReaderApp        # noqa: E402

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


def classes(top):
    out = []
    for w in walk(top):
        try:
            out.append(w.winfo_class())
        except Exception:
            pass
    return out


def find_button(top, text):
    for w in walk(top):
        if isinstance(w, skin.RoundButton) and getattr(w, "_text", "") == text:
            return w
    return None


def settle(root, sec=0.06):
    root.update_idletasks()
    root.update()
    time.sleep(sec)
    root.update_idletasks()
    root.update()


def visible_in(win, top):
    try:
        y1 = win.winfo_rooty()
        y2 = y1 + win.winfo_height()
        t1 = top.winfo_rooty()
        t2 = t1 + top.winfo_height()
        return win.winfo_ismapped() and y1 >= t1 - 2 and y2 <= t2 + 2
    except Exception:
        return False


def find_toplevel(root, title):
    for w in root.winfo_children():
        try:
            if isinstance(w, tk.Toplevel) and w.title() == title:
                return w
        except Exception:
            pass
    return None


def main():
    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.deiconify()
    root.geometry("360x200+0+0")
    root.update_idletasks()

    for theme in constants.UI_THEMES:
        _, pal = skin.resolve_palette(theme)
        skin.apply_app_theme(app, theme)
        root.update_idletasks()

        # ---- 关于弹窗 ----
        app._show_about()
        top = app._about_win
        settle(root)
        cls = classes(top)
        check("%s 关于弹窗无旧式按钮/下拉框" % theme,
              not any(c in ("TButton", "TCombobox") for c in cls),
              [c for c in cls if c in ("TButton", "TCombobox")])
        check("%s 关于弹窗使用圆角卡片" % theme,
              sum(isinstance(w, skin.RoundedCard) for w in walk(top)) >= 1)
        check("%s 关于弹窗有主/次/关闭与语言胶囊按钮" % theme,
              all(find_button(top, t) is not None for t in
                  ("支持开发者", "检查最新版本", "关闭", "简体中文",
                   "繁體中文", "English", "日本語", "한국어")))
        req_h = top.winfo_reqheight()
        act_h = top.winfo_height()
        check("%s 关于弹窗高度贴合内容（无底部大片空白）" % theme,
              req_h - 2 <= act_h <= req_h + 4, (act_h, req_h))
        check("%s 关于弹窗底部按钮完整可见" % theme,
              visible_in(find_button(top, "支持开发者"), top)
              and visible_in(find_button(top, "关闭"), top))
        check("%s 关于弹窗链接与卡片底色跟随主题" % theme,
              app._email_label.cget("fg") == pal["link"]
              and app._email_label.cget("bg") == pal["card"]
              and top.cget("bg") == pal["bg"],
              (app._email_label.cget("fg"), pal["link"],
               app._email_label.cget("bg"), pal["card"]))
        sig = getattr(top, "_dd_titlebar_sig", None)
        check("%s 关于弹窗标题栏已按主题染色" % theme,
              sig is not None and sig[1] == pal.get("panel", pal["bg"])
              and sig[2] == pal.get("title", pal["fg"])
              and sig[3] == pal.get("border", pal["bg"]),
              sig)
        top.destroy()
        root.update_idletasks()

        # ---- 定时停止弹窗 ----
        app._open_timer_dialog()
        settle(root)
        tdlg = find_toplevel(root, "定时停止朗读")
        check("%s 定时弹窗使用圆角输入框与按钮" % theme,
              tdlg is not None
              and any(isinstance(w, skin.RoundedEntry) for w in walk(tdlg))
              and find_button(tdlg, "开始") is not None
              and find_button(tdlg, "取消定时") is not None)
        if tdlg is not None:
            check("%s 定时弹窗高度贴合内容" % theme,
                  tdlg.winfo_reqheight() - 2 <= tdlg.winfo_height()
                  <= tdlg.winfo_reqheight() + 6,
                  (tdlg.winfo_height(), tdlg.winfo_reqheight()))
            tdlg.destroy()
        root.update_idletasks()

        # ---- 跳转到进度弹窗 ----
        app.book = types.SimpleNamespace(
            total_chars=100, cum=[0],
            chapters=[types.SimpleNamespace(content="x" * 100)])
        app.chapter_idx = 0
        app.char_offset = 10
        app._open_percent_dialog()
        settle(root)
        pdlg = find_toplevel(root, "跳转到进度")
        check("%s 进度跳转弹窗使用圆角输入框与按钮" % theme,
              pdlg is not None
              and any(isinstance(w, skin.RoundedEntry) for w in walk(pdlg))
              and find_button(pdlg, "跳转") is not None
              and find_button(pdlg, "取消") is not None)
        if pdlg is not None:
            check("%s 进度跳转弹窗高度贴合内容" % theme,
                  pdlg.winfo_reqheight() - 2 <= pdlg.winfo_height()
                  <= pdlg.winfo_reqheight() + 6,
                  (pdlg.winfo_height(), pdlg.winfo_reqheight()))
            pdlg.destroy()
        app.book = None
        root.update_idletasks()

    root.destroy()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nRESULT:", "ALL PASS" if not FAIL else "FAILED: %s" % FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()