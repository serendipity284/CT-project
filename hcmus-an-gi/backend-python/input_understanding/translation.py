"""Translate foreign-language input for the deterministic /chat fallback.

Nhà cung cấp (chỉ dùng khi Gemini không khả dụng — Gemini tự đọc được tiếng Anh):
1. Google Cloud Translation v2 nếu có GOOGLE_TRANSLATE_API_KEY trong .env server.
2. MyMemory (api.mymemory.translated.net) — API công khai, miễn phí, không cần key.
Thay cho thư viện googletrans (gọi lén endpoint không chính thức, hay hỏng và lỗi im lặng).
"""
import html
import logging
import os
import re

import requests

from .search_modifiers import fold


_ENGLISH = re.compile(
    r"\b(find|show|please|restaurants?|near|within|under|over|least|most|cheapest|"
    r"expensive|budget|looking|want|would|prefer|bored|sad|happy|tired|hungry|"
    r"recommend|suggest|nearby|food|dish|second|instead|without)\b", re.I
)
_VI = re.compile(
    r"\b(tim|quan|mon|muon|toi|minh|an|bun|pho|com|banh|ngan sach|ban kinh|"
    r"khong|duoi|tren|lang|gan|buon|met|chan|cay|bo gioi han|trong|duoc)\b"
)
_LITERAL = r'["“][^"”\n]+["”]|(?<!\w)(?:Q\.?\s*5|NVC)(?!\w)|\d+(?:[.,]\d+)*(?:\s*(?:km|m|k|vnd|đ|₫)\b)?'


logger = logging.getLogger(__name__)
_TIMEOUT = 4


def _google_translate(text: str):
    key = os.getenv("GOOGLE_TRANSLATE_API_KEY", "").strip()
    if not key:
        return None
    r = requests.post(
        "https://translation.googleapis.com/language/translate/v2",
        params={"key": key},
        json={"q": text, "target": "vi", "format": "text"},
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    t = r.json()["data"]["translations"][0]
    return t.get("detectedSourceLanguage", ""), t["translatedText"]


def _mymemory(text: str):
    r = requests.get(
        "https://api.mymemory.translated.net/get",
        params={"q": text[:500], "langpair": "en|vi"},
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    data = r.json()
    if data.get("responseStatus") != 200 or data.get("quotaFinished"):
        return None
    return "en", html.unescape(data["responseData"]["translatedText"])


def _translate(text: str):
    """(ngôn ngữ nguồn, bản dịch) hoặc None nếu mọi nhà cung cấp đều lỗi."""
    for provider in (_google_translate, _mymemory):
        try:
            got = provider(text)
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            logger.warning("Dịch %s lỗi: %s", provider.__name__, exc)
            continue
        if got and got[1]:
            return got
    return None


def _has_marks(text: str) -> bool:
    """Có dấu tiếng Việt. Không dùng khoảng [ạ-ỹ]: "á", "è", "ô"... nằm ngoài khoảng đó,
    nên "tránh mè nha" từng bị gửi đi dịch như tiếng Anh và thành "tránh mẹ nha"."""
    import unicodedata
    return "đ" in text.lower() or any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", text))


def translate_for_regex(message, names=()):
    """Keep local Vietnamese input usable when the external service is unavailable."""
    text = message.strip()
    if not text or not any(c.isalpha() for c in text):
        return message
    known = sorted({name for name in names if name}, key=len, reverse=True)
    literals = _LITERAL
    if known:
        literals += r"|(?<!\w)(?:" + "|".join(map(re.escape, known)) + r")(?!\w)"
    saved = {}

    def protect(match):
        key = f"ZXQ{len(saved)}QXZ"
        saved[key] = match.group().strip('"“”')
        return key

    masked = re.sub(literals, protect, text, flags=re.I)
    remaining = re.sub(r"ZXQ\d+QXZ", " ", masked).strip()
    if not re.search(r"[^\W\d_]", remaining):
        return message
    if not _ENGLISH.search(remaining) and (_VI.search(fold(remaining)) or _has_marks(remaining)):
        return message
    try:
        result = _translate(masked)
    except Exception:  # không để lỗi dịch làm hỏng nhánh dự phòng
        return message
    if not result or result[0] == "vi":
        return message
    translated = result[1]
    for key, value in saved.items():
        if translated.lower().count(key.lower()) != 1:
            return message
        translated = re.sub(key, lambda _: value, translated, flags=re.I)
    return translated
