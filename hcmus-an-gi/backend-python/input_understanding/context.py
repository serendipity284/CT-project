"""Hợp nhất món, quán, bộ lọc và cảm xúc qua các lượt chat."""

import json
import re
from pathlib import Path

from .config import EMOTION_TTL_TURNS


_patterns = json.loads(Path(__file__).with_name("unlimited_patterns.json").read_text())
UNLIMITED_PATTERNS = {key: re.compile(pattern) for key, pattern in _patterns.items()}


def merge_limits(result, data):
    low, high = data.get("budget_min"), data.get("budget")
    if data.get("budget_unlimited"):
        result.update(budget_min=None, budget=None, budget_unlimited=True, budget_is_default=False)
    elif low is not None or high is not None:
        result.update(budget_min=low, budget=high, budget_unlimited=False, budget_is_default=False)
    elif result.get("budget_is_default") or (result.get("budget_min") is None and result.get("budget") is None):
        result.update(budget_min=None, budget=None, budget_unlimited=True, budget_is_default=False)

    unlimited = "radius_unlimited"
    defaulted = "radius_is_default"
    if data.get(unlimited):
        result.update({"radius_m": None, unlimited: True, defaulted: False})
    elif data.get("radius_m") is not None:
        result.update({"radius_m": data["radius_m"], unlimited: False, defaulted: False})
    elif result.get(unlimited) or result.get("radius_m") is None or result.get(defaulted):
        result.update({"radius_m": None, unlimited: True, defaulted: False})



def merge_context(previous: dict, extracted) -> dict:
    """
    Hợp nhất ngữ cảnh cũ (previous) với thông tin mới trích xuất (extracted).

    Parameters
    ----------
    previous : dict
        Ngữ cảnh từ các lượt trước.
    extracted : ExtractedIntent
        Kết quả trích xuất của lượt hiện tại.

    Returns
    -------
    dict
        Ngữ cảnh đã được cập nhật đầy đủ và chính xác.
    """
    result = previous.copy()
    data = extracted.model_dump()

    # Tăng bộ đếm lượt
    turn_count = result.get("turn_count", 0) + 1
    result["turn_count"] = turn_count

    # Xác định intent hiện tại
    current_intent = data.get("intent") or result.get("intent", "search_food")
    result["intent"] = current_intent

    # --- Cơ sở HCMUS (campus) ---
    if data.get("campus") is not None:
        result["campus"] = data["campus"]

    # --- Cuisine / Món ăn cũ ---
    if data.get("cuisine") is not None:
        result["cuisine"] = data["cuisine"]

    # --- Food Understanding: food_name, place_name, preference#  ---
    if data.get("preference") is not None:
        result["preference"] = data["preference"]
        # Nếu user đổi chế độ ăn (chay/mặn) mà lượt này không nêu món cụ thể, xóa món cũ tránh xung đột
        if data.get("food_name") is None and data["preference"] in ("chay", "man"):
            result["food_name"] = None

    for food_key in ("food_name", "place_name"):
        if data.get(food_key) is not None:
            result[food_key] = data[food_key]
    # Dọn dữ liệu bẩn từ session cũ nếu food_name đang là "món mặn" / "món chay"
    if result.get("food_name"):
        old_fn = result["food_name"].strip().lower()
        if old_fn in {"mặn", "ăn mặn", "món mặn", "đồ mặn", "man", "an man", "mon man", "do man"}:
            result["food_name"] = None
            result.setdefault("preference", "man")
        elif old_fn in {"chay", "ăn chay", "món chay", "đồ chay", "an chay", "mon chay", "do chay"}:
            result["food_name"] = None
            result.setdefault("preference", "chay")
    # --- Dị ứng / Kiêng kỵ (cộng dồn qua các lượt chat) ---
    merged_allergies = list(result.get("allergies") or [])
    for a in data.get("allergies") or []:
        if a and a not in merged_allergies:
            merged_allergies.append(a)
    result["allergies"] = merged_allergies

    # --- Keywords: giữ cũ nếu lượt mới không có ---
    if data.get("keywords"):
        result["keywords"] = data["keywords"]
    elif "keywords" not in result:
        result["keywords"] = []

    merge_limits(result, data)

    # --- Cảm xúc (Emotion Context & Aging) ---
    new_emotion = data.get("emotion")

    if new_emotion and new_emotion.get("category"):
        # Lượt này có cảm xúc mới → ghi đè
        result["emotion"] = new_emotion
        result["emotion_turn"] = turn_count
    else:
        # Không có cảm xúc mới → kiểm tra aging của cảm xúc cũ
        old_emotion_turn = result.get("emotion_turn")
        if old_emotion_turn is not None:
            age = turn_count - old_emotion_turn
            if age > EMOTION_TTL_TURNS:
                result["emotion"] = None
                result["emotion_turn"] = None

    # Nếu intent là tìm kiếm rõ ràng, reset cờ wants_food_suggestion để không hỏi lại
    if current_intent in ("search_food", "refine_search"):
        if result.get("emotion") and isinstance(result["emotion"], dict):
            result["emotion"]["wants_food_suggestion"] = False

    return result
