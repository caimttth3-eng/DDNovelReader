# -*- coding: utf-8 -*-
"""Legado（阅读）书源规则引擎的 Python 子集。

支持：默认语法（class./tag./id./text./children/@、索引 [n]/[!n]/[a:b]）、
@css:、@xpath:、@json:、顶层 || / && / %% 与 ## 正则替换。
不支持 @js: / <js> / @webview（书源导入时会标为不支持）。
"""
import json
import re
from urllib.parse import urljoin

from lxml import etree, html as lhtml

_ATTR_NAMES = {
    "href", "src", "title", "alt", "value", "content", "id", "class",
    "name", "action", "datetime", "poster", "style", "type", "srcset",
    "data-src", "data-original", "data-url",
}


def parse_html(text):
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = str(text or "")
    if not text.strip():
        text = "<html></html>"
    try:
        return lhtml.document_fromstring(text)
    except Exception:
        try:
            return lhtml.fromstring(text)
        except Exception:
            return lhtml.fromstring("<html></html>")


def _split_top(text, sep):
    """按顶层分隔符切分，忽略 [] () 与引号内部。"""
    out, buf = [], []
    depth = 0
    quote = ""
    i = 0
    n = len(text)
    sl = len(sep)
    while i < n:
        c = text[i]
        if quote:
            buf.append(c)
            if c == quote:
                quote = ""
            i += 1
            continue
        if c in "'\"":
            quote = c
            buf.append(c)
            i += 1
            continue
        if c in "[(":
            depth += 1
        elif c in "])" and depth > 0:
            depth -= 1
        if depth == 0 and text.startswith(sep, i):
            out.append("".join(buf))
            buf = []
            i += sl
            continue
        buf.append(c)
        i += 1
    out.append("".join(buf))
    return out


def _is_attr(seg):
    s = seg.strip()
    if s in ("text", "textNodes", "ownText", "html", "all", "textContent"):
        return True
    if s.startswith("abs:"):
        return True
    if s.startswith("data-") or s.startswith("aria-"):
        return True
    return s in _ATTR_NAMES


def _node_text(node):
    if isinstance(node, etree._Element):
        return "".join(node.itertext()).strip()
    if node is None:
        return ""
    return str(node).strip()


def _inner_html(el):
    try:
        return (el.text or "") + "".join(
            etree.tostring(c, encoding="unicode", method="html") for c in el
        )
    except Exception:
        return ""


def _outer_html(el):
    try:
        return etree.tostring(el, encoding="unicode", method="html").strip()
    except Exception:
        return ""


def _own_text(el):
    return (el.text or "").strip()


def _text_nodes(el):
    return "".join((x or "").strip() for x in el.xpath("./text()")).strip()


def _attr_value(el, attr, base_url=""):
    attr = str(attr or "").strip()
    if attr in ("text", "textContent"):
        return _node_text(el)
    if attr == "ownText":
        return _own_text(el)
    if attr == "textNodes":
        return _text_nodes(el)
    if attr == "html":
        return _inner_html(el).strip()
    if attr == "all":
        return _outer_html(el)
    if attr.startswith("abs:"):
        v = el.get(attr[4:])
        return _resolve(base_url, v) if v else None
    v = el.get(attr)
    return v.strip() if isinstance(v, str) else None


def _resolve(base, href):
    h = str(href or "").strip()
    if not h:
        return ""
    try:
        return urljoin(base or "", h)
    except Exception:
        return h


def _all_elements(root):
    if isinstance(root, etree._Element):
        return [e for e in root.iter() if isinstance(e.tag, str)]
    return []


def _descendants(roots, test=None):
    out, seen = [], set()
    for r in roots:
        for e in _all_elements(r):
            if e is r:
                continue
            if id(e) in seen:
                continue
            if test is None or test(e):
                seen.add(id(e))
                out.append(e)
    return out


def _has_class(el, cls):
    c = el.get("class") or ""
    return bool(cls) and cls in c.split()


# ---------------------------------------------------------------- CSS 子集

_CSS_TOKEN = re.compile(
    r"(?P<tag>^[a-zA-Z][\w-]*|^\*)|#(?P<id>[\w-]+)|\.(?P<cls>[\w-]+)|"
    r"\[(?P<attr>[^\]]+)\]|:(?P<pseudo>[a-zA-Z-]+)(?:\((?P<arg>[^)]*)\))?"
)


def _parse_compound(comp):
    comp = comp.strip()
    tokens = []
    pos = 0
    while pos < len(comp):
        m = _CSS_TOKEN.match(comp, pos)
        if not m:
            # 遇到不支持的字符：按整段落空，避免误匹配
            return None
        tokens.append(m.groupdict())
        pos = m.end()
    return tokens


def _match_compound(el, tokens):
    for t in tokens:
        if t.get("tag"):
            tag = t["tag"].lower()
            if tag != "*" and str(el.tag).lower() != tag:
                return False
        if t.get("id") and el.get("id") != t["id"]:
            return False
        if t.get("cls") and not _has_class(el, t["cls"]):
            return False
        if t.get("attr"):
            a = t["attr"].strip()
            m = re.match(r"([\w:-]+)\s*(?:([*^$~|]?=)\s*['\"]?([^'\"]*)['\"]?)?$", a)
            if not m:
                return False
            name, op, val = m.group(1), m.group(2), m.group(3)
            got = el.get(name)
            if got is None:
                return False
            if op:
                got = str(got)
                val = val or ""
                if op == "=" and got != val:
                    return False
                if op == "*=" and val not in got:
                    return False
                if op == "^=" and not got.startswith(val):
                    return False
                if op == "$=" and not got.endswith(val):
                    return False
                if op == "~=" and val not in got.split():
                    return False
                if op == "|=" and not (got == val or got.startswith(val + "-")):
                    return False
        if t.get("pseudo"):
            p = t["pseudo"].lower()
            arg = (t.get("arg") or "").strip()
            parent = el.getparent()
            siblings = [c for c in parent if isinstance(c.tag, str)] if parent is not None else [el]
            try:
                idx = siblings.index(el) + 1
            except ValueError:
                idx = 0
            if p == "first-child" and idx != 1:
                return False
            if p == "last-child" and idx != len(siblings):
                return False
            if p == "nth-child":
                try:
                    n = int(arg)
                    if idx != n:
                        return False
                except Exception:
                    if arg == "odd" and idx % 2 == 0:
                        return False
                    if arg == "even" and idx % 2 == 1:
                        return False
            if p == "not":
                sub = _parse_compound(arg)
                if sub and _match_compound(el, sub):
                    return False
    return True


def _parse_css_selector(sel):
    """拆成 [(combinator, compound_tokens)]；combinator: ' ' 或 '>'。"""
    sel = sel.strip()
    if not sel:
        return None
    parts = []
    # 把 > 两侧加空格，再按空白切
    norm = re.sub(r"\s*>\s*", " > ", sel)
    raw = norm.split()
    comb = " "
    cur = []
    for tok in raw:
        if tok == ">":
            if cur:
                parts.append((comb, cur))
                cur = []
            comb = ">"
        else:
            if cur:
                # 两个 compound 之间没有显式 >：后代
                parts.append((comb, cur))
                cur = []
                comb = " "
            cur = [tok]
    if cur:
        parts.append((comb, cur))
    out = []
    for i, (c, toks) in enumerate(parts):
        parsed = []
        for t in toks:
            p = _parse_compound(t)
            if p is None:
                return None
            parsed.extend(p)
        if not parsed:
            return None
        out.append((" " if i == 0 else c, parsed))
    return out


def _css_select(root, selector, include_self=False):
    """在 root（Element）下按 CSS 选择器找元素，返回文档顺序去重列表。"""
    if root is None:
        return []
    groups = [g.strip() for g in selector.split(",") if g.strip()]
    all_elems = _all_elements(root)
    if include_self and isinstance(root, etree._Element):
        pass
    out, seen = [], set()

    def descendants(base):
        for e in all_elems:
            # 仅允许 base 自己或其子树内的元素
            got = e
            allowed = False
            while got is not None:
                if got is base:
                    allowed = True
                    break
                got = got.getparent()
            if not allowed:
                continue
            if e is base and not include_self:
                continue
            yield e

    for g in groups:
        steps = _parse_css_selector(g)
        if not steps:
            continue
        first_comb, first_tokens = steps[0]
        # 第一步：从 root 的后代（或自身）筛选
        cand = [e for e in descendants(root) if _match_compound(e, first_tokens)]
        for comb, tokens in steps[1:]:
            nxt = []
            if comb == ">":
                for e in cand:
                    for c in e:
                        if isinstance(c.tag, str) and _match_compound(c, tokens):
                            nxt.append(c)
            else:
                for e in cand:
                    for d in descendants(e):
                        if d is e:
                            continue
                        if _match_compound(d, tokens):
                            nxt.append(d)
            # 保持文档顺序并去重
            order = {id(e): i for i, e in enumerate(all_elems)}
            seen2, uniq = set(), []
            for e in sorted(nxt, key=lambda x: order.get(id(x), 10 ** 9)):
                if id(e) not in seen2:
                    seen2.add(id(e))
                    uniq.append(e)
            cand = uniq
        for e in cand:
            if id(e) not in seen:
                seen.add(id(e))
                out.append(e)
    order = {id(e): i for i, e in enumerate(all_elems)}
    out.sort(key=lambda e: order.get(id(e), 10 ** 9))
    return out


# ---------------------------------------------------------------- 默认语法

def _apply_selector(lst, spec):
    s = str(spec or "").strip()
    if not s:
        return lst
    if s.startswith("!"):
        idxs = set()
        for p in s[1:].split(","):
            try:
                n = int(p.strip())
                idxs.add(len(lst) + n if n < 0 else n)
            except Exception:
                pass
        return [x for i, x in enumerate(lst) if i not in idxs]
    if ":" in s:
        parts = s.split(":")
        try:
            start = int(parts[0].strip()) if parts[0].strip() else 0
        except Exception:
            start = 0
        try:
            end = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else None
        except Exception:
            end = None
        if start < 0:
            start = len(lst) + start
        # Legado：[-1:0] 表示从倒数第一个取到末尾
        if end == 0 and "-" in parts[0]:
            end = len(lst)
        if end is not None and end < 0:
            end = len(lst) + end
        if end is None:
            end = len(lst)
        start = max(0, min(start, len(lst)))
        end = max(0, min(end, len(lst)))
        return [] if end < start else lst[start:end]
    if "," in s:
        out = []
        for p in s.split(","):
            try:
                n = int(p.strip())
            except Exception:
                continue
            i = len(lst) + n if n < 0 else n
            if 0 <= i < len(lst):
                out.append(lst[i])
        return out
    try:
        n = int(s)
    except Exception:
        return lst
    i = len(lst) + n if n < 0 else n
    return [lst[i]] if 0 <= i < len(lst) else []


def _strip_bracket(raw, selectors):
    raw = raw.strip()
    br = raw.find("[")
    if br >= 0 and raw.endswith("]"):
        selectors.append(raw[br + 1:-1].strip())
        return raw[:br].strip()
    return raw


def _apply_default_segment(current, seg, is_first=False):
    selectors = []
    tokens = [t.strip() for t in seg.split(".")]
    head_raw = _strip_bracket(tokens[0], selectors)
    kinds = {"class", "tag", "id", "text", "children", "tagName"}
    if head_raw in kinds:
        name = _strip_bracket(tokens[1], selectors) if len(tokens) > 1 else ""
        for t in tokens[2:]:
            if not t:
                continue
            br = t.find("[")
            if br >= 0 and t.endswith("]"):
                selectors.append(t[br + 1:-1].strip())
                pre = t[:br].strip()
                if pre:
                    selectors.append(pre)
            else:
                selectors.append(t)
        if head_raw == "class":
            cand = _descendants(current, lambda e: _has_class(e, name))
        elif head_raw in ("tag", "tagName"):
            t = name.lower()
            cand = _descendants(current, lambda e: str(e.tag).lower() == t)
        elif head_raw == "id":
            cand = _descendants(current, lambda e: e.get("id") == name)
        elif head_raw == "text":
            exact = _descendants(current, lambda e: _node_text(e) == name)
            cand = exact if exact else _descendants(current, lambda e: name in _node_text(e))
        elif head_raw == "children":
            cand = []
            for n in current:
                cand.extend([c for c in n if isinstance(c.tag, str)])
        else:
            cand = []
        for s in selectors:
            cand = _apply_selector(cand, s)
        return cand

    # 非关键字：允许 CSS 风格选择器
    css_parts = []
    leading_dot = tokens[0] == "" and len(tokens) > 1
    start_i = 1 if leading_dot else 0
    for i in range(start_i, len(tokens)):
        t = tokens[i].strip()
        if not t:
            continue
        m = re.search(r"!(\d+)$", t)
        if m:
            selectors.append("!" + m.group(1))
            t = t[:m.start()].strip()
        br = t.find("[")
        if br >= 0 and t.endswith("]"):
            selectors.append(t[br + 1:-1].strip())
            t = t[:br].strip()
        if not t:
            continue
        if re.match(r"^!?\d+([:,]\d+)*$", t):
            selectors.append(t)
            continue
        if leading_dot:
            css_parts.append("." + t)
        else:
            css_parts.append(t)
    css = "".join(css_parts)
    if not css:
        return []
    out, seen = [], set()
    for r in current:
        for e in _css_select(r, css):
            if id(e) not in seen:
                seen.add(id(e))
                out.append(e)
    cand = out
    for s in selectors:
        cand = _apply_selector(cand, s)
    return cand


def _eval_dom(root, rule, base_url="", as_list=False):
    if isinstance(root, str):
        root = parse_html(root)
    if root is None:
        return []
    if isinstance(root, lhtml.HtmlElement) and root.getroottree() is not None:
        # lxml document_fromstring 返回 html 元素（无父节点），仍按根处理
        pass
    nodes = [root] if isinstance(root, etree._Element) else []
    if not nodes:
        return []
    segments = [s.strip() for s in rule.split("@") if s.strip()]
    if not segments:
        return []
    attr = None
    for i, seg in enumerate(segments):
        if _is_attr(seg):
            attr = seg
            continue
        nodes = _apply_default_segment(nodes, seg, is_first=(i == 0))
        if not nodes:
            return []
    if attr:
        out = []
        for n in nodes:
            v = _attr_value(n, attr, base_url)
            if v is not None:
                out.append(v)
        return out
    if not as_list:
        return [_node_text(n) for n in nodes]
    return nodes


# ---------------------------------------------------------------- XPath

_XPATH_TAIL = re.compile(r"/(text\(\)|@[\w:-]+|textNodes|ownText|html)$")


def _eval_xpath(root, xpath, base_url="", as_list=False):
    if isinstance(root, str):
        root = parse_html(root)
    if not isinstance(root, etree._Element):
        return []
    xp = xpath.strip()
    if xp.startswith("@xpath:"):
        xp = xp[7:].strip()
    if not xp:
        return []
    attr = None
    m = _XPATH_TAIL.search(xp)
    if m:
        t = m.group(1)
        xp = xp[:m.start()].strip()
        if t == "text()":
            attr = "text"
        elif t.startswith("@"):
            attr = t[1:]
        else:
            attr = t
    # 元素 root 下避免 // 跳出子树：绝对路径 // 改为 .//
    try:
        if xp.startswith("/"):
            is_doc_root = root.getparent() is None
            if not is_doc_root:
                if xp.startswith("//"):
                    xp = "." + xp
                elif xp.startswith("/"):
                    xp = "." + xp
        res = root.xpath(xp)
    except Exception:
        return []
    if not isinstance(res, list):
        res = [res]
    if attr:
        out = []
        for x in res:
            if isinstance(x, etree._Element):
                v = _attr_value(x, attr, base_url)
                if v is not None:
                    out.append(v)
            elif isinstance(x, etree._ElementUnicodeResult) or isinstance(x, str):
                s = str(x).strip()
                if s:
                    out.append(s)
        return out
    if as_list:
        out = []
        for x in res:
            if isinstance(x, etree._Element):
                out.append(x)
            elif x is not None and str(x).strip():
                out.append(str(x).strip())
        return out
    out = []
    for x in res:
        if isinstance(x, etree._Element):
            out.append(_node_text(x))
        elif x is not None:
            s = str(x).strip()
            if s:
                out.append(s)
    return out


# ---------------------------------------------------------------- JSONPath

def _json_root(root):
    if isinstance(root, (dict, list)):
        return root
    if isinstance(root, str):
        try:
            return json.loads(root)
        except Exception:
            return None
    return None


def _json_walk(data, path):
    """常用 JSONPath：.key、[n]、[*]、..key、['key']。"""
    path = str(path or "").strip()
    if path.startswith("$"):
        path = path[1:]
    if not path or path == "@json":
        return [data]
    out = []
    tokens = []
    i = 0
    while i < len(path):
        if path.startswith("..", i):
            j = i + 2
            m = re.match(r"[\w$-]+", path[j:])
            key = m.group(0) if m else ""
            tokens.append(("desc", key))
            i = j + len(key)
        elif path[i] == ".":
            m = re.match(r"[^.\[\]$]+", path[i + 1:])
            if not m:
                i += 1
                continue
            tokens.append(("key", m.group(0)))
            i += 1 + len(m.group(0))
        elif path[i] == "[":
            j = path.find("]", i)
            if j < 0:
                break
            inner = path[i + 1:j].strip()
            if inner in ("*", ""):
                tokens.append(("all", None))
            elif inner.startswith(("'", '"')) and inner.endswith(inner[0]):
                tokens.append(("key", inner[1:-1]))
            else:
                try:
                    tokens.append(("idx", int(inner)))
                except Exception:
                    pass
            i = j + 1
        else:
            m = re.match(r"[^.\[]+", path[i:])
            if not m:
                break
            tokens.append(("key", m.group(0)))
            i += len(m.group(0))
    cur = [data]
    for kind, val in tokens:
        nxt = []
        for d in cur:
            if kind == "key":
                if isinstance(d, dict) and val in d:
                    nxt.append(d[val])
            elif kind == "idx":
                if isinstance(d, list):
                    if -len(d) <= val < len(d):
                        nxt.append(d[val])
            elif kind == "all":
                if isinstance(d, list):
                    nxt.extend(d)
                elif isinstance(d, dict):
                    nxt.extend(d.values())
            elif kind == "desc":
                stack = [d]
                while stack:
                    x = stack.pop()
                    if isinstance(x, dict):
                        if val in x:
                            nxt.append(x[val])
                        stack.extend(reversed(list(x.values())))
                    elif isinstance(x, list):
                        stack.extend(reversed(x))
        cur = nxt
        if not cur:
            break
    return cur


def _apply_regex(items, pattern, repl):
    if not pattern:
        return items
    flags = 0
    if pattern.startswith("(?i)"):
        flags |= re.I
        pattern = pattern[4:]
    try:
        rx = re.compile(pattern, flags)
    except Exception:
        return items
    out = []
    for x in items:
        if isinstance(x, str):
            try:
                out.append(rx.sub(repl, x))
            except Exception:
                out.append(x)
        else:
            out.append(x)
    return out


def _eval_top(root, rule, base_url="", as_list=False):
    r = str(rule or "").strip()
    if not r:
        return []
    or_parts = _split_top(r, "||")
    if len(or_parts) > 1:
        for p in or_parts:
            res = _eval_top(root, p.strip(), base_url, as_list)
            if res:
                return res
        return []
    and_parts = _split_top(r, "&&")
    if len(and_parts) > 1:
        out = []
        for p in and_parts:
            out.extend(_eval_top(root, p.strip(), base_url, as_list))
        return out
    pct_parts = _split_top(r, "%%")
    if len(pct_parts) > 1:
        out, seen = [], set()
        for p in pct_parts:
            for x in _eval_top(root, p.strip(), base_url, as_list):
                key = x if isinstance(x, str) else _node_text(x)
                if key not in seen:
                    seen.add(key)
                    out.append(x)
        return out
    body = r
    regex = None
    repl = ""
    idx = body.find("##")
    if idx >= 0:
        rest = body[idx + 2:]
        body = body[:idx].strip()
        if rest.startswith("#"):
            i2 = rest.find("###")
            if i2 >= 0:
                regex, repl = rest[:i2], rest[i2 + 3:]
            else:
                regex = rest
        else:
            i2 = rest.find("##")
            if i2 >= 0:
                regex, repl = rest[:i2], rest[i2 + 2:]
            else:
                regex = rest
    raw = _eval_atomic(root, body, base_url, as_list)
    if regex:
        raw = _apply_regex(raw, regex, repl)
    return raw


def _eval_atomic(root, rule, base_url="", as_list=False):
    r = str(rule or "").strip()
    if not r or r in ("-", "null", "none"):
        return []
    if r.startswith("@js:") or "<js>" in r or r == "@js":
        return []
    if r.startswith("@css:"):
        payload = r[5:].strip()
        if isinstance(root, str):
            root = parse_html(root)
        if not isinstance(root, etree._Element):
            return []
        selector = payload
        attr = None
        at = selector.rfind("@")
        if at > 0 and _is_attr(selector[at + 1:].strip()):
            attr = selector[at + 1:].strip()
            selector = selector[:at].strip()
        nodes = [root] if selector in ("", "html") else _css_select(root, selector)
        if not nodes:
            return []
        if attr:
            out = []
            for n in nodes:
                v = _attr_value(n, attr, base_url)
                if v is not None:
                    out.append(v)
            return out
        if as_list:
            return nodes
        return [_node_text(n) for n in nodes]
    if r.startswith("@xpath:"):
        return _eval_xpath(root, r, base_url, as_list)
    if r.startswith("//") or r.startswith("/html") or r.startswith("//*"):
        return _eval_xpath(root, r, base_url, as_list)
    if r.startswith("@json:"):
        data = _json_root(root)
        if data is None:
            return []
        return _json_walk(data, r[6:].strip())
    if isinstance(root, (dict, list)):
        res = _json_walk(root, r)
        if res:
            return res
    if isinstance(root, str):
        return _eval_dom(parse_html(root), r, base_url, as_list)
    if isinstance(root, etree._Element):
        return _eval_dom(root, r, base_url, as_list)
    return []


def rule_list(root, rule, base_url=""):
    return _eval_top(root, rule, base_url=base_url or "", as_list=True)


def rule_str(root, rule, base_url=""):
    r = str(rule or "").strip()
    if not r or root is None:
        return ""
    res = _eval_top(root, r, base_url=base_url or "", as_list=False)
    for x in res:
        s = x if isinstance(x, str) else _node_text(x)
        if s and s.strip():
            return s.strip()
    return ""


def parse_html_rule_list(root, rule, base_url=""):
    """抓列表节点：返回元素/字符串的混合列表。"""
    return rule_list(root, rule, base_url) or []