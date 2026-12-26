# -*- coding: utf-8 -*-
"""朗读纠音规则层：显示原文不动，只生成送去 TTS 的朗读文本与偏移映射。

词典优先级：仅本句 > 当前书 > 全局；同一位置优先匹配更长的原文。
映射表 mapping[i] 表示朗读文本第 i 个字符对应纯净原文句子的下标，
供逐词高亮把 Edge 的 WordBoundary 下标映射回阅读区显示文本。
"""
import hashlib
import json


class SpeechResult:
    """一次纠音应用结果：speech=送 TTS 的文本，mapping=朗读下标→原句下标。"""

    __slots__ = ("speech", "mapping", "changed")

    def __init__(self, speech, mapping, changed):
        self.speech = speech
        self.mapping = mapping
        self.changed = changed

    def __repr__(self):  # pragma: no cover
        return "SpeechResult(%r, len(map)=%d, changed=%s)" % (
            self.speech, len(self.mapping), self.changed)


def normalize_rules(entries):
    """把词典条目规范成 [{"from": 原文, "to": 朗读文本}]，去空、去重（后者覆盖前者）。"""
    out = []
    index = {}
    for item in entries or []:
        if isinstance(item, dict):
            frm = item.get("from")
            to = item.get("to")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            frm, to = item[0], item[1]
        else:
            continue
        frm = str(frm or "").strip()
        to = str(to or "").strip()
        if not frm or not to:
            continue
        if frm in index:
            out[index[frm]] = {"from": frm, "to": to}
        else:
            index[frm] = len(out)
            out.append({"from": frm, "to": to})
    return out


def normalize_sentence_rules(entries):
    """按句规则：[{"ci": 章, "off": 句首原文偏移, "source": 原句, "rules": [...]}]。"""
    out = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        try:
            ci = int(item.get("ci", -1))
            off = int(item.get("off", -1))
        except (TypeError, ValueError):
            continue
        source = str(item.get("source") or "")
        rules = normalize_rules(item.get("rules") or [])
        if ci < 0 or off < 0 or not source or not rules:
            continue
        out.append({"ci": ci, "off": off, "source": source, "rules": rules})
    return out


def add_rule(entries, frm, to):
    """新增或覆盖一条同原文词条，返回新列表。"""
    rules = normalize_rules(entries)
    frm = str(frm or "").strip()
    to = str(to or "").strip()
    if not frm or not to:
        return rules
    for r in rules:
        if r["from"] == frm:
            r["to"] = to
            return rules
    rules.append({"from": frm, "to": to})
    return rules


def remove_rule(entries, frm):
    return [r for r in normalize_rules(entries) if r["from"] != str(frm or "").strip()]


def upsert_sentence_rule(entries, ci, off, source, frm, to):
    """给某一句话加/改一条纠音规则，返回新的按句规则列表。"""
    out = normalize_sentence_rules(entries)
    ci, off = int(ci), int(off)
    source = str(source or "")
    frm = str(frm or "").strip()
    to = str(to or "").strip()
    if ci < 0 or off < 0 or not source or not frm or not to:
        return out
    for entry in out:
        if int(entry["ci"]) == ci and int(entry["off"]) == off and entry["source"] == source:
            entry["rules"] = add_rule(entry["rules"], frm, to)
            return out
    out.append({"ci": ci, "off": off, "source": source,
                "rules": [{"from": frm, "to": to}]})
    return out


def remove_sentence_rule(entries, ci, off, source, frm=None):
    """删除某句的一条规则；frm 为空则删除整句全部规则。"""
    out = []
    for entry in normalize_sentence_rules(entries):
        same = (int(entry["ci"]) == int(ci) and int(entry["off"]) == int(off)
                and entry["source"] == str(source or ""))
        if same:
            if frm is None:
                continue
            entry["rules"] = remove_rule(entry["rules"], frm)
            if not entry["rules"]:
                continue
        out.append(entry)
    return out


class PronunciationRules:
    """给定全局/本书/按句规则，按句生成朗读文本及映射。"""

    def __init__(self, global_rules=None, book_rules=None, sentence_rules=None):
        self.global_rules = normalize_rules(global_rules)
        self.book_rules = normalize_rules(book_rules)
        self.sentence_rules = normalize_sentence_rules(sentence_rules)
        self._sentence_map = {}
        for entry in self.sentence_rules:
            key = (int(entry["ci"]), int(entry["off"]), entry["source"])
            self._sentence_map.setdefault(key, []).extend(entry["rules"])
        self.has_rules = bool(self.global_rules or self.book_rules or self.sentence_rules)

    def rules_for(self, ci=None, off=None, source=""):
        """组装当前句适用的规则列表：按句 > 本书 > 全局，同原文只留最高优先级。"""
        combined = []
        seen = set()
        layers = []
        if ci is not None and off is not None:
            layers.append(self._sentence_map.get((int(ci), int(off), str(source or "")), []))
        layers.append(self.book_rules)
        layers.append(self.global_rules)
        for layer in layers:
            for rule in layer:
                if rule["from"] in seen:
                    continue
                seen.add(rule["from"])
                combined.append(rule)
        # 同位置最长匹配优先；长度相同保持 按句 > 本书 > 全局 的先后顺序
        combined.sort(key=lambda r: -len(r["from"]))
        return combined

    def apply(self, text, ci=None, off=None):
        """把 rules 应用到一句纯净原文，返回 SpeechResult。"""
        text = str(text or "")
        if not self.has_rules or not text:
            return SpeechResult(text, tuple(range(len(text))), False)
        rules = self.rules_for(ci, off, text)
        if not rules:
            return SpeechResult(text, tuple(range(len(text))), False)
        out = []
        mapping = []
        i = 0
        n = len(text)
        while i < n:
            matched = None
            for rule in rules:
                frm = rule["from"]
                if frm and text.startswith(frm, i):
                    matched = rule
                    break
            if matched is None:
                out.append(text[i])
                mapping.append(i)
                i += 1
                continue
            frm, to = matched["from"], matched["to"]
            fl, tl = len(frm), len(to)
            out.append(to)
            if tl == fl:
                mapping.extend(i + j for j in range(tl))
            elif tl == 1:
                mapping.append(i)
            else:
                mapping.extend(i + min(fl - 1, (j * fl) // tl) for j in range(tl))
            i += fl
        speech = "".join(out)
        return SpeechResult(speech, tuple(mapping), speech != text)


def rules_version(global_rules=None, book_rules=None, sentence_rules=None):
    """当前生效纠音规则的短哈希；没有规则返回空串（保持旧缓存目录不变）。"""
    g = normalize_rules(global_rules)
    b = normalize_rules(book_rules)
    s = normalize_sentence_rules(sentence_rules)
    if not (g or b or s):
        return ""
    payload = json.dumps({"g": g, "b": b, "s": s}, ensure_ascii=False,
                         sort_keys=True, separators=(",", ":"))
    return hashlib.md5(payload.encode("utf-8")).hexdigest()[:8]


def speech_display_map(speech_map, clean_text, display_window):
    """把「朗读文本下标→原句下标」合成为「朗读下标→显示窗口下标」。

    逐词高亮读到的词下标来自 TTS 的朗读文本，需经此映射落回阅读区显示文字。
    没有纠音映射时退回原来的 align_to_display（清洗文本→显示窗口）。
    """
    from .speech_word import align_to_display
    base = align_to_display(clean_text or "", display_window or "")
    if not speech_map:
        return base
    out = []
    for idx in speech_map:
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            idx = -1
        out.append(base[idx] if 0 <= idx < len(base) else -1)
    return out