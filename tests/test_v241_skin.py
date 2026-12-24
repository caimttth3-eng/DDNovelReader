# -*- coding: utf-8 -*-
"""v2.4.1：风暴夜幕 + A-F 主题复刻 / 原布局工具栏 / 文字可读性 / 自动换肤回归测试。"""
import ctypes
import os
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

# 与打包 exe 一致按 DPI 感知运行，否则 Windows 虚拟化到 100% 会掩盖 200% 缩放下的工具栏溢出
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

TMP = tempfile.mkdtemp(prefix="novel_skin_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk
from tkinter import ttk

from novelreader import __version__, bookmark_ui, constants, dpi, skin
from novelreader.gui import NovelReaderApp

FAIL = []
EXPECTED_THEMES = [
    "G·风暴夜幕", "A·米黄暖读", "B·深色夜间", "C·清爽浅蓝",
    "D·原生微调", "E·青绿科技", "F·豆沙暖粉",
]


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def _luminance(color):
    h = color.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    vals = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def _contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def main():
    def _watchdog():
        time.sleep(75)
        os._exit(2)

    threading.Thread(target=_watchdog, daemon=True).start()

    # 1) 版本与主题常量
    check("版本号 2.4.1", __version__ == "2.4.1", __version__)
    check("七套 UI 主题（G 默认 + A-F 复刻）",
          list(constants.UI_THEMES.keys()) == EXPECTED_THEMES,
          list(constants.UI_THEMES.keys()))
    G = constants.UI_THEMES[constants.DEFAULT_UI_THEME]
    g_keys = set(G.keys())
    for _name, _pal in constants.UI_THEMES.items():
        check("主题 %s 调色板键完整" % _name, set(_pal.keys()) == g_keys,
              g_keys ^ set(_pal.keys()))
        _bad = [k for k, v in _pal.items()
                if not (isinstance(v, str) and len(v) == 7 and v.startswith("#"))]
        check("主题 %s 颜色值格式正确" % _name, not _bad, _bad)
    name, pal = skin.resolve_palette("A·米黄暖读")
    check("旧主题 A 可正常选中", name == "A·米黄暖读" and pal is constants.UI_THEMES[name], name)
    name, pal = skin.resolve_palette("不存在的主题")
    check("无效主题名回落到默认主题", name == constants.DEFAULT_UI_THEME and pal is G, name)
    for _name, _pal in constants.UI_THEMES.items():
        check("主题 %s 正文/标题/按钮/错误文字对比度达标" % _name,
              _contrast(_pal["fg"], _pal["bg"]) >= 4.5
              and _contrast(_pal["title"], _pal["card"]) >= 4.5
              and _contrast(_pal["fg"], _pal["btn"]) >= 4.5
              and _contrast(_pal["error"], _pal["bg"]) >= 4.5
              and _contrast(_pal["warning"], _pal["bg"]) >= 4.5
              and _contrast(_pal["link"], _pal["card"]) >= 4.5)
        check("主题 %s 辅助文字对比度达标" % _name,
              _contrast(_pal["muted"], _pal["panel"]) >= 4.0
              and _contrast(_pal["dim"], _pal["panel"]) >= 4.0)
    check("夜间书页配色改为风暴深色", constants.THEMES["夜间"]["bg"] == G["bg"]
          and constants.THEMES["夜间"]["fg"] == "#cdd6f4", constants.THEMES["夜间"])
    check("书签模块已导入翻译函数 _T", callable(getattr(bookmark_ui, "_T", None)))

    # 2) 主窗口真实 Tk 冒烟
    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    for _ in range(120):
        root.update()
        time.sleep(0.01)
        if getattr(app, "_loading_done", False):
            break
    check("应用加载完成", bool(getattr(app, "_loading_done", False)))
    check("默认 UI 主题为 G·风暴夜幕", app.settings.get("ui_theme") == constants.DEFAULT_UI_THEME,
          app.settings.get("ui_theme"))
    check("默认书页主题为夜间", app.settings.get("theme") == "夜间", app.settings.get("theme"))
    check("主窗口底色为风暴深蓝黑", str(root.cget("bg")).lower() == G["bg"], root.cget("bg"))

    tb = getattr(app, "_toolbar", None)
    check("工具栏存在", tb is not None and tb.winfo_exists())
    if tb is not None:
        check("工具栏使用面板底色", str(tb.cget("bg")).lower() == G["panel"], tb.cget("bg"))
        rows = [w for w in tb.winfo_children() if isinstance(w, tk.Frame)]
        check("工具栏恢复 6 行原布局", len(rows) == 6, len(rows))
        _s = dpi.factor(root)
        check("工具栏请求宽度不超默认窗口内部宽度", int(tb.winfo_reqwidth()) <= dpi.px(root, 1268) + 8,
              (tb.winfo_reqwidth(), dpi.px(root, 1268)))
        for _ri, _row in enumerate(rows):
            check("工具栏第 %d 行不超过缩放后的 1250" % (_ri + 1),
                  int(_row.winfo_reqwidth()) <= dpi.px(root, 1250) + 8, _row.winfo_reqwidth())
        check("排版/阅读/朗读/音量分别位于独立行",
              app.font_cb.master is rows[2] and app.page_cb.master is rows[3]
              and app.tts_toggle_btn.master is rows[4] and app.voice_cb.master is rows[5],
              (app.font_cb.master, app.page_cb.master, app.tts_toggle_btn.master, app.voice_cb.master))
        check("工具栏控件尺寸恢复原版",
              app.tts_toggle_btn.winfo_reqheight() >= dpi.px(root, 33)
              and int(app.font_cb.cget("width")) == 14
              and int(app.page_cb.cget("width")) == 12
              and int(app.theme_cb.cget("width")) == 6
              and int(app.voice_cb.cget("width")) == 34,
              (app.tts_toggle_btn.winfo_reqheight(), app.font_cb.cget("width"),
               app.page_cb.cget("width"), app.theme_cb.cget("width"), app.voice_cb.cget("width")))
    for attr in ("tts_toggle_btn", "tts_stop_btn", "tts_cache_btn", "timer_btn", "fullscreen_btn", "toc_btn"):
        w = getattr(app, attr, None)
        check("工具栏 %s 为圆角按钮" % attr, isinstance(w, skin.RoundButton), type(w).__name__)
    check("圆角按钮兼容 state=disabled", app.tts_stop_btn.cget("state") == "disabled",
          app.tts_stop_btn.cget("state"))
    check("圆角按钮兼容 cget('text')", app.tts_stop_btn.cget("text") != "", app.tts_stop_btn.cget("text"))

    # 状态栏文字：首次启动也必须被皮肤覆盖，不能保留系统黑色
    for _attr in ("percent_label", "pos_label", "total_label"):
        _w = getattr(app, _attr)
        _fg = str(_w.cget("fg")).lower()
        _bg = str(_w.cget("bg")).lower()
        check("状态栏 %s 文字颜色已换肤" % _attr,
              getattr(_w, "_dd_skin_ver", None) == app._skin_version
              and _fg.startswith("#") and _contrast(_fg, _bg) >= 4.5,
              (_fg, _bg, getattr(_w, "_dd_skin_ver", None)))
    check("状态栏缓存进度使用主题语义色",
          str(app.tts_cache_label.cget("fg")).lower() == G["link"]
          and str(app.book_cache_label.cget("fg")).lower() == G["warning"],
          (app.tts_cache_label.cget("fg"), app.book_cache_label.cget("fg")))

    # 3) RoundButton / ttk 滚动条 / 新窗口自动换肤
    top = tk.Toplevel(root)
    top.title("皮肤回归测试")
    hits = []
    btn = skin.RoundButton(top, text="原文字", command=lambda: hits.append(1))
    btn.pack()
    lbl = tk.Label(top, text="白色旧标签", bg="#ffffff")
    lbl.pack()
    txt = tk.Text(top, bg="#ffffff", fg="#000000")
    txt.pack()
    sb = skin.make_skin_scrollbar(top, None)
    sb.pack()
    native_btn = tk.Button(top, text="普通按钮", width=10, command=lambda: hits.append(2))
    native_btn.pack()
    primary_btn = tk.Button(top, text="主按钮", bg="#2a7fff", fg="#ffffff",
                            command=lambda: hits.append(4))
    primary_btn.pack()
    tree_tv = ttk.Treeview(top, columns=("a",), show="headings")
    tree_tv.heading("a", text="列")
    tree_tv.tag_configure("cur", background="#e6effb")
    tree_tv.pack()
    ttk_btn = ttk.Button(top, text="ttk按钮", command=lambda: hits.append(3))
    ttk_btn.pack()
    btn.configure(text="新文字", state="disabled")
    btn.invoke()
    check("圆角按钮禁用时不触发", not hits, hits)
    btn.configure(state="normal")
    btn.invoke()
    check("圆角按钮恢复后可触发", hits == [1], hits)
    check("圆角按钮 configure/cget text", btn.cget("text") == "新文字", btn.cget("text"))
    check("滚动条为 ttk.Scrollbar", isinstance(sb, ttk.Scrollbar), type(sb).__name__)
    check("滚动条使用 DD 深色样式", str(sb.cget("style")) == "DD.Vertical.TScrollbar", sb.cget("style"))

    for _ in range(80):
        root.update()
        time.sleep(0.01)
    check("新弹窗底色自动套皮", str(top.cget("bg")).lower() == G["bg"], top.cget("bg"))
    check("新弹窗 Label 自动去白底", str(lbl.cget("bg")).lower() == G["bg"], lbl.cget("bg"))
    check("新弹窗 Label 自动换亮字", str(lbl.cget("fg")).lower() == G["fg"], lbl.cget("fg"))
    check("新弹窗 Text 自动改用深色输入框", str(txt.cget("bg")).lower() == G["field"], txt.cget("bg"))
    check("弹窗普通 tk.Button 自动套圆角底图", bool(str(native_btn.cget("image"))),
          native_btn.cget("image"))
    check("弹窗普通 tk.Button 套皮后不塌成 width 字符数像素宽",
          int(native_btn.winfo_width()) >= 80 and int(native_btn.winfo_height()) >= 24
          and getattr(native_btn, "_dd_btn_size", None) ==
          (int(native_btn.winfo_width()), int(native_btn.winfo_height())),
          (native_btn.winfo_width(), native_btn.winfo_height(),
           getattr(native_btn, "_dd_btn_size", None)))
    check("弹窗 Treeview cur 标签改为主题选中底色",
          str(tree_tv.tag_configure("cur", "background")).lower() == G["selected"].lower(),
          tree_tv.tag_configure("cur", "background"))
    native_btn.invoke()
    check("弹窗普通 tk.Button 点击回调正常", hits.count(2) == 1, hits)
    st = ttk.Style(root)
    _lay = st.layout("TButton")
    _el_g = _lay[0][0] if _lay else ""
    check("ttk.Button 全局使用圆角布局", _el_g.startswith("DD.RoundButton."), _lay)
    check("ttk 滚动条样式已注册深色轨道",
          str(st.lookup("DD.Vertical.TScrollbar", "troughcolor")).lower() == G["trough"],
          st.lookup("DD.Vertical.TScrollbar", "troughcolor"))
    menu = tk.Menu(root)
    check("新建菜单默认为深色输入框底", str(menu.cget("bg")).lower() == G["field"], menu.cget("bg"))
    check("新建菜单 hover 高亮为深蓝", str(menu.cget("activebackground")).lower() == G["hover"],
          menu.cget("activebackground"))
    check("新建输入框默认深色底", str(tk.Entry(top).cget("bg")).lower() == G["field"],
          tk.Entry(top).cget("bg"))

    # 4) 切换主题：主窗口、工具栏、RoundButton、ttk 圆角按钮同步换色
    A = constants.UI_THEMES["A·米黄暖读"]
    B = constants.UI_THEMES["B·深色夜间"]
    app._apply_ui_theme("A·米黄暖读")
    for _ in range(20):
        root.update()
        time.sleep(0.01)
    _lay_a = st.layout("TButton")
    _el_a = _lay_a[0][0] if _lay_a else ""
    check("切到 A·米黄暖读：主窗口底色更新", str(root.cget("bg")).lower() == A["bg"].lower(), root.cget("bg"))
    check("切到 A：工具栏面板更新", str(tb.cget("bg")).lower() == A["panel"].lower(), tb.cget("bg"))
    check("切到 A：状态栏文字更新", str(app.percent_label.cget("fg")).lower() == A["fg"].lower(),
          app.percent_label.cget("fg"))
    check("切到 A：RoundButton 调色板更新",
          app.tts_toggle_btn._palette["accent"] == A["accent"], app.tts_toggle_btn._palette["accent"])
    check("切到 A：ttk 按钮样式更新",
          str(st.lookup("TButton", "background")).lower() == A["btn"].lower(),
          st.lookup("TButton", "background"))
    check("切到 A：ttk 圆角图片元素随主题切换",
          _el_a.startswith("DD.RoundButton.") and _el_a != _el_g, (_el_g, _el_a))
    check("切到 A：弹窗普通按钮跟随换色且保留主按钮类型",
          bool(str(native_btn.cget("image")))
          and getattr(primary_btn, "_dd_kind", "") == "primary"
          and bool(str(primary_btn.cget("image"))),
          (native_btn.cget("image"), getattr(primary_btn, "_dd_kind", "")))
    check("切到 A：新建菜单默认色跟随",
          str(tk.Menu(root).cget("bg")).lower() == A["field"].lower())
    app._apply_ui_theme(constants.DEFAULT_UI_THEME)
    for _ in range(10):
        root.update()
        time.sleep(0.01)
    check("切回 G：主窗口与状态栏恢复",
          str(root.cget("bg")).lower() == G["bg"]
          and str(app.percent_label.cget("fg")).lower() == G["fg"],
          (root.cget("bg"), app.percent_label.cget("fg")))

    # 5) 主题选择弹窗可打开、七套配色预览不被统一皮肤吞掉、点击可切换
    try:
        root.deiconify()
        root.update()
        app._open_skin_picker()
        for _ in range(40):
            root.update()
            time.sleep(0.01)
        _pickers = [w for w in root.winfo_children()
                    if isinstance(w, tk.Toplevel) and str(w.title()) == "主题选择"]
        check("主题选择弹窗可打开", len(_pickers) == 1, len(_pickers))
        if _pickers:
            _p = _pickers[0]
            _p.update_idletasks()
            _pg = _p.geometry().split("+")[0]
            _pw, _ph = [int(_v) for _v in _pg.split("x")]
            check("主题选择弹窗内容不超出缩放后的默认 680x360",
                  int(_p.winfo_reqwidth()) <= dpi.px(root, 680)
                  and int(_p.winfo_reqheight()) <= dpi.px(root, 360)
                  and (_pw, _ph) == (dpi.px(root, 680), dpi.px(root, 360)),
                  (_p.winfo_reqwidth(), _p.winfo_reqheight(), _p.geometry()))

            def _walk(w):
                yield w
                for _ch in w.winfo_children():
                    yield from _walk(_ch)

            _card_bgs = []
            _a_card = None
            for _w in _walk(_p):
                if (isinstance(_w, tk.Frame) and str(_w.cget("cursor")) == "hand2"
                        and int(_w.cget("highlightthickness")) in (1, 2)):
                    _card_bgs.append(str(_w.cget("bg")).lower())
                    _txt = " ".join(str(_c.cget("text")) for _c in _walk(_w)
                                    if isinstance(_c, tk.Label) and "text" in _c.keys())
                    if "米黄暖读" in _txt:
                        _a_card = _w
            check("主题弹窗保留各主题配色预览",
                  G["card"].lower() in _card_bgs and A["card"].lower() in _card_bgs
                  and B["card"].lower() in _card_bgs,
                  _card_bgs)
            if _a_card is not None:
                _a_card.event_generate("<Button-1>")
                for _ in range(20):
                    root.update()
                    time.sleep(0.01)
                check("点击主题卡片可切换并关闭弹窗",
                      app.settings.get("ui_theme") == "A·米黄暖读"
                      and str(root.cget("bg")).lower() == A["bg"].lower()
                      and not _p.winfo_exists(),
                      (app.settings.get("ui_theme"), root.cget("bg")))
                app._apply_ui_theme(constants.DEFAULT_UI_THEME)
                root.update()
            else:
                check("主题弹窗含 A·米黄暖读 卡片", False)
                _p.destroy()
    except Exception as _e:
        check("主题选择弹窗可打开", False, repr(_e))

    try:
        top.destroy()
    except Exception:
        pass
    root.destroy()


main()

if FAIL:
    raise SystemExit(1)
print("ALL PASS")