"""So khớp tên món theo NGUYÊN TỪ, tôn trọng dấu tiếng Việt.

Thay cho kiểu cũ "bỏ dấu rồi tìm chuỗi con" (phở khớp phô mai, cơm khớp cốm, gà khớp ga tô...).
Luật (bản TypeScript giống hệt: src/lib/dish-match.ts):
1. Tách thành từ; cụm từ truy vấn phải xuất hiện LIỀN NHAU, trọn từ, trong tên món.
2. Truy vấn có dấu -> so có dấu ("phở" chỉ khớp "phở"). Truy vấn không dấu, hoặc tên món
   được nhập không dấu -> so không dấu như cũ ("pho bo" vẫn khớp "Phở bò").
3. Từ ngắn không được khớp vào giữa một MÓN GHÉP mà người dùng không gõ đủ:
   "mì" không khớp "bánh mì", "gà" không khớp "bánh ga tô", "bò" không khớp "bò bía".
"""
from __future__ import annotations

import re
import unicodedata

# Món ghép; từ trong [ ] là từ bị "nhốt": gõ riêng từ đó không được khớp vào món ghép này.
# ("bánh" vẫn khớp "bánh mì", nhưng "mì" thì không.)
COMPOUND_DISHES = (
    "bánh [mì]", "bột [mì]", "[bò] bía", "[ga] tô", "[phô] mai", "bánh [canh]", "bánh [căn]",
    "sữa [chua]", "[cà] phê", "[cà] ri", "bánh [bò]", "[mì] căn",
)


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", (text or "").lower()))


def _strip(token: str) -> str:
    s = unicodedata.normalize("NFD", token.replace("đ", "d"))
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def _has_marks(tokens: list[str]) -> bool:
    return any(_strip(t) != t for t in tokens)


def _find(hay: list[str], needle: list[str]):
    n = len(needle)
    return [i for i in range(len(hay) - n + 1) if hay[i:i + n] == needle]


def _parse_compound(spec: str):
    words = spec.split()
    toks = [_tokens(w.strip("[]"))[0] for w in words]
    locked = {k for k, w in enumerate(words) if w.startswith("[")}
    return toks, locked


_COMPOUNDS = [_parse_compound(c) for c in COMPOUND_DISHES]


def dish_matches(query: str, text: str) -> bool:
    q = _tokens(query)
    if not q:
        return True
    t = _tokens(text)
    accented = _has_marks(q) and _has_marks(t)
    norm = (lambda xs: xs) if accented else (lambda xs: [_strip(x) for x in xs])
    cq, ct = norm(q), norm(t)
    compounds = [(norm(toks), locked) for toks, locked in _COMPOUNDS]
    for i in _find(ct, cq):
        end = i + len(cq)
        trapped = False
        for comp, locked in compounds:
            for j in _find(ct, comp):
                covers = i <= j and end >= j + len(comp)
                hits_locked = any(i <= j + k < end for k in locked)
                if hits_locked and not covers:
                    trapped = True
                    break
            if trapped:
                break
        if not trapped:
            return True
    return False


def any_dish_matches(query: str, texts) -> bool:
    return any(dish_matches(query, t) for t in texts if t)
