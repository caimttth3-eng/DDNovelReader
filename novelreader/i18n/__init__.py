# -*- coding: utf-8 -*-
"""国际化组件入口。

对外保持原有 API：T(text) / set_lang(lang) / get_lang() / detect_system_lang()。
内部按语言拆分到 locales/*.py，由 Translator 按当前语言懒加载。
"""
from . import locales as _locales
from .translator import Translator, SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE

_translator = Translator()
_LANG = _translator.lang  # 兼容旧代码读取模块级当前语言


def set_lang(lang):
    global _LANG
    _LANG = _translator.set_lang(lang)
    return _LANG


def get_lang():
    return _translator.lang


def T(text):
    """按当前语言返回译文；未收录或简体中文模式返回原文。"""
    return _translator.translate(text)


def detect_system_lang():
    """检测系统默认界面语言，返回 zh / zh_tw / en / ja / ko；其他系统默认用英语。
    zh=简体中文（大陆/新加坡），zh_tw=繁体中文（台湾/香港/澳门）。"""
    import os as _os
    code = None
    try:
        if _os.name == "nt":
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            prim = lid & 0x3FF
            sub = (lid >> 10) & 0x3F
            if prim == 4:          # 中文：子语言区分简繁（1=台湾 3=香港 5=澳门 → 繁体；2=大陆 4=新加坡 → 简体）
                code = "zh_tw" if sub in (1, 3, 5) else "zh"
            elif prim == 9:
                code = "en"
            elif prim == 17:
                code = "ja"
            elif prim == 18:
                code = "ko"
            else:
                code = "en"
        else:
            import locale
            loc = (locale.getdefaultlocale() or (None, None))[0] or ""
            loc = loc.lower()
            base = loc.split(".", 1)[0].split("@", 1)[0]   # 去掉编码/修饰符后缀：zh_TW.UTF-8 → zh_tw
            if base.startswith("zh"):
                if "_hant" in base or base.endswith(("tw", "hk", "mo")):
                    code = "zh_tw"
                else:
                    code = "zh"
            elif base.startswith("ja"):
                code = "ja"
            elif base.startswith("ko"):
                code = "ko"
            else:
                code = "en"
    except Exception:
        code = "en"
    return code if code in SUPPORTED_LANGUAGES else "en"


# 兼容旧模块级的 _ZH_TW / _EN / _JA / _KO（懒加载，不增加启动开销）
_COMPAT_TABLES = {
    "_ZH_TW": "zh_tw",
    "_EN": "en",
    "_JA": "ja",
    "_KO": "ko",
}


def __getattr__(name):
    lang = _COMPAT_TABLES.get(name)
    if lang is not None:
        return _locales.load_messages(lang)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))