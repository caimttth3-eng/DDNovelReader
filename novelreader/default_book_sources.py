# -*- coding: utf-8 -*-
"""内置 Legado 书源（来自公开书源合集 luanmuc/legado-book-sources，经本程序实测搜索/详情/目录/正文）。"""

DEFAULT_BOOK_SOURCES_JSON = r"""[
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "笔趣阁6",
  "bookSourceType": 0,
  "bookSourceUrl": "http://m.bbiquge.net",
  "customButton": false,
  "customOrder": 17,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "eventListener": false,
  "lastUpdateTime": 1751331522171,
  "respondTime": 1339,
  "ruleBookInfo": {
   "author": ".pt-info.0@a@text",
   "coverUrl": ".baseinfo@img@src",
   "init": "",
   "intro": ".intro@text",
   "kind": ".pt-info.1@a@text",
   "lastChapter": ".ptm-list-view-cell.0@text",
   "name": ".pt-name.0@a@text",
   "tocUrl": ".ptm-card-footer@a@href"
  },
  "ruleContent": {
   "content": ".chaptercontent@p@html",
   "nextContentUrl": "text.下一页@href"
  },
  "ruleExplore": {},
  "ruleSearch": {
   "author": ".pt-info.0@a@text",
   "bookList": ".pt-novel",
   "bookUrl": ".pt-name@a@href",
   "checkKeyWord": "之上",
   "kind": ".pt-info.1@a@text",
   "lastChapter": ".ptm-text-cut@text",
   "name": ".pt-name@a@text"
  },
  "ruleToc": {
   "chapterList": ".ptm-list-view-cell",
   "chapterName": "a@text",
   "chapterUrl": "a@href",
   "nextTocUrl": "text.下一页@href"
  },
  "searchUrl": "http://m.bbiquge8.net/search.html?searchkey={{key}}",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "笔趣阁14",
  "bookSourceType": 0,
  "bookSourceUrl": "http://m.iinbqg.com/",
  "concurrentRate": "3",
  "customButton": false,
  "customOrder": 25,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "eventListener": false,
  "exploreUrl": "@js:\nsort=[];\npush=(title,url,type1,type2)=>sort.push({\n\t\ttitle: title,\n\t\turl: url,\n\t\tstyle: {\n\t\t\t\tlayout_flexGrow: type1,\n\t\t\t\tlayout_flexBasisPercent: type2\n\t\t\t}\n\t});\npush(\"全部🌊分类\",null,1,1)\npush(\"🌊全本🌊\",`/quanben.html`,1,1)\n\tarList=[\"玄幻\",\"修真\",\"都市\",\"穿越\",\"网游\",\"科幻\",\"其他\"]\n\tarList.map((tag,uri)=>{\n\t\turl=`/xclass/${uri+1}/{{page}}.html`;\n\t\tpush(tag, url, 1, 0.25);\n\t\t});\n//java.log(JSON.stringify(sort))\nJSON.stringify(sort)",
  "header": "{\n  \"User-Agent\": \"Mozilla/5.0 (Linux; Android 15; V2304A Build/AP3A.240905.015.A2; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.6478.71 Mobile Safari/537.36\",\n  \"sec-ch-ua-platform\": \"Android\",\n  \"origin\": \"http://m.iinbqg.com/\",\n  \"x-requested-with\": \"cn.mujiankeji.mbrowser\",\n  \"referer\": \"http://m.iinbqg.com/\",\n  \"accept-language\": \"zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7\"\n}\n",
  "lastUpdateTime": 1786407949130,
  "respondTime": 5679,
  "ruleBookInfo": {
   "author": "[property=\"og:novel:author\"]@content",
   "coverUrl": "[property=\"og:image\"]@content",
   "intro": "[property=\"og:description\"]@content##\\s",
   "kind": "[property~=category|status|update_time]@content",
   "lastChapter": "[property~=las?test_chapter_name]@content",
   "name": "[property=\"og:novel:book_name\"]@content",
   "tocUrl": "text.查看更多章节@href"
  },
  "ruleContent": {
   "content": "#chaptercontent@html",
   "nextContentUrl": "text.下ー页@href",
   "replaceRegex": "##.*手机版网址.*|.*加入书签.*|.*本章未完.*|第(.*?)章.*"
  },
  "ruleExplore": {
   "author": "span.0@text&&.s3@text",
   "bookList": ".item&&ul@li",
   "bookUrl": "a.0@href",
   "coverUrl": "img@src",
   "intro": "dd@text",
   "kind": ".s1@text",
   "name": "a.1@text&&.s2@text"
  },
  "ruleSearch": {
   "author": ".author@text",
   "bookList": ".bookbox",
   "bookUrl": "a.0@href",
   "coverUrl": "img@src",
   "kind": ".cat@text",
   "lastChapter": "a.-1@text",
   "name": "h4@text"
  },
  "ruleToc": {
   "chapterList": "dl@dd!0",
   "chapterName": "a@text",
   "chapterUrl": "a@href"
  },
  "searchUrl": "/s.php?q={{key}}",
  "weight": 0
 },
 {
  "bookSourceComment": "Edward",
  "bookSourceGroup": "内置",
  "bookSourceName": "笔趣阁18",
  "bookSourceType": 0,
  "bookSourceUrl": "http://m.xbiqusa.info/",
  "customButton": false,
  "customOrder": 29,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "eventListener": false,
  "lastUpdateTime": 1691419973911,
  "respondTime": 8652,
  "ruleBookInfo": {
   "coverUrl": ".synopsisArea_detail img@src",
   "init": "",
   "intro": ".review@textNodes",
   "tocUrl": ".btn a@href"
  },
  "ruleContent": {
   "content": ".ReadAjax_content@html",
   "nextContentUrl": "text.下一页@href",
   "replaceRegex": "##『章节.*举报』|天才一秒记住本站地址.*最快更新！无广告！|（本章.*阅读）|『加入.*阅读』|.*\\(第.*/3页\\)|"
  },
  "ruleExplore": {
   "bookList": ""
  },
  "ruleSearch": {
   "author": ".author a.1@text",
   "bookList": ".hot_sale",
   "bookUrl": ".hot_sale @a@href",
   "lastChapter": ".author a.2@text",
   "name": ".title@text"
  },
  "ruleToc": {
   "chapterList": ".directoryArea@p!0",
   "chapterName": "a@text",
   "chapterUrl": "a@href"
  },
  "searchUrl": "http://m.xbiqusa.info/SearchBook.php?keyword={{key}}",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "玄幻阁书1",
  "bookSourceType": 0,
  "bookSourceUrl": "http://www.xuankuge.com/",
  "bookUrlPattern": "http://www.xuankuge.com/files/article/html/\\d+/\\d+/",
  "customOrder": 206,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "exploreUrl": "玄幻小说::/sort1/{{page}}/\n武侠小说::/sort2/{{page}}/\n都市小说::/sort3/{{page}}/\n历史小说::/sort4/{{page}}/\n言情小说::/sort5/{{page}}/\n穿越小说::/sort6/{{page}}/\n科幻小说::/sort7/{{page}}/\n恐怖小说::/sort8/{{page}}/\n校园小说::/sort9/{{page}}/\n异界小说::/sort10/{{page}}/",
  "lastUpdateTime": 1678672211018,
  "loginUrl": "",
  "respondTime": 3185,
  "ruleBookInfo": {
   "author": "id.count@tag.span.0@text",
   "coverUrl": "id.bookimg@img@src",
   "intro": "id.bookintro@text",
   "kind": "id.count@tag.span.3@text&&\nid.count@tag.span.2@text&&\nid.count@tag.span.1@text",
   "lastChapter": "class.new@tag.a.0@text",
   "name": "class.booktitle@h1@text"
  },
  "ruleContent": {
   "content": "id.content@textNodes##随机推荐："
  },
  "ruleExplore": {},
  "ruleSearch": {
   "author": "tag.dd.1@tag.span.0@text",
   "bookList": "id.sitebox@dl",
   "bookUrl": "h3@a@href",
   "coverUrl": "img@src",
   "intro": "tag.dd.3@text",
   "kind": "class.uptime@text",
   "lastChapter": "tag.dd.2@tag.a@text",
   "name": "h3@a@text",
   "wordCount": "tag.dd.1@tag.span.2@text"
  },
  "ruleToc": {
   "chapterList": "id.readerlist@li@a",
   "chapterName": "text",
   "chapterUrl": "href"
  },
  "searchUrl": "http://www.xuankuge.com/modules/article/search.php?s=7673184438602983814&s={{key}}&searchtype=articlename",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "不爱小说",
  "bookSourceType": 0,
  "bookSourceUrl": "https://m.20xs.org",
  "customOrder": 286,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "header": "{\n\"cookie\":\"Hm_lvt_9fbd4deb6f6233d8b76d2cdf00af401d=1625015016\"\n}",
  "lastUpdateTime": 1733129355202,
  "loginUrl": "{\n  \"url\": \"null\"\n}",
  "respondTime": 2869,
  "ruleBookInfo": {
   "author": "class.author@tag.a@text",
   "lastChapter": "class.new@tag.a@text",
   "name": "class.name@text",
   "wordCount": "class.detail@tag.p.2@tag.span.1@text"
  },
  "ruleContent": {
   "content": "class.content@html",
   "nextContentUrl": "text.下一页@href",
   "replaceRegex": "##喜欢.*大家收藏.*更新速度最快。|本小章还未完(.|\\n)*?推荐20小说网！|.*推荐20小说网！|（ps.*月票."
  },
  "ruleExplore": {},
  "ruleSearch": {
   "author": "class.data.0@tag.a@text",
   "bookList": "class.list@tag.li",
   "bookUrl": "class.bookname@tag.a@href",
   "coverUrl": "tag.img@src",
   "intro": "class.intro@text",
   "kind": "class.data.0@tag.span.0@text",
   "lastChapter": "class.data.1@tag.a@text",
   "name": "class.bookname@text"
  },
  "ruleToc": {
   "chapterList": "class.read@li@a",
   "chapterName": "text",
   "chapterUrl": "href",
   "nextTocUrl": "text.下一页@href"
  },
  "searchUrl": "https://m.20xs.org/search.html,{\n  \"method\": \"POST\",\n  \"body\": \"searchkey={{key}}\"\n}",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "东滩小说",
  "bookSourceType": 0,
  "bookSourceUrl": "http://www.dongtanxs.com",
  "customButton": false,
  "customOrder": 289,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": false,
  "eventListener": false,
  "header": "{\"User-Agent\": \"Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36\"}",
  "lastUpdateTime": 1787413443390,
  "respondTime": 1810,
  "ruleBookInfo": {
   "author": "[property=\"og:novel:author\"]@content",
   "coverUrl": "[property=\"og:image\"]@content",
   "intro": "[property=\"og:description\"]@content",
   "kind": "[property=\"og:novel:status\"]@content&&[property=\"og:novel:category\"]@content&&[property=\"og:novel:update_time\"]@content",
   "lastChapter": "[property=\"og:novel:latest_chapter_name\"]",
   "name": "[property=\"og:novel:book_name\"]@content"
  },
  "ruleContent": {
   "content": "#content@html"
  },
  "ruleExplore": {},
  "ruleSearch": {
   "author": ".author@text##.*?：",
   "bookList": ".bookbox",
   "bookUrl": "h4@a@href",
   "intro": "img@src",
   "kind": ".cat@text##.*?：",
   "lastChapter": ".update@a@text",
   "name": "h4@text"
  },
  "ruleToc": {
   "chapterList": "dl dd + dt ~ dd a",
   "chapterName": "text",
   "chapterUrl": "href"
  },
  "searchUrl": "/s.php?ie=utf-8&q={{key}}",
  "weight": 0
 },
 {
  "bookSourceComment": "//2025.1.17by.◎辞晨◎",
  "bookSourceGroup": "内置",
  "bookSourceName": "乐库小说2",
  "bookSourceType": 0,
  "bookSourceUrl": "http://m.6lk.la",
  "customOrder": 306,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "exploreUrl": "@js:\nsort=[];\npush=(title,url,type1,type2)=>sort.push({\n\t\ttitle: title,\n\t\turl: url,\n\t\tstyle: {\n\t\t\t\tlayout_flexGrow: type1,\n\t\t\t\tlayout_flexBasisPercent: type2\n\t\t\t}\n\t});\npush(\"全部🌊分类\",null,1,1)\n\tarList=[\"言情\",\"总裁\",\"都市\",\"穿越\",\"仙侠\",\"武侠\",\"恐怖\",\"悬疑\",\"耽美\",\"玄幻\"]\n\tarList.map((tag,index)=>{\n\t\turl=`/sort/${index+1}/{{page}}.html`;\n\t\tpush(tag, url, 1, 0.25);\n\t\t});\n//java.log(JSON.stringify(sort))\nJSON.stringify(sort)",
  "header": "{\n  'User-Agent': \"Mozilla/5.0 (Linux; Android 15; V2304A Build/AP3A.240905.015.A2; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.6478.71 Mobile Safari/537.36\",\n  'sec-ch-ua-platform': \"\\\"Android\\\"\",\n  'origin': \"baseUrl\",\n  'x-requested-with': \"cn.mujiankeji.mbrowser\",\n  'referer': \"baseUrl\",\n  'accept-language': \"zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7\"\n}",
  "lastUpdateTime": 1737104074477,
  "respondTime": 3428,
  "ruleBookInfo": {
   "author": "[property=\"og:novel:author\"]@content",
   "coverUrl": "[property=\"og:image\"]@content",
   "intro": "[property=\"og:description\"]@content##\\s",
   "kind": "[property~=category|status|update_time]@content",
   "lastChapter": "[property~=las?test_chapter_name]@content",
   "name": "[property=\"og:novel:book_name\"]@content",
   "wordCount": ""
  },
  "ruleContent": {
   "content": "#nr1@html",
   "nextContentUrl": "text.下一页@href",
   "replaceRegex": "##.*最新网址.*|.*第\\d\\/\\d页.*|.*本章未完.*"
  },
  "ruleExplore": {
   "author": ".line@textNodes##.*\\]|\\/",
   "bookList": ".line",
   "bookUrl": "a.0@href",
   "coverUrl": "a.0@href##\\/(\\d+)\\.##$1###\n@js:\nbid = parseInt(result);\naid = parseInt(bid / 1000);\nresult = `/image/${aid}/${bid}/${bid}s.jpg`;\n",
   "kind": ".line@textNodes##\\[|]|\\/.*",
   "name": "a.0@text"
  },
  "ruleSearch": {
   "author": "p.3@text",
   "bookList": ".block",
   "bookUrl": "h2@a.0@href",
   "coverUrl": "img@src",
   "kind": "p.2@text##分类：",
   "lastChapter": "p.-1@a@text",
   "name": "h2@a@text"
  },
  "ruleToc": {
   "chapterList": ".chapter!0@li",
   "chapterName": "a@text",
   "chapterUrl": "a@href",
   "nextTocUrl": "option@value||text.下一页@href"
  },
  "searchUrl": "/s.php,{\n \"body\": \"q={{key}}&submit=\",\n \"method\": \"POST\"\n}",
  "weight": 0
 },
 {
  "bookSourceComment": "4+2+8++,0++,\n登录搜索一下",
  "bookSourceGroup": "内置",
  "bookSourceName": "书海阁子1",
  "bookSourceType": 0,
  "bookSourceUrl": "https://m.shuhaige.net/",
  "bookUrlPattern": "https?://m\\.shuhaige\\.net(/html)?/\\d+/?",
  "customOrder": 362,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "exploreUrl": "[\n{\"title\": \"小说排行\",\"url\": \"\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 1\n}},\n{\"title\": \"总点击榜\",\"url\": \"/allvisit/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"月点击榜\",\"url\": \"/monthvisit/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"周点击榜\",\"url\": \"/weekvisit/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"日点击榜\",\"url\": \"/dayvisit/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"总推荐榜\",\"url\": \"/allvote/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"月推荐榜\",\"url\": \"/monthvote/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"周推荐榜\",\"url\": \"/weekvote/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"日推荐榜\",\"url\": \"/dayvote/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"总收藏榜\",\"url\": \"/goodnum/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"总字数榜\",\"url\": \"/size/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"强推榜单\",\"url\": \"/toptime/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"新书榜单\",\"url\": \"/goodnew/{{page}}.html\",\n\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"书库全部\",\"url\": \"/shuku/0_0_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 1\n}},\n{\"title\": \"都市生活\",\"url\": \"/shuku/0_1_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"现代言情\",\"url\": \"/shuku/0_2_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"古代言情\",\"url\": \"/shuku/0_3_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"青春校园\",\"url\": \"/shuku/0_4_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"玄幻奇幻\",\"url\": \"/shuku/0_5_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"武侠仙侠\",\"url\": \"/shuku/0_6_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"悬疑灵异\",\"url\": \"/shuku/0_7_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"历史军事\",\"url\": \"/shuku/0_8_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"游戏竞技\",\"url\": \"/shuku/0_9_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"科幻未来\",\"url\": \"/shuku/0_10_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"二次元い\",\"url\": \"/shuku/0_11_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"新书入库\",\"url\": \"/shuku/0_12_0_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 0.29\n}},\n{\"title\": \"连载更新\",\"url\": \"/shuku/0_0_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 1\n}},\n{\"title\": \"都市生活\",\"url\": \"/shuku/0_1_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"现代言情\",\"url\": \"/shuku/0_2_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"古代言情\",\"url\": \"/shuku/0_3_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"青春校园\",\"url\": \"/shuku/0_4_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"玄幻奇幻\",\"url\": \"/shuku/0_5_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"武侠仙侠\",\"url\": \"/shuku/0_6_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"悬疑灵异\",\"url\": \"/shuku/0_7_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"历史军事\",\"url\": \"/shuku/0_8_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"游戏竞技\",\"url\": \"/shuku/0_9_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"科幻未来\",\"url\": \"/shuku/0_10_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"二次元い\",\"url\": \"/shuku/0_11_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"新书入库\",\"url\": \"/shuku/0_12_1_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 0.29\n}},\n{\"title\": \"完本完结\",\"url\": \"/shuku/0_0_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 1\n}},\n{\"title\": \"都市生活\",\"url\": \"/shuku/0_1_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"现代言情\",\"url\": \"/shuku/0_2_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"古代言情\",\"url\": \"/shuku/0_3_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"青春校园\",\"url\": \"/shuku/0_4_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"玄幻奇幻\",\"url\": \"/shuku/0_5_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"武侠仙侠\",\"url\": \"/shuku/0_6_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"悬疑灵异\",\"url\": \"/shuku/0_7_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"历史军事\",\"url\": \"/shuku/0_8_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"游戏竞技\",\"url\": \"/shuku/0_9_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"科幻未来\",\"url\": \"/shuku/0_10_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"二次元い\",\"url\": \"/shuku/0_11_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0.25,\n\"layout_flexBasisPercent\": -1\n}},\n{\"title\": \"新书入库\",\"url\": \"/shuku/0_12_2_{{page}}.html\",\"style\": {\"layout_flexGrow\": 0,\n\"layout_flexBasisPercent\": 0.29\n}}\n]",
  "header": "{\n\"cookie\":\"Hm_lvt_573bdc8da64ee3b78702a1da827da09f=1625029116\"\n}",
  "lastUpdateTime": 1721096166567,
  "loginUrl": "https://m.shuhaige.net/",
  "respondTime": 12765,
  "ruleBookInfo": {
   "author": "class.author@tag.a@text",
   "coverUrl": "img@src",
   "init": "class.detail",
   "kind": "tag.p.2@tag.a@text&&\ntag.p.2@tag.span.0@text&&\ntag.p.4@text##最后更新：",
   "lastChapter": "class.new@tag.a@text##免费章节 |正文卷 |正文 |VIP章节 ",
   "name": "class.name@text##\\（.*|\\(.*|免费阅读|全文.*阅读|最新章节",
   "wordCount": "tag.p.2@tag.span.1@text"
  },
  "ruleContent": {
   "content": "class.content@html##喜欢.*更新速度最快。|《.*》无错章节将持续.*",
   "imageStyle": "full",
   "nextContentUrl": "text.下一页@href"
  },
  "ruleExplore": {
   "name": ""
  },
  "ruleSearch": {
   "author": "class.data.0@tag.a@text##的小说",
   "bookList": "class.list@li",
   "bookUrl": "class.bookname@tag.a@href",
   "coverUrl": "img@src",
   "intro": "class.intro@text",
   "kind": "class.data@tag.span.0@text",
   "lastChapter": "tag.p.3@tag.a@text##免费章节 |正文卷 |正文 |VIP章节 ",
   "name": "class.bookname@tag.a@text##\\（.*|\\(.*|免费阅读|全文.*阅读|最新章节",
   "wordCount": "tag.p.1@tag.span.1@text"
  },
  "ruleToc": {
   "chapterList": "class.read@tag.li",
   "chapterName": "tag.a@text",
   "chapterUrl": "tag.a@href",
   "nextTocUrl": "text.下一页@href"
  },
  "searchUrl": "https://m.shuhaige.net/search.html,{\n\"method\": \"POST\",\n\"body\": \"searchkey={{key}}\"\n}",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "八月文学",
  "bookSourceType": 0,
  "bookSourceUrl": "http://www.jiuxs.la",
  "bookUrlPattern": "",
  "customButton": false,
  "customOrder": 482,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "eventListener": false,
  "exploreUrl": "玄幻::/shu/1-default-0-0-0-0-2-0-{{page}}.html\n仙侠::/shu/2-default-0-0-0-0-2-0-{{page}}.html\n都市::/shu/3-default-0-0-0-0-2-0-{{page}}.html\n军史::/shu/4-default-0-0-0-0-2-0-{{page}}.html\n网游::/shu/5-default-0-0-0-0-2-0-{{page}}.html\n科幻::/shu/6-default-0-0-0-0-2-0-{{page}}.html\n灵异::/shu/7-default-0-0-0-0-2-0-{{page}}.html\n其他::/shu/8-default-0-0-0-0-2-0-{{page}}.html",
  "lastUpdateTime": 1629771804237,
  "loginUrl": "{\n\"url\":\"null\"\n}",
  "respondTime": 3156,
  "ruleBookInfo": {
   "author": "[property=\"og:novel:author\"]@content",
   "coverUrl": "[property=\"og:image\"]@content",
   "intro": "class.bookinfo_intro@text##.*简介.|您要是觉得.*",
   "kind": "[property=\"og:novel:category\"]@content&&[property=\"og:novel:status\"]@content&&[property=\"og:novel:update_time\"]@content##小说|\\s.*",
   "lastChapter": "[property=\"og:novel:latest_chapter_name\"]@content",
   "name": "[property=\"og:novel:book_name\"]@content##\\《|\\》",
   "tocUrl": "href##$##$,{\"webView\":true}"
  },
  "ruleContent": {
   "content": "id.htmlContent@html##阅读.*最新章节.*|\\(第.*页\\)|ＷＷw．８Ｙｕｅ.ＯRG",
   "imageStyle": "0",
   "nextContentUrl": "class.nextpager_next@tag.a@href"
  },
  "ruleExplore": {
   "author": "tag.span.1@text",
   "bookList": "class.sitebox@tag.dl",
   "bookUrl": "tag.a@href",
   "coverUrl": "tag.img@src",
   "intro": "tag.dd.2@text",
   "kind": "tag.span.0@text##\\s.*",
   "lastChapter": "tag.a.2@text",
   "name": "tag.a.1@text##\\《|\\》"
  },
  "ruleSearch": {
   "author": "class.s3l@text",
   "bookList": "class.toplist@tag.li",
   "bookUrl": "tag.a@href",
   "coverUrl": "tag.a.0@href##.*/(\\d+)/(\\d+).*##/files/article/image/$1/$2/$2s.jpg",
   "kind": "class.s5l@text&&class.s6l@text##\\s.*",
   "lastChapter": "class.s2l@text",
   "name": "class.s1l@tag.a@text##\\《|\\》",
   "wordCount": "class.s4l@text"
  },
  "ruleToc": {
   "chapterList": "id.newlist@tag.li@tag.a",
   "chapterName": "text",
   "chapterUrl": "href"
  },
  "searchUrl": "/modules/article/search.php,{\n\"charset\":\"utf-8\",\n\"method\":\"POST\",\n\"body\":\"searchtype=articlename&searchkey={{key}}\"\n}",
  "weight": 0
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "去读书书2",
  "bookSourceType": 0,
  "bookSourceUrl": "http://www.qudushu.org",
  "bookUrlPattern": "http://www.qudushu.com/book/info/\\d+/\\d+.html",
  "concurrentRate": "",
  "coverDecodeJs": "",
  "customOrder": 519,
  "enabled": true,
  "enabledCookieJar": true,
  "enabledExplore": true,
  "exploreScreen": "",
  "exploreUrl": "[{\"title\":\"玄幻魔法\",\"url\":\"/book/sort1/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}},{\"title\":\"武侠修真\",\"url\":\"/book/sort2/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}},{\"title\":\"都市言情\",\"url\":\"/book/sort3/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}},{\"title\":\"历史军事\",\"url\":\"/book/sort4/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}},{\"title\":\"穿越架空\",\"url\":\"/book/sort5/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}},{\"title\":\"游戏竞技\",\"url\":\"/book/sort6/0/{{page}}.html\",\"style\":{\"layout_flexGrow\":1,\"layout_flexBasisPercent\":0.25}}]",
  "header": "",
  "lastUpdateTime": 1686059413669,
  "loginCheckJs": "",
  "loginUi": "",
  "loginUrl": "",
  "respondTime": 5189,
  "ruleBookInfo": {
   "author": "[property=\"og:novel:author\"]@content",
   "canReName": "",
   "coverUrl": "class.divbox cf@img@src",
   "init": "",
   "intro": "class.tabcontent@class.tabvalue.0@text",
   "kind": "class.tabcontent@class.tabvalue.1@tag.td.0@text&&class.tabcontent@class.tabvalue.1@tag.td.1@text&&class.tabcontent@class.tabvalue.1@tag.td.2@text##最后更新：|连载状态：|作品分类：",
   "lastChapter": "h3@a@text",
   "name": "[property=\"og:novel:book_name\"]@content##\\（.*|\\(.*|免费阅读|全文.*阅读|最新章节|小说|笔趣阁|免费.*",
   "tocUrl": "text.点击阅读@href",
   "wordCount": ""
  },
  "ruleContent": {
   "content": "id.acontent@html",
   "imageStyle": "",
   "nextContentUrl": "",
   "replaceRegex": "##去读书推荐各位.*|去读书.*com|如果您中途有事.*以便以后接着观看！|\\(|\\)|.*第.*章.*\\s|[da-zA-Z0-9]+\\.[da-zA-Z0-9]+\\.[da-zA-Z0-9]+|去读书.*org|",
   "sourceRegex": "",
   "webJs": ""
  },
  "ruleExplore": {
   "author": "class.c_tag@tag.span.1@text&&",
   "bookList": "class.blockcontent@class.c_row",
   "bookUrl": "class.c_subject@tag.a.1@href",
   "coverUrl": "img@src",
   "intro": "class.c_description@text",
   "kind": "class.c_tag@tag.span.5@text&&\nclass.c_tag@tag.span.7@text",
   "lastChapter": "class.c_subject@tag.a.2@text",
   "name": "class.c_subject@tag.a.1@text",
   "wordCount": ""
  },
  "ruleSearch": {
   "author": "class.c_tag.0@tag.span.1@text",
   "bookList": "id.jieqi_page_contents@class.c_row",
   "bookUrl": "class.c_subject@a@href",
   "coverUrl": "img@src",
   "intro": "",
   "kind": "class.c_tag.0@tag.span.3@text&&\nclass.c_tag.0@tag.span.7@text&&\nclass.c_tag.1@tag.span.3@text",
   "lastChapter": "class.c_tag.1@tag.span.1@a@text",
   "name": "class.c_subject@a@text",
   "wordCount": ""
  },
  "ruleToc": {
   "chapterList": "class.index@li",
   "chapterName": "tag.a@text",
   "chapterUrl": "tag.a@href",
   "isVip": "",
   "isVolume": "",
   "nextTocUrl": "",
   "updateTime": ""
  },
  "searchUrl": "/modules/article/search.php?q={{key}}",
  "variableComment": "",
  "weight": 1
 },
 {
  "bookSourceComment": "",
  "bookSourceGroup": "内置",
  "bookSourceName": "九五小说2",
  "bookSourceType": 0,
  "bookSourceUrl": "http://m.95shubao.cc",
  "bookUrlPattern": "",
  "concurrentRate": "",
  "coverDecodeJs": "",
  "customButton": false,
  "customOrder": 329,
  "enabled": true,
  "enabledCookieJar": false,
  "enabledExplore": true,
  "eventListener": false,
  "exploreScreen": "",
  "exploreUrl": "",
  "header": "",
  "lastUpdateTime": 1694026212217,
  "loginCheckJs": "",
  "loginUi": "",
  "loginUrl": "",
  "respondTime": 13391,
  "ruleBookInfo": {
   "author": "class.block_txt2@p.2@a@text",
   "canReName": "",
   "coverUrl": "class.block_img2@img@src",
   "init": "",
   "intro": ".intro_info@text##最新章节推荐地址.*",
   "kind": "class.block_txt2@p.3@a@text",
   "lastChapter": "class.block_txt2@p.6@a@text",
   "name": "class.block_txt2@h2@text",
   "tocUrl": "",
   "wordCount": ""
  },
  "ruleContent": {
   "content": "id.nr1@html",
   "imageStyle": "",
   "nextContentUrl": "text.下一页@href",
   "replaceRegex": "##\\n.*本章未完.*点击下一页继续阅读.*\\n|\\n最新网址.*\\n|\\n.*\\(第.*页\\)|最新网址.*\\n|.*\\(第.*页\\)\\n",
   "sourceRegex": "",
   "webJs": ""
  },
  "ruleExplore": {
   "author": "a.2@text",
   "bookList": "class.line",
   "bookUrl": "a.1@href",
   "coverUrl": "img@src",
   "intro": ".intro@text",
   "kind": "",
   "lastChapter": "",
   "name": "a.1@text##《|》"
  },
  "ruleSearch": {
   "author": "tag.a.2@text",
   "bookList": ".line",
   "bookUrl": "tag.a.1@href",
   "coverUrl": "tag.a.1@href##\\/(\\d+)\\/(\\d+)\\/.*##http://www.95dushu.com/files/article/image/$1/$2/$2s.jpg",
   "intro": "",
   "kind": "tag.a.0@text##\\[|\\]",
   "lastChapter": "td.1@text##[\\(（【].*?[求更谢乐发订合补加].*?[】）\\)]",
   "name": "tag.a.1@text",
   "wordCount": "td.3@text"
  },
  "ruleToc": {
   "chapterList": "class.chapter.1@li",
   "chapterName": "tag.a@text",
   "chapterUrl": "tag.a@href",
   "isVip": "",
   "isVolume": "",
   "nextTocUrl": "text.下一页@href",
   "updateTime": ""
  },
  "searchUrl": "/s.php?type=articlename&s={{key}}&submit=",
  "variableComment": "",
  "weight": 0
 }
]"""
