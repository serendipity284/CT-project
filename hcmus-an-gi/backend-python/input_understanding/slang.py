"""Chuẩn hoá tiếng lóng / cách nói tự nhiên cho nhánh regex dự phòng (khi Gemini không khả dụng).

- Tiền: "1 xị" = 100k, "nửa xị" = 50k, "2 chục" = 20k, "chục ngàn" = 10k
- Khoảng cách: "nửa cây số" = 500m, "2 cây số" / "2 cây" = 2km (tránh "cây số" bị hiểu là món "cay")
- Cơ sở: "cs1", "cơ sở 1", "campus 1", "khuôn viên 1" -> Quận 5; "cs2", "cơ sở 2", "làng đh" -> Làng Đại học
- "gần thôi", "gần gần", "gần trường thôi" -> trong 500m (chỉ khi câu chưa có bán kính); "gần trường" không phải bán kính
"""
from __future__ import annotations

import re
import unicodedata

_NUM_WORDS = {
    "một": 1, "mot": 1, "hai": 2, "ba": 3, "bốn": 4, "bon": 4, "năm": 5, "nam": 5,
    "sáu": 6, "sau": 6, "bảy": 7, "bay": 7, "tám": 8, "tam": 8, "chín": 9, "chin": 9,
}
_NUM = r"(\d+(?:[.,]\d+)?|một|mot|hai|ba|bốn|bon|năm|nam|sáu|sau|bảy|bay|tám|tam|chín|chin)"
_HALF = r"(?:nửa|nua|rưỡi)"


def _num(tok: str) -> float:
    tok = tok.lower()
    if tok in _NUM_WORDS:
        return float(_NUM_WORDS[tok])
    return float(tok.replace(",", "."))


def _fmt_money(v: float) -> str:
    return f"{int(round(v / 1000))}k"


def _fmt_dist(m: float) -> str:
    return f"{int(round(m))}m"


def normalize_slang(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    f = re.IGNORECASE

    # ---- tiền
    s = re.sub(rf"\b{_HALF}\s+(?:xị|xi)\b", "50k", s, flags=f)
    # "1 xị nửa" = 150k, nhưng "1 xị nửa cây số" là 100k + 500m
    s = re.sub(rf"\b{_NUM}\s+(?:xị|xi)\s+{_HALF}\b(?!\s+(?:cây|cay|km|ki lô|ky lo))", lambda m: _fmt_money(_num(m[1]) * 100000 + 50000), s, flags=f)
    s = re.sub(rf"\b{_NUM}\s+(?:xị|xi)\b", lambda m: _fmt_money(_num(m[1]) * 100000), s, flags=f)
    s = re.sub(r"(?<!\d\s)\b(?:xị|xi)\b(?=\s*(?:$|[,.!?]|đổ|do|trở|tro))", "100k", s, flags=f)
    s = re.sub(rf"\b{_NUM}\s+chục(?:\s+(?:ngàn|nghìn|ngan|nghin|k))?\b", lambda m: _fmt_money(_num(m[1]) * 10000), s, flags=f)
    s = re.sub(r"\bchục\s+(?:ngàn|nghìn|ngan|nghin)\b", "10k", s, flags=f)

    # ---- khoảng cách (trước khi bỏ dấu, để "cây số" không thành "cay")
    s = re.sub(rf"\b{_HALF}\s+(?:cây|cay)(?:\s+(?:số|so))?\b", "500m", s, flags=f)
    s = re.sub(rf"\b{_NUM}\s+(?:cây|cay)\s+{_HALF}\b", lambda m: _fmt_dist(_num(m[1]) * 1000 + 500), s, flags=f)
    s = re.sub(rf"\b{_NUM}\s+(?:cây\s+số|cay\s+so|cây|cây số)\b", lambda m: _fmt_dist(_num(m[1]) * 1000), s, flags=f)
    s = re.sub(r"\b(?:cây số|cay so)\b", "1000m", s, flags=f)

    # ---- cơ sở
    s = re.sub(r"\b(?:cs|cơ sở|co so|campus|khuôn viên|khuon vien)\s*1\b", "Quận 5", s, flags=f)
    s = re.sub(r"\b(?:cs|cơ sở|co so|campus|khuôn viên|khuon vien)\s*2\b", "Làng Đại học", s, flags=f)
    s = re.sub(r"\b(?:làng\s+đh|lang\s+dh|làng\s+đại\s+học|lang\s+dai\s+hoc|ldh|lđh)\b", "Làng Đại học", s, flags=f)

    # ---- "gần thôi" -> 500m nếu chưa có bán kính
    if not re.search(r"\d\s*(?:m|km|met|mét)\b", s, flags=f):
        # "gần trường" / "gần nvc" chỉ cho biết cơ sở, KHÔNG phải bán kính; "gần trường thôi" mới là 500m
        s = re.sub(r"\bgần\s+(?:trường\s+|truong\s+)?(?:thôi|thui)\b|\bgần\s+gần\b|\bgan\s+(?:truong\s+)?(?:thoi|thui)\b|\bgan\s+gan\b",
                   "trong 500m", s, flags=f)
    return s


# ---------------------------------------------------------------- cảm xúc (theo TỪ, không theo chuỗi con)
# Từ có dấu: khớp theo ranh giới từ. Từ không dấu dễ trùng nghĩa ("duoi" = dưới, "met" = mét,
# "ngan" = ngàn, "chan" = chân) chỉ nhận khi không đứng cạnh số / đơn vị.
_EMOTIONS: list[tuple[str, list[str], list[str]]] = [
    ("stress", ["stress", "căng thẳng", "áp lực", "deadline"], ["cang thang", "ap luc"]),
    ("sadness", ["buồn", "thất vọng", "cô đơn"], ["buon qua", "that vong", "co don"]),
    ("tiredness", ["mệt", "kiệt sức", "uể oải", "đuối"], ["met qua", "met moi", "kiet suc", "ue oai"]),
    ("happiness", ["vui", "hạnh phúc", "phấn khởi"], ["vui qua", "hanh phuc"]),
    ("celebration", ["tự thưởng", "ăn mừng"], ["tu thuong", "an mung"]),
    ("boredom", ["chán", "ngán"], ["chan qua", "ngan qua"]),
]


def fallback_emotion(text: str) -> str | None:
    low = unicodedata.normalize("NFC", text.lower())
    low = re.sub(r"\b(?:không|khong|ko|chẳng|chang|chưa|chua)\s+(?:còn\s+|con\s+)?\S+", " ", low)
    for cat, accented, plain in _EMOTIONS:
        if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low) for w in accented):
            return cat
        if any(re.search(rf"(?<![\w\d])(?<!\d\s){re.escape(w)}(?!\w)", low) for w in plain):
            return cat
    return None
