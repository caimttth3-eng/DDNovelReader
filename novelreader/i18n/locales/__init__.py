# -*- coding: utf-8 -*-
"""内置语言包注册表：按语言代码懒加载对应模块，避免启动时一次载入全部翻译表。"""
import importlib

# 语言代码 -> 语言包模块名（相对本包）。简体中文是原文，不需要翻译表。
_LOCALE_MODULES = {
    "zh_tw": "zh_tw",
    "en": "en",
    "ja": "ja",
    "ko": "ko",
}

_cache = {}


def available_codes():
    """返回内置翻译语言代码（不含原文简体中文）。"""
    return tuple(_LOCALE_MODULES)


def load_messages(lang):
    """按语言代码加载 MESSAGES 字典；同一语言只解析一次，后续复用缓存。"""
    if lang == "zh":
        return {}
    module_name = _LOCALE_MODULES.get(lang)
    if module_name is None:
        raise KeyError("unknown locale: %r" % (lang,))
    if lang not in _cache:
        module = importlib.import_module("." + module_name, __name__)
        table = getattr(module, "MESSAGES", None)
        if not isinstance(table, dict):
            raise TypeError("locale %s has no MESSAGES dict" % lang)
        _cache[lang] = table
    return _cache[lang]