# -*- coding: utf-8 -*-
"""书架元数据辅助：标签/系列/状态、筛选排序、封面提取与默认封面生成。"""
import hashlib
import os
import re
import time

from . import dpi as _dpi

SHELF_MIN_WIDTH = 250
COVER_W, COVER_H = 240, 360


def normalize_tags(value):
    """接受 list 或字符串，统一为去重后的标签列表。"""
    if isinstance(value, (list, tuple, set)):
        parts = [str(x).strip() for x in value]
    else:
        parts = re.split(r"[,，;；、|]+", str(value or ""))
    out = []
    seen = set()
    for p in parts:
        s = p.strip().lstrip("#").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def tags_text(value):
    return "、".join(normalize_tags(value))


def normalize_status(value):
    v = str(value or "").strip().lower()
    if v in ("reading", "在读", "reading_now"):
        return "reading"
    if v in ("done", "finished", "读完", "已读完"):
        return "done"
    return "unread"


def status_label(status):
    return {"unread": "未读", "reading": "在读", "done": "读完"}.get(
        normalize_status(status), "未读")


def status_candidates():
    return (("unread", "未读"), ("reading", "在读"), ("done", "读完"))


def clamp_rating(value):
    try:
        v = float(value or 0)
    except Exception:
        v = 0.0
    return max(0.0, min(5.0, round(v * 2) / 2))


def rating_stars(value):
    r = clamp_rating(value)
    full = int(r)
    half = 1 if (r - full) >= 0.5 else 0
    return "★" * full + ("☆" if half else "") + "·" * (5 - full - half)


def book_matches(meta, query="", status="all", tag="", series=""):
    """书架搜索与筛选：书名/作者/标签/系列/出版信息。"""
    q = str(query or "").strip().lower()
    if status and status != "all":
        # 老数据没有 status 时按未读处理；有进度则视为在读
        st = meta.get("status")
        if not st:
            pct = (meta.get("progress") or {}).get("percent", 0) or 0
            st = "reading" if pct > 0 else "unread"
        if normalize_status(st) != status:
            return False
    if tag:
        if tag not in normalize_tags(meta.get("tags")):
            return False
    if series:
        if str(meta.get("series") or "").strip() != series:
            return False
    if not q:
        return True
    hay = " ".join([
        str(meta.get("title") or ""),
        str(meta.get("author") or ""),
        str(meta.get("series") or ""),
        str(meta.get("publisher") or ""),
        " ".join(normalize_tags(meta.get("tags"))),
    ]).lower()
    return q in hay


def sort_books(rows, col="time", rev=True):
    """rows: list[dict] with id/title/author/progress/size/time/series/rating 等。"""
    col = col or "time"

    def key(r):
        if col == "progress":
            return float(r.get("progress") or 0)
        if col == "size":
            return int(r.get("size") or 0)
        if col == "title":
            return str(r.get("title") or "").lower()
        if col == "author":
            return str(r.get("author") or "").lower()
        if col == "series":
            return (str(r.get("series") or "").lower(),
                    float(r.get("series_index") or 0))
        if col == "rating":
            return float(r.get("rating") or 0)
        return float(r.get("time") or 0)

    try:
        return sorted(rows, key=key, reverse=bool(rev))
    except Exception:
        return sorted(rows, key=lambda r: str(r.get("title") or "").lower())


def covers_dir(cache_root=None):
    from .storage import resolve_cache_dir, cache_dir
    root = resolve_cache_dir(cache_root or "") if cache_root else cache_dir()
    d = os.path.join(root, "covers")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def cover_cache_path(bid, cache_root=None):
    return os.path.join(covers_dir(cache_root), "%s.jpg" % bid)


def _art_dir(cache_root=None):
    from .storage import art_dir
    return art_dir(cache_root)


def _find_art_cover(bid, cache_root=None, storage=None):
    """从正文解析缓存的首章 art 列表里找第一张可用插图当封面。"""
    try:
        from .storage import Storage
        st = storage or Storage()
        data = st.read_cache(bid)
        if not data:
            return None
        chapters = data.get("chapters") or []
        for ch in chapters[:1]:
            arts = ch.get("art") or []
            for item in arts:
                name = item[1] if isinstance(item, (list, tuple)) and len(item) >= 2 else item
                if not name:
                    continue
                p = os.path.join(_art_dir(cache_root), str(name))
                if os.path.exists(p):
                    return p
    except Exception:
        return None
    return None


def _load_font(size):
    from PIL import ImageFont
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ]
    for p in candidates:
        try:
            if os.path.exists(p):
                return ImageFont.truetype(p, int(size))
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _gradient_cover(title, author, dest):
    from PIL import Image, ImageDraw
    # 按书名哈希选一对相近的深色，保证每本书都有区分度但不刺眼
    h = hashlib.md5((title or "?").encode("utf-8")).hexdigest()
    base = (
        40 + int(h[0:2], 16) % 70,
        52 + int(h[2:4], 16) % 70,
        82 + int(h[4:6], 16) % 90,
    )
    top = tuple(min(255, v + 36) for v in base)
    img = Image.new("RGB", (COVER_W, COVER_H), base)
    d = ImageDraw.Draw(img)
    for y in range(COVER_H):
        t = y / max(1, COVER_H - 1)
        c = tuple(int(top[i] * (1 - t) + base[i] * t) for i in range(3))
        d.line([(0, y), (COVER_W, y)], fill=c)
    # 细边框与装饰线
    d.rectangle([8, 8, COVER_W - 9, COVER_H - 9], outline=(235, 230, 215), width=1)
    d.line([(28, 92), (COVER_W - 28, 92)], fill=(230, 220, 200), width=1)
    title = (title or "未命名").strip()
    author = (author or "").strip()
    f_title = _load_font(24)
    f_author = _load_font(14)

    def wrap(text, font, max_w):
        lines = []
        cur = ""
        for ch in text:
            if ch == "\n":
                lines.append(cur)
                cur = ""
                continue
            test = cur + ch
            try:
                w = d.textlength(test, font=font)
            except Exception:
                w = len(test) * 14
            if w > max_w and cur:
                lines.append(cur)
                cur = ch
            else:
                cur = test
        if cur:
            lines.append(cur)
        return lines

    lines = wrap(title, f_title, COVER_W - 58)[:5]
    y = 126
    for ln in lines:
        d.text((30, y), ln, font=f_title, fill=(248, 244, 232))
        y += 34
    if author:
        al = wrap("作者：" + author, f_author, COVER_W - 60)[:1]
        if al:
            d.text((30, COVER_H - 58), al[0], font=f_author, fill=(220, 214, 198))
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        img.save(dest, "JPEG", quality=88)
    except Exception:
        return None
    return dest


def make_cover_from_image(src, dest):
    """把任意图片裁成 2:3 竖版封面并缓存。"""
    try:
        from PIL import Image, ImageOps
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im = ImageOps.fit(im, (COVER_W, COVER_H), method=Image.Resampling.LANCZOS)
            im.save(dest, "JPEG", quality=90)
        return dest
    except Exception:
        return None


def ensure_cover(bid, meta, cache_root=None, regenerate=False, storage=None):
    """返回可用封面文件路径：用户指定封面 > 首章插图 > 默认生成封面。"""
    dest = cover_cache_path(bid, cache_root)
    if not regenerate and os.path.exists(dest):
        return dest
    src = str(meta.get("cover") or "").strip()
    if src and os.path.exists(src) and make_cover_from_image(src, dest):
        return dest
    art = _find_art_cover(bid, cache_root, storage=storage)
    if art and make_cover_from_image(art, dest):
        return dest
    title = str(meta.get("title") or "未命名")
    author = str(meta.get("author") or "")
    if _gradient_cover(title, author, dest):
        return dest
    return None