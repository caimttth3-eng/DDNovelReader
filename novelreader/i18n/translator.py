# -*- coding: utf-8 -*-
"""翻译器组件：只保存当前语言与按需加载的语言表，不依赖界面层。"""
from . import locales

SUPPORTED_LANGUAGES = ("zh", "zh_tw", "en", "ja", "ko")
DEFAULT_LANGUAGE = "zh"


class Translator:
    """可复用的翻译组件。

    用法：
        tr = Translator("en")
        tr.translate("关于")  # -> "About"

    对未知语言（包括旧代码里的 "zh_cn"）统一回退到简体中文原文。
    """

    def __init__(self, lang=DEFAULT_LANGUAGE):
        self._lang = DEFAULT_LANGUAGE
        self._messages = None
        self.set_lang(lang)

    @property
    def lang(self):
        return self._lang

    def set_lang(self, lang):
        new_lang = lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
        if new_lang != self._lang:
            self._messages = None
        self._lang = new_lang
        return self._lang

    def _table(self):
        if self._lang == DEFAULT_LANGUAGE:
            return {}
        if self._messages is None:
            self._messages = locales.load_messages(self._lang)
        return self._messages

    def translate(self, text):
        """按当前语言返回译文；未收录或简体中文模式返回原文。"""
        if self._lang == DEFAULT_LANGUAGE:
            return text
        return self._table().get(text, text)