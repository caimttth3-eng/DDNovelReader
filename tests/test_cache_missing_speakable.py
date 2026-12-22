# -*- coding: utf-8 -*-
"""回归：验证补全不应把无法合成的纯标点/假名句算作缺失。"""
import os
import sys
import tempfile

from novelreader.book_loader import BookContent, Chapter
from novelreader.tts_engine import (
    WholeBookCacher, SpeechController, split_sentences,
    _has_speakable_chars, _tts_task_speakable,
)

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name + ((" | " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


# 1) 切句过滤：纯标点/符号/颜文字句不再产出
out = split_sentences("“？”\n。\n/(⊙⊙;）\n【)】\n他说：“你好。”\n“おはよう！”\n下一句。")
check("纯标点句被切句过滤", "“？”" not in out and "。" not in out and "/(⊙⊙;）" not in out, str(out))
check("正常句子与带引号句子保留", "他说：“你好。”" in out and "下一句。" in out, str(out))
check("日文假名句在切句层保留（交由音色过滤）", "“おはよう！”" in out, str(out))

# 2) 可朗读判断
check("纯标点无可朗读字符", _has_speakable_chars("“？”") is False)
check("私用区字符不算可朗读", _has_speakable_chars("\ue5e5\ue5e5。") is False)
check("中文音色过滤假名句", _tts_task_speakable("ここはどこだ！", "zh-CN-XiaoxiaoNeural") is False)
check("日文音色保留假名句", _tts_task_speakable("ここはどこだ！", "ja-JP-NanamiNeural") is True)
check("中文音色保留中文/英文/数字", _tts_task_speakable("你好。", "zh-CN-XiaoxiaoNeural") and
      _tts_task_speakable("Hello world.", "zh-CN-XiaoxiaoNeural") and
      _tts_task_speakable("12345", "zh-CN-XiaoxiaoNeural"))

# 3) _next_chunk 跳过纯标点，不把空句交给朗读
text, nxt, start = SpeechController._next_chunk("“？”这是第一句。", 0)
check("_next_chunk 跳过前置纯标点", text == "这是第一句。" and start == 3, (text, nxt, start))

# 4) 整本任务构建与验证任务一致：纯标点句不入任务列表
book = BookContent("测试", "", "txt", [Chapter("第1章", "“？”\n。\n这是第一句。\n/(⊙⊙;）\n第二句！")])
with tempfile.TemporaryDirectory() as td:
    c = WholeBookCacher(book, "bid", td, "zh-CN-XiaoxiaoNeural", 200)
    c._build_ready.wait(timeout=5)
    check("整本缓存任务只含可朗读句", [t[2] for t in c._tasks] == ["这是第一句。", "第二句！"], str(c._tasks))

print("\n==== %d FAIL ====" % len(FAIL))
for f in FAIL:
    print(f)
sys.exit(1 if FAIL else 0)