# -*- coding: utf-8 -*-
"""窗口记忆（主窗口 + 桌面模式）与「恢复默认位置」的单元 / GUI 集成测试。

覆盖三件事：
1. winpos.parse / fit 的矫正规则（1x1 占位、尺寸下限、屏幕外拉回）；
2. 桌面模式窗口「设尺寸 → 保存 → 关闭 → 重建」后几何一致，
   且从未映射的 1x1 不会被写回设置（用户反馈「每次都要重调」的根因）；
3. 关掉「记住窗口大小」后，重启一律回默认值。
"""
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
TMP = tempfile.mkdtemp(prefix="novel_window_mem_test_")
os.environ["DOUBAO_NOVEL_DATA"] = TMP

import tkinter as tk

from novelreader import winpos
from novelreader.lyric_ui import DEF_GEO, MIN_H, MIN_W, LyricWindow

FAIL = []


def check(name, cond, detail=""):
    if cond:
        print(f"  [PASS] {name}")
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}  {detail}")


class _Storage:
    """替代真实 Storage：只在内存里记值，不落盘（接口与 Storage 一致）。"""

    def __init__(self, settings):
        self._settings = settings

    def set_setting(self, key, value):
        self._settings[key] = value

    def settings(self):
        return self._settings

    def save(self):
        pass


class _Host:
    """LyricWindow 需要的最小宿主接口。"""

    def __init__(self, root, settings):
        self.root = root
        self.settings = settings
        self.storage = _Storage(settings)
        self.book = None
        self.chapter_idx = 0
        self.char_offset = 0
        self.status = []
        self.tts = type("T", (), {"is_playing": lambda self: False,
                                  "is_paused": lambda self: False,
                                  "set_volume": lambda self, v: None})()

    def _flash_status(self, msg):
        self.status.append(msg)

    def _change_volume(self, delta):
        pass

    def _add_bookmark_text(self, text):
        pass

    def _tts_toggle(self):
        pass


def test_parse():
    print("[1] winpos.parse")
    check("正常串解析", winpos.parse("1280x720+100+50") == (1280, 720, 100, 50))
    check("负坐标解析", winpos.parse("900x300-40-20") == (900, 300, -40, -20))
    check("1x1 视为无效", winpos.parse("1x1+400+250") is None)
    check("0x0 视为无效", winpos.parse("0x0+0+0") is None)
    check("空串无效", winpos.parse("") is None)
    check("乱码无效", winpos.parse("abc") is None)
    check("None 无效", winpos.parse(None) is None)


def test_fit():
    print("[2] winpos.fit")
    sw, sh = 1920, 1080
    b = (0, 0, sw, sh)          # 单屏边界（显式传入，不受本机虚拟桌面分辨率影响）
    check("合法且在屏内原样保留",
          winpos.fit("1200x700+300+200", 800, 500, sw, sh, bounds=b) == "1200x700+300+200")
    check("尺寸小于下限抬到下限",
          winpos.fit("300x100+300+200", 800, 500, sw, sh, bounds=b) == "800x500+300+200")
    check("1x1 走 fallback",
          winpos.fit("1x1+400+250", 800, 500, sw, sh, "DEF", bounds=b) == "DEF")
    check("完全跑到右侧屏外被拉回",
          winpos.fit("1200x700+5000+200", 800, 500, sw, sh, bounds=b) == "1200x700+1760+200")
    check("跑到左侧屏外被拉回",
          winpos.fit("1200x700-1500+200", 800, 500, sw, sh, bounds=b) == "1200x700+0+200")
    check("y 为负被拉回 0",
          winpos.fit("1200x700+300-500", 800, 500, sw, sh, bounds=b) == "1200x700+300+0")
    check("y 超出底部被收回",
          winpos.fit("1200x700+300+5000", 800, 500, sw, sh, bounds=b) == "1200x700+300+960")
    check("超大尺寸压到屏幕内",
          winpos.fit("5000x4000+0+0", 800, 500, sw, sh, bounds=b) == "1920x1080+0+0")
    # 多屏：副屏负坐标与跨屏中间位置都不得被拉回主屏
    multi = (-1920, 0, 3840, 1080)
    check("副屏负坐标原样保留",
          winpos.fit("1000x200+-1500+300", 1000, 200, sw, sh, bounds=multi) == "1000x200+-1500+300")
    check("跨屏中间位置原样保留",
          winpos.fit("1000x200+1500+300", 1000, 200, sw, sh, bounds=multi) == "1000x200+1500+300")
    check("屏幕尺寸不可信时只矫正尺寸",
          winpos.fit("300x100+300+200", 800, 500, 0, 0) == "800x500+300+200")


def test_lyric_memory(root):
    print("[3] 桌面模式窗口记忆")
    settings = {"remember_windows": True, "lyric_geometry": ""}
    host = _Host(root, settings)

    w1 = LyricWindow(root, host)
    root.update()
    w1.win.geometry("1100x260+120+300")
    root.update()
    w1._save_all()
    saved = settings.get("lyric_geometry", "")
    check("保存下的几何是设定的值", saved == "1100x260+120+300", f"实际 {saved!r}")
    w1.close()
    root.update()

    w2 = LyricWindow(root, host)
    root.update()
    geo2 = w2.win.geometry()
    check("重建后还原上次的尺寸/位置", geo2 == "1100x260+120+300", f"实际 {geo2!r}")
    w2.close()
    root.update()

    # 关键回归：未映射时的 1x1 不能被写回设置
    settings["lyric_geometry"] = "1x1+400+250"
    w3 = LyricWindow(root, host)
    root.update()
    geo3 = w3.win.geometry()
    check("1x1 不被还原成 1 像素窗口", geo3 != "1x1+400+250", f"实际 {geo3!r}")
    w, h = winpos.parse(geo3)[:2]
    check("1x1 时回落到默认尺寸", (w, h) == (MIN_W, MIN_H), f"实际 {geo3!r}")
    check("1x1 不被写回设置",
          winpos.parse(settings.get("lyric_geometry", "")) is not None
          and settings["lyric_geometry"] != "1x1+400+250",
          f"实际 {settings.get('lyric_geometry')!r}")

    # reset_geometry：一键回默认位置
    w3.reset_geometry()
    root.update()
    check("reset_geometry 回默认几何", w3.win.geometry() == DEF_GEO, f"实际 {w3.win.geometry()!r}")
    check("reset_geometry 写回设置", settings.get("lyric_geometry") == DEF_GEO)
    w3.close()
    root.update()

    # 关掉记忆：即使存了合法值也用默认
    settings["remember_windows"] = False
    settings["lyric_geometry"] = "1100x260+120+300"
    w4 = LyricWindow(root, host)
    root.update()
    check("关闭记忆后回默认几何", w4.win.geometry() == DEF_GEO, f"实际 {w4.win.geometry()!r}")
    w4._save_all()
    check("关闭记忆后不再覆盖已存值",
          settings.get("lyric_geometry") == "1100x260+120+300",
          f"实际 {settings.get('lyric_geometry')!r}")
    w4.close()
    root.update()


def test_main_window(app, root):
    print("[4] 主窗口记忆与「恢复默认位置」")
    s = app.settings
    default_geo = app._default_geometry()

    s["remember_windows"] = True
    s["window_geometry"] = "1100x700+50+40"
    check("启动几何还原已存值", app._startup_geometry() == "1100x700+50+40",
          f"实际 {app._startup_geometry()!r}")

    s["window_geometry"] = "1x1+0+0"
    got = app._startup_geometry()
    check("1x1 走默认几何", got == default_geo, f"实际 {got!r}")

    s["window_geometry"] = "1100x700+99999+99999"
    got = app._startup_geometry()
    p = winpos.parse(got)
    check("屏幕外坐标被拉回", p is not None and p[2] <= root.winfo_screenwidth() - 100,
          f"实际 {got!r}")

    s["remember_windows"] = False
    s["window_geometry"] = "1100x700+50+40"
    check("关闭记忆后用默认几何", app._startup_geometry() == default_geo,
          f"实际 {app._startup_geometry()!r}")

    # 开启记忆 + 改尺寸 → 关闭时保存
    s["remember_windows"] = True
    root.geometry("1000x640+30+30")
    root.update()
    app._remember_main_geometry()
    check("关闭时保存主窗口几何", s.get("window_geometry") == "1000x640+30+30",
          f"实际 {s.get('window_geometry')!r}")
    check("关闭时写入 storage",
          app.storage.get_setting("window_geometry") == "1000x640+30+30",
          f"实际 {app.storage.get_setting('window_geometry')!r}")
    check("非最大化时 zoomed 为 False", s.get("window_zoomed") is False,
          f"实际 {s.get('window_zoomed')!r}")

    # 托盘「恢复默认位置」
    root.geometry("640x480+1600+900")
    root.update()
    app.restore_default_windows()
    root.update()
    got = winpos.parse(root.geometry())
    exp = winpos.parse(default_geo)
    check("恢复默认位置后尺寸正确", got is not None and got[:2] == exp[:2],
          f"实际 {root.geometry()!r} 期望 {default_geo!r}")
    check("恢复默认位置后写回设置", s.get("window_geometry") == default_geo,
          f"实际 {s.get('window_geometry')!r}")
    check("恢复默认位置清掉最大化标记", s.get("window_zoomed") is False)

    # 设置面板开关
    s["remember_windows"] = True
    app._toggle_remember_windows()
    check("开关切到关", s.get("remember_windows") is False)
    check("开关切到关已落盘", app.storage.get_setting("remember_windows") is False)
    check("关闭后提示文案", any("关闭窗口记忆" in x for x in [app.tts_status_label.cget("text")]),
          f"实际 {app.tts_status_label.cget('text')!r}")
    app._toggle_remember_windows()
    check("开关再切回开", s.get("remember_windows") is True)
    check("切回开时立刻记录当前尺寸",
          winpos.parse(s.get("window_geometry", "")) is not None,
          f"实际 {s.get('window_geometry')!r}")

    # 桌面模式在开着时也跟着复位
    from novelreader.lyric_ui import LyricWindow
    lyr = LyricWindow(root, app)
    root.update()
    lyr.win.geometry("1200x300+700+500")
    root.update()
    app._lyric = lyr
    app.restore_default_windows()
    root.update()
    check("恢复默认位置同时复位桌面模式", lyr.win.geometry() == DEF_GEO,
          f"实际 {lyr.win.geometry()!r}")
    lyr.close()
    app._lyric = None
    root.update()


def test_app_lyric_disk(app, root):
    """真 App + 真 Storage：桌面模式几何必须写进 library.json（用户反馈的回归）。"""
    print("[7] 真实 App：桌面模式几何真落盘")
    from novelreader.storage import Storage

    app.settings["remember_windows"] = True
    app.storage.set_setting("remember_windows", True)
    app._toggle_lyric()          # 走按钮同一条路径
    root.update()
    lyr = getattr(app, "_lyric", None)
    check("桌面模式窗口已创建", lyr is not None and lyr.win.winfo_exists())
    if lyr is not None:
        lyr.win.geometry("1050x240+380+470")
        root.update()
        lyr._save_all()
        check("写入 storage 的是真几何",
              app.storage.get_setting("lyric_geometry") == "1050x240+380+470",
              f"实际 {app.storage.get_setting('lyric_geometry')!r}")
        check("App 设置副本同步",
              app.settings.get("lyric_geometry") == "1050x240+380+470",
              f"实际 {app.settings.get('lyric_geometry')!r}")
        app.storage.save()
        st = Storage(os.path.join(TMP, "library.json"))
        check("重新读盘后 lyric_geometry 还在",
              st.get_setting("lyric_geometry") == "1050x240+380+470",
              f"实际 {st.get_setting('lyric_geometry')!r}")
        app._toggle_lyric()      # 关闭
        root.update()


def test_tray_and_i18n(app, root):
    print("[5] 托盘菜单项与五语言文案")
    from novelreader import i18n
    from novelreader.tray import TrayIcon

    default_geo = app._default_geometry()
    tray = TrayIcon(root, app)
    root.geometry("700x500+1500+800")
    root.update()
    tray._reset_windows()
    root.update()
    check("托盘「恢复默认位置」回调生效",
          winpos.parse(root.geometry())[:2] == winpos.parse(default_geo)[:2],
          f"实际 {root.geometry()!r}")
    check("托盘复位后主窗口可见", root.state() != "withdrawn")

    # 用假 Icon 走一遍 _start_tray：菜单项写错会被 try/except 吞掉，这里能抓出来
    import pystray
    captured = {}

    class _FakeIcon:
        def __init__(self, name, image, title, menu):
            captured["menu"] = menu

        def run(self):
            pass

        def stop(self):
            pass

    _real_icon = pystray.Icon
    pystray.Icon = _FakeIcon
    try:
        tray._start_tray()
    finally:
        pystray.Icon = _real_icon
    menu = captured.get("menu")
    check("托盘菜单可构建", menu is not None)
    check("托盘菜单共四项", len(menu.items) == 4 if menu else False,
          f"实际 {len(menu.items) if menu else 0}")
    labels = [str(getattr(m, "text", "")) for m in menu.items] if menu else []
    check("托盘菜单含「恢复默认窗口位置」", any("恢复默认" in x for x in labels), f"实际 {labels}")
    tray._icon = None
    tray._thread = None

    # 托盘后端不可用时（本会话 pystray 被系统拒绝）不能把窗口藏了找不回
    tray2 = TrayIcon(root, app)
    tray2._start_tray = lambda: None
    root.iconify()
    root.update()
    tray2._poll_state()
    root.update()
    check("托盘不可用时窗口没被收起", root.state() != "withdrawn", f"实际 {root.state()!r}")
    try:
        root.deiconify()
        root.state("normal")
    except Exception:
        pass
    root.update()

    keys = ["恢复默认窗口位置", "记住窗口", "窗口已恢复默认位置"]
    old = i18n._LANG
    try:
        for lang in ("zh_cn", "zh_tw", "en", "ja", "ko"):
            i18n.set_lang(lang)
            missing = [k for k in keys if not i18n.T(k) or i18n.T(k) == k] if lang != "zh_cn" else []
            check(f"{lang} 文案齐全", not missing, f"缺失 {missing}")
        i18n.set_lang("en")
        check("英文托盘文案", i18n.T("恢复默认窗口位置") == "Reset window position",
              i18n.T("恢复默认窗口位置"))
        i18n.set_lang("ja")
        check("日文托盘文案", "初期化" in i18n.T("恢复默认窗口位置"),
              i18n.T("恢复默认窗口位置"))
    finally:
        i18n.set_lang(old)


def test_defaults_and_disk(root):
    """默认值 + 真正落盘（app.settings 只是 storage.settings() 的副本，这层最容易漏）。"""
    print("[6] 默认关闭 + 真落盘")
    from novelreader.storage import DEFAULT_SETTINGS, Storage

    check("remember_windows 默认关", DEFAULT_SETTINGS.get("remember_windows") is False,
          f"实际 {DEFAULT_SETTINGS.get('remember_windows')!r}")
    check("window_zoomed 默认关", DEFAULT_SETTINGS.get("window_zoomed") is False)

    path = os.path.join(TMP, "lib_disk.json")
    if os.path.exists(path):
        os.remove(path)
    st = Storage(path)
    # 复刻 gui.py 的做法：应用层拿的是副本
    settings_copy = dict(st.settings())
    settings_copy["remember_windows"] = True
    st.set_setting("remember_windows", True)
    host = _Host(root, settings_copy)
    host.storage = st

    w = LyricWindow(root, host)
    root.update()
    w.win.geometry("1150x280+520+430")
    root.update()
    w._save_all()
    w.close()
    root.update()

    check("内存副本里有几何", winpos.parse(settings_copy.get("lyric_geometry", "")) is not None,
          f"实际 {settings_copy.get('lyric_geometry')!r}")
    st2 = Storage(path)
    check("重新读盘后 geometry 还在",
          st2.get_setting("lyric_geometry") == "1150x280+520+430",
          f"实际 {st2.get_setting('lyric_geometry')!r}")

    # 重建窗口（用读盘的设置）应还原到同一位置
    settings2 = dict(st2.settings())
    host2 = _Host(root, settings2)
    host2.storage = st2
    w2 = LyricWindow(root, host2)
    root.update()
    check("重启后桌面模式回到上次位置", w2.win.geometry() == "1150x280+520+430",
          f"实际 {w2.win.geometry()!r}")
    w2.close()
    root.update()


def main():
    threading.Thread(target=lambda: (time.sleep(180), os._exit(2)), daemon=True).start()

    test_parse()
    test_fit()

    root = tk.Tk()
    root.geometry("900x620+2100+80")
    try:
        root.attributes("-alpha", 0.05)
    except Exception:
        pass
    root.update()
    try:
        test_lyric_memory(root)
        test_defaults_and_disk(root)
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    # 主窗口：单独一个进程内实例
    from novelreader import lyric_ui as _lyric_mod
    _lyric_mod._icon_cache.clear()   # 前一个 Tk 解释器已销毁，缓存里的 PhotoImage 不可复用
    from novelreader.gui import NovelReaderApp
    root2 = tk.Tk()
    try:
        root2.attributes("-alpha", 0.05)
    except Exception:
        pass
    app = NovelReaderApp(root2)
    root2.update()
    try:
        test_main_window(app, root2)
        test_tray_and_i18n(app, root2)
        test_app_lyric_disk(app, root2)
    finally:
        try:
            app.storage.save()
        except Exception:
            pass
        try:
            root2.destroy()
        except Exception:
            pass

    print()
    if FAIL:
        print(f"FAILED {len(FAIL)}: {FAIL}")
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
