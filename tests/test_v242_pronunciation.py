# -*- coding: utf-8 -*-
"""v2.4.2 朗读纠音回归：规则优先级、映射、缓存版本隔离、整本缓存命中。"""
import os
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name +
          ((" | " + str(detail)) if detail != "" and not cond else ""))
    if not cond:
        FAIL.append(name)


class DummyChapter:
    def __init__(self, title, content):
        self.title = title
        self.content = content

    def tts_content(self):
        from novelreader.textproc import preprocess_for_tts
        return preprocess_for_tts(self.content)


class DummyBook:
    def __init__(self, title, chapters):
        self.title = title
        self.chapters = chapters


def main():
    from novelreader.pronunciation import (
        PronunciationRules, add_rule, normalize_rules, normalize_sentence_rules,
        remove_rule, remove_sentence_rule, rules_version, speech_display_map,
        upsert_sentence_rule)
    from novelreader.storage import DEFAULT_SETTINGS

    print("[1] 规则归一化与编辑")
    check("默认设置含全局纠音词典", "tts_pron_dict" in DEFAULT_SETTINGS)
    r = normalize_rules([{"from": " 重庆 ", "to": " 崇庆 "}, {"from": "", "to": "x"},
                         {"from": "重庆", "to": "重 庆"}])
    check("去空并以后者覆盖同词条", r == [{"from": "重庆", "to": "重 庆"}], r)
    r = add_rule(r, "长", "常")
    check("add_rule 新增", len(r) == 2 and r[-1] == {"from": "长", "to": "常"}, r)
    r = remove_rule(r, "重庆")
    check("remove_rule 删除", r == [{"from": "长", "to": "常"}], r)
    s = upsert_sentence_rule([], 0, 5, "我在重庆长大。", "重庆", "崇庆")
    s = upsert_sentence_rule(s, 0, 5, "我在重庆长大。", "长大", "掌大")
    check("按句规则同一句合并", len(s) == 1 and len(s[0]["rules"]) == 2, s)
    s = remove_sentence_rule(s, 0, 5, "我在重庆长大。", "重庆")
    check("按句规则单删", len(s) == 1 and s[0]["rules"] == [{"from": "长大", "to": "掌大"}], s)
    s = remove_sentence_rule(s, 0, 5, "我在重庆长大。")
    check("按句规则整句删除", s == [], s)

    print("[2] 优先级、最长匹配与映射")
    rules = PronunciationRules(
        [{"from": "重庆", "to": "崇庆"}, {"from": "长", "to": "常"}],
        [{"from": "重庆", "to": "崇庆市"}],
        [{"ci": 0, "off": 5, "source": "我在重庆长大。",
          "rules": [{"from": "长大", "to": "掌大"}]}],
    )
    res = rules.apply("我在重庆长大。", 0, 5)
    check("按句>本书>全局", res.speech == "我在崇庆市掌大。", res.speech)
    check("标记为已改音", res.changed is True)
    check("映射长度=朗读文本长度", len(res.mapping) == len(res.speech),
          (len(res.mapping), len(res.speech)))
    # 普通位置是 1:1，变长替换落在原词范围
    check("映射保序", list(res.mapping) == sorted(res.mapping), res.mapping)
    same = rules.apply("我在重庆长大。", 0, 999)
    check("不同句偏移不命中按句规则", same.speech == "我在崇庆市常大。", same.speech)
    plain = rules.apply("今天天气不错。", 0, 0)
    check("无规则句 changed=False", plain.changed is False and plain.speech == "今天天气不错。")
    empty = PronunciationRules()
    base = empty.apply("我在重庆长大。", 0, 0)
    check("空规则保持原文", base.speech == "我在重庆长大。" and base.changed is False)
    longest = PronunciationRules([{"from": "重庆", "to": "崇庆"},
                                  {"from": "重庆长", "to": "崇庆常"}])
    check("同位置最长原文优先", longest.apply("重庆长江", 0, 0).speech == "崇庆常江",
          longest.apply("重庆长江", 0, 0).speech)

    print("[3] 版本号与显示映射")
    v0 = rules_version([], [], [])
    v1 = rules_version([{"from": "重庆", "to": "崇庆"}])
    v2 = rules_version([{"from": "重庆", "to": "重 庆"}])
    check("无规则版本为空", v0 == "")
    check("有规则版本非空且稳定", bool(v1) and v1 == rules_version(
        [{"from": "重庆", "to": "崇庆"}]))
    check("改规则版本变化", v1 != v2, (v1, v2))
    disp = speech_display_map(res.mapping, "我在重庆长大。", "我在重庆长大。")
    check("显示映射与朗读文本等长", len(disp) == len(res.speech), (disp, res.speech))
    check("句首映射不越界", all(0 <= x < 11 for x in disp), disp)

    print("[4] SpeechController provider 与语音目录版本")
    from novelreader.tts_engine import (
        SpeechController, WholeBookCacher, _voice_cache_dir)
    ctl = SpeechController()
    ctl.set_book_id("b1")
    ctl.set_pronunciation_provider(lambda bid: (
        [{"from": "重庆", "to": "崇庆"}] if bid == "b1" else [], [], []))
    _ctx, ver = ctl._pron_context()
    check("provider 被调用并生成版本", ver == rules_version([{"from": "重庆", "to": "崇庆"}]),
          ver)
    check("有规则语音目录带 ~p 版本",
          ctl._voice_dir_for("zh-CN-XiaoxiaoNeural", False)
          == "zh-CN-XiaoxiaoNeural~p" + ver,
          ctl._voice_dir_for("zh-CN-XiaoxiaoNeural", False))
    ctl.invalidate_pronunciation("b1")
    ctl.set_pronunciation_provider(lambda bid: ([], [], []))
    check("无规则沿用旧语音目录",
          ctl._voice_dir_for("zh-CN-XiaoxiaoNeural", False) == "zh-CN-XiaoxiaoNeural")
    check("_voice_cache_dir 无版本不变",
          _voice_cache_dir("zh-CN-XiaoxiaoNeural", False, "") == "zh-CN-XiaoxiaoNeural")

    # 当前书朗读期间若另一本书的整本缓存改写了 _book_id，朗读仍按 _play_book_id 取规则
    ctl.set_book_id("b1")
    ctl._play_book_id = "b1"
    ctl.set_pronunciation_provider(lambda bid: (
        [{"from": "重庆", "to": "崇庆"}] if bid == "b1" else [{"from": "重庆", "to": "重 庆"}],
        [], []))
    ctl._book_id = "b2"
    seen = []
    ctl._edge_synthesize = lambda text: (seen.append(text) or (None, []))
    ctl._synth_for_book(ctl._play_book_id, "我在重庆长大", 0, 0)
    check("多书缓存改写 _book_id 后预取仍按当前书纠音", seen == ["我在崇庆长大"], seen)
    check("当前书规则不受另一书缓存影响",
          ctl._pron_context()[0].apply("我在重庆长大", 0, 0).speech == "我在崇庆长大",
          ctl._pron_context()[0].apply("我在重庆长大", 0, 0).speech)

    print("[5] 整本缓存按纠音朗读并写入版本目录")
    import novelreader.tts_engine as te
    tmp = tempfile.mkdtemp(prefix="ddnr_pron_")
    old_synth = te.synth_audio
    seen_texts = []

    def fake_synth(text, voice, rate):
        seen_texts.append(text)
        return b"ID3" + b"\x00" * 240, []

    te.synth_audio = fake_synth
    try:
        book = DummyBook("测试书", [DummyChapter("一", "我在重庆长大。")])
        pr = PronunciationRules([{"from": "重庆", "to": "崇庆"}])
        pv = rules_version([{"from": "重庆", "to": "崇庆"}])
        cacher = WholeBookCacher(
            book, "bid1", tmp, "zh-CN-XiaoxiaoNeural", 200,
            cache_key="ck1", pron_rules=pr, pron_version=pv,
            workers=1,
        )
        cacher.start()
        deadline = time.time() + 10
        while time.time() < deadline:
            if cacher.status().get("state") in ("done", "failed", "cancelled"):
                break
            time.sleep(0.05)
        st = cacher.status()
        check("整本缓存完成", st.get("state") == "done", st)
        mtime = os.path.getmtime(te.__file__)  # no-op, keep module ref used
        expect_speech = pr.apply("我在重庆长大。", 0, 0).speech
        check("送 TTS 的是纠音后的文本", seen_texts == [expect_speech],
              (seen_texts, expect_speech))
        want_dir = os.path.join(tmp, "ck1", "zh-CN-XiaoxiaoNeural~p" + pv, "0")
        check("文件写入 ~p 版本目录", os.path.isdir(want_dir), want_dir)
        mp3s = [f for f in os.listdir(want_dir) if f.endswith(".mp3")] if os.path.isdir(want_dir) else []
        check("版本目录内有 mp3", bool(mp3s), mp3s)
        old_dir = os.path.join(tmp, "ck1", "zh-CN-XiaoxiaoNeural", "0")
        check("无版本旧目录不混入新缓存", not os.path.isdir(old_dir), old_dir)
    finally:
        te.synth_audio = old_synth
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAIL:
        print("FAILED %d: %s" % (len(FAIL), ", ".join(FAIL)))
        raise SystemExit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()