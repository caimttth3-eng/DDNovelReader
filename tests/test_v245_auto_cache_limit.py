# -*- coding: utf-8 -*-
"""v2.4.5：点播放自动缓存最多 100 章，完成即停，不冒充整本缓存完成。"""
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novelreader import tts_engine
from novelreader.book_loader import BookContent, Chapter
from novelreader.content_key import content_key_of_chapters, rate_dir_key
from novelreader.tts_engine import (
    AUTO_CACHE_CHAPTER_LIMIT, SpeechController, WholeBookCacher, _voice_cache_dir,
)

FAIL = []


def check(name, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (name, extra))
        print("[FAIL] %s %s" % (name, extra))
    else:
        print("[ OK ] %s" % name)


def make_book(title, n_chapters):
    chapters = [("第%d章" % i, "第%d章第一句。" % i) for i in range(n_chapters)]
    return BookContent(title, "", "txt", [Chapter(t, c) for t, c in chapters])


_orig_synth = tts_engine.synth_audio
_synth_calls = []


def _fake_synth(text, voice="", rate=200):
    _synth_calls.append(text)
    return b"ID3FAKE" + b"\x00" * 32, []


tts_engine.synth_audio = _fake_synth
TMP_DIRS = []


def _make_tmp(tag):
    d = tempfile.mkdtemp(prefix="dd_autolimit_%s_" % tag)
    TMP_DIRS.append(d)
    return d


def wait_state(ctl, bid, states, timeout=15):
    deadline = time.time() + timeout
    cur = {}
    while time.time() < deadline:
        cur = ctl.book_cache_status(bid) or {}
        if cur.get("state") in states:
            return cur
        time.sleep(0.05)
    return cur


try:
    voice = "zh-CN-XiaoxiaoNeural"
    check("自动缓存上限常量为 100 章", AUTO_CACHE_CHAPTER_LIMIT == 100)

    # 1) 130 章书从第 0 章点播放：只缓存 0..99，完成为 auto_limited
    book = make_book("限章测试", 130)
    root = _make_tmp("limit")
    ck = content_key_of_chapters(book.title, book.chapters)
    ctl = SpeechController()
    ctl.set_tts_cache_dir(root)
    ctl.set_voice(voice)
    ctl.set_cache_workers(4)
    ctl.set_read_chapter_title(False)
    ctl.set_book_id("bid-limit", ck)
    ctl._speak_edge_play = lambda *a, **k: True
    ctl.start(book, 0, 0)
    cur = wait_state(ctl, "bid-limit", ("auto_limited", "done"))
    cacher = ctl._cacher_for("bid-limit")
    check("点播放自动批次最多 100 章且状态 auto_limited",
          cur.get("state") == "auto_limited" and cur.get("done") == 100
          and cur.get("total") == 100 and cur.get("auto_limited") is True, str(cur))
    check("自动批次只缓存 0..99 章",
          cacher is not None and set(cacher._chapter_indices or []) == set(range(100)),
          str(len(getattr(cacher, "_chapter_indices", []) or [])))
    mp3s = [f for f in os.listdir(cacher._dir) if f.endswith(".mp3")]
    check("写盘文件只落在 0..99 章",
          len(mp3s) == 100 and not any(f.startswith("0100_") for f in mp3s),
          "files=%d" % len(mp3s))

    # 2) 已完成后再次点播放：不重开新批次，不追加 100..129
    n_before = len(_synth_calls)
    ctl.start(book, 0, 0)
    ctl.start(book, 50, 0)
    time.sleep(0.3)
    cur2 = ctl.book_cache_status("bid-limit") or {}
    check("再次点播放不重开批次、不扩范围",
          ctl._cacher_for("bid-limit") is cacher
          and cur2.get("state") == "auto_limited"
          and len(_synth_calls) == n_before,
          "state=%s synth=%d/%d" % (cur2.get("state"), len(_synth_calls), n_before))
    try:
        ctl.stop()
    except Exception:
        pass

    # 3) 重启后（无内存 cacher）：已完成的自动批次不再自动新建
    ctl_r = SpeechController()
    ctl_r.set_tts_cache_dir(root)
    ctl_r.set_voice(voice)
    ctl_r.set_cache_workers(2)
    ctl_r.set_book_id("bid-limit", ck)
    ctl_r._speak_edge_play = lambda *a, **k: True
    n_before = len(_synth_calls)
    ctl_r.start(book, 0, 0)
    time.sleep(0.3)
    st_r = ctl_r.book_cache_history("bid-limit") or {}
    check("重启后再次点播放不自动新建/扩范围",
          ctl_r._cacher_for("bid-limit") is None
          and len([f for f in os.listdir(cacher._dir) if f.endswith(".mp3")]) == 100
          and st_r.get("state") == "auto_limited",
          "cacher=%r mp3=%d st=%r" % (ctl_r._cacher_for("bid-limit"),
                                      len([f for f in os.listdir(cacher._dir) if f.endswith(".mp3")]),
                                      st_r))
    try:
        ctl_r.stop()
    except Exception:
        pass

    # 4) 终态保护：done/auto_limited 后 pause()/cancel() 不覆盖 progress.json
    prog_path = os.path.join(cacher._dir, "progress.json")
    with open(prog_path, "r", encoding="utf-8") as f:
        data_before = json.load(f)
    cacher.pause()
    cacher.cancel()
    with open(prog_path, "r", encoding="utf-8") as f:
        data_after = json.load(f)
    check("auto_limited 终态不被 pause/cancel 覆盖",
          data_after.get("state") == "auto_limited"
          and data_after.get("done") == data_before.get("done"),
          "%r -> %r" % (data_before.get("state"), data_after.get("state")))
    ctl_r2 = SpeechController()
    ctl_r2.set_tts_cache_dir(root)
    ctl_r2.set_voice(voice)
    # 5) 手动整本缓存不受 100 章限制：从 auto_limited 状态继续整本，补齐 130 章为 done
    ctl3 = SpeechController()
    ctl3.set_tts_cache_dir(root)
    ctl3.set_voice(voice)
    ctl3.set_cache_workers(4)
    ctl3.set_book_id("bid-limit", ck)
    n_before = len(_synth_calls)
    ctl3.start_book_cache(book, "bid-limit", None, resume=True)
    cur3 = wait_state(ctl3, "bid-limit", ("done", "auto_limited"))
    c3 = ctl3._cacher_for("bid-limit")
    check("手动整本缓存仍可补齐全部 130 章并标记 done",
          cur3.get("state") == "done" and cur3.get("done") == 130
          and cur3.get("total") == 130 and c3 is not None
          and c3._chapter_indices is None
          and len(_synth_calls) - n_before == 30,
          "cur=%s new_synth=%d" % (cur3, len(_synth_calls) - n_before))
    try:
        ctl3.stop()
    except Exception:
        pass

    # 6) 未完成的自动批次：进度扫描返回 auto_limited 标记；重启点播放只续原 100 章
    root6 = _make_tmp("resume")
    book6 = make_book("续传限章", 130)
    ck6 = content_key_of_chapters(book6.title, book6.chapters)
    voice6 = "zh-CN-XiaoxiaoNeural"
    d6 = os.path.join(root6, ck6, _voice_cache_dir(voice6, False, ""), rate_dir_key(200))
    os.makedirs(d6, exist_ok=True)
    # 用真实任务数构造一份“前 2 句已完成”的自动批次进度
    from novelreader.tts_engine import build_tts_tasks
    all_tasks = build_tts_tasks(book6, voice6, False)
    tasks_100 = [t for t in all_tasks if t[0] < 100]
    chapters_100 = list(range(100))
    for ci_, off_, _txt in tasks_100[:2]:
        with open(os.path.join(d6, "%04d_%08d.mp3" % (ci_, off_)), "wb") as f:
            f.write(b"ID3EXIST")
    with open(os.path.join(d6, "progress.json"), "w", encoding="utf-8") as f:
        json.dump({"book_id": ck6, "bookId": ck6, "voice": voice6,
                   "rate": rate_dir_key(200), "total": len(tasks_100), "done": 2,
                   "completed": [0, 1], "chapters": chapters_100,
                   "state": "paused", "auto_limited": True,
                   "updated_at": time.time()}, f)
    from novelreader.cache_ui import CacheMixin

    class _Dummy(CacheMixin):
        pass

    cands = _Dummy()._auto_resume_scan_progress(root6)
    check("扫描未完成的自动批次并带 auto_limited 标记",
          len(cands) == 1 and cands[0]["auto_limited"] is True
          and cands[0]["chapters"] == chapters_100, str(cands))

    # 已完成只剩 auto_limited 状态：扫描跳过
    root6_done = _make_tmp("scan_done")
    d6b = os.path.join(root6_done, ck6, _voice_cache_dir(voice6, False, ""), rate_dir_key(200))
    os.makedirs(d6b, exist_ok=True)
    with open(os.path.join(d6b, "progress.json"), "w", encoding="utf-8") as f:
        json.dump({"book_id": ck6, "voice": voice6, "rate": rate_dir_key(200),
                   "total": len(tasks_100), "done": len(tasks_100),
                   "completed": [], "chapters": chapters_100,
                   "state": "auto_limited", "auto_limited": True,
                   "updated_at": time.time()}, f)
    check("扫描跳过已完成的 auto_limited 批次",
          _Dummy()._auto_resume_scan_progress(root6_done) == [])

    ctl6 = SpeechController()
    ctl6.set_tts_cache_dir(root6)
    ctl6.set_voice(voice6)
    ctl6.set_cache_workers(4)
    ctl6.set_book_id("bid6", ck6)
    n_before = len(_synth_calls)
    ctl6._auto_start_book_cache(book6, 5, 0)
    cur6 = wait_state(ctl6, "bid6", ("auto_limited", "done"))
    c6 = ctl6._cacher_for("bid6")
    check("重启点播放只续原 auto_limited 的 100 章批次",
          cur6.get("state") == "auto_limited" and cur6.get("total") == 100
          and cur6.get("done") == 100 and cur6.get("auto_limited") is True
          and c6 is not None and set(c6._chapter_indices or []) == set(range(100))
          and len(_synth_calls) - n_before == len(tasks_100) - 2,
          "cur=%s new=%d" % (cur6, len(_synth_calls) - n_before))

    # 7) 运行中的自动批次暂停后，再次点播放只恢复原批次
    root7 = _make_tmp("pause")
    book7 = make_book("暂停续传", 130)
    ck7 = content_key_of_chapters(book7.title, book7.chapters)
    slow_release = tts_engine.threading.Event()

    def _slow_synth(text, voice_="", rate_=200):
        slow_release.wait(0.05)
        return b"ID3SLOW" + b"\x00" * 32, []

    tts_engine.synth_audio = _slow_synth
    ctl7 = SpeechController()
    ctl7.set_tts_cache_dir(root7)
    ctl7.set_voice(voice6)
    ctl7.set_cache_workers(1)
    ctl7.set_book_id("bid7", ck7)
    ctl7._auto_start_book_cache(book7, 0, 0)
    c7 = ctl7._cacher_for("bid7")
    deadline = time.time() + 5
    while time.time() < deadline:
        st7 = ctl7.book_cache_status("bid7") or {}
        if st7.get("state") == "caching" and int(st7.get("done") or 0) >= 1:
            break
        time.sleep(0.02)
    c7.pause()
    slow_release.set()
    time.sleep(0.2)
    st7 = ctl7.book_cache_status("bid7") or {}
    check("运行中自动批次可暂停且保留 auto_limited 标记",
          st7.get("state") == "paused" and st7.get("auto_limited") is True
          and set(c7._chapter_indices or []) == set(range(100)), str(st7))
    ctl7._auto_start_book_cache(book7, 10, 0)
    time.sleep(0.2)
    c7b = ctl7._cacher_for("bid7")
    check("暂停的自动批次再次点播放只恢复原批次不扩范围",
          c7b is c7 and set(c7b._chapter_indices or []) == set(range(100))
          and bool(getattr(c7b, "_auto_limited", False)), str(c7b.status()))
    try:
        c7.cancel()
    except Exception:
        pass
    try:
        ctl7.stop()
    except Exception:
        pass
    tts_engine.synth_audio = _fake_synth

    # 8) 下载管理器不把 auto_limited 当成整本已完成
    from novelreader.download_ui import DownloadMixin

    class _DummyDl(DownloadMixin):
        pass

    dl = _DummyDl()

    class _TTSStub:
        def __init__(self, st):
            self._st = st

        def book_cache_status(self, bid):
            return self._st

        def book_cache_history(self, bid):
            return self._st

    dl.tts = _TTSStub({"state": "auto_limited", "done": 100, "total": 100,
                       "auto_limited": True})
    check("auto_limited 不被 _cache_mgr_is_fully_cached 当作整本完成",
          dl._cache_mgr_is_fully_cached("bid") is False)
    dl.tts = _TTSStub({"state": "done", "done": 130, "total": 130,
                       "auto_limited": False})
    check("done 整本缓存仍判定为完整",
          dl._cache_mgr_is_fully_cached("bid") is True)

    # 9) 从第 1 章点播放 3 章短书（旧行为）：范围仍为当前章到末尾，状态 auto_limited
    root9 = _make_tmp("short")
    book9 = make_book("短书", 3)
    ck9 = content_key_of_chapters(book9.title, book9.chapters)
    ctl9 = SpeechController()
    ctl9.set_tts_cache_dir(root9)
    ctl9.set_voice(voice6)
    ctl9.set_cache_workers(2)
    ctl9.set_book_id("bid9", ck9)
    ctl9._auto_start_book_cache(book9, 1, 0)
    cur9 = wait_state(ctl9, "bid9", ("auto_limited", "done"))
    c9 = ctl9._cacher_for("bid9")
    check("未覆盖全书的自动批次（从第1章起）标记 auto_limited",
          cur9.get("state") == "auto_limited" and c9 is not None
          and set(c9._chapter_indices or []) == {1, 2}, str(cur9))
    try:
        ctl9.stop()
    except Exception:
        pass

finally:
    tts_engine.synth_audio = _orig_synth
    for d_ in TMP_DIRS:
        try:
            shutil.rmtree(d_, ignore_errors=True)
        except Exception:
            pass

print("RESULT:", "PASS" if not FAIL else "FAIL %d" % len(FAIL))
sys.exit(0 if not FAIL else 1)
