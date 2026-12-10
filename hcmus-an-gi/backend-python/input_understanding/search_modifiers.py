"""Extract explicit search modifiers before interpreting a dish or restaurant name."""
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from .normalizer import parse_budget_bounds


def fold(text):
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def search_modifiers(message):
    text = unicodedata.normalize("NFC", message)
    fields = {}

    def remove(pattern):
        nonlocal text
        match = re.search(pattern, fold(text))
        if match:
            text = text[:match.start()] + " " + text[match.end():]
        return match

    for order, pattern in [
        ("price_asc", r"\b(?:re nhat|gia thap nhat|re hon)\b"),
        ("price_desc", r"\b(?:mac nhat|dat nhat|gia cao nhat|mac hon|dat hon)\b"),
        ("near", r"\bgan (?:nhat|hon)(?: (?:mot )?(?:chut|ti))?\b"),
    ]:
        if remove(pattern):
            fields["sort_order"] = order
            break
    if remove(r"\b(?:theo (?:duong|lo trinh) di bo|(?:duong |quang duong )?di bo)\b"):
        fields["distance_mode"] = "walking"
    elif remove(r"\b(?:theo )?duong chim bay\b"):
        fields["distance_mode"] = "radius"
    hour = remove(r"\b(?:(?:con |dang )?mo(?: cua)? (?:luc |vao )?|luc )([01]?\d|2[0-3])(?:h|:| gio)([0-5]\d)?"
                  r"(?:\s*(sang|trua|chieu|toi|dem|khuya))?\b")
    if hour:
        h, part = int(hour[1]), hour[3]
        # "11h đêm" = 23:00, "7h tối" = 19:00, "2h chiều" = 14:00, "12h đêm" = 00:00
        if part in ("chieu", "toi") and h < 12:
            h += 12
        elif part in ("dem", "khuya"):
            h = 0 if h == 12 else (h + 12 if 6 <= h < 12 else h)
        elif part == "trua" and h < 5:
            h += 12
        fields["open_at"] = (h % 24) * 60 + int(hour[2] or 0)
    elif remove(r"\b(?:(?:dang|con) mo(?: cua)?(?: bay gio)?|mo cua bay gio)\b"):
        now = datetime.now(timezone(timedelta(hours=7)))
        fields["open_at"] = now.hour * 60 + now.minute

    for pref, pattern in [
        ("khong_cay", r"\b(?:(?:khong|ko|k|hong) (?:an )?(?:(?:duoc|dc|noi) )?cay(?: (?:duoc|dc|noi))?|an cay (?:khong|ko|k) (?:duoc|dc|noi))\b"), ("it_cay", r"\b(?:it|bot) cay\b"),
        ("cay", r"\bcay\b(?! so\b)"), ("chay", r"\b(?:thuan )?chay\b"),
        ("thanh_dam", r"\b(?:thanh dam|it dau mo)\b"),
    ]:
        # Keep a dish name such as "mì cay" intact as well as setting the preference.
        # Vietnamese "cháy" (crispy/burnt) is distinct from "chay" (vegetarian).
        if pref == "chay" and not re.search(r"\bchay\b", text, re.I):
            continue
        if re.search(pattern, fold(text)):
            # "cây xăng", "cây số" (có dấu) không phải vị cay
            if "cay" in pref and not re.search(r"(?<!\w)cay(?!\w)", text.lower()):
                continue
            fields["preference"] = pref
            if pref in ("khong_cay", "it_cay", "thanh_dam") or re.search(r"(?:mon|an) " + pattern, fold(text)):
                remove(pattern)
            break

    group = re.search(r"\b(?:cho|nhom)\s+([1-9]\d?)\s+nguoi\b", fold(text))
    if group and not re.search(r"\b(?:moi nguoi|mot nguoi|/nguoi)\b", fold(text)):
        low, high = parse_budget_bounds(fold(text))
        if low or high:
            count = int(group[1])
            fields["group_bounds"] = ((low + count - 1) // count if low else None, high // count if high else None)
            text = text[:group.start()] + text[group.end():]
    if fields and re.fullmatch(r"[\s?!.]*(?:(?:co )?(?:cho|quan|mon) (?:nao|gi)(?: khong)?|tim quan|tim mon|tim|co|cho minh)[\s?!.]*", fold(text)):
        text = ""
    return " ".join(text.split()), fields


def ordinal_choice(message, choices):
    match = re.search(r"\b(?:mon|cai|so|lua chon|option)(?: so)? (?:thu )?(dau tien|dau|nhat|mot|hai|ba|bon|cuoi|sau|[1-9])\b"
                      r"|^\s*(?:thu )?(dau tien|nhat|hai|ba|[1-9])\s*$", fold(message))
    if not match:
        return None
    word = match[1] or match[2]
    index = {"dau tien": 1, "dau": 1, "nhat": 1, "mot": 1, "hai": 2, "ba": 3, "bon": 4,
             "cuoi": len(choices), "sau": len(choices)}.get(word)
    index = int(word) if index is None else index
    return choices[index - 1] if 1 <= index <= len(choices) else ""
