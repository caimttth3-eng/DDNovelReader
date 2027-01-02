# -*- coding: utf-8 -*-
"""通用 MCP 接口（Model Context Protocol）：让任意支持 MCP 的 AI 客户端调用多多朗读。

传输方式（同一端口，默认 127.0.0.1:8932）：
- Streamable HTTP：POST /mcp（JSON-RPC 2.0，返回 application/json）—— 新版客户端首选；
- 旧版 HTTP+SSE：GET /sse 拿 endpoint 事件，POST /messages?session=xxx 发消息；
- stdio 桥：`多多朗读.exe --mcp-stdio`（由 AI 客户端按 command 启动，内部转发到本机 HTTP）。
另有 GET / 返回服务状态信息，方便用户直接用浏览器确认服务是否在跑。

设计约束：
- 只绑定 127.0.0.1，不对外网开放；不暴露任何凭据（library.json 里的同步密码等绝不返回）；
- 所有会碰 Tk / 应用状态的操作统一投递到主线程队列（app._mcp_ui_queue）执行，
  后台 HTTP 线程绝不直接调用 Tk（坑 16）；
- 协议处理只用标准库，不引入额外依赖；无状态调用，不强制 Mcp-Session-Id（尽量兼容各家客户端）。
"""
import json
import os
import queue
import sys
import threading
import time
import urllib.parse
import uuid
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__

DEFAULT_MCP_PORT = 8932
MCP_PATH = "/mcp"
SSE_PATH = "/sse"
MESSAGES_PATH = "/messages"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2024-11-05"
SERVER_NAME = "DDNovelReader"


# ---------------------------------------------------------------- 工具定义
TOOLS = [
    {
        "name": "get_app_info",
        "description": "获取多多朗读的应用信息、MCP 服务状态、当前打开的书与朗读状态。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_bookshelf",
        "description": "查询书架上的书籍列表：书名、作者、格式、阅读进度百分比、阅读状态、标签、章节数等。可按关键词和阅读状态筛选。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "按书名/作者/标签/系列筛选的文字，可省略"},
                "status": {"type": "string", "enum": ["all", "unread", "reading", "done"],
                           "description": "阅读状态筛选：all 全部 / unread 未读 / reading 在读 / done 读完"},
                "limit": {"type": "integer", "description": "最多返回条数，默认 200，最大 500"},
            },
        },
    },
    {
        "name": "get_current_reading",
        "description": "获取当前正在阅读的书籍、章节下标与标题、阅读位置、总进度百分比，以及朗读状态（播放中/暂停/空闲）、语音、语速。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_chapters",
        "description": "获取指定书籍（默认当前打开的书）的章节目录列表。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID，可省略（默认当前书）"},
                "title": {"type": "string", "description": "书名（book_id 未给时可用书名查找）"},
                "offset": {"type": "integer", "description": "从第几章开始返回，默认 0"},
                "limit": {"type": "integer", "description": "最多返回多少章，默认 500，最大 5000"},
            },
        },
    },
    {
        "name": "get_chapter_content",
        "description": "读取指定书籍（默认当前书）某一章的正文内容（纯文本）。章节下标从 0 开始。",
        "inputSchema": {
            "type": "object",
            "required": ["chapter_index"],
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID，可省略（默认当前书）"},
                "title": {"type": "string", "description": "书名，可替代 book_id"},
                "chapter_index": {"type": "integer", "description": "章节下标（0 为第一章）"},
                "max_chars": {"type": "integer", "description": "最多返回的字符数，默认 20000，最大 200000"},
            },
        },
    },
    {
        "name": "get_reading_context",
        "description": "获取当前阅读位置附近的正文片段（当前位置之前 before 字、之后 after 字），便于 AI 结合上下文回答或续写。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "integer", "description": "当前位置之前的字数，默认 800，最大 5000"},
                "after": {"type": "integer", "description": "当前位置之后的字数，默认 2500，最大 10000"},
            },
        },
    },
    {
        "name": "open_book",
        "description": "在多多朗读阅读器中打开一本书（可通过 book_id 或书名指定）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID"},
                "title": {"type": "string", "description": "书名（精确或唯一部分匹配）"},
            },
        },
    },
    {
        "name": "goto_position",
        "description": "跳转到指定位置：可指定 book_id、chapter_index、char_offset（章内字符偏移）或 percent（全书进度百分比 0~100）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID，默认当前书"},
                "title": {"type": "string", "description": "书名，可替代 book_id"},
                "chapter_index": {"type": "integer", "description": "章节下标（0 开始）"},
                "char_offset": {"type": "integer", "description": "章内字符偏移，默认 0"},
                "percent": {"type": "number", "description": "全书进度百分比 0~100（优先于章节定位）"},
            },
        },
    },
    {
        "name": "search_in_book",
        "description": "在指定书籍（默认当前书）正文中搜索关键词，返回匹配的章节、字符位置与上下文片段。",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string", "description": "要搜索的关键词"},
                "book_id": {"type": "string", "description": "书籍 ID，可省略（默认当前书）"},
                "title": {"type": "string", "description": "书名，可替代 book_id"},
                "limit": {"type": "integer", "description": "最多返回多少条匹配，默认 20，最大 100"},
                "case_sensitive": {"type": "boolean", "description": "是否区分大小写，默认 false"},
            },
        },
    },
    {
        "name": "list_bookmarks",
        "description": "列出指定书籍（默认当前书）的书签、划线与笔记。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID，可省略（默认当前书）"},
                "title": {"type": "string", "description": "书名，可替代 book_id"},
            },
        },
    },
    {
        "name": "start_reading",
        "description": "开始语音朗读。可先指定 book_id/title、chapter_index、char_offset 或 percent 定位；都不给则从当前位置开始。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string", "description": "书籍 ID，默认当前书"},
                "title": {"type": "string", "description": "书名，可替代 book_id"},
                "chapter_index": {"type": "integer", "description": "章节下标（0 开始）"},
                "char_offset": {"type": "integer", "description": "章内字符偏移"},
                "percent": {"type": "number", "description": "全书进度百分比 0~100"},
            },
        },
    },
    {
        "name": "pause_reading",
        "description": "暂停正在进行的语音朗读。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "resume_reading",
        "description": "继续已暂停的语音朗读。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stop_reading",
        "description": "停止语音朗读并清除高亮。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_reading_stats",
        "description": "获取阅读统计：今日朗读时长/字数/软件开启时长、本周数据、累计数据、连续阅读天数等。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "set_reading_speed",
        "description": "设置朗读语速倍数（0.50~2.00，1.00 为正常速度）。",
        "inputSchema": {
            "type": "object",
            "required": ["multiplier"],
            "properties": {
                "multiplier": {"type": "number", "description": "语速倍数，0.50~2.00"},
            },
        },
    },
]

TOOL_NAMES = {t["name"] for t in TOOLS}


# ---------------------------------------------------------------- 主线程派发
def ui_call(app, fn, timeout=15.0):
    """在 Tk 主线程执行 fn（后台 HTTP 线程绝不直接碰 Tk）。

    app 没有主线程队列（单元测试/无界面场景）时直接执行。
    """
    q = getattr(app, "_mcp_ui_queue", None)
    if q is None or threading.current_thread() is threading.main_thread():
        return fn()
    box = {}
    ev = threading.Event()
    q.put((fn, box, ev))
    if not ev.wait(timeout):
        raise TimeoutError("等待多多朗读界面响应超时")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def _json_result(obj):
    return {"content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}],
            "isError": False}


def _text_result(text, is_error=False):
    return {"content": [{"type": "text", "text": str(text)}], "isError": bool(is_error)}


# ---------------------------------------------------------------- 工具实现
class McpTools:
    """MCP 工具实现：只做参数校验与数据整理，真正操作都经 ui_call 回主线程。"""

    def __init__(self, app):
        self.app = app

    # ---------- 基础辅助 ----------
    @staticmethod
    def _book_summary(meta, current_bid=None):
        meta = meta or {}
        prog = meta.get("progress") or {}
        titles = meta.get("chapter_titles") or []
        try:
            ci = int(prog.get("chapter_idx") or 0)
        except Exception:
            ci = 0
        chapter_title = ""
        if 0 <= ci < len(titles):
            chapter_title = str(titles[ci] or "")
        tags = meta.get("tags") or []
        if not isinstance(tags, list):
            tags = [str(tags)]
        return {
            "book_id": str(meta.get("id") or ""),
            "title": str(meta.get("title") or "未命名"),
            "author": str(meta.get("author") or ""),
            "format": str(meta.get("format") or ""),
            "tags": tags,
            "status": str(meta.get("status") or ""),
            "chapter_count": len(titles) or int(meta.get("chapter_count") or 0),
            "total_chars": int(meta.get("total_chars") or 0),
            "percent": round(float(prog.get("percent") or 0), 2),
            "chapter_index": ci,
            "chapter_title": chapter_title,
            "char_offset": int(prog.get("char_offset") or 0),
            "last_read_at": meta.get("last_read_at") or 0,
            "is_current": bool(current_bid and meta.get("id") == current_bid),
        }

    def _resolve_book(self, args):
        """按 book_id / title / 当前书解析书籍，返回 (bid, meta副本, current_bid)。"""
        app = self.app
        book_id = str(args.get("book_id") or "").strip()
        title = str(args.get("title") or "").strip()

        def collect():
            books = {}
            try:
                for k, v in list(app.storage.all_books().items()):
                    if isinstance(v, dict):
                        books[str(k)] = dict(v)
            except Exception:
                pass
            return books, getattr(app, "current_bid", None)

        books, cur = ui_call(app, collect)
        if book_id:
            if book_id in books:
                return book_id, books[book_id], cur
            raise ValueError("未找到 book_id=%s 的书籍" % book_id)
        if title:
            exact = [b for b, m in books.items() if str(m.get("title") or "") == title]
            if len(exact) == 1:
                return exact[0], books[exact[0]], cur
            part = [b for b, m in books.items()
                    if title.lower() in str(m.get("title") or "").lower()]
            if len(part) == 1:
                return part[0], books[part[0]], cur
            if not part:
                raise ValueError("未找到书名包含「%s」的书籍" % title)
            cand = ", ".join("%s(%s)" % (books[b].get("title") or "", b) for b in part[:10])
            raise ValueError("书名不唯一，请改用 book_id：%s" % cand)
        if cur:
            return str(cur), books.get(str(cur), {"id": str(cur)}), cur
        raise ValueError("当前没有打开的书，请指定 book_id 或 title")

    def _book_content(self, bid, meta):
        """取 BookContent：当前书直接用内存对象，其它书读解析缓存/源文件（后台线程安全）。"""
        app = self.app

        def cur_snap():
            return getattr(app, "current_bid", None), getattr(app, "book", None)

        cur, book = ui_call(app, cur_snap)
        if cur == bid and book is not None:
            return book
        cached = None
        try:
            cached = app.storage.read_cache(bid)
        except Exception:
            cached = None
        if cached:
            try:
                from .book_loader import BookContent
                b = BookContent.from_dict(cached)
                if getattr(b, "chapters", None):
                    return b
            except Exception:
                pass
        for field in ("source_bak", "path"):
            p = meta.get(field) or ""
            if p and os.path.exists(p):
                try:
                    from . import book_loader
                    b = book_loader.parse_book(p)
                    if getattr(b, "chapters", None):
                        return b
                except Exception:
                    continue
        raise ValueError("无法读取书籍内容：%s" % (meta.get("title") or bid))

    def _state_snapshot(self):
        """当前阅读状态快照（须在主线程执行）。"""
        app = self.app
        book = getattr(app, "book", None)
        cur = getattr(app, "current_bid", None)
        tts = getattr(app, "tts", None)
        try:
            playing = bool(tts and tts.is_playing())
            paused = bool(tts and tts.is_paused())
        except Exception:
            playing = paused = False
        state = "playing" if playing else ("paused" if paused else "idle")
        out = {"book": None, "reading_state": state}
        if not book or not cur:
            return out
        try:
            ci = int(getattr(app, "chapter_idx", 0) or 0)
            off = int(getattr(app, "char_offset", 0) or 0)
            chapters = book.chapters
            ci = max(0, min(ci, len(chapters) - 1))
            ch = chapters[ci]
            off = max(0, min(off, len(ch.content)))
            cum = getattr(book, "cum", None)
            total = int(getattr(book, "total_chars", 0) or 0)
            percent = 0.0
            if cum and len(cum) > ci + 1 and total > 0:
                percent = round((cum[ci] + off) / float(total) * 100.0, 2)
            voice = ""
            try:
                voice = str(getattr(tts, "_edge_voice", "") or "")
                if getattr(tts, "_backend", "") == "external":
                    voice = str(getattr(tts, "_external_voice", "") or "")
            except Exception:
                voice = ""
            try:
                rate = int(app.settings.get("tts_rate", 200))
            except Exception:
                rate = 200
            from .content_key import format_multiplier
            out["book"] = {
                "book_id": str(cur),
                "title": str(getattr(book, "title", "") or ""),
                "author": str(getattr(book, "author", "") or ""),
                "chapter_index": ci,
                "chapter_title": str(ch.title or ""),
                "char_offset": off,
                "chapter_chars": len(ch.content),
                "percent": percent,
                "total_chapters": len(chapters),
                "total_chars": total,
                "voice": voice,
                "rate_multiplier": format_multiplier(rate),
                "playing": playing,
                "paused": paused,
            }
        except Exception as e:
            out["error"] = str(e)
        return out

    def _locate(self, book, args, ci, off):
        """根据 percent / chapter_index / char_offset 计算目标 (ci, off)；未给定位参数返回原值。"""
        children = book.chapters
        n = len(children)
        if not n:
            raise ValueError("书籍没有章节")
        if args.get("percent") is not None:
            pct = max(0.0, min(100.0, float(args.get("percent"))))
            total = int(getattr(book, "total_chars", 0) or 0)
            cum = getattr(book, "cum", None) or [0]
            target = int(total * pct / 100.0)
            import bisect
            ci2 = bisect.bisect_right(cum, target) - 1
            ci2 = max(0, min(ci2, n - 1))
            off2 = target - cum[ci2]
            off2 = max(0, min(off2, len(children[ci2].content)))
            return ci2, off2
        if args.get("chapter_index") is not None:
            ci2 = max(0, min(int(args.get("chapter_index")), n - 1))
            if args.get("char_offset") is not None:
                off2 = max(0, min(int(args.get("char_offset")), len(children[ci2].content)))
            else:
                off2 = 0
            return ci2, off2
        if args.get("char_offset") is not None:
            off2 = max(0, min(int(args.get("char_offset")), len(children[ci].content)))
            return ci, off2
        return ci, off

    # ---------- 工具：查询 ----------
    def tool_get_app_info(self, args):
        st = None
        srv = getattr(self.app, "_mcp_server", None)
        try:
            st = srv.status() if srv is not None else None
        except Exception:
            st = None
        state = ui_call(self.app, self._state_snapshot)
        return _json_result({
            "app": "多多朗读（DDNovelReader）",
            "version": __version__,
            "mcp": {
                "server": SERVER_NAME,
                "port": (st or {}).get("port"),
                "state": (st or {}).get("state", "stopped"),
                "http_url": "http://127.0.0.1:%s/mcp" % ((st or {}).get("port") or DEFAULT_MCP_PORT),
            },
            "current": state,
        })

    def tool_get_bookshelf(self, args):
        query = str(args.get("query") or "").strip().lower()
        status = str(args.get("status") or "all").strip().lower()
        try:
            limit = int(args.get("limit") or 200)
        except Exception:
            limit = 200
        limit = max(1, min(500, limit))

        def collect():
            cur = getattr(self.app, "current_bid", None)
            rows = []
            try:
                items = list(self.app.storage.all_books().items())
            except Exception:
                items = []
            for _bid, meta in items:
                if not isinstance(meta, dict):
                    continue
                s = self._book_summary(meta, cur)
                if status and status != "all":
                    st = str(meta.get("status") or "").strip().lower()
                    if not st:
                        st = "reading" if s["percent"] > 0 else "unread"
                    if st in ("在读", "reading_now"):
                        st = "reading"
                    elif st in ("读完", "finished"):
                        st = "done"
                    if st != status:
                        continue
                if query:
                    hay = " ".join([s["title"], s["author"], str(meta.get("series") or ""),
                                    str(meta.get("publisher") or ""), " ".join(map(str, s["tags"]))]).lower()
                    if query not in hay:
                        continue
                rows.append(s)
            rows.sort(key=lambda r: float(r.get("last_read_at") or 0), reverse=True)
            return len(rows), rows[:limit]

        total, rows = ui_call(self.app, collect)
        return _json_result({"total": total, "count": len(rows), "books": rows})

    def tool_get_current_reading(self, args):
        return _json_result(ui_call(self.app, self._state_snapshot))

    def tool_get_chapters(self, args):
        bid, meta, _cur = self._resolve_book(args)
        book = self._book_content(bid, meta)
        try:
            offset = max(0, int(args.get("offset") or 0))
            limit = int(args.get("limit") or 500)
        except Exception:
            offset, limit = 0, 500
        limit = max(1, min(5000, limit))
        chs = book.chapters
        slice_ = chs[offset:offset + limit]
        out = {
            "book_id": bid,
            "title": str(getattr(book, "title", "") or meta.get("title") or ""),
            "total": len(chs),
            "offset": offset,
            "count": len(slice_),
            "chapters": [{"index": offset + i, "title": str(c.title or "")}
                         for i, c in enumerate(slice_)],
        }
        return _json_result(out)

    def tool_get_chapter_content(self, args):
        bid, meta, _cur = self._resolve_book(args)
        try:
            ci = int(args.get("chapter_index"))
        except Exception:
            raise ValueError("chapter_index 必须是整数（0 表示第一章）")
        try:
            max_chars = int(args.get("max_chars") or 20000)
        except Exception:
            max_chars = 20000
        max_chars = max(1, min(200000, max_chars))
        book = self._book_content(bid, meta)
        chs = book.chapters
        if ci < 0:
            ci = len(chs) + ci
        if ci < 0 or ci >= len(chs):
            raise ValueError("chapter_index 超出范围：共 %d 章（下标 0~%d）" % (len(chs), len(chs) - 1))
        ch = chs[ci]
        content = ch.content or ""
        truncated = len(content) > max_chars
        return _json_result({
            "book_id": bid,
            "title": str(getattr(book, "title", "") or meta.get("title") or ""),
            "chapter_index": ci,
            "chapter_title": str(ch.title or ""),
            "total_chapters": len(chs),
            "char_count": len(content),
            "truncated": truncated,
            "content": content[:max_chars],
        })

    def tool_get_reading_context(self, args):
        try:
            before = max(0, min(5000, int(args.get("before") or 800)))
            after = max(0, min(10000, int(args.get("after") or 2500)))
        except Exception:
            before, after = 800, 2500

        def snap():
            st = self._state_snapshot()
            info = st.get("book")
            if not info:
                return st
            app = self.app
            book = app.book
            ci = info["chapter_index"]
            off = info["char_offset"]
            ch = book.chapters[ci]
            c = ch.content or ""
            s = max(0, off - before)
            e = min(len(c), off + after)
            info = dict(info)
            info["window_start"] = s
            info["window_end"] = e
            info["text"] = c[s:e]
            st["book"] = info
            return st

        return _json_result(ui_call(self.app, snap))

    def tool_get_reading_stats(self, args):
        def snap():
            try:
                stats = getattr(self.app, "stats", None)
                if stats is None:
                    from .stats import StatsStore
                    stats = StatsStore()
                return stats.snapshot()
            except Exception as e:
                raise RuntimeError("读取统计失败：%s" % e)
        return _json_result(ui_call(self.app, snap))

    def tool_list_bookmarks(self, args):
        bid, meta, _cur = self._resolve_book(args)
        titles = meta.get("chapter_titles") or []
        bms = meta.get("bookmarks") or []
        out = []
        if isinstance(bms, list):
            for bm in bms:
                if not isinstance(bm, dict):
                    continue
                ci = bm.get("chapter_idx")
                try:
                    ci_i = int(ci)
                except Exception:
                    ci_i = -1
                item = {
                    "chapter_index": ci_i,
                    "chapter_title": str(titles[ci_i]) if 0 <= ci_i < len(titles) else "",
                    "offset": bm.get("offset"),
                    "text": bm.get("text") or bm.get("snippet") or "",
                    "note": bm.get("note") or "",
                    "created_at": bm.get("created_at") or 0,
                }
                out.append(item)
        return _json_result({"book_id": bid, "title": str(meta.get("title") or ""),
                             "count": len(out), "bookmarks": out})

    # ---------- 工具：动作（主线程执行） ----------
    def tool_open_book(self, args):
        bid, meta, _cur = self._resolve_book(args)

        def do():
            self.app.open_book(bid)
            st = self._state_snapshot()
            if not st.get("book"):
                raise RuntimeError("打开书籍失败：%s" % (meta.get("title") or bid))
            return st

        return _json_result(ui_call(self.app, do))

    def tool_goto_position(self, args):
        bid, meta, _cur = self._resolve_book(args)

        def do():
            app = self.app
            if getattr(app, "current_bid", None) != bid:
                app.open_book(bid)
            book = getattr(app, "book", None)
            if not book:
                raise RuntimeError("打开书籍失败：%s" % (meta.get("title") or bid))
            ci = int(getattr(app, "chapter_idx", 0) or 0)
            off = int(getattr(app, "char_offset", 0) or 0)
            target_ci, target_off = self._locate(book, args, ci, off)
            if (target_ci, target_off) != (ci, off) or args.get("percent") is not None \
                    or args.get("chapter_index") is not None or args.get("char_offset") is not None:
                app._goto_chapter(target_ci, target_off)
            return self._state_snapshot()

        return _json_result(ui_call(self.app, do))

    def tool_search_in_book(self, args):
        q = str(args.get("query") or "").strip()
        if not q:
            raise ValueError("query 不能为空")
        bid, meta, _cur = self._resolve_book(args)
        try:
            limit = int(args.get("limit") or 20)
        except Exception:
            limit = 20
        limit = max(1, min(100, limit))
        case_sensitive = bool(args.get("case_sensitive", False))
        book = self._book_content(bid, meta)
        needle = q if case_sensitive else q.lower()
        matches = []
        total_matches = 0
        for ci, ch in enumerate(book.chapters):
            text = ch.content or ""
            hay = text if case_sensitive else text.lower()
            pos = 0
            nlen = len(needle)
            while True:
                idx = hay.find(needle, pos)
                if idx < 0:
                    break
                total_matches += 1
                if len(matches) < limit:
                    s = max(0, idx - 40)
                    e = min(len(text), idx + nlen + 60)
                    snippet = text[s:e].replace("\n", " ")
                    matches.append({
                        "chapter_index": ci,
                        "chapter_title": str(ch.title or ""),
                        "offset": idx,
                        "snippet": snippet,
                    })
                pos = idx + max(1, nlen)
        return _json_result({
            "book_id": bid,
            "title": str(getattr(book, "title", "") or meta.get("title") or ""),
            "query": q,
            "total_matches": total_matches,
            "count": len(matches),
            "truncated": total_matches > len(matches),
            "matches": matches,
        })

    def tool_start_reading(self, args):
        bid, meta, _cur = self._resolve_book(args)

        def do():
            app = self.app
            if getattr(app, "current_bid", None) != bid:
                app.open_book(bid)
            book = getattr(app, "book", None)
            if not book:
                raise RuntimeError("打开书籍失败：%s" % (meta.get("title") or bid))
            ci = int(getattr(app, "chapter_idx", 0) or 0)
            off = int(getattr(app, "char_offset", 0) or 0)
            target_ci, target_off = self._locate(book, args, ci, off)
            has_pos = any(args.get(k) is not None for k in ("chapter_index", "char_offset", "percent"))
            if has_pos and (target_ci, target_off) != (ci, off):
                try:
                    app._tts_stop()
                except Exception:
                    pass
                app._goto_chapter(target_ci, target_off)
            app._start_tts(app.book, target_ci, target_off)
            app._set_tts_ui("playing")
            return self._state_snapshot()

        return _json_result(ui_call(self.app, do))

    def tool_pause_reading(self, args):
        def do():
            app = self.app
            if app.tts.is_playing():
                app.tts.pause()
                app._set_tts_ui("paused")
            return self._state_snapshot()
        return _json_result(ui_call(self.app, do))

    def tool_resume_reading(self, args):
        def do():
            app = self.app
            if app.tts.is_paused():
                app.tts.resume()
                app._set_tts_ui("playing")
            return self._state_snapshot()
        return _json_result(ui_call(self.app, do))

    def tool_stop_reading(self, args):
        def do():
            app = self.app
            app._tts_stop()
            return self._state_snapshot()
        return _json_result(ui_call(self.app, do))

    def tool_set_reading_speed(self, args):
        try:
            mult = float(args.get("multiplier"))
        except Exception:
            raise ValueError("multiplier 必须是 0.50~2.00 之间的数字")
        from .content_key import RATE_MIN, RATE_MAX, rate_of_multiplier, multiplier_of_rate
        if mult < RATE_MIN / 200.0 or mult > RATE_MAX / 200.0:
            raise ValueError("multiplier 超出范围：0.50~2.00")
        rate = rate_of_multiplier(mult)

        def do():
            app = self.app
            app.settings["tts_rate"] = rate
            try:
                app.tts.set_rate(rate)
            except Exception:
                pass
            try:
                app.storage.set_setting("tts_rate", rate)
            except Exception:
                pass
            try:
                app.rate_var.set(rate)
            except Exception:
                pass
            try:
                apply_display = getattr(app, "_apply_rate_display", None)
                if callable(apply_display):
                    apply_display(rate)
                else:
                    from .content_key import format_multiplier
                    app.rate_label.configure(text=format_multiplier(rate))
            except Exception:
                pass
            return {"multiplier": round(multiplier_of_rate(rate), 2), "rate": rate}
        return _json_result(ui_call(self.app, do))

    def call(self, name, args):
        if name not in TOOL_NAMES:
            raise KeyError("未知工具：%s" % name)
        args = args if isinstance(args, dict) else {}
        fn = getattr(self, "tool_" + name, None)
        if fn is None:
            raise KeyError("工具未实现：%s" % name)
        return fn(args)


# ---------------------------------------------------------------- MCP 协议与 HTTP 服务
class McpProtocol:
    """与传输无关的 JSON-RPC 2.0 消息处理。"""

    def __init__(self, app):
        self.app = app
        self.tools = McpTools(app)

    def handle_rpc(self, msg):
        """处理单条消息；notification 返回 None，request 返回响应 dict。"""
        if not isinstance(msg, dict):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32600, "message": "Invalid Request"}}
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method is None:
            return None  # 客户端发来的 response / 无 method，无需回复
        is_notification = ("id" not in msg)
        if is_notification:
            # notifications/initialized、notifications/cancelled 等：无需响应
            return None
        try:
            if method == "initialize":
                pv = str(params.get("protocolVersion") or DEFAULT_PROTOCOL)
                if pv not in SUPPORTED_PROTOCOLS:
                    pv = DEFAULT_PROTOCOL
                result = {
                    "protocolVersion": pv,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "title": "多多朗读", "version": __version__},
                    "instructions": "这是多多朗读（中文小说阅读器）的本地 MCP 接口。"
                                    "可用工具查询书架、当前阅读进度、章节正文、搜索正文、"
                                    "查看阅读统计，并可打开书、跳转位置、开始/暂停/停止语音朗读。",
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                name = params.get("name", "")
                arguments = params.get("arguments") or {}
                if name not in TOOL_NAMES:
                    return {"jsonrpc": "2.0", "id": mid,
                            "error": {"code": -32602, "message": "未知工具：%s" % name}}
                try:
                    result = self.tools.call(name, arguments)
                except Exception as e:
                    result = _text_result("调用失败：%s" % e, is_error=True)
            elif method == "resources/list":
                result = {"resources": []}
            elif method == "resources/templates/list":
                result = {"resourceTemplates": []}
            elif method == "prompts/list":
                result = {"prompts": []}
            else:
                return {"jsonrpc": "2.0", "id": mid,
                        "error": {"code": -32601, "message": "Method not found: %s" % method}}
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32603, "message": "Internal error: %s" % e}}

    def handle_payload(self, payload):
        """支持单条或批量消息。返回 list/dict；全是 notification 时返回 None。"""
        if isinstance(payload, list):
            out = []
            for m in payload:
                r = self.handle_rpc(m)
                if r is not None:
                    out.append(r)
            return out or None
        return self.handle_rpc(payload)


class _McpHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # Windows 上禁止 SO_REUSEADDR，避免同端口重复绑定
    daemon_threads = True

    def __init__(self, addr, handler, protocol_obj, state_lock, state, sessions):
        super().__init__(addr, handler)
        self.mcp_protocol = protocol_obj
        self.mcp_lock = state_lock
        self.mcp_state = state
        self.mcp_sessions = sessions  # legacy SSE: sid -> queue.Queue


class _McpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DDNovelReader-MCP/" + __version__

    def log_message(self, fmt, *args):  # 静默，不往控制台刷
        return

    # ---------- 公共 ----------
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Accept, Mcp-Session-Id, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

    def _send_json(self, code, obj=None):
        body = b""
        if obj is not None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self._cors()
            if obj is not None:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if body:
                self.wfile.write(body)
        except Exception:
            pass
        self.close_connection = True

    def _bump(self, key, n=1):
        try:
            with self.server.mcp_lock:
                self.server.mcp_state[key] = int(self.server.mcp_state.get(key, 0)) + n
        except Exception:
            pass

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length <= 0:
            return b""
        if length > 8 * 1024 * 1024:
            raise ValueError("request too large")
        return self.rfile.read(length)

    # ---------- OPTIONS ----------
    def do_OPTIONS(self):
        try:
            self.send_response(204)
            self._cors()
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
        except Exception:
            pass
        self.close_connection = True

    # ---------- GET ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path in ("/", "/health"):
            st = dict(self.server.mcp_state)
            self._send_json(200, {
                "service": "多多朗读 MCP 接口",
                "state": st.get("state"),
                "port": st.get("port"),
                "endpoints": {
                    "streamable_http": "http://127.0.0.1:%s/mcp" % st.get("port"),
                    "sse": "http://127.0.0.1:%s/sse" % st.get("port"),
                    "stdio": "多多朗读.exe --mcp-stdio",
                },
                "tools": len(TOOLS),
                "version": __version__,
            })
            return
        if path in ("/mcp", MCP_PATH):
            # Streamable HTTP 规范允许服务器在无会话时对 GET 返回 405
            self._send_json(405, {"error": "GET not supported; POST JSON-RPC to /mcp"})
            return
        if path == SSE_PATH:
            self._handle_sse(parsed)
            return
        self._send_json(404, {"error": "not found"})

    def _handle_sse(self, parsed):
        """旧版 HTTP+SSE 传输：先推 endpoint 事件，再持续推 message 事件。"""
        sid = uuid.uuid4().hex
        q = queue.Queue()
        self.server.mcp_sessions[sid] = q
        self._bump("requests")
        base_host = self.headers.get("Host") or ""
        port_now = self.server.mcp_state.get("port")
        if (not base_host) or (":" not in base_host and port_now):
            base_host = "127.0.0.1:%s" % port_now
        endpoint = "http://%s%s?session=%s" % (base_host, MESSAGES_PATH, sid)
        self.close_connection = True
        try:
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(("event: endpoint\ndata: %s\n\n" % endpoint).encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    item = q.get(timeout=12.0)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                if item is None:
                    break
                data = json.dumps(item, ensure_ascii=False)
                self.wfile.write(("event: message\ndata: %s\n\n" % data).encode("utf-8"))
                self.wfile.flush()
        except Exception:
            pass
        finally:
            try:
                self.server.mcp_sessions.pop(sid, None)
            except Exception:
                pass

    # ---------- POST ----------
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            raw = self._read_body()
        except Exception as e:
            self._send_json(413, {"jsonrpc": "2.0", "id": None,
                                  "error": {"code": -32700, "message": str(e)}})
            return
        try:
            payload = json.loads(raw.decode("utf-8", "replace")) if raw else None
        except Exception as e:
            self._send_json(400, {"jsonrpc": "2.0", "id": None,
                                  "error": {"code": -32700, "message": "Parse error: %s" % e}})
            return
        self._bump("requests")
        if path in (MCP_PATH, "/"):
            self._handle_mcp_post(payload)
            return
        if path == MESSAGES_PATH:
            qs = urllib.parse.parse_qs(parsed.query or "")
            sid = (qs.get("session") or [""])[0]
            q = self.server.mcp_sessions.get(sid)
            if q is None:
                self._send_json(404, {"error": "unknown session"})
                return
            try:
                resp = self.server.mcp_protocol.handle_payload(payload)
                if resp is not None:
                    try:
                        if "tools/call" in str(payload):
                            self._bump("tool_calls")
                    except Exception:
                        pass
                    q.put(resp if not isinstance(resp, list) else resp)
                self._send_json(202, None)
            except Exception as e:
                self._send_json(500, {"jsonrpc": "2.0", "id": None,
                                      "error": {"code": -32603, "message": str(e)}})
            return
        self._send_json(404, {"error": "not found"})

    def _handle_mcp_post(self, payload):
        if payload is None:
            self._send_json(400, {"jsonrpc": "2.0", "id": None,
                                  "error": {"code": -32600, "message": "Invalid Request"}})
            return
        try:
            resp = self.server.mcp_protocol.handle_payload(payload)
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32603, "message": "Internal error: %s" % e}}
        # 统计工具调用次数
        try:
            msgs = payload if isinstance(payload, list) else [payload]
            for m in msgs:
                if isinstance(m, dict) and m.get("method") == "tools/call":
                    self._bump("tool_calls")
        except Exception:
            pass
        if resp is None:
            # 纯 notification：按 Streamable HTTP 规范回 202 空体
            self._send_json(202, None)
            return
        self._send_json(200, resp)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in (MCP_PATH, "/"):
            self._send_json(200, {"ok": True})
            return
        self._send_json(404, {"error": "not found"})


class McpServer:
    """多多朗读内置 MCP 服务（仅本机 127.0.0.1）。"""

    def __init__(self, app, port=DEFAULT_MCP_PORT):
        self.app = app
        self.port = int(DEFAULT_MCP_PORT if port is None else port)
        self._lock = threading.Lock()
        self._httpd = None
        self._thread = None
        self._state = {
            "state": "stopped", "port": self.port, "error": "",
            "started_at": 0.0, "requests": 0, "tool_calls": 0,
            "last_error": "", "last_request_at": 0.0,
        }
        self._sessions = {}
        self._protocol = McpProtocol(app)
        self.app._mcp_server = self

    def status(self):
        with self._lock:
            return dict(self._state)

    def start(self):
        """启动服务；返回 (ok, message)。幂等。"""
        with self._lock:
            if self._state["state"] == "running" and self._httpd is not None:
                return True, ""
            self._state["state"] = "starting"
            self._state["error"] = ""
        try:
            httpd = _McpHTTPServer(
                ("127.0.0.1", self.port), _McpHandler, self._protocol,
                self._lock, self._state, self._sessions,
            )
        except OSError as e:
            msg = "端口 %d 已被占用或无法监听：%s" % (self.port, e)
            with self._lock:
                self._state["state"] = "error"
                self._state["error"] = msg
                self._state["last_error"] = msg
            return False, msg
        except Exception as e:
            msg = str(e)
            with self._lock:
                self._state["state"] = "error"
                self._state["error"] = msg
                self._state["last_error"] = msg
            return False, msg
        real_port = int(httpd.server_address[1])
        th = threading.Thread(target=self._serve, args=(httpd,),
                              name="ddreader-mcp", daemon=True)
        with self._lock:
            self._httpd = httpd
            self._thread = th
            self._state.update({
                "state": "running", "port": real_port, "started_at": time.time(),
                "error": "",
            })
        th.start()
        return True, ""

    def _serve(self, httpd):
        try:
            httpd.serve_forever(poll_interval=0.5)
        except Exception as e:
            with self._lock:
                self._state["state"] = "error"
                self._state["error"] = str(e)

    def stop(self, timeout=2.0):
        with self._lock:
            httpd = self._httpd
            self._httpd = None
            if self._state.get("state") == "running":
                self._state["state"] = "stopped"
            sessions = list(self._sessions.values())
        for q in sessions:
            try:
                q.put(None)
            except Exception:
                pass
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
        th = self._thread
        if th is not None and th.is_alive():
            try:
                th.join(timeout=timeout)
            except Exception:
                pass
        self._thread = None


# ---------------------------------------------------------------- stdio 桥
def load_mcp_port():
    """读取本机设置里的 MCP 端口（默认 8932）；只读 library.json，不创建文件。"""
    try:
        env = os.environ.get("DD_MCP_PORT")
        if env:
            p = int(env)
            if 1024 <= p <= 65535:
                return p
    except Exception:
        pass
    port = DEFAULT_MCP_PORT
    try:
        from .storage import data_dir
        p = os.path.join(data_dir(), "library.json")
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            v = int(((data.get("settings") or {}).get("mcp_port") or DEFAULT_MCP_PORT))
            if 1024 <= v <= 65535:
                port = v
    except Exception:
        pass
    return port


def _post_local(port, payload, timeout=60.0):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    conn = HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        conn.request("POST", MCP_PATH, body=body, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        })
        resp = conn.getresponse()
        raw = resp.read()
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def run_stdio_bridge(port=None, stdin=None, stdout=None):
    """stdio MCP 桥：读 stdin 的 JSON-RPC 行，转发到本机多多朗读 MCP HTTP 服务，
    再把响应按行写到 stdout。供只支持 command/args 启动的 AI 客户端使用。"""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for stream, enc in ((stdin, "utf-8"), (stdout, "utf-8")):
        try:
            stream.reconfigure(encoding=enc)
        except Exception:
            pass
    if port is None:
        port = load_mcp_port()
    for line in stdin:
        line = (line or "").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        is_req = False
        if isinstance(msg, dict):
            is_req = "id" in msg and "method" in msg
        elif isinstance(msg, list):
            is_req = any(isinstance(m, dict) and "id" in m and "method" in m for m in msg)
        try:
            resp = _post_local(port, msg)
        except Exception as e:
            if not is_req:
                continue
            resp = {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                    "error": {"code": -32000,
                              "message": "连接本机多多朗读 MCP 服务失败（请先打开多多朗读并在设置中启用 MCP 接口）：%s" % e}}
        if resp is None:
            continue
        try:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
        except Exception:
            break
