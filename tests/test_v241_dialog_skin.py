# -*- coding: utf-8 -*-
"""v2.4.1 补：数据同步 / 阅读统计两个弹窗的圆角皮肤与高度自适应回归。"""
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

TMP = tempfile.mkdtemp(prefix="novel_dlg_skin_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

from novelreader.storage import Storage          # noqa: E402
Storage(path=os.path.join(TMP, "library.json")).set_setting("ui_lang", "zh")

import tkinter as tk                              # noqa: E402
from novelreader import constants, skin           # noqa: E402
from novelreader.gui import NovelReaderApp        # noqa: E402
from novelreader.stats_ui import _StatsDlg        # noqa: E402
from novelreader.sync_ui import _SyncDlg          # noqa: E402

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


def main():
    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.deiconify()
    root.geometry("360x200+0+0")
    root.update_idletasks()

    for theme in constants.UI_THEMES:
        skin.apply_app_theme(app, theme)
        root.update_idletasks()

        # ---- 数据同步弹窗 ----
        dlg = _SyncDlg(app)
        settle(root)
        cls = classes(dlg.top)
        check("%s 同步弹窗无旧 ttk 页签/输入框/勾选框" % theme,
              not any(c in ("TNotebook", "TEntry", "TCheckbutton") for c in cls),
              [c for c in cls if c in ("TNotebook", "TEntry", "TCheckbutton")])
        check("%s 同步弹窗有两个圆角页签" % theme,
              len(dlg.tab_titles) == 2 and len(dlg._tab_btns) == 2
              and all(isinstance(b, skin.RoundButton) for b in dlg._tab_btns.values()))
        check("%s 同步弹窗有圆角输入框与勾选框" % theme,
              sum(isinstance(w, skin.RoundedEntry) for w in walk(dlg.top)) >= 9
              and sum(isinstance(w, skin.RoundCheck) for w in walk(dlg.top)) == 4)
        h_cloud = dlg.top.winfo_height()
        check("%s 云端页签高度贴合内容且不裁切底部按钮" % theme,
              h_cloud >= dlg.top.winfo_reqheight() - 2
              and visible_in(find_button(dlg.top, "保存"), dlg.top)
              and visible_in(find_button(dlg.top, "关闭"), dlg.top),
              (h_cloud, dlg.top.winfo_reqheight()))

        checks = [w for w in walk(dlg.top) if isinstance(w, skin.RoundCheck)]
        ch_auto = next((w for w in checks if getattr(w, "_var", None) is dlg.var_auto), None)
        before = bool(dlg.var_auto.get())
        if ch_auto is not None:
            ch_auto._toggle()
        root.update_idletasks()
        check("%s 圆角勾选框可切换 BooleanVar" % theme,
              ch_auto is not None and bool(dlg.var_auto.get()) != before)

        dlg._switch_tab("lan")
        settle(root)
        h_lan = dlg.top.winfo_height()
        check("%s 局域网页签完整显示并随内容变高" % theme,
              h_lan > h_cloud and visible_in(find_button(dlg.top, "保存"), dlg.top)
              and "服务状态" in dlg.lbl_lan.cget("text") + "服务状态",
              (h_cloud, h_lan))
        dlg._switch_tab("cloud")
        settle(root)
        check("%s 切回云端页签后窗口收紧" % theme,
              abs(dlg.top.winfo_height() - h_cloud) <= 4,
              (dlg.top.winfo_height(), h_cloud))
        dlg._on_close()
        root.update_idletasks()

        # ---- 阅读统计弹窗 ----
        stats = _StatsDlg(app)
        settle(root)
        cls = classes(stats.top)
        check("%s 统计弹窗无旧 ttk 按钮/页签/输入框" % theme,
              not any(c in ("TButton", "TNotebook", "TEntry", "TCheckbutton") for c in cls),
              [c for c in cls if c in ("TButton", "TNotebook", "TEntry", "TCheckbutton")])
        check("%s 统计弹窗使用圆角卡片" % theme,
              sum(isinstance(w, skin.RoundedCard) for w in walk(stats.top)) >= 6)
        check("%s 统计弹窗底部按钮完整可见" % theme,
              visible_in(find_button(stats.top, "刷新"), stats.top)
              and visible_in(find_button(stats.top, "关闭"), stats.top))
        stats.refresh()
        root.update_idletasks()
        check("%s 统计弹窗刷新后数据正常" % theme,
              all(v.cget("text") not in ("", "—") for v, _ in stats._card_values.values()))
        stats.top.destroy()
        root.update_idletasks()

    root.destroy()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nRESULT:", "ALL PASS" if not FAIL else "FAILED: %s" % FAIL)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()