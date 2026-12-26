# -*- coding: utf-8 -*-
"""Legado 书源：模型、持久化、规则抓取引擎（与移动端 1.4.0 同一套字段）。"""
import json
import os
import re
import threading
import time
from urllib.parse import quote, urljoin

import requests

from .legado_rule import parse_html, rule_list, rule_str

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _as_map(v):
    if isinstance(v, dict):
        return {str(k): x for k, x in v.items()}
    if isinstance(v, str) and v.strip().startswith("{"):
        try:
            d = json.loads(v)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _as_str(v):
    return "" if v is None else str(v)


def _as_int(v, fallback=0):
    try:
        return int(v)
    except Exception:
        return fallback


def _parse_header(v):
    m = _as_map(v)
    return {str(k): str(x) for k, x in m.items() if x is not None}


class BookSource:
    _UNSUPPORTED_JS = re.compile(r"@js:|<js>|@webview|@webView", re.I)

    def __init__(self, id, name, url, group, type, enabled, search_url,
                 search_rule, book_info_rule, toc_rule, content_rule,
                 header, raw, unsupported_reason="", explore_rule=None):
        self.id = int(id)
        self.name = name
        self.url = url
        self.group = group
        self.type = int(type)
        self.enabled = bool(enabled)
        self.search_url = search_url
        self.search_rule = search_rule
        self.book_info_rule = book_info_rule
        self.toc_rule = toc_rule
        self.content_rule = content_rule
        self.explore_rule = explore_rule or {}
        self.header = header
        self.raw = raw
        self.unsupported_reason = unsupported_reason

    @property
    def supported(self):
        return not self.unsupported_reason

    def rule(self, rule_map, key):
        v = rule_map.get(key, "")
        return ("" if v is None else str(v)).strip()

    # 搜索规则
    @property
    def rule_search_list(self):
        return self.rule(self.search_rule, "bookList")

    @property
    def rule_search_name(self):
        return self.rule(self.search_rule, "name")

    @property
    def rule_search_author(self):
        return self.rule(self.search_rule, "author")

    @property
    def rule_search_kind(self):
        return self.rule(self.search_rule, "kind")

    @property
    def rule_search_last(self):
        return self.rule(self.search_rule, "lastChapter")

    @property
    def rule_search_intro(self):
        return self.rule(self.search_rule, "intro")

    @property
    def rule_search_cover(self):
        return self.rule(self.search_rule, "coverUrl")

    @property
    def rule_search_book_url(self):
        return self.rule(self.search_rule, "bookUrl")

    # 详情规则
    def _info(self, key):
        return self.rule(self.book_info_rule, key)

    @property
    def rule_book_name(self):
        return self._info("name")

    @property
    def rule_book_author(self):
        return self._info("author")

    @property
    def rule_book_intro(self):
        return self._info("intro")

    @property
    def rule_book_cover(self):
        return self._info("coverUrl")

    @property
    def rule_book_toc_url(self):
        return self._info("tocUrl")

    @property
    def rule_book_kind(self):
        return self._info("kind")

    @property
    def rule_book_last(self):
        return self._info("lastChapter")

    # 目录
    def _toc(self, key):
        return self.rule(self.toc_rule, key)

    @property
    def rule_toc_list(self):
        return self._toc("chapterList")

    @property
    def rule_toc_name(self):
        return self._toc("chapterName")

    @property
    def rule_toc_url(self):
        return self._toc("chapterUrl")

    @property
    def rule_toc_next(self):
        return self._toc("nextTocUrl")

    # 正文
    def _content(self, key):
        return self.rule(self.content_rule, key)

    @property
    def rule_content(self):
        return self._content("content")

    @property
    def rule_content_next(self):
        return self._content("nextContentUrl")

    @property
    def rule_content_replace(self):
        return self._content("replaceRegex")

    @property
    def explore_url(self):
        return _as_str(self.raw.get("exploreUrl")).strip()

    def explore_categories(self):
        """解析 Legado exploreUrl，返回 [(分类名, 绝对URL)]。

        支持 JSON 数组（title/name + url）和 `分类名::url` 多行文本；
        含 @js 的动态发现页无法静态解析，返回空列表。
        """
        raw = self.explore_url
        if not raw or self._UNSUPPORTED_JS.search(raw):
            return []
        items = []
        text = raw.strip()
        if text.startswith("["):
            try:
                data = json.loads(text)
                if isinstance(data, list):
                    for item in data:
                        if not isinstance(item, dict):
                            continue
                        name = _as_str(item.get("title") or item.get("name")).strip()
                        link = _as_str(item.get("url")).strip()
                        if name and link and not link.startswith("#"):
                            items.append((name, link))
            except Exception:
                items = []
        else:
            for line in text.splitlines():
                line = line.strip()
                if not line or "::" not in line:
                    continue
                name, link = line.split("::", 1)
                name, link = name.strip(), link.strip()
                if name and link:
                    items.append((name, link))
        out = []
        seen = set()
        for name, link in items:
            link = link.replace("{{page}}", "1")
            full = urljoin(self.url.rstrip("/") + "/", link)
            full = self._resolve_explore_template(full)
            if full in seen:
                continue
            seen.add(full)
            out.append((name, full))
        return out

    def _resolve_explore_template(self, url):
        # Legado 发现页常带 `{{(page-1)*20}}` 一类页码表达式，第一页统一按 0 展开
        def _repl(m):
            expr = m.group(1).replace("page", "1")
            if re.fullmatch(r"[\d\s+\-*/()]+", expr):
                try:
                    return str(int(eval(expr, {"__builtins__": {}}, {})))
                except Exception:
                    return "0"
            return m.group(0)

        url = re.sub(r"\{\{([^{}]+)\}\}", _repl, url)
        return url.replace("{{page}}", "1")

    def to_json(self):
        m = dict(self.raw)
        m["_id"] = self.id
        m["_enabled"] = self.enabled
        return m

    @staticmethod
    def from_json(raw, sid):
        if not isinstance(raw, dict):
            return None
        raw = {str(k): v for k, v in raw.items()}
        name = _as_str(raw.get("bookSourceName")).strip()
        url = _as_str(raw.get("bookSourceUrl")).strip()
        if not name and not url:
            return None
        search_rule = _as_map(raw.get("ruleSearch"))
        book_info_rule = _as_map(raw.get("ruleBookInfo"))
        toc_rule = _as_map(raw.get("ruleToc"))
        content_rule = _as_map(raw.get("ruleContent"))
        explore_rule = _as_map(raw.get("ruleExplore"))
        enabled = raw.get("enabled")
        if isinstance(enabled, bool):
            en = enabled
        else:
            en = _as_int(raw.get("_enabled", 1), 1) != 0
        s = BookSource(
            id=sid,
            name=name or url,
            url=url,
            group=_as_str(raw.get("bookSourceGroup")).strip(),
            type=_as_int(raw.get("bookSourceType"), 0),
            enabled=en,
            search_url=_as_str(raw.get("searchUrl")),
            search_rule=search_rule,
            book_info_rule=book_info_rule,
            toc_rule=toc_rule,
            content_rule=content_rule,
            explore_rule=explore_rule,
            header=_parse_header(raw.get("header")),
            raw=raw,
        )
        s.unsupported_reason = s._detect_unsupported()
        return s

    def _detect_unsupported(self):
        if self.type != 0:
            return "非文本类书源"
        all_txt = [self.search_url]
        for m in (self.search_rule, self.book_info_rule, self.toc_rule, self.content_rule):
            all_txt.extend("" if v is None else str(v) for v in m.values())
        if self._UNSUPPORTED_JS.search("\n".join(all_txt)):
            return "包含 JS 动态规则"
        if re.search(r"\{\{(?!\s*(?:key|searchKey|page|searchPage)\s*\}\})", self.search_url or ""):
            return "包含不支持的动态模板"
        login_ui = self.raw.get("loginUi")
        if isinstance(login_ui, list) and login_ui:
            return "需要登录"
        return ""

    @staticmethod
    def parse_list(text, start_id=1):
        if isinstance(text, (bytes, bytearray)):
            text = text.decode("utf-8-sig", "replace")
        try:
            data = json.loads(text)
        except Exception:
            return []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict) and isinstance(data.get("bookSources"), list):
            items = data["bookSources"]
        elif isinstance(data, dict) and data.get("bookSourceName") is not None:
            items = [data]
        else:
            return []
        out = []
        sid = start_id
        for item in items:
            s = BookSource.from_json(item, sid)
            if s:
                out.append(s)
                sid += 1
        return out

    @staticmethod
    def encode_list(sources):
        arr = []
        for s in sources:
            m = {k: v for k, v in s.raw.items() if not str(k).startswith("_")}
            m["enabled"] = bool(s.enabled)
            m["bookSourceName"] = s.name
            m["bookSourceUrl"] = s.url
            m["bookSourceGroup"] = s.group
            arr.append(m)
        return json.dumps(arr, ensure_ascii=False, indent=1)


class SourceSearchResult:
    def __init__(self, source_id, source_name, name, author="", kind="",
                 intro="", last_chapter="", book_url="", cover_url=""):
        self.source_id = source_id
        self.source_name = source_name
        self.name = name
        self.author = author
        self.kind = kind
        self.intro = intro
        self.last_chapter = last_chapter
        self.book_url = book_url
        self.cover_url = cover_url


class SourceBookInfo:
    def __init__(self, name="", author="", intro="", kind="", last_chapter="",
                 cover_url="", toc_url=""):
        self.name = name
        self.author = author
        self.intro = intro
        self.kind = kind
        self.last_chapter = last_chapter
        self.cover_url = cover_url
        self.toc_url = toc_url


class SourceChapter:
    def __init__(self, name, url):
        self.name = name
        self.url = url


class SourceResponse:
    def __init__(self, status, text, url):
        self.status = status
        self.text = text
        self.url = url

    @property
    def ok(self):
        return 200 <= int(self.status) < 300


class BookSourceStore:
    """书源持久化：<数据目录>/book_sources.json。"""
    FILE_NAME = "book_sources.json"
    _instance = None

    def __init__(self, path=None):
        self.path = path
        self._sources = []
        self._loaded = False
        self._lock = threading.RLock()

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _file(self):
        if self.path:
            return self.path
        from .storage import data_dir
        return os.path.join(data_dir(), self.FILE_NAME)

    def load(self, force=False):
        with self._lock:
            if self._loaded and not force:
                return list(self._sources)
            p = self._file()
            self._sources = []
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        text = f.read()
                    self._sources = BookSource.parse_list(text, start_id=1)
                    try:
                        arr = json.loads(text)
                        if isinstance(arr, list):
                            for s in self._sources:
                                for item in arr:
                                    if not isinstance(item, dict):
                                        continue
                                    if (_as_str(item.get("bookSourceUrl")).strip() == s.url
                                            and _as_str(item.get("bookSourceName")).strip() == s.name):
                                        if isinstance(item.get("_enabled"), bool):
                                            s.enabled = item["_enabled"]
                                        break
                    except Exception:
                        pass
                except Exception:
                    self._sources = []
            elif self.path is None:
                # 首次运行且数据目录尚无 book_sources.json：写入随程序内置的可用书源
                try:
                    from .default_book_sources import DEFAULT_BOOK_SOURCES_JSON
                    self._sources = BookSource.parse_list(DEFAULT_BOOK_SOURCES_JSON, start_id=1)
                    if self._sources:
                        self.save()
                except Exception:
                    self._sources = []
            self._loaded = True
            return list(self._sources)

    @property
    def sources(self):
        with self._lock:
            return list(self._sources)

    def save(self):
        with self._lock:
            p = self._file()
            try:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tmp = p + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump([s.to_json() for s in self._sources], f, ensure_ascii=False, indent=1)
                os.replace(tmp, p)
            except Exception:
                pass

    def _next_id(self):
        return max((s.id for s in self._sources), default=0) + 1

    def import_text(self, text):
        with self._lock:
            if not self._sources:
                self.load()
            parsed = BookSource.parse_list(text, start_id=self._next_id())
            if not parsed:
                return 0
            existing = {"%s|%s" % (s.name, s.url) for s in self._sources}
            added = 0
            nid = self._next_id()
            for s in parsed:
                key = "%s|%s" % (s.name, s.url)
                if key in existing:
                    continue
                existing.add(key)
                s.id = nid
                nid += 1
                self._sources.append(s)
                added += 1
            if added:
                self.save()
            return added

    def remove(self, sid):
        with self._lock:
            self._sources = [s for s in self._sources if s.id != int(sid)]
            self.save()

    def clear(self):
        with self._lock:
            self._sources = []
            self.save()

    def set_enabled(self, sid, enabled):
        with self._lock:
            for s in self._sources:
                if s.id == int(sid):
                    s.enabled = bool(enabled)
            self.save()

    @property
    def enabled_sources(self):
        with self._lock:
            return [s for s in self._sources if s.enabled and s.supported]


def _decode_bytes(raw, content_type=""):
    try:
        from charset_normalizer import from_bytes
        best = from_bytes(raw).best()
        if best is not None:
            return str(best)
    except Exception:
        pass
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        try:
            return raw.decode(m.group(1), "replace")
        except Exception:
            pass
    for enc in ("utf-8", "gb18030", "big5", "utf-16"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


class SourceHTTP:
    def __init__(self, timeout=15):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": DEFAULT_UA,
            "Accept": "text/html,application/xhtml+xml,application/json,*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })

    def fetch(self, url, method="GET", headers=None, body=None, timeout=None):
        h = dict(self.session.headers)
        for k, v in (headers or {}).items():
            if str(k).lower() == "user-agent" and not v:
                continue
            h[str(k)] = str(v)
        to = timeout if timeout is not None else self.timeout
        method = (method or "GET").upper()
        if body is not None and method != "GET":
            if not any(k.lower() == "content-type" for k in h):
                h["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            resp = self.session.request(
                method, url, headers=h, data=(body.encode("utf-8") if isinstance(body, str) else body),
                timeout=to, allow_redirects=True,
            )
        except Exception as e:
            raise RuntimeError(str(e))
        text = _decode_bytes(resp.content or b"", resp.headers.get("content-type", ""))
        return SourceResponse(resp.status_code, text, resp.url or url)


class BookSourceEngine:
    def __init__(self, http=None):
        self.http = http or SourceHTTP()

    @staticmethod
    def _extract_options(s):
        i = s.find("{")
        if i < 0:
            return None
        tail = s[i:].strip()
        for cand in (tail, tail.replace("'", '"')):
            try:
                d = json.loads(cand)
                if isinstance(d, dict):
                    return d
            except Exception:
                continue
        return None

    @staticmethod
    def _resolve(base, href):
        h = str(href or "").strip()
        if not h:
            return ""
        try:
            return urljoin(base or "", h)
        except Exception:
            return h

    @staticmethod
    def _root_of(text, content_type=None):
        t = str(text or "").lstrip()
        looks_json = (content_type and "json" in content_type.lower()) or t.startswith("{") or t.startswith("[")
        if looks_json:
            try:
                return json.loads(t)
            except Exception:
                pass
        return parse_html(t)

    def _build_search_request(self, source, key, page=1):
        raw = (source.search_url or "").strip()
        if not raw:
            return "", "GET", None, dict(source.header), False
        opt = None
        url_part = raw
        m = re.search(r",\s*\{", raw)
        if m:
            opt = self._extract_options(raw[m.start() + 1:])
            url_part = raw[:m.start()].strip()
        method = str((opt or {}).get("method") or "GET").upper()
        body_tpl = (opt or {}).get("body")
        body_tpl = None if body_tpl is None else str(body_tpl)
        headers = dict(source.header)
        if isinstance((opt or {}).get("headers"), dict):
            for k, v in opt["headers"].items():
                if v is not None:
                    headers[str(k)] = str(v)
        unsupported = bool((opt or {}).get("webView") is True or (opt or {}).get("js") is not None)

        def apply(s):
            s = str(s)
            for ph, val in (("{{key}}", quote(str(key), safe="")),
                            ("{{searchKey}}", quote(str(key), safe="")),
                            ("{{searchPage}}", str(page)),
                            ("{{page}}", str(page))):
                s = s.replace(ph, val)
            return s

        url = self._resolve(source.url, apply(url_part))
        body = apply(body_tpl) if body_tpl is not None else None
        final_url = url
        if method == "GET" and body:
            final_url = url + ("&" if "?" in url else "?") + body
        return final_url, method, (None if method == "GET" else body), headers, unsupported

    def search(self, source, key, page=1):
        if not source.supported:
            return []
        url, method, body, headers, unsupported = self._build_search_request(source, key, page)
        if not url or unsupported:
            return []
        resp = self.http.fetch(url, method=method, headers=headers, body=body)
        if not resp.ok:
            raise RuntimeError("HTTP %s" % resp.status)
        root = self._root_of(resp.text, None)
        list_rule = source.rule_search_list
        if not list_rule:
            return []
        items = rule_list(root, list_rule, base_url=resp.url)
        out, seen = [], set()

        def pick(item, rule):
            if not str(rule or "").strip():
                return ""
            return (rule_str(item, rule, base_url=resp.url) or "").strip()

        for item in items:
            node = item if hasattr(item, "tag") else None
            name = pick(item, source.rule_search_name)
            if not name and node is not None:
                name = "".join(node.itertext()).strip()
            if not name:
                continue
            author = pick(item, source.rule_search_author)
            kind = pick(item, source.rule_search_kind)
            intro = pick(item, source.rule_search_intro)
            last = pick(item, source.rule_search_last)
            book_url = pick(item, source.rule_search_book_url)
            if not book_url and node is not None:
                book_url = node.get("href") or ""
                if not book_url:
                    a = node.xpath(".//a[@href]")
                    if a:
                        book_url = a[0].get("href") or ""
            book_url = self._resolve(resp.url, book_url)
            if not book_url:
                continue
            cover = pick(item, source.rule_search_cover)
            if cover:
                cover = self._resolve(resp.url, cover)
            dedup = "%s|%s|%s" % (name, author, book_url)
            if dedup in seen:
                continue
            seen.add(dedup)
            out.append(SourceSearchResult(
                source.id, source.name, name, author, kind, intro, last,
                book_url, cover,
            ))
        return out

    def explore(self, source, category_url):
        """抓取发现页/分类列表，返回 SourceSearchResult 列表。"""
        if not source.supported or not category_url:
            return []
        rule_map = dict(source.search_rule or {})
        if str((source.explore_rule or {}).get("bookList") or "").strip():
            rule_map = dict(source.explore_rule)
        all_rules = "\n".join("" if v is None else str(v) for v in rule_map.values())
        if BookSource._UNSUPPORTED_JS.search(all_rules):
            return []
        resp = self.http.fetch(category_url, headers=source.header)
        if not resp.ok:
            raise RuntimeError("HTTP %s" % resp.status)
        root = self._root_of(resp.text, None)
        list_rule = str(rule_map.get("bookList") or "").strip()
        if not list_rule:
            return []
        items = rule_list(root, list_rule, base_url=resp.url)
        out, seen = [], set()

        def pick(item, key):
            rule = str(rule_map.get(key) or "").strip()
            if not rule:
                return ""
            return (rule_str(item, rule, base_url=resp.url) or "").strip()

        for item in items:
            node = item if hasattr(item, "tag") else None
            name = pick(item, "name")
            if not name and node is not None:
                name = "".join(node.itertext()).strip()
            if not name:
                continue
            author = pick(item, "author")
            kind = pick(item, "kind")
            intro = pick(item, "intro")
            last = pick(item, "lastChapter")
            book_url = pick(item, "bookUrl")
            if not book_url and node is not None:
                book_url = node.get("href") or ""
                if not book_url:
                    a = node.xpath(".//a[@href]")
                    if a:
                        book_url = a[0].get("href") or ""
            book_url = self._resolve(resp.url, book_url)
            if not book_url:
                continue
            cover = pick(item, "coverUrl")
            if cover:
                cover = self._resolve(resp.url, cover)
            dedup = "%s|%s|%s" % (name, author, book_url)
            if dedup in seen:
                continue
            seen.add(dedup)
            out.append(SourceSearchResult(
                source.id, source.name, name, author, kind, intro, last,
                book_url, cover,
            ))
        return out

    def check_source(self, source, keyword="诡秘之主", timeout=8):
        """快速检测书源搜索是否可用，返回 (是否可用, 结果数, 说明)。"""
        if not source.supported:
            return False, 0, source.unsupported_reason or "不支持"
        had_timeout = hasattr(self.http, "timeout")
        old_timeout = getattr(self.http, "timeout", None)
        try:
            try:
                self.http.timeout = timeout
            except Exception:
                pass
            items = self.search(source, keyword or "诡秘之主", 1)
            if items:
                return True, len(items), ""
            return False, 0, "搜索无结果"
        except Exception as e:
            return False, 0, str(e)[:80]
        finally:
            if had_timeout:
                self.http.timeout = old_timeout

    def book_info(self, source, book_url, fallback=None):
        info = SourceBookInfo(
            name=fallback.name if fallback else "",
            author=fallback.author if fallback else "",
            intro=fallback.intro if fallback else "",
            kind=fallback.kind if fallback else "",
            last_chapter=fallback.last_chapter if fallback else "",
            cover_url=fallback.cover_url if fallback else "",
            toc_url="",
        )
        if not source.supported:
            return info
        try:
            resp = self.http.fetch(book_url, headers=source.header)
            if not resp.ok:
                return info
            root = self._root_of(resp.text, None)

            def pick(rule):
                if not str(rule or "").strip():
                    return ""
                return (rule_str(root, rule, base_url=resp.url) or "").strip()

            name = pick(source.rule_book_name)
            author = pick(source.rule_book_author)
            intro = pick(source.rule_book_intro)
            kind = pick(source.rule_book_kind)
            last = pick(source.rule_book_last)
            cover = pick(source.rule_book_cover)
            if cover:
                cover = self._resolve(resp.url, cover)
            toc_raw = pick(source.rule_book_toc_url)
            toc = self._resolve(resp.url, toc_raw) if toc_raw else ""
            return SourceBookInfo(
                name or info.name, author or info.author, intro or info.intro,
                kind or info.kind, last or info.last_chapter,
                cover or info.cover_url, toc or resp.url,
            )
        except Exception:
            return info

    _FALLBACK_CHAPTER_RE = re.compile(
        r"^\s*(第\s*[0-9零一二三四五六七八九十百千万两]+\s*[章章节回卷部篇卷]|Chapter\s+\d+|序章|楔子|后记|番外)",
        re.I,
    )

    def chapters(self, source, info, book_url):
        if not source.supported:
            return []
        toc_url = info.toc_url or book_url
        resp = self.http.fetch(toc_url, headers=source.header)
        if not resp.ok:
            raise RuntimeError("目录 HTTP %s" % resp.status)
        root = self._root_of(resp.text, None)
        rule = source.rule_toc_list
        out, seen = [], set()

        def add(name, url):
            u = self._resolve(resp.url, url)
            n = str(name or "").strip()
            if not u or not n or u in seen:
                return
            seen.add(u)
            out.append(SourceChapter(n, u))

        if rule:
            for item in rule_list(root, rule, base_url=resp.url):
                node = item if hasattr(item, "tag") else None
                name = rule_str(item, source.rule_toc_name, base_url=resp.url) if source.rule_toc_name else ""
                if not str(name or "").strip() and node is not None:
                    name = "".join(node.itertext()).strip()
                url = rule_str(item, source.rule_toc_url, base_url=resp.url) if source.rule_toc_url else ""
                if not str(url or "").strip() and node is not None:
                    url = node.get("href") or ""
                    if not url:
                        a = node.xpath(".//a[@href]")
                        if a:
                            url = a[0].get("href") or ""
                if not str(url or "").strip() and isinstance(item, str):
                    url = item
                add(name, url)
        if not out and hasattr(root, "xpath"):
            for a in root.xpath("//a[@href]"):
                t = "".join(a.itertext()).strip()
                h = a.get("href") or ""
                if not h or len(t) > 40:
                    continue
                if self._FALLBACK_CHAPTER_RE.match(t):
                    add(t, h)
        return out

    def content(self, source, chapter_url, chapter_name=""):
        if not source.supported:
            return ""
        if not (source.rule_content or "").strip():
            raise RuntimeError("书源未配置正文规则")
        url = chapter_url
        parts, visited = [], set()
        for _ in range(20):
            if not url or url in visited:
                break
            visited.add(url)
            resp = self.http.fetch(url, headers=source.header)
            if not resp.ok:
                raise RuntimeError("正文 HTTP %s" % resp.status)
            root = self._root_of(resp.text, None)
            raw = self._extract_content(root, source.rule_content, resp.url)
            cleaned = self.apply_replace_regex(raw, source.rule_content_replace)
            if cleaned.strip():
                parts.append(cleaned)
            nxt = ""
            if source.rule_content_next and not re.search(r"@js:|<js>", source.rule_content_next, re.I):
                v = rule_str(root, source.rule_content_next, base_url=resp.url)
                if v and v.strip():
                    nxt = self._resolve(resp.url, v.strip())
            if not nxt or nxt == url:
                break
            url = nxt
        return self.clean_content("\n".join(parts))

    def _extract_content(self, root, rule, base_url):
        res = rule_list(root, rule, base_url=base_url)
        if not res:
            return ""
        parts = []
        for x in res:
            if hasattr(x, "tag"):
                parts.append(self._html_to_text(self._inner_html(x)))
            else:
                s = str(x)
                parts.append(self._html_to_text(s) if "<" in s else s)
        return "\n".join(parts)

    @staticmethod
    def _inner_html(el):
        from lxml import etree
        try:
            return (el.text or "") + "".join(
                etree.tostring(c, encoding="unicode", method="html") for c in el
            )
        except Exception:
            return "".join(el.itertext())

    @staticmethod
    def _html_to_text(fragment):
        from lxml import html as lhtml
        s = str(fragment or "")
        s = re.sub(r"<script[\s\S]*?</script>", "", s, flags=re.I)
        s = re.sub(r"<style[\s\S]*?</style>", "", s, flags=re.I)
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"</(p|div|section|article|li|h[1-6]|tr|dd|dt)\s*>", "\n", s, flags=re.I)
        s = re.sub(r"<(p|div|section|article|li|h[1-6]|tr|dd|dt)(\s[^>]*)?>", "\n", s, flags=re.I)
        try:
            frag = lhtml.fragment_fromstring(s, create_parent="div")
            text = frag.text_content()
        except Exception:
            text = re.sub(r"<[^>]+>", "", s)
        text = text.replace("\u00a0", " ").replace("\u3000", " ")
        return "\n".join(line.rstrip() for line in text.split("\n"))

    @staticmethod
    def apply_replace_regex(text, rule):
        if not str(rule or "").strip():
            return text
        out = text
        for line in str(rule).splitlines():
            l = line.strip()
            if not l:
                continue
            if l.startswith("##"):
                l = l[2:]
            idx = l.find("##")
            if idx >= 0:
                pattern, repl = l[:idx], l[idx + 2:]
            else:
                pattern, repl = l, ""
            if not pattern:
                continue
            try:
                out = re.sub(pattern, repl, out)
            except Exception:
                continue
        return out

    @staticmethod
    def clean_content(s):
        lines = str(s or "").replace("\r", "").split("\n")
        out, blank = [], 0
        for l in lines:
            l = l.strip()
            if not l:
                blank += 1
                if blank <= 1 and out:
                    out.append("")
            else:
                blank = 0
                out.append(l)
        while out and not out[-1]:
            out.pop()
        return "\n".join(out)

    def download_book(self, source, info, book_url, on_progress=None, is_cancelled=None):
        toc = self.chapters(source, info, book_url)
        if not toc:
            raise RuntimeError("没有抓到目录")
        contents = [None] * len(toc)
        failed = []
        done = 0
        next_index = 0
        lock = threading.Lock()
        workers = 4

        def worker():
            nonlocal done, next_index
            while True:
                if is_cancelled and is_cancelled():
                    return
                with lock:
                    i = next_index
                    next_index += 1
                if i >= len(toc):
                    return
                ok = False
                for _attempt in range(2):
                    if is_cancelled and is_cancelled():
                        return
                    try:
                        txt = self.content(source, toc[i].url, toc[i].name)
                        if txt.strip():
                            contents[i] = txt
                            ok = True
                            break
                    except Exception:
                        pass
                with lock:
                    if not ok:
                        failed.append(i)
                    done += 1
                    cur_done = done
                if on_progress:
                    try:
                        on_progress(cur_done, len(toc), toc[i].name)
                    except Exception:
                        pass

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(workers, len(toc)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if is_cancelled and is_cancelled():
            raise RuntimeError("已取消")
        if not any(c and c.strip() for c in contents):
            raise RuntimeError("正文全部抓取失败")
        sb = []
        sb.append(info.name or "未知书名")
        if info.author:
            sb.append("作者：%s" % info.author)
        sb.append("")
        for i, ch in enumerate(toc):
            body = contents[i]
            if not body or not body.strip():
                continue
            sb.append(ch.name.strip())
            sb.append(body.strip())
            sb.append("")
        return "\n".join(sb)

    def search_many(self, sources, key, timeout=20):
        """并发搜索多个书源，返回 (results, failed_count)。"""
        results, failed = [], 0
        lock = threading.Lock()

        def run(s):
            nonlocal failed
            try:
                r = self.search(s, key)
                with lock:
                    results.extend(r)
            except Exception:
                with lock:
                    failed += 1

        threads = []
        for s in sources:
            t = threading.Thread(target=run, args=(s,), daemon=True)
            threads.append(t)
            t.start()
        deadline = time.time() + timeout
        for t in threads:
            t.join(max(0.1, deadline - time.time()))
        seen, merged = set(), []
        for r in results:
            k = "%s|%s" % (r.name, r.author)
            if k in seen:
                continue
            seen.add(k)
            merged.append(r)
        return merged, failed