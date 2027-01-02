# -*- coding: utf-8 -*-
"""v2.4.6：整本缓存管理（多书）窗口新增请求语速滑块，与主工具栏同款并双向同步。"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


tmp = tempfile.mkdtemp(prefix="dd_v246_cache_rate_")
try:
    os.environ["DOUBAO_NOVEL_DATA"] = tmp
    import tkinter as tk
    from novelreader.gui import NovelReaderApp

    root = tk.Tk()
    root.withdraw()
    app = NovelReaderApp(root)
    root.update_idletasks()
    try:
        app.settings["tts_rate"] = 200
        app.storage.set_setting("tts_rate", 200)
        app.rate_var.set(200)
        app._apply_rate_display(200)

        app._open_cache_dialog()
        root.update()
        dlg = app._cache_dlg
        check("整本缓存窗口打开", bool(dlg and dlg.winfo_exists()))
        check("缓存窗口存在请求语速滑块与数值标签",
              hasattr(app, "_cache_rate_scale") and hasattr(app, "_cache_rate_label"))
        check("滑块范围与工具栏一致（100~400）",
              float(app._cache_rate_scale.cget("from")) == 100.0
              and float(app._cache_rate_scale.cget("to")) == 400.0,
              (app._cache_rate_scale.cget("from"), app._cache_rate_scale.cget("to")))
        check("滑块长度与工具栏一致（110）",
              float(app._cache_rate_scale.cget("length")) == float(app.rate_scale.cget("length")) == 110.0)
        check("滑块与工具栏共用同一个 rate_var",
              str(app._cache_rate_scale.cget("variable")) == str(app.rate_scale.cget("variable")),
              (app._cache_rate_scale.cget("variable"), app.rate_scale.cget("variable")))
        check("初始标签和参数行显示 1.00×",
              app._cache_rate_label.cget("text") == "1.00×"
              and "语速 1.00×" in app._cache_params_label.cget("text"),
              (app._cache_rate_label.cget("text"), app._cache_params_label.cget("text")))
        check("缓存窗口内滑块与标签已布局（pack 且请求尺寸正常）",
              app._cache_rate_scale.winfo_manager() == "pack"
              and app._cache_rate_label.winfo_manager() == "pack"
              and app._cache_rate_scale.winfo_reqheight() > 0
              and app._cache_rate_label.winfo_reqheight() > 0,
              (app._cache_rate_scale.winfo_manager(), app._cache_rate_label.winfo_manager(),
               app._cache_rate_scale.winfo_reqheight(), app._cache_rate_label.winfo_reqheight()))
        check("滑块未超出缓存窗口右边界",
              app._cache_rate_scale.winfo_rootx() + app._cache_rate_scale.winfo_width()
              <= dlg.winfo_rootx() + dlg.winfo_width() + 2,
              (app._cache_rate_scale.winfo_rootx(), app._cache_rate_scale.winfo_width(),
               dlg.winfo_rootx(), dlg.winfo_width()))

        # 缓存窗口拖动 -> 工具栏同步
        app._cache_rate_scale.set(300)
        root.update()
        check("缓存窗口拖到 300 → 设置/控制器/工具栏同步 1.50×",
              int(app.settings["tts_rate"]) == 300 and int(app.tts._rate) == 300
              and int(round(app.rate_var.get())) == 300 and float(app.rate_scale.get()) == 300.0
              and app.rate_label.cget("text") == "1.50×"
              and app._cache_rate_label.cget("text") == "1.50×"
              and "语速 1.50×" in app._cache_params_label.cget("text"),
              (app.settings.get("tts_rate"), app.tts._rate, app.rate_var.get(),
               app.rate_scale.get(), app.rate_label.cget("text"),
               app._cache_rate_label.cget("text"), app._cache_params_label.cget("text")))

        # 工具栏拖动 -> 缓存窗口同步
        app.rate_scale.set(360)
        root.update()
        check("工具栏拖到 360 → 缓存窗口滑块/标签/参数行同步 1.80×",
              int(app.settings["tts_rate"]) == 360 and int(app.tts._rate) == 360
              and float(app._cache_rate_scale.get()) == 360.0
              and app.rate_label.cget("text") == "1.80×"
              and app._cache_rate_label.cget("text") == "1.80×"
              and "语速 1.80×" in app._cache_params_label.cget("text"),
              (app.settings.get("tts_rate"), app._cache_rate_scale.get(),
               app.rate_label.cget("text"), app._cache_rate_label.cget("text"),
               app._cache_params_label.cget("text")))

        # 档位吸附：与工具栏一致按 0.05× 取整
        app._cache_rate_scale.set(333)
        root.update()
        check("缓存窗口拖动按 0.05× 档位吸附为 1.65×",
              int(app.settings["tts_rate"]) == 330
              and app._cache_rate_label.cget("text") == "1.65×"
              and app.rate_label.cget("text") == "1.65×",
              (app.settings.get("tts_rate"), app._cache_rate_label.cget("text"),
               app.rate_label.cget("text")))

        # 快捷键改语速 -> 两边同步
        app._cache_rate_scale.set(200)
        root.update()
        app._change_rate(20)
        root.update()
        check("快捷键改为 220 → 两边滑块与缓存参数行同步 1.10×",
              int(app.settings["tts_rate"]) == 220 and int(app.tts._rate) == 220
              and float(app.rate_scale.get()) == 220.0
              and float(app._cache_rate_scale.get()) == 220.0
              and app.rate_label.cget("text") == "1.10×"
              and app._cache_rate_label.cget("text") == "1.10×"
              and "语速 1.10×" in app._cache_params_label.cget("text"),
              (app.settings.get("tts_rate"), app._cache_rate_scale.get(),
               app._cache_rate_label.cget("text"), app._cache_params_label.cget("text")))

        # 外部/程序设置语速（MCP 路径）走统一显示同步
        app.settings["tts_rate"] = 250
        app.rate_var.set(250)
        app._apply_rate_display(250)
        root.update()
        check("程序设置 250 → 缓存窗口标签/参数行同步 1.25×",
              float(app._cache_rate_scale.get()) == 250.0
              and app._cache_rate_label.cget("text") == "1.25×"
              and "语速 1.25×" in app._cache_params_label.cget("text"),
              (app._cache_rate_scale.get(), app._cache_rate_label.cget("text"),
               app._cache_params_label.cget("text")))

        # 松手落盘（临时数据无缓存，不弹提示）
        app._cache_rate_scale.set(280)
        root.update()
        orig_has = app._has_any_book_cache
        app._has_any_book_cache = lambda: False
        try:
            app._on_rate_release(None)
        finally:
            app._has_any_book_cache = orig_has
        check("松手落盘 tts_rate=280",
              int(app.storage.get_setting("tts_rate", 0)) == 280,
              app.storage.get_setting("tts_rate", 0))

        # 关闭再打开：新窗口滑块与标签沿用当前语速
        dlg.destroy()
        root.update()
        app.rate_scale.set(350)
        root.update()
        app._open_cache_dialog()
        root.update()
        check("重开缓存窗口同步当前 350（1.75×）",
              float(app._cache_rate_scale.get()) == 350.0
              and app._cache_rate_label.cget("text") == "1.75×"
              and "语速 1.75×" in app._cache_params_label.cget("text"),
              (app._cache_rate_scale.get(), app._cache_rate_label.cget("text"),
               app._cache_params_label.cget("text")))

        # 停顿变化也刷新参数行（同一行参数保持实时）
        app._on_gap_change(0.3)
        root.update()
        check("停顿改为 0.3s → 参数行同步刷新",
              "停顿 0.3s" in app._cache_params_label.cget("text"),
              app._cache_params_label.cget("text"))
    finally:
        try:
            root.destroy()
        except Exception:
            pass
finally:
    try:
        import shutil
        shutil.rmtree(tmp)
    except Exception:
        pass

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)
