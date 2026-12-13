# -*- coding: utf-8 -*-
"""v2.3.5 回归：引号保留 / 句子切分收尾引号 / 章节名朗读 / 章节停顿。

不启动 GUI、不联网：TTS 用假 _speak_sapi 记录调用顺序与时间。
"""
import os
import sys
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from novelreader.textproc import preprocess_for_tts
from novelreader.tts_engine import SpeechController, split_sentences

FAIL = []


def check(name, cond, detail=""):
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else "  " + str(detail)))
    if not cond:
        FAIL.append(name)


class Ch:
    def __init__(self, title, content):
        self.title = title
        self.content = content

    def tts_content(self):
        return self.content, list(range(len(self.content)))


class Book:
    def __init__(self, chs):
        self.chapters = chs


def test_quotes():
    print("[1] 引号保留")
    cases = [
        ("她说：“你好。”", "她说：“你好。”"),
        ("“这是引号。”他说。", "“这是引号。”他说。"),
        ("“……”", "“…”"),
        ("“喂！！”", "“喂！”"),
        ("「双重引号」他说。", "「双重引号」他说。"),
        ("他愣了一下。 ”", "他愣了一下。”"),
    ]
    for raw, want in cases:
        got, _ = preprocess_for_tts(raw)
        check(f"{raw} → {want}", got == want, got)
    check("引号不再被当成连续标点折叠", preprocess_for_tts("“你好。”")[0].count("”") == 1)


def test_split():
    print("[2] 句子切分收尾引号")
    check("切分不拆散右引号",
          split_sentences("他说：“你好。”天亮了。") == ["他说：“你好。”", "天亮了。"],
          split_sentences("他说：“你好。”天亮了。"))
    check("对白后叙述独立成句",
          split_sentences("“别走。”她喊道。") == ["“别走。”", "她喊道。"],
          split_sentences("“别走。”她喊道。"))
    check("多个对白连贯",
          split_sentences("他说：“你好。”天亮了。“别走。”她喊道。")
          == ["他说：“你好。”", "天亮了。", "“别走。”", "她喊道。"])


def test_chapter_flow(read_title=True, announce=True, gap=0.25):
    tts = SpeechController()
    calls = []
    stamps = {}

    def fake(text, gen, fallback=False, start_event=None):
        calls.append(text)
        stamps.setdefault(text, time.time())
        if start_event:
            tts._post(start_event, gen)
        return True

    tts._speak_sapi = fake
    tts._read_title = read_title
    tts._chapter_gap = gap
    tts._sentence_gap = 0.0
    tts._announce_first = announce
    book = Book([Ch("第一章 开端", "甲句。乙句。"), Ch("第二章 转折", "丙句。")])
    token = tts._clock.next()
    with tts._cv:
        tts._book = book
        tts._state = "playing"
        tts._gen = token
    th = threading.Thread(target=tts._run_session, args=(book, 0, 0, token), daemon=True)
    th.start()
    th.join(5.0)
    events = [e["type"] for e in tts.drain()]
    return calls, events, stamps


def test_chapter():
    print("[3] 章节名与章节停顿")
    calls, events, stamps = test_chapter_flow()
    check("首章名朗读", calls and calls[0] == "第一章 开端", calls)
    check("跨章名朗读", "第二章 转折" in calls, calls)
    check("跨章有停顿（>=0.22s）",
          stamps["第二章 转折"] - stamps["乙句。"] >= 0.22,
          round(stamps["第二章 转折"] - stamps["乙句。"], 3))
    check("章名事件两次", events.count("chapter_title") == 2, events)
    check("朗读正常结束", "finished" in events and "stopped" in events, events)

    c2, _, _ = test_chapter_flow(read_title=False)
    check("关闭章节名后不读", c2 == ["甲句。", "乙句。", "丙句。"], c2)

    c3, _, _ = test_chapter_flow(announce=False)
    check("跳句会话不重读首章名", c3[0] == "甲句。", c3)


def main():
    test_quotes()
    test_split()
    test_chapter()
    print()
    if FAIL:
        print("共 %d 项失败: %s" % (len(FAIL), FAIL))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
