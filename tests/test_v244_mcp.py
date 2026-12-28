# -*- coding: utf-8 -*-
"""v2.4.4：通用 MCP 接口（Streamable HTTP / 旧版 SSE / stdio 桥）协议与工具测试。"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novelreader.book_loader import BookContent, Chapter
from novelreader.mcp_server import (
    McpProtocol, McpServer, TOOL_NAMES, run_stdio_bridge, _post_local,
)
from novelreader.storage import DEFAULT_SETTINGS

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


class _FakeTTS:
    def __init__(self):
        self._state = "idle"
        self._edge_voice = "zh-CN-XiaoxiaoNeural"
        self._backend = "edge"
        self._external_voice = None
        self.rate = 200

    def is_playing(self):
        return self._state == "playing"

    def is_paused(self):
        return self._state == "paused"

    def pause(self):
        if self._state == "playing":
            self._state = "paused"

    def resume(self):
        if self._state == "paused":
            self._state = "playing"

    def stop(self):
        self._state = "idle"

    def set_rate(self, r):
        self.rate = int(r)


class _FakeStorage:
    def __init__(self, books, contents):
        self._books = books
        self._contents = contents
        self.saved = {}

    def all_books(self):
        return self._books

    def get_book(self, bid):
        return self._books.get(bid)

    def read_cache(self, bid, any_version=True):
        b = self._contents.get(bid)
        return b.to_dict() if b is not None else None

    def set_setting(self, k, v):
        self.saved[k] = v


class _FakeVar:
    def __init__(self):
        self.value = None

    def set(self, v):
        self.value = v


class _FakeLabel:
    def __init__(self):
        self.text = ""

    def configure(self, **kw):
        self.text = kw.get("text", self.text)


class _FakeStats:
    def snapshot(self):
        return {"today": {"speak": 10.0, "chars": 100, "app": 60.0}, "streak": 2}


class _FakeApp:
    def __init__(self):
        self.books = {
            "b1": {
                "id": "b1", "title": "测试书一", "author": "作者甲", "format": "txt",
                "chapter_titles": ["第一章 开端", "第二章 发展"], "total_chars": 20,
                "progress": {"chapter_idx": 0, "char_offset": 2, "percent": 10.0},
                "tags": ["玄幻"], "status": "reading", "last_read_at": 100.0,
                "bookmarks": [{"chapter_idx": 1, "offset": 3, "text": "找到关键词",
                               "note": "备注一", "created_at": 5.0}],
            },
            "b2": {
                "id": "b2", "title": "测试书二", "author": "作者乙", "format": "txt",
                "chapter_titles": ["序章"], "total_chars": 6,
                "progress": {"chapter_idx": 0, "char_offset": 0, "percent": 0.0},
                "tags": [], "status": "unread", "last_read_at": 50.0,
            },
        }
        self.b1 = BookContent("测试书一", "作者甲", "txt", [
            Chapter("第一章 开端", "这是第一句话。这里有目标词。"),
            Chapter("第二章 发展", "第二章继续。找到关键词在这里。"),
        ])
        self.b2 = BookContent("测试书二", "作者乙", "txt", [Chapter("序章", "另一本书。")])
        self.storage = _FakeStorage(self.books, {"b1": self.b1, "b2": self.b2})
        self.settings = {"tts_rate": 200}
        self.current_bid = "b1"
        self.book = self.b1
        self.chapter_idx = 0
        self.char_offset = 2
        self.tts = _FakeTTS()
        self.stats = _FakeStats()
        self.rate_var = _FakeVar()
        self.rate_label = _FakeLabel()
        self.ui_state = "stopped"
        self.flashes = []
        self._mcp_ui_queue = None  # 测试场景：ui_call 直接执行
        self._mcp_server = None

    def open_book(self, bid):
        b = {"b1": self.b1, "b2": self.b2}.get(bid)
        if not b:
            return
        self.current_bid = bid
        self.book = b
        meta = self.books.get(bid, {})
        prog = meta.get("progress") or {}
        self.chapter_idx = int(prog.get("chapter_idx", 0))
        self.char_offset = int(prog.get("char_offset", 0))

    def _goto_chapter(self, ci, off=0):
        if not self.book:
            return
        ci = max(0, min(int(ci), len(self.book.chapters) - 1))
        self.chapter_idx = ci
        self.char_offset = int(off)

    def _start_tts(self, book, ci, off, keep_prefetch=False):
        self.book = book
        self.chapter_idx = int(ci)
        self.char_offset = int(off)
        self.tts._state = "playing"

    def _tts_stop(self):
        self.tts.stop()

    def _set_tts_ui(self, state):
        self.ui_state = state
        if state == "playing":
            self.tts._state = "playing"
        elif state == "paused":
            self.tts._state = "paused"
        elif state == "stopped":
            self.tts._state = "idle"

    def _flash_status(self, msg):
        self.flashes.append(msg)


def _text_of(resp):
    return resp["result"]["content"][0]["text"]


def _json_of(resp):
    return json.loads(_text_of(resp))


app = _FakeApp()
proto = McpProtocol(app)

# 1) 协议握手 / 能力 / 工具列表
check("设置默认开启 MCP 且端口 8932",
      DEFAULT_SETTINGS.get("mcp_enabled") is True and DEFAULT_SETTINGS.get("mcp_port") == 8932)
r = proto.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                 "clientInfo": {"name": "test", "version": "1"}}})
check("initialize 返回协议版本与服务器信息",
      r["result"]["protocolVersion"] == "2025-03-26"
      and r["result"]["serverInfo"]["name"] == "DDNovelReader"
      and "tools" in r["result"]["capabilities"], str(r))
check("notifications/initialized 不返回响应",
      proto.handle_rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None)
check("ping 返回空对象", proto.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"] == {})
r = proto.handle_rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
names = {t["name"] for t in r["result"]["tools"]}
want = {"get_bookshelf", "get_current_reading", "get_chapters", "get_chapter_content",
        "get_reading_context", "open_book", "goto_position", "search_in_book",
        "list_bookmarks", "start_reading", "pause_reading", "resume_reading",
        "stop_reading", "get_reading_stats", "set_reading_speed", "get_app_info"}
check("tools/list 暴露通用阅读/朗读工具且有 inputSchema",
      want.issubset(names) and all("inputSchema" in t and "description" in t
                                   for t in r["result"]["tools"]),
      str(sorted(names)))
check("未知 method 返回 -32601",
      proto.handle_rpc({"jsonrpc": "2.0", "id": 9, "method": "no/such"})["error"]["code"] == -32601)


def call(name, args=None):
    return proto.handle_rpc({"jsonrpc": "2.0", "id": 100, "method": "tools/call",
                             "params": {"name": name, "arguments": args or {}}})


# 2) 查询类工具
res = _json_of(call("get_bookshelf"))
check("get_bookshelf 返回书架列表与进度", res["total"] == 2 and res["books"][0]["book_id"] == "b1"
      and res["books"][0]["percent"] == 10.0, str(res)[:200])
res = _json_of(call("get_bookshelf", {"query": "作者乙"}))
check("get_bookshelf 按关键词筛选", res["count"] == 1 and res["books"][0]["book_id"] == "b2")
res = _json_of(call("get_current_reading"))
check("get_current_reading 返回当前章节/进度/朗读状态",
      res["book"]["book_id"] == "b1" and res["book"]["chapter_title"] == "第一章 开端"
      and res["reading_state"] == "idle", str(res)[:200])
res = _json_of(call("get_chapters", {"book_id": "b1"}))
check("get_chapters 返回目录", res["total"] == 2 and res["chapters"][1]["title"] == "第二章 发展")
res = _json_of(call("get_chapter_content", {"book_id": "b2", "chapter_index": 0}))
check("get_chapter_content 读取非当前书章节正文",
      res["content"] == "另一本书。" and res["chapter_title"] == "序章")
res = _json_of(call("get_chapter_content", {"chapter_index": 1}))
check("get_chapter_content 默认当前书 + 支持负下标",
      res["content"].startswith("第二章继续") and res["chapter_index"] == 1)
res = _json_of(call("get_chapter_content", {"chapter_index": -1, "max_chars": 4}))
check("get_chapter_content max_chars 截断标记", res["truncated"] is True and len(res["content"]) == 4)
res = _json_of(call("get_reading_context", {"before": 3, "after": 5}))
check("get_reading_context 返回当前位置上下文窗口",
      res["book"]["window_start"] == 0 and "target" not in res["book"]["text"]
      and "第一句话" in res["book"]["text"], str(res["book"])[:200])
res = _json_of(call("search_in_book", {"query": "目标词"}))
check("search_in_book 搜索当前书", res["total_matches"] == 1
      and res["matches"][0]["chapter_index"] == 0 and res["matches"][0]["offset"] == 10,
      str(res))
res = _json_of(call("search_in_book", {"query": "关键词", "book_id": "b1"}))
check("search_in_book 跨章搜索", res["total_matches"] == 1
      and res["matches"][0]["chapter_index"] == 1)
res = _json_of(call("list_bookmarks"))
check("list_bookmarks 返回书签与章节标题",
      res["count"] == 1 and res["bookmarks"][0]["chapter_title"] == "第二章 发展"
      and res["bookmarks"][0]["note"] == "备注一", str(res))
res = _json_of(call("get_reading_stats"))
check("get_reading_stats 返回统计", res.get("streak") == 2)
res = _json_of(call("get_app_info"))
check("get_app_info 返回应用与 MCP 信息", "version" in res and res["current"]["book"]["book_id"] == "b1")

# 3) 动作类工具
res = _json_of(call("open_book", {"title": "测试书二"}))
check("open_book 按书名打开", app.current_bid == "b2" and res["book"]["book_id"] == "b2")
res = _json_of(call("goto_position", {"book_id": "b1", "chapter_index": 1, "char_offset": 3}))
check("goto_position 跳章并定位", app.current_bid == "b1" and app.chapter_idx == 1
      and app.char_offset == 3 and res["book"]["chapter_index"] == 1)
res = _json_of(call("goto_position", {"book_id": "b1", "percent": 50}))
check("goto_position 按百分比定位", app.current_bid == "b1" and res["book"]["percent"] > 40
      and res["book"]["percent"] < 60, str(res["book"]))
res = _json_of(call("start_reading", {"book_id": "b1", "chapter_index": 0, "char_offset": 1}))
check("start_reading 从指定位置开始朗读", app.tts._state == "playing"
      and app.chapter_idx == 0 and app.char_offset == 1 and res["reading_state"] == "playing")
res = _json_of(call("pause_reading"))
check("pause_reading 暂停", app.tts._state == "paused" and res["reading_state"] == "paused")
res = _json_of(call("resume_reading"))
check("resume_reading 继续", app.tts._state == "playing" and res["reading_state"] == "playing")
res = _json_of(call("stop_reading"))
check("stop_reading 停止", app.tts._state == "idle" and res["reading_state"] == "idle")
res = _json_of(call("set_reading_speed", {"multiplier": 1.25}))
check("set_reading_speed 设置语速", app.settings["tts_rate"] == 250
      and app.storage.saved.get("tts_rate") == 250 and res["multiplier"] == 1.25)
r = call("set_reading_speed", {"multiplier": 9})
check("set_reading_speed 越界返回 isError", r["result"]["isError"] is True)
r = proto.handle_rpc({"jsonrpc": "2.0", "id": 101, "method": "tools/call",
                      "params": {"name": "no_such_tool", "arguments": {}}})
check("未知工具返回 -32602 错误", r["error"]["code"] == -32602)

# 4) HTTP（Streamable HTTP）往返 + GET / 状态页
app._mcp_server = None
srv = McpServer(app, port=0)
ok, msg = srv.start()
check("MCP HTTP 服务可启动", ok and srv.status()["state"] == "running", msg)
port = srv.status()["port"]
h1 = _post_local(port, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05"}})
check("HTTP POST /mcp initialize 正常", h1 and h1["result"]["serverInfo"]["name"] == "DDNovelReader")
h2 = _post_local(port, {"jsonrpc": "2.0", "method": "notifications/initialized"})
check("HTTP notification 返回空（202）", h2 is None)
h3 = _post_local(port, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
check("HTTP tools/list 正常", h3 and len(h3["result"]["tools"]) == len(TOOL_NAMES))
h4 = _post_local(port, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "get_current_reading", "arguments": {}}})
check("HTTP tools/call 正常", h4 and "测试书" in _text_of(h4))

# 5) stdio 桥：转发 initialize + notification + tools/call
inp = io.StringIO("\n".join([
    json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"}}),
    json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "get_bookshelf", "arguments": {}}}),
]) + "\n")
out = io.StringIO()
run_stdio_bridge(port=port, stdin=inp, stdout=out)
lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
resps = [json.loads(ln) for ln in lines]
check("stdio 桥按行转发并只回请求响应", len(resps) == 2
      and resps[0]["id"] == 1 and resps[1]["id"] == 2, out.getvalue()[:200])
check("stdio 桥 tools/call 返回书架", resps and resps[1]["result"]["content"][0]["type"] == "text"
      and "测试书一" in resps[1]["result"]["content"][0]["text"])
srv.stop()
check("MCP 服务可停止", srv.status()["state"] == "stopped")

# 6) 旧版 SSE：GET /sse 拿 endpoint，POST /messages 推进 message 事件
srv2 = McpServer(app, port=0)
ok2, _ = srv2.start()
port2 = srv2.status()["port"]
sse_ok = False
try:
    from http.client import HTTPConnection
    conn = HTTPConnection("127.0.0.1", port2, timeout=5)
    conn.request("GET", "/sse")
    resp = conn.getresponse()
    buf = b""
    t0 = time.time()
    while b"\n\n" not in buf and time.time() - t0 < 3:
        line = resp.fp.readline()
        if not line:
            break
        buf += line
    text = buf.decode("utf-8", "replace")
    endpoint = ""
    for ln in text.splitlines():
        if ln.startswith("data:"):
            endpoint = ln[5:].strip()
    if "/messages?session=" in endpoint:
        path = endpoint.split("127.0.0.1:%d" % port2, 1)[-1]
        r2 = _post_local(port2, {"jsonrpc": "2.0", "id": 7, "method": "ping"})
        # ping 是普通请求，走 /mcp；这里用 /messages 发 tools/list 检查 SSE 推回
        body = json.dumps({"jsonrpc": "2.0", "id": 8, "method": "tools/list"}).encode("utf-8")
        c2 = HTTPConnection("127.0.0.1", port2, timeout=5)
        c2.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        rr = c2.getresponse()
        rr.read()
        c2.close()
        t0 = time.time()
        got = b""
        while time.time() - t0 < 3:
            line = resp.fp.readline()
            if not line:
                break
            got += line
            if line.strip() == b"" and b"event: message" in got:
                break
        sse_ok = b"event: message" in got and b'"id": 8' in got
    conn.close()
except Exception as e:
    sse_ok = False
    print("sse test error:", e)
srv2.stop()
check("旧版 SSE 端点事件与消息推送可用", sse_ok)

print("RESULT:", "PASS" if not FAIL else "FAIL %d" % len(FAIL))
sys.exit(0 if not FAIL else 1)
