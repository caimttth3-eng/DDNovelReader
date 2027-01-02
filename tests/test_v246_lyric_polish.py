# -*- coding: utf-8 -*-
"""v2.4.6 桌面字幕窗：透明+锁定收起工具栏/悬停解锁 + 字幕字体自定义。"""
import os
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
VENV = os.path.join(BASE, ".venv")
os.environ.setdefault("TCL_LIBRARY", os.path.join(VENV, "Lib", "tcl8.6"))
os.environ.setdefault("TK_LIBRARY", os.path.join(VENV, "Lib", "tk8.6"))
TMP = tempfile.mkdtemp(prefix="novel_lyric_polish_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from novelreader.lyric_ui import DEFAULT_FONT_FAMILY, LyricWindow
from novelreader.skin import RoundButton
from novelreader.storage import DEFAULT_SETTINGS

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


class _Storage:
    def __init__(self, settings):
        self._settings = settings

    def set_setting(self, key, value):
        self._settings[key] = value

    def settings(self):
        return self._settings

    def save(self):
        pass


class _Host:
    def __init__(self, root, settings):
        self.root = root
        self.settings = settings
        self.storage = _Storage(settings)
        self.tts = type("T", (), {"is_playing": lambda self: False,
                                  "is_paused": lambda self: False,
                                  "set_volume": lambda self, v: None})()

    def _flash_status(self, msg):
        pass

    def _change_volume(self, delta):
        pass

    def _add_bookmark_text(self, text):
        pass

    def _tts_toggle(self):
        pass


def _walk(widget):
    yield widget
    try:
        for ch in widget.winfo_children():
            yield from _walk(ch)
    except Exception:
        return


def _find(widget, cls, text=None):
    out = []
    for w in _walk(widget):
        if isinstance(w, cls):
            if text is None:
                out.append(w)
            else:
                try:
                    if w.cget("text") == text:
                        out.append(w)
                except Exception:
                    pass
    return out


def main():
    threading.Thread(target=lambda: (time.sleep(120), os._exit(2)), daemon=True).start()
    root = tk.Tk()
    root.geometry("800x600+1600+60")
    root.update()

    print("[1] 默认字体与自定义持久化")
    check("DEFAULT_SETTINGS 含 lyric_font_family 默认微软雅黑",
          DEFAULT_SETTINGS.get("lyric_font_family") == "微软雅黑",
          DEFAULT_SETTINGS.get("lyric_font_family"))
    settings = {"lyric_geometry": ""}
    host = _Host(root, settings)
    lyr = LyricWindow(root, host)
    root.update()
    try:
        check("默认字体为微软雅黑", lyr._font_family == "微软雅黑", lyr._font_family)
        check("画布初始字体使用默认字体",
              tuple(lyr.text_cv._font)[:2] == ("微软雅黑", 26), lyr.text_cv._font)
        lyr.win.geometry("1100x260+80+80")
        root.update()
        lyr.show_sentence("第一章", "床前明月光，疑是地上霜。")
        root.update()
        fams = lyr._font_families()
        check("可用字体列表非空且默认字体排第一",
              bool(fams) and fams[0] == "微软雅黑", fams[:3])
        check("过滤竖排 @ 字体", not any(str(f).startswith("@") for f in fams))

        lyr._set_font_family("宋体")
        root.update()
        check("切换字体后画布生效",
              tuple(lyr.text_cv._font) == ("宋体", 26, "bold"), lyr.text_cv._font)
        check("字体写入设置",
              settings.get("lyric_font_family") == "宋体",
              settings.get("lyric_font_family"))
        lyr._change_font(2)
        check("改字号保留自定义字体",
              tuple(lyr.text_cv._font) == ("宋体", 28, "bold"), lyr.text_cv._font)
        lyr._toggle_fullscreen()
        root.update()
        check("全屏放大字号仍保留自定义字体",
              tuple(lyr.text_cv._font) == ("宋体", 38, "bold"), lyr.text_cv._font)
        lyr._toggle_fullscreen()
        root.update()
        check("退出全屏恢复字号且保留自定义字体",
              tuple(lyr.text_cv._font) == ("宋体", 28, "bold"), lyr.text_cv._font)
        lyr.close()
        root.update()

        lyr2 = LyricWindow(root, host)
        root.update()
        check("重建窗口恢复已保存字体",
              lyr2._font_family == "宋体"
              and tuple(lyr2.text_cv._font)[:2] == ("宋体", 28),
              (lyr2._font_family, lyr2.text_cv._font))
        lyr2.close()
        root.update()
    finally:
        try:
            lyr.close()
        except Exception:
            pass

    print("[2] 透明+锁定收起整条工具栏 / 悬停小锁")
    settings2 = {"lyric_geometry": "", "lyric_font_family": "微软雅黑"}
    host2 = _Host(root, settings2)
    w = LyricWindow(root, host2)
    w.win.geometry("1100x260+80+80")
    root.update()
    try:
        w.show_sentence("第一章", "测试字幕内容")
        root.update()
        bar_children_before = [str(x) for x in w.bar.winfo_children()]
        y_unlocked = w.chapter_lbl.winfo_y()
        check("初始未锁定工具栏已显示", w.bar.winfo_manager() == "pack")
        w._toggle_bg_lock()
        root.update()
        check("合并按钮进入透明+锁定", w._locked and w._transparent)
        check("锁定后整条工具栏退出布局（无空白占位）",
              w.bar.winfo_manager() == "", w.bar.winfo_manager())
        check("锁定后不再有残留分隔线/按钮显示",
              not any(c.winfo_ismapped() for c in w.bar.winfo_children()))
        check("锁定后章节标题上移填补空白",
              w.chapter_lbl.winfo_y() < y_unlocked - 20,
              (y_unlocked, w.chapter_lbl.winfo_y()))
        check("锁定后悬停解锁小锁已出现",
              w._unlock_chip.winfo_manager() == "place", w._unlock_chip.winfo_manager())
        w._hide_unlock_chip()
        check("小锁可自动隐藏", w._unlock_chip.winfo_manager() == "")
        w._win_motion(SimpleNamespace(x=20, y=30))
        check("鼠标在字幕上移动时小锁重新浮现",
              w._unlock_chip.winfo_manager() == "place")
        # 通过真实点击事件解除
        w._unlock_chip.event_generate("<Button-1>")
        root.update()
        check("点击小锁解除透明+锁定", not w._locked and not w._transparent)
        check("解锁后小锁隐藏", w._unlock_chip.winfo_manager() == "")
        check("解锁后工具栏恢复", w.bar.winfo_manager() == "pack")
        check("解锁后按钮与分隔线顺序未变",
              [str(x) for x in w.bar.winfo_children()] == bar_children_before)
        check("解锁后工具栏重新占位",
              w.chapter_lbl.winfo_y() > y_unlocked - 2,
              (y_unlocked, w.chapter_lbl.winfo_y()))
        check("工具栏含「字体」文字按钮", w._b_font["cv"].cget("text") == _T("字体"))
        check("字体按钮实际可见且有宽度",
              w._b_font["frame"].winfo_ismapped()
              and w._b_font["frame"].winfo_width() >= 30
              and w._b_font["cv"].winfo_ismapped(),
              (w._b_font["frame"].winfo_width(), w._b_font["cv"].winfo_width()))
        check("新增字体按钮后工具栏仍在默认宽度内",
              w.bar.winfo_reqwidth() + 20 <= 1000, w.bar.winfo_reqwidth())
    finally:
        w.close()
        root.update()

    print("[3] 以透明+锁定状态启动")
    settings3 = {"lyric_geometry": "", "lyric_transparent": True, "lyric_locked": True}
    host3 = _Host(root, settings3)
    w3 = LyricWindow(root, host3)
    root.update()
    try:
        check("启动即锁定态时工具栏不占位", w3.bar.winfo_manager() == "")
        check("启动锁定态顶部无残留按钮显示",
              not any(c.winfo_ismapped() for c in w3.bar.winfo_children()))
    finally:
        w3.close()
        root.update()

    print("[4] 字幕字体选择对话框")
    settings4 = {"lyric_geometry": ""}
    host4 = _Host(root, settings4)
    w4 = LyricWindow(root, host4)
    root.update()
    try:
        w4.show_sentence("第一章", "床前明月光")
        w4._open_font_dialog()
        root.update()
        dlg = w4._font_dlg
        check("字体对话框已打开", dlg is not None and dlg.winfo_exists())
        check("对话框标题为字幕字体", dlg.title() == _T("字幕字体"), dlg.title())
        check("字体对话框高度不超出屏幕",
              dlg.winfo_y() + dlg.winfo_height() <= dlg.winfo_screenheight() + 2,
              (dlg.winfo_y(), dlg.winfo_height(), dlg.winfo_screenheight()))
        lbs = _find(dlg, tk.Listbox)
        ents = _find(dlg, tk.Entry)
        check("含字体列表与搜索框", len(lbs) == 1 and len(ents) == 1)
        lb = lbs[0]
        names = list(lb.get(0, "end"))
        check("列表包含当前字体且已选中",
              "微软雅黑" in names and lb.curselection()
              and lb.get(lb.curselection()[0]) == "微软雅黑",
              names[:5])
        ent = ents[0]
        ent.delete(0, "end")
        ent.insert(0, "宋")
        root.update()
        filtered = list(lb.get(0, "end"))
        check("搜索框可按关键词过滤字体",
              bool(filtered) and all("宋" in x for x in filtered), filtered[:5])
        ent.delete(0, "end")
        root.update()
        full = list(lb.get(0, "end"))
        target = next((f for f in full if f != "微软雅黑" and f in w4._font_families()), "")
        check("存在可切换的其他字体", bool(target), full[:5])
        if target:
            idx = full.index(target)
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.event_generate("<<ListboxSelect>>")
            root.update()
            ok_btns = _find(dlg, (tk.Button, RoundButton), _T("确定"))
            check("含确定按钮", len(ok_btns) == 1)
            if ok_btns:
                ok_btns[0].invoke()
                root.update()
            check("点击确定应用所选字体",
                  w4._font_family == target
                  and tuple(w4.text_cv._font)[0] == target
                  and settings4.get("lyric_font_family") == target,
                  (w4._font_family, target, w4.text_cv._font))
            check("确定后对话框关闭", w4._font_dlg is None)
        # 取消不改字体
        cur_fam = w4._font_family
        w4._open_font_dialog()
        root.update()
        cancel_btns = _find(w4._font_dlg, (tk.Button, RoundButton), _T("取消"))
        check("含取消按钮", len(cancel_btns) == 1)
        if cancel_btns:
            cancel_btns[0].invoke()
            root.update()
        check("取消后字体保持不变", w4._font_family == cur_fam)
        # 恢复默认
        w4._open_font_dialog()
        root.update()
        reset_btns = _find(w4._font_dlg, (tk.Button, RoundButton), _T("恢复默认"))
        check("含恢复默认按钮", len(reset_btns) == 1)
        if reset_btns:
            reset_btns[0].invoke()
            root.update()
        check("恢复默认回到微软雅黑",
              w4._font_family == "微软雅黑"
              and tuple(w4.text_cv._font)[0] == "微软雅黑")
    finally:
        w4.close()
        root.update()

    print("[5] 五语言文案")
    import novelreader.i18n as i18n
    keys = ["字幕字体", "搜索字体", "恢复默认", "当前字体："]
    old = getattr(i18n, "_LANG", "zh")
    try:
        for lang in ("zh_cn", "zh_tw", "en", "ja", "ko"):
            i18n.set_lang(lang)
            if lang == "zh_cn":
                continue
            missing = [k for k in keys if not i18n.T(k) or i18n.T(k) == k]
            check("语言 %s 新词条齐全" % lang, not missing, missing)
    finally:
        i18n.set_lang(old if old != "zh" else "zh")
    root.destroy()

    print("\n==== %d FAIL ====" % len(FAIL))
    for f in FAIL:
        print(f)
    sys.exit(1 if FAIL else 0)


from novelreader.i18n import T as _T


if __name__ == "__main__":
    main()
