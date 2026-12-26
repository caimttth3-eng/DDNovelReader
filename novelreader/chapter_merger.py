# -*- coding: utf-8 -*-
"""章节音频合并（v2.4.x）。

模式：
- chapters（单张合并）：每章一个 mp3，文件名为「前缀_章号4位.mp3」；
- whole（整本合并）：全书合成一个 mp3，文件名为「前缀.mp3」。

实现要点：
- 缓存 mp3 均为 MPEG 帧，直接按字节拼接，不重新编码；
- 输出 mp3 开头写入 ID3v2.3：标题 TIT2 = 书名，艺术家 TPE1 = TTS 语音名；
- 任务按章节顺序执行，支持暂停和关闭后下次继续（进度持久化）；
- 开始前校验全部句子缓存，只有 100% 缓存完成才允许合并。
"""
import json
import os
import re
import struct
import threading
import time

from .content_key import rate_dir_key


def sanitize_merge_prefix(prefix, fallback="chapter"):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(prefix or "").strip())
    s = s.strip(" .")
    if not s:
        s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(fallback or "chapter").strip()).strip(" .")
    return (s or "chapter")[:80]


# ---------- ID3v2.3 标签（标题 / 艺术家） ----------
def _id3_text_frame(frame_id, text):
    """ID3v2.3 文本帧：编码 0x01 = UTF-16（带 BOM），帧长度按 v2.3 为大端 32 位。"""
    payload = b"\x01" + b"\xff\xfe" + str(text or "").encode("utf-16-le") + b"\x00\x00"
    return frame_id + struct.pack(">I", len(payload)) + b"\x00\x00" + payload


def build_id3v2_tag(title, artist):
    frames = _id3_text_frame(b"TIT2", title) + _id3_text_frame(b"TPE1", artist)
    size = len(frames)
    syncsafe = bytes([
        (size >> 21) & 0x7F,
        (size >> 14) & 0x7F,
        (size >> 7) & 0x7F,
        size & 0x7F,
    ])
    return b"ID3\x03\x00\x00" + syncsafe + frames


class ChapterAudioMerger:
    def __init__(self, book, book_id, cache_root, cache_key, voice, rate,
                 out_dir, prefix, is_external=False, mode="chapters",
                 title="", artist="", pron_version=""):
        self._book = book
        self._book_id = str(book_id or "book")
        self._cache_root = cache_root
        self._cache_key = str(cache_key or self._book_id)
        self._voice = voice
        self._rate = int(rate)
        self._is_external = is_external
        self._mode = "whole" if str(mode).lower() == "whole" else "chapters"
        self._out_dir = os.path.abspath(os.path.expanduser(out_dir or "."))
        self._prefix = sanitize_merge_prefix(prefix, getattr(book, "title", "chapter"))
        self._title = str(title or getattr(book, "title", "") or "")
        self._artist = str(artist or voice or "")
        _vdir = self._sanitize(voice)
        _pver = str(pron_version or "").strip()
        if _pver:
            _vdir = _vdir + "~p" + _pver
        vdir = os.path.join(self._cache_root, self._cache_key, _vdir,
                            rate_dir_key(self._rate))
        self._src_dir = vdir
        fname = "merge_whole_progress.json" if self._mode == "whole" else "merge_progress.json"
        self._progress_path = os.path.join(vdir, fname)
        self._lock = threading.Lock()
        self._progress_lock = threading.Lock()
        self._pause_evt = threading.Event()
        self._pause_evt.set()
        self._cancel_evt = threading.Event()
        self._thread = None
        self._state = "idle"  # idle/preparing/merging/paused/done/incomplete/error/cancelled
        self._chapters = []
        self._files = []       # whole 模式：[(ci, path)]
        self._total = 0
        self._done = 0
        self._completed = set()  # chapters 模式：已完成章索引
        self._done_files = 0     # whole 模式：已写入缓存句文件数
        self._bytes_written = 0  # whole 模式：.part 已确认字节数（含 ID3 标签）
        self._current = -1
        self._message = ""

    @staticmethod
    def _sanitize(s):
        return re.sub(r"[^A-Za-z0-9_\-]", "_", str(s)) or "default"

    def _out_path(self, ci):
        return os.path.join(self._out_dir, "%s_%04d.mp3" % (self._prefix, int(ci) + 1))

    def _whole_path(self):
        return os.path.join(self._out_dir, "%s.mp3" % self._prefix)

    def _whole_part_path(self):
        return self._whole_path() + ".part"

    @staticmethod
    def _has_id3(path):
        try:
            if os.path.getsize(path) < 10:
                return False
            with open(path, "rb") as f:
                return f.read(3) == b"ID3"
        except Exception:
            return False

    def _valid_output(self, path):
        try:
            return os.path.isfile(path) and os.path.getsize(path) > 16 and self._has_id3(path)
        except Exception:
            return False

    def _load_progress(self):
        try:
            with open(self._progress_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if os.path.abspath(str(data.get("out_dir") or "")) != self._out_dir:
                return {}
            if str(data.get("prefix") or "") != self._prefix:
                return {}
            if str(data.get("mode") or "chapters") != self._mode:
                return {}
            return data
        except Exception:
            return {}

    def _save_progress(self, state=None):
        with self._progress_lock:
            try:
                os.makedirs(self._src_dir, exist_ok=True)
                with self._lock:
                    data = {
                        "book_id": self._cache_key,
                        "voice": self._voice,
                        "rate": rate_dir_key(self._rate),
                        "out_dir": self._out_dir,
                        "prefix": self._prefix,
                        "mode": self._mode,
                        "completed": sorted(self._completed),
                        "done": self._done,
                        "total": self._total,
                        "done_files": self._done_files,
                        "total_files": len(self._files),
                        "bytes_written": self._bytes_written,
                        "state": state or self._state,
                        "updated_at": time.time(),
                    }
                tmp = self._progress_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, self._progress_path)
            except Exception:
                pass

    def _build_chapters(self):
        from .tts_engine import build_tts_tasks
        tasks = build_tts_tasks(self._book, self._voice, self._is_external)
        by_ch = {}
        texts = {}
        for ci, off, text in tasks:
            by_ch.setdefault(ci, []).append(
                os.path.join(self._src_dir, "%04d_%08d.mp3" % (int(ci), int(off))))
            texts.setdefault(ci, []).append(text)
        chapters = []
        for ci in sorted(by_ch.keys()):
            files = by_ch[ci]
            missing = 0
            for p in files:
                try:
                    if not (os.path.isfile(p) and os.path.getsize(p) > 0):
                        missing += 1
                except Exception:
                    missing += 1
            title = ""
            try:
                title = self._book.chapters[ci].title
            except Exception:
                title = "第 %d 章" % (ci + 1)
            chapters.append({"ci": ci, "title": title, "files": files,
                             "missing": missing, "sentences": len(files),
                             "texts": texts[ci]})
        return chapters

    def start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self._status_locked()
            self._cancel_evt.clear()
            self._pause_evt.set()
            self._state = "preparing"
            self._message = ""
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return self._status_locked()

    def pause(self):
        self._pause_evt.clear()
        save = None
        with self._lock:
            if self._state in ("merging", "preparing"):
                self._state = "paused"
                save = "paused"
        if save:
            self._save_progress(save)
        return self.status()

    def resume(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._pause_evt.set()
                if self._state == "paused":
                    self._state = "merging"
                return self._status_locked()
        return self.start()

    def cancel(self):
        self._cancel_evt.set()
        self._pause_evt.set()

    def _wait_if_paused(self):
        """暂停时原地等待，线程常驻，恢复后继续；取消时返回 False。"""
        if self._pause_evt.is_set():
            return not self._cancel_evt.is_set()
        with self._lock:
            self._state = "paused"
        self._save_progress("paused")
        while not self._pause_evt.wait(0.2):
            if self._cancel_evt.is_set():
                return False
        if self._cancel_evt.is_set():
            return False
        with self._lock:
            self._state = "merging"
        self._save_progress("merging")
        return True

    def _merge_one(self, ch):
        """单张合并：把一章的句 mp3 拼成「前缀_章号.mp3」，开头写 ID3。"""
        out = self._out_path(ch["ci"])
        tmp = out + ".tmp"
        try:
            with open(tmp, "wb") as dst:
                dst.write(build_id3v2_tag(self._title, self._artist))
                for p in ch["files"]:
                    with open(p, "rb") as src:
                        while True:
                            if self._cancel_evt.is_set():
                                raise RuntimeError("cancelled")
                            if not self._pause_evt.is_set():
                                raise RuntimeError("paused")
                            buf = src.read(1 << 20)
                            if not buf:
                                break
                            dst.write(buf)
            os.replace(tmp, out)
            return True
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            return False

    def _run_chapters(self, chapters):
        prog = self._load_progress()
        completed = set()
        try:
            completed = set(int(x) for x in (prog.get("completed") or []))
        except Exception:
            completed = set()
        valid = set()
        for c in chapters:
            if c["ci"] in completed:
                try:
                    if self._valid_output(self._out_path(c["ci"])):
                        valid.add(c["ci"])
                except Exception:
                    pass
        with self._lock:
            self._completed = valid
            self._done = len(valid)
            self._total = len(chapters)
            self._state = "merging"
        self._save_progress("merging")
        os.makedirs(self._out_dir, exist_ok=True)
        for c in chapters:
            if not self._wait_if_paused():
                with self._lock:
                    self._state = "cancelled"
                self._save_progress("cancelled")
                return
            if c["ci"] in self._completed:
                continue
            with self._lock:
                self._current = c["ci"]
            ok = self._merge_one(c)
            while not ok:
                if self._cancel_evt.is_set():
                    with self._lock:
                        self._state = "cancelled"
                    self._save_progress("cancelled")
                    return
                if not self._wait_if_paused():
                    with self._lock:
                        self._state = "cancelled"
                    self._save_progress("cancelled")
                    return
                ok = self._merge_one(c)
            with self._lock:
                self._completed.add(c["ci"])
                self._done = len(self._completed)
            self._save_progress("merging")
        self._save_progress("done")
        with self._lock:
            self._state = "done"
            self._current = -1
            self._message = ""

    def _run_whole(self, chapters):
        files = []
        for c in chapters:
            for p in c["files"]:
                files.append((c["ci"], p))
        with self._lock:
            self._files = files
            self._total = len(files)
            self._done = 0
            self._done_files = 0
            self._bytes_written = 0
            self._current = chapters[0]["ci"] if chapters else -1
            self._state = "merging"
        os.makedirs(self._out_dir, exist_ok=True)
        final = self._whole_path()
        part = self._whole_part_path()
        prog = self._load_progress()
        resumed = False
        try:
            df = int(prog.get("done_files") or 0)
            bw = int(prog.get("bytes_written") or 0)
        except Exception:
            df, bw = 0, 0
        if df > len(files):
            df, bw = 0, 0
        if df > 0 and os.path.isfile(part) and os.path.getsize(part) >= bw:
            try:
                with open(part, "r+b") as f:
                    f.truncate(bw)
                resumed = True
            except Exception:
                resumed = False
        if not resumed:
            df, bw = 0, 0
            # 新开：清掉旧的 part，稍后写入 ID3 标签
            try:
                if os.path.exists(part):
                    os.remove(part)
            except Exception:
                pass
        with self._lock:
            self._done_files = df
            self._done = df
            self._bytes_written = bw
        if not resumed:
            try:
                tag = build_id3v2_tag(self._title, self._artist)
                with open(part, "wb") as f:
                    f.write(tag)
                bw = len(tag)
                with self._lock:
                    self._bytes_written = bw
                self._save_progress("merging")
            except Exception as e:
                with self._lock:
                    self._state = "error"
                    self._message = str(e)
                self._save_progress("error")
                return
        while df < len(files):
            if not self._wait_if_paused():
                with self._lock:
                    self._state = "cancelled"
                self._save_progress("cancelled")
                return
            ci, src_path = files[df]
            with self._lock:
                self._current = ci
            try:
                with open(part, "ab") as dst:
                    with open(src_path, "rb") as src:
                        while True:
                            if self._cancel_evt.is_set():
                                raise RuntimeError("cancelled")
                            if not self._pause_evt.is_set():
                                raise RuntimeError("paused")
                            buf = src.read(1 << 20)
                            if not buf:
                                break
                            dst.write(buf)
                            bw += len(buf)
            except RuntimeError:
                # 暂停/取消打断当前句：回退到上一次已确认的文件边界
                try:
                    with open(part, "r+b") as f:
                        f.truncate(self._bytes_written)
                except Exception:
                    pass
                bw = self._bytes_written
                if self._cancel_evt.is_set():
                    with self._lock:
                        self._state = "cancelled"
                    self._save_progress("cancelled")
                    return
                continue
            except Exception as e:
                with self._lock:
                    self._state = "error"
                    self._message = str(e)
                self._save_progress("error")
                return
            df += 1
            with self._lock:
                self._done_files = df
                self._done = df
                self._bytes_written = bw
            if df % 200 == 0 or df >= len(files):
                self._save_progress("merging")
        try:
            os.replace(part, final)
        except Exception as e:
            with self._lock:
                self._state = "error"
                self._message = str(e)
            self._save_progress("error")
            return
        self._save_progress("done")
        with self._lock:
            self._state = "done"
            self._current = -1
            self._message = ""

    def _run(self):
        try:
            chapters = self._build_chapters()
            missing_total = sum(c["missing"] for c in chapters)
            with self._lock:
                self._chapters = chapters
                self._total = len(chapters) if self._mode == "chapters" else sum(c["sentences"] for c in chapters)
            if missing_total > 0:
                self._save_progress("incomplete")
                with self._lock:
                    self._state = "incomplete"
                    self._message = "缓存不完整，缺失 %d 句" % missing_total
                return
            if not chapters:
                self._save_progress("done")
                with self._lock:
                    self._state = "done"
                    self._message = ""
                return
            if self._mode == "whole":
                # 若整本文件已经完成且带标签，直接 done
                if self._valid_output(self._whole_path()):
                    prog = self._load_progress()
                    if (prog.get("state") == "done"
                            and int(prog.get("done_files") or 0) == sum(c["sentences"] for c in chapters)):
                        with self._lock:
                            self._total = sum(c["sentences"] for c in chapters)
                            self._done = self._total
                            self._done_files = self._total
                            self._state = "done"
                            self._current = -1
                            self._message = ""
                        return
                self._run_whole(chapters)
            else:
                self._run_chapters(chapters)
        except Exception as e:
            self._save_progress("error")
            with self._lock:
                self._state = "error"
                self._message = str(e)

    def _status_locked(self):
        return {"state": self._state, "done": self._done, "total": self._total,
                "out_dir": self._out_dir, "prefix": self._prefix,
                "current": self._current, "message": self._message,
                "mode": self._mode,
                "out_path": self._whole_path() if self._mode == "whole" else self._out_dir,
                "progress_path": self._progress_path}

    def status(self):
        with self._lock:
            return self._status_locked()