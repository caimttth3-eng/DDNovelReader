# -*- coding: utf-8 -*-
"""v2.4.6 字体粗体选项：主阅读正文 + 桌面字幕字体弹窗。"""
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
TMP = tempfile.mkdtemp(prefix="novel_font_bold_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk
import tkinter.font as tkfont

from novelreader import i18n
from novelreader.gui import NovelReaderApp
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


def _walk(widget):
    yield widget
    try:
        for ch in widget.winfo_children():
            yield from _walk(ch)
    except Exception:
        return


def _find_text(widget, cls, text):
    out = []
    for w in _walk(widget):
        if isinstance(w, cls):
            try:
                if w.cget("text") == text:
                    out.append(w)
            except Exception:
                pass
    return out


def _weight(widget_or_font, text=None, root=None):
    spec = widget_or_font.cget("font") if text is None else widget_or_font.tag_cget(text, "font")
    return tkfont.Font(root=root, font=spec).actual("weight")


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


def main():
    threading.Thread(target=lambda: (time.sleep(120), os._exit(2)), daemon=True).start()
    root = tk.Tk()
    root.geometry("1280x720+120+40")
    root.update()

    print("[1] 默认值与文案")
    check("DEFAULT_SETTINGS font_bold 默认 False",
          DEFAULT_SETTINGS.get("font_bold") is False, DEFAULT_SETTINGS.get("font_bold"))
    check("DEFAULT_SETTINGS lyric_font_bold 默认 True",
          DEFAULT_SETTINGS.get("lyric_font_bold") is True, DEFAULT_SETTINGS.get("lyric_font_bold"))
    old_lang = getattr(i18n, "_LANG", "zh")
    try:
        for lang in ("zh_tw", "en", "ja", "ko"):
            i18n.set_lang(lang)
            v = i18n.T("粗体")
            check("语言 %s 含粗体词条" % lang, bool(v) and v != "粗体", v)
    finally:
        i18n.set_lang(old_lang if old_lang != "zh" else "zh")

    print("[2] 主阅读器正文粗体开关")
    app = NovelReaderApp(root)
    root.update()
    try:
        check("工具栏有粗体复选框", app.font_bold_chk.cget("text") == "粗体")
        check("粗体复选框可见", bool(app.font_bold_chk.winfo_ismapped()))
        check("默认正文常规字重", _weight(app.text, root=root) == "normal", _weight(app.text, root=root))
        row2 = app.font_bold_chk.master
        right_max = max(c.winfo_x() + c.winfo_width() for c in row2.winfo_children())
        check("排版行新增粗体后仍不超出工具栏宽度",
              row2.winfo_reqwidth() <= row2.winfo_width() + 2
              and right_max <= row2.winfo_width() + 2,
              (row2.winfo_reqwidth(), row2.winfo_width(), right_max))
        app.font_bold_var.set(True)
        app._on_font_bold_toggle()
        root.update()
        check("勾选后正文加粗", _weight(app.text, root=root) == "bold", _weight(app.text, root=root))
        check("勾选后设置保存", app.settings.get("font_bold") is True
              and app.storage.settings().get("font_bold") is True)
        check("章节标题仍保持加粗",
              _weight(app.text, "chapter_title", root=root) == "bold")
        app.font_bold_var.set(False)
        app._on_font_bold_toggle()
        root.update()
        check("取消后正文恢复常规", _weight(app.text, root=root) == "normal", _weight(app.text, root=root))
        check("取消后设置保存", app.settings.get("font_bold") is False
              and app.storage.settings().get("font_bold") is False)
    finally:
        try:
            app._on_close()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    root2 = tk.Tk()
    root2.geometry("200x120+1600+80")
    root2.update()

    print("[3] 桌面字幕粗体开关")
    settings = {"lyric_geometry": ""}
    host = _Host(root2, settings)
    w = LyricWindow(root2, host)
    root2.update()
    try:
        check("字幕默认加粗", w._font_bold is True
              and tuple(w.text_cv._font)[2] == "bold", w.text_cv._font)
        w._change_font(2)
        check("改字号保留粗体", tuple(w.text_cv._font) == ("微软雅黑", 28, "bold"), w.text_cv._font)
        w._set_font_family("宋体", False)
        root2.update()
        check("可关闭粗体且改字体生效",
              tuple(w.text_cv._font) == ("宋体", 28, "normal"), w.text_cv._font)
        check("粗体状态落盘", settings.get("lyric_font_bold") is False
              and settings.get("lyric_font_family") == "宋体")
        w._toggle_fullscreen()
        root2.update()
        check("全屏仍保持关闭粗体",
              tuple(w.text_cv._font) == ("宋体", 38, "normal"), w.text_cv._font)
        w._toggle_fullscreen()
        root2.update()

        w.show_sentence("第一章", "床前明月光，疑是地上霜。")
        w._open_font_dialog()
        root2.update()
        dlg = w._font_dlg
        chks = _find_text(dlg, tk.Checkbutton, "粗体")
        check("字体弹窗有粗体复选框", len(chks) == 1)
        if chks:
            chk = chks[0]
            var = dlg.getvar(chk.cget("variable"))
            check("弹窗粗体复选框反映当前关闭状态", str(var) in ("0", "False", ""), var)
            chk.invoke()
            root2.update()
            lbs = [x for x in _walk(dlg) if isinstance(x, tk.Label)]
            has_bold_preview = any(
                "bold" in str(x.cget("font")).lower() or tkfont.Font(root=dlg, font=x.cget("font")).actual("weight") == "bold"
                for x in lbs if "床前" in str(x.cget("text"))
            )
            check("弹窗勾选粗体后预览变粗", has_bold_preview)
            ok_btns = _find_text(dlg, (tk.Button, RoundButton), i18n.T("确定"))
            if ok_btns:
                ok_btns[0].invoke()
                root2.update()
            check("确定后字幕恢复粗体",
                  w._font_bold is True
                  and tuple(w.text_cv._font) == ("宋体", 28, "bold")
                  and settings.get("lyric_font_bold") is True,
                  (w._font_bold, w.text_cv._font, settings.get("lyric_font_bold")))

        w._open_font_dialog()
        root2.update()
        chks = _find_text(w._font_dlg, tk.Checkbutton, "粗体")
        if chks:
            chks[0].invoke()
            root2.update()
            reset_btns = _find_text(w._font_dlg, (tk.Button, RoundButton), i18n.T("恢复默认"))
            if reset_btns:
                reset_btns[0].invoke()
                root2.update()
        check("恢复默认回到微软雅黑且加粗",
              w._font_family == DEFAULT_FONT_FAMILY and w._font_bold is True
              and tuple(w.text_cv._font) == ("微软雅黑", 28, "bold"),
              (w._font_family, w._font_bold, w.text_cv._font))
    finally:
        try:
            w.close()
        except Exception:
            pass
        root2.update()

    print("[4] 重启保留桌面字幕粗体设置")
    settings4 = {"lyric_geometry": "", "lyric_font_family": "宋体", "lyric_font_bold": False}
    w4 = LyricWindow(root2, _Host(root2, settings4))
    root2.update()
    try:
        check("重开字幕窗恢复常规字重",
              tuple(w4.text_cv._font) == ("宋体", 26, "normal"), w4.text_cv._font)
    finally:
        w4.close()
        try:
            root2.destroy()
        except Exception:
            pass

    print("\n==== %d FAIL ====" % len(FAIL))
    for f in FAIL:
        print(f)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
