"""Translate foreign-language input for the deterministic /chat fallback."""
import asyncio
import re

import httpx
from googletrans import Translator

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


async def _translate(text):
    async with Translator(timeout=httpx.Timeout(3.0), raise_exception=True) as client:
        return await client.translate(text, dest="vi")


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
    if not _ENGLISH.search(remaining) and (
        _VI.search(fold(remaining)) or re.search(r"[đơưăạ-ỹ]", remaining, re.I)
    ):
        return message
    try:
        async def request():
            return await asyncio.wait_for(_translate(masked), timeout=4)
        result = asyncio.run(request())
        if result.src == "vi" or not result.text:
            return message
        translated = result.text
        for key, value in saved.items():
            if translated.lower().count(key.lower()) != 1:
                return message
            translated = re.sub(key, lambda _: value, translated, flags=re.I)
        return translated
    except (httpx.HTTPError, TimeoutError, ValueError, IndexError, TypeError, RuntimeError):
        return message
    except Exception:
        # googletrans also raises plain Exception for non-200 replies.
        return message
