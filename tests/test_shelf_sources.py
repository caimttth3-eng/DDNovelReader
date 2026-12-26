# -*- coding: utf-8 -*-
"""新书架与 Legado 书源核心测试（无需启动 GUI）。"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from novelreader import legado_rule
from novelreader.book_source import (
    BookSource, BookSourceEngine, BookSourceStore, SourceResponse,
)
from novelreader import shelf_meta
from novelreader.storage import Storage

PASS = 0
FAIL = []


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("  [PASS]", name)
    else:
        FAIL.append(name)
        print("  [FAIL]", name, detail)


class FakeHTTP:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def fetch(self, url, method="GET", headers=None, body=None, timeout=None):
        self.calls.append((url, method))
        if url in self.pages:
            return SourceResponse(200, self.pages[url], url)
        return SourceResponse(404, "", url)


SOURCE_JSON = [{
    "bookSourceName": "测试书源",
    "bookSourceUrl": "http://t.local",
    "bookSourceGroup": "测试",
    "bookSourceType": 0,
    "enabled": True,
    "searchUrl": "http://t.local/search?q={{key}}",
    "header": {"X-Test": "1"},
    "ruleSearch": {
        "bookList": "class.item",
        "name": "class.name@text",
        "author": "class.author@text",
        "kind": "class.kind@text",
        "lastChapter": "class.last@text",
        "bookUrl": "tag.a.0@href",
    },
    "ruleBookInfo": {
        "name": "class.bt@text",
        "author": "class.ba@text",
        "intro": "id.intro@text",
        "tocUrl": "class.toc.0@href",
    },
    "ruleToc": {
        "chapterList": "class.ch",
        "chapterName": "text",
        "chapterUrl": "href",
    },
    "ruleContent": {
        "content": "id.content@html",
        "nextContentUrl": "id.next@href",
        "replaceRegex": "##广告##",
    },
}]

SEARCH_HTML = """<html><body>
<div class="item"><a href="/book/1"><span class="name">星火</span></a>
<span class="author">作者甲</span><span class="kind">科幻</span>
<span class="last">第二章</span></div>
<div class="item"><a href="/book/2"><span class="name">星火</span></a>
<span class="author">作者甲</span></div>
</body></html>"""

DETAIL_HTML = """<html><body><h1 class="bt">星火</h1><span class="ba">作者甲</span>
<div id="intro">这是一本测试书</div><a class="toc" href="/toc/1">目录</a></body></html>"""

TOC_HTML = """<html><body>
<a class="ch" href="/c/1">第一章 起点</a>
<a class="ch" href="/c/2">第二章 终点</a>
</body></html>"""

C1_HTML = """<html><body><div id="content">正文一<br>第二行广告文字</div>
<a id="next" href="/c/1_2">下一页</a></body></html>"""
C1B_HTML = """<html><body><div id="content">正文一续页</div></body></html>"""
C2_HTML = """<html><body><div id="content">正文二</div></body></html>"""


def main():
    print("== 规则引擎 ==")
    src = BookSource.parse_list(json.dumps(SOURCE_JSON, ensure_ascii=False))[0]
    check("书源解析/可用", src is not None and src.supported, getattr(src, "unsupported_reason", ""))
    check("书源字段", src.name == "测试书源" and src.group == "测试" and src.enabled)
    js = BookSource.parse_list(json.dumps([{
        "bookSourceName": "JS源", "bookSourceUrl": "http://js.local",
        "ruleSearch": {"name": "@js:result"},
    }], ensure_ascii=False))[0]
    check("JS 书源标记不支持", (not js.supported) and "JS" in js.unsupported_reason)
    login = BookSource.parse_list(json.dumps([{
        "bookSourceName": "登录源", "bookSourceUrl": "http://l.local", "loginUi": [{"x": 1}],
    }], ensure_ascii=False))[0]
    check("登录书源标记不支持", (not login.supported) and "登录" in login.unsupported_reason)

    doc = legado_rule.parse_html(SEARCH_HTML)
    check("默认语法 class", legado_rule.rule_str(doc, "class.item.0@class.name@text") == "星火")
    check("XPath", legado_rule.rule_str(doc, "@xpath://div[@class='item'][1]/a/span/text()") == "星火")
    check("CSS", legado_rule.rule_str(doc, "@css:div.item .author@text") == "作者甲")
    jdoc = {"data": {"list": [{"name": "甲"}, {"name": "乙"}]}}
    check("JSONPath", legado_rule.rule_str(jdoc, "@json:$.data.list[*].name") == "甲")
    check("替换规则", legado_rule.rule_str(doc, "class.name@text##星火##火花") == "火花")

    print("== 搜索/详情/目录/正文/下载 ==")
    pages = {
        "http://t.local/search?q=%E6%98%9F%E7%81%AB": SEARCH_HTML,
        "http://t.local/book/1": DETAIL_HTML,
        "http://t.local/toc/1": TOC_HTML,
        "http://t.local/c/1": C1_HTML,
        "http://t.local/c/1_2": C1B_HTML,
        "http://t.local/c/2": C2_HTML,
    }
    http = FakeHTTP(pages)
    eng = BookSourceEngine(http=http)
    res = eng.search(src, "星火")
    check("搜索两条不同书链接", len(res) == 2, str([(r.name, r.author, r.book_url) for r in res]))
    if res:
        r = res[0]
        check("搜索结果字段", r.name == "星火" and r.author == "作者甲" and r.kind == "科幻"
              and r.last_chapter == "第二章" and r.book_url == "http://t.local/book/1", str(vars(r)))
        info = eng.book_info(src, r.book_url, fallback=r)
        check("详情字段", info.name == "星火" and info.author == "作者甲" and info.intro == "这是一本测试书"
              and info.toc_url == "http://t.local/toc/1", str(vars(info)))
        toc = eng.chapters(src, info, r.book_url)
        check("目录两章", len(toc) == 2 and toc[0].name == "第一章 起点"
              and toc[0].url == "http://t.local/c/1", str([(c.name, c.url) for c in toc]))
        txt = eng.content(src, "http://t.local/c/1", "第一章")
        check("正文多页+清理", "正文一" in txt and "正文一续页" in txt and "广告" not in txt, repr(txt))
        prog = []
        full = eng.download_book(src, info, r.book_url, on_progress=lambda d, t, n: prog.append((d, t)))
        check("整本抓取", "第一章 起点" in full and "第二章 终点" in full and "正文二" in full, full[:160])
        check("抓取进度回调", any(d == 2 and t == 2 for d, t in prog), str(prog))

    print("== 书源存储 ==")
    tmp = tempfile.mkdtemp(prefix="dd_src_")
    try:
        p = os.path.join(tmp, "book_sources.json")
        store = BookSourceStore(path=p)
        n1 = store.import_text(json.dumps(SOURCE_JSON, ensure_ascii=False))
        n2 = store.import_text(json.dumps(SOURCE_JSON, ensure_ascii=False))
        check("导入书源", n1 == 1 and n2 == 0, f"{n1}/{n2}")
        store.set_enabled(store.sources[0].id, False)
        store2 = BookSourceStore(path=p)
        store2.load(force=True)
        check("停用状态持久化", len(store2.sources) == 1 and store2.sources[0].enabled is False)
        check("停用后不在可用列表", len(store2.enabled_sources) == 0)
        store2.set_enabled(store2.sources[0].id, True)
        store2.remove(store2.sources[0].id)
        check("删除书源", len(store2.sources) == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("== 内置默认书源与多行 searchUrl ==")
    from novelreader.default_book_sources import DEFAULT_BOOK_SOURCES_JSON
    defaults = BookSource.parse_list(DEFAULT_BOOK_SOURCES_JSON, start_id=1)
    check("内置书源数量与兼容性", len(defaults) >= 8 and all(s.supported for s in defaults),
          f"n={len(defaults)} bad={[s.name for s in defaults if not s.supported]}")
    check("内置书源默认启用并分组内置", all(s.enabled and s.group == "内置" for s in defaults))
    tmpdef = tempfile.mkdtemp(prefix="dd_default_src_")
    old_env = os.environ.get("DOUBAO_NOVEL_DATA")
    try:
        os.environ["DOUBAO_NOVEL_DATA"] = tmpdef
        seeded = BookSourceStore()
        loaded = seeded.load(force=True)
        check("首次加载自动写入内置书源", len(loaded) == len(defaults)
              and os.path.exists(os.path.join(tmpdef, "book_sources.json")))
        seeded2 = BookSourceStore()
        seeded2.load(force=True)
        seeded2.clear()
        seeded3 = BookSourceStore()
        seeded3.load(force=True)
        check("清空后不再重新塞入内置书源", len(seeded3.sources) == 0)
    finally:
        if old_env is None:
            os.environ.pop("DOUBAO_NOVEL_DATA", None)
        else:
            os.environ["DOUBAO_NOVEL_DATA"] = old_env
        shutil.rmtree(tmpdef, ignore_errors=True)

    check("文件名非法字符与多行标题清理",
          __import__("novelreader.book_source_ui", fromlist=["_clean_book_title"])._clean_book_title(
              "归来做凡人\n分类：都市\n作者：笔尖逐梦\n最新章节：第023章") == "归来做凡人"
          and __import__("novelreader.book_source_ui", fromlist=["_clean_book_title"])._clean_book_title(
              'A/B:C*D?"E<F>G|H') == "A_B_C_D_E_F_G_H")

    ml = json.loads(json.dumps(SOURCE_JSON[0]))
    ml["searchUrl"] = 'http://t.local/search.php,{\n "method":"POST",\n "body":"searchkey={{key}}&page={{page}}"\n}'
    s_ml = BookSource.from_json(ml, 99)
    eng_ml = BookSourceEngine(http=FakeHTTP({}))
    url, method, body, headers, unsup = eng_ml._build_search_request(s_ml, "诡 秘", 2)
    check("多行 searchUrl 选项解析为 POST", method == "POST" and not unsup
          and body == "searchkey=%E8%AF%A1%20%E7%A7%98&page=2", f"{method}/{body}")

    print("== 发现页/分类浏览/检测 ==")
    ex = json.loads(json.dumps(SOURCE_JSON[0]))
    ex["exploreUrl"] = json.dumps([
        {"title": "玄幻", "url": "/sort/1/{{page}}.html"},
        {"title": "科幻", "url": "/sort/2/{{page}}.html"},
    ], ensure_ascii=False)
    s_ex = BookSource.from_json(ex, 98)
    cats = s_ex.explore_categories()
    check("exploreUrl JSON 解析分类", len(cats) == 2 and cats[0][0] == "玄幻"
          and cats[0][1] == "http://t.local/sort/1/1.html", str(cats))
    ex2 = json.loads(json.dumps(SOURCE_JSON[0]))
    ex2["exploreUrl"] = "玄幻::/sort/1/{{page}}.html\n科幻::{{(page-1)*20}}/sort2.html"
    cats2 = BookSource.from_json(ex2, 97).explore_categories()
    check("exploreUrl 文本与页码表达式解析", len(cats2) == 2
          and cats2[1][1] == "http://t.local/0/sort2.html", str(cats2))
    ex3 = json.loads(json.dumps(SOURCE_JSON[0]))
    ex3["exploreUrl"] = "@js:sort=[]"
    check("JS 动态发现页静态解析返回空", BookSource.from_json(ex3, 96).explore_categories() == [])
    ex_page = """<html><body>
    <div class="item"><a href="/book/9"><span class="name">分类书</span></a>
    <span class="author">作者乙</span><span class="kind">玄幻</span>
    <span class="last">第九章</span></div></body></html>"""
    eng_ex = BookSourceEngine(http=FakeHTTP({"http://t.local/sort/1/1.html": ex_page}))
    ex_res = eng_ex.explore(s_ex, cats[0][1])
    check("分类页抓取书籍", len(ex_res) == 1 and ex_res[0].name == "分类书"
          and ex_res[0].book_url == "http://t.local/book/9", str([vars(r) for r in ex_res]))
    check("书源检测可用", eng_ex.check_source(s_ex, "星火")[0] is False)  # FakeHTTP 未提供搜索页
    eng_ok = BookSourceEngine(http=FakeHTTP({
        "http://t.local/search?q=%E6%98%9F%E7%81%AB": SEARCH_HTML,
    }))
    ok, cnt, msg = eng_ok.check_source(s_ex, "星火")
    check("书源检测返回结果数", ok and cnt == 2, f"{ok}/{cnt}/{msg}")

    print("== 书架元数据/筛选/封面 ==")
    meta = {"title": "星火", "author": "作者甲", "series": "银河", "series_index": 2,
            "tags": ["科幻", "测试"], "publisher": "某社", "progress": {"percent": 12.0}}
    check("搜索命中书名", shelf_meta.book_matches(meta, "星火"))
    check("搜索命中作者", shelf_meta.book_matches(meta, "作者甲"))
    check("搜索命中标签", shelf_meta.book_matches(meta, "科幻"))
    check("筛选在读按进度推断", shelf_meta.book_matches(meta, status="reading"))
    check("筛选未读不命中", not shelf_meta.book_matches(meta, status="unread"))
    check("标签规范化去重", shelf_meta.normalize_tags("科幻，测试;科幻") == ["科幻", "测试"])
    rows = [{"id": "a", "title": "B", "progress": 50, "size": 10, "time": 1},
            {"id": "b", "title": "A", "progress": 90, "size": 20, "time": 2}]
    check("按进度排序", [r["id"] for r in shelf_meta.sort_books(rows, "progress", True)] == ["b", "a"])
    check("按书名排序", [r["id"] for r in shelf_meta.sort_books(rows, "title", False)] == ["b", "a"])

    tmp2 = tempfile.mkdtemp(prefix="dd_shelf_")
    try:
        cover = shelf_meta.ensure_cover("book1", {"title": "星火", "author": "作者甲"}, tmp2)
        check("默认封面生成", bool(cover) and os.path.exists(cover) and os.path.getsize(cover) > 1000, str(cover))
        # 元数据存储
        os.environ["DOUBAO_NOVEL_DATA"] = os.path.join(tmp2, "data")
        st = Storage()
        bid = st.add_book({"id": "book_test_1", "title": "星火", "content_key": "k1", "total_chars": 100})
        st.update_book_meta(bid, {"author": "作者甲", "tags": "科幻,测试",
                                  "series": "银河", "series_index": 2, "rating": 4.5,
                                  "status": "reading"})
        m = st.get_book(bid)
        check("元数据写回与归一化", m["author"] == "作者甲" and m["tags"] == ["科幻", "测试"]
              and m["rating"] == 4.5 and m["status"] == "reading", str(m))
        st2 = Storage()
        m2 = st2.get_book(bid)
        check("元数据持久化", m2["series"] == "银河" and m2["tags"] == ["科幻", "测试"])
    finally:
        os.environ.pop("DOUBAO_NOVEL_DATA", None)
        shutil.rmtree(tmp2, ignore_errors=True)

    print("\nRESULT:", "ALL PASS" if not FAIL else "FAIL %d: %s" % (len(FAIL), FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())