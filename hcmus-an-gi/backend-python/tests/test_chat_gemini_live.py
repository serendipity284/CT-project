"""
tests/test_chat_gemini_live.py

Gọi GEMINI THẬT (tốn quota). Cùng bộ câu với test_chat_edge.py (nhánh regex) để so sánh.

- Tự BỎ QUA nếu chưa có GEMINI_API_KEY trong backend-python/.env.
- Chạy riêng:   PYTHONUTF8=1 .venv/Scripts/python -m pytest -m gemini -v tests/test_chat_gemini_live.py
- Bỏ khỏi lần chạy thường:   pytest -m "not gemini"
- Giãn nhịp giữa các lượt gọi (gói free có giới hạn số request/phút): GEMINI_TEST_DELAY (giây, mặc định 4).
- Nếu Gemini lỗi (hết quota, mạng...) test bị SKIP kèm lý do, không âm thầm rơi về regex
  (để kết quả phản ánh đúng Gemini).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app as app_module
from input_understanding.extractor import extract_intent as real_extract_intent

pytestmark = [
    pytest.mark.gemini,
    pytest.mark.skipif(not os.getenv("GEMINI_API_KEY", "").strip(),
                       reason="chưa có GEMINI_API_KEY trong backend-python/.env"),
]

client = TestClient(app_module.app)
DELAY = float(os.getenv("GEMINI_TEST_DELAY", "4"))


def _guarded(message, previous):
    time.sleep(DELAY)
    try:
        return real_extract_intent(message, previous)
    except Exception as exc:  # không cho rơi về regex
        pytest.skip(f"Gemini lỗi: {exc}"[:300])


def chat(*messages, state=None):
    data = dict(state or {})
    with patch("app.extract_intent", side_effect=_guarded):
        for m in messages:
            data = client.post("/chat", json={**data, "message": m}).json()
    return data


def low(v):
    return (v or "").lower().strip()


# ---------------------------------------------------------------- nhận món (bỏ trợ từ, giữ đúng chữ)
@pytest.mark.parametrize("message, food", [
    ("cho tôi cơm tấm đi", "cơm tấm"),
    ("thèm bánh mì quá", "bánh mì"),
    ("tìm quán bún chả nào ngon", "bún chả"),
    ("đi bộ tới quán phở", "phở"),
    ("muon an com ga", "com ga"),
    ("tui muốn ăn bò bía", "bò bía"),
    ("ăn bánh canh cua ở quận 5", "bánh canh cua"),
])
def test_food_extracted(message, food):
    assert low(chat(message)["food_name"]) == food


@pytest.mark.parametrize("message, wrong", [
    ("ăn phở ở quận 5", "phô mai"),
    ("ăn cốm ở quận 5", "cơm"),
    ("ăn bánh căn ở quận 5", "bánh canh"),
    ("ăn lẩu ở quận 5", "lâu"),
])
def test_food_not_changed_to_lookalike(message, wrong):
    assert low(chat(message)["food_name"]) != wrong


def test_allergy_not_food():
    d = chat("tôi bị dị ứng tôm, muốn ăn bún ở quận 5")
    assert low(d["food_name"]) == "bún"
    assert any("tôm" in a.lower() for a in d["allergies"])


# ---------------------------------------------------------------- sở thích & từ na ná
@pytest.mark.parametrize("message, pref", [
    ("ăn mì cay ở quận 5", "cay"),
    ("ăn bún bò không cay ở quận 5", "khong_cay"),
    ("ăn bún ít cay ở quận 5", "it_cay"),
    ("ăn chay ở quận 5", "chay"),
    ("ăn cơm cháy ở quận 5", None),           # cháy ≠ chay
    ("ăn phở trong 2 cây số ở quận 5", None),  # cây ≠ cay
    ("ăn phở gần cây xăng ở quận 5", None),
])
def test_preference_lookalikes(message, pref):
    assert chat(message)["preference"] == pref


# ---------------------------------------------------------------- đổi món nhiều lượt
def test_switch_food_resets_cay():
    d = chat("tôi muốn ăn mì cay ở quận 5", "cho tôi cơm tấm đi")
    assert low(d["food_name"]) == "cơm tấm" and d["preference"] != "cay"


def test_switch_food_keeps_cay_when_restated():
    d = chat("tôi muốn ăn mì cay ở quận 5", "đổi sang bún bò cay")
    assert d["preference"] == "cay"


def test_switch_food_keeps_vegetarian():
    d = chat("tôi ăn chay, ở quận 5", "ăn bún đi")
    assert d["preference"] == "chay"


def test_switch_keeps_campus_and_budget():
    d = chat("ăn phở ở làng đại học dưới 40k", "cho tôi cơm tấm đi")
    assert d["campus"] == "lang" and d["budget"] == 40000


# ---------------------------------------------------------------- ngân sách / bán kính (cả tiếng lóng)
@pytest.mark.parametrize("message, budget", [
    ("ăn phở ở quận 5 dưới 1 xị", 100000),
    ("ăn phở ở quận 5 dưới nửa xị", 50000),
    ("ăn phở ở quận 5 dưới 2 chục", 20000),
    ("ăn phở ở quận 5 dưới 45.000đ", 45000),
    ("ăn phở ở quận 5 dưới 45 nghìn", 45000),
])
def test_budget_formats(message, budget):
    assert chat(message)["budget"] == budget


@pytest.mark.parametrize("message, radius", [
    ("ăn phở ở quận 5 trong 1.5km", 1500),
    ("ăn phở ở quận 5 trong nửa cây số", 500),
    ("ăn phở ở quận 5 trong 2 cây", 2000),
])
def test_radius_formats(message, radius):
    assert chat(message)["radius_m"] == radius


def test_budget_range():
    d = chat("ăn phở ở quận 5 từ 30k đến 50k")
    assert d["budget_min"] == 30000 and d["budget"] == 50000


def test_group_budget():
    d = chat("đi 3 người, tổng 150k, ăn lẩu ở quận 5")
    assert d["budget"] == 50000


def test_distance_mode_straight():
    d = chat("ăn phở ở quận 5, tính theo đường chim bay")
    assert d["distance_mode"] == "radius"


# ---------------------------------------------------------------- cơ sở
@pytest.mark.parametrize("message, campus", [
    ("ăn phở ở cs1", "q5"),
    ("ăn phở ở cs2", "lang"),
    ("an pho o quan 5", "q5"),
    ("ăn phở ở quận 10", None),
])
def test_campus(message, campus):
    assert chat(message)["campus"] == campus


# ---------------------------------------------------------------- lỗi tìm ra nhờ bộ 137 quán thật (10/12/2026)
def test_live_money_k_not_allergy():
    d = chat("nhóm 3 đứa có 120k ăn cơm tấm")
    assert d["allergies"] == [] and low(d["food_name"]) == "cơm tấm" and d["budget"] == 40000


def test_live_food_stops_at_allergy_clause():
    d = chat("ăn bánh canh mà mình dị ứng cua")
    assert low(d["food_name"]) == "bánh canh" and "cua" in [a.lower() for a in d["allergies"]]


@pytest.mark.parametrize("message", ["cho mình cơm gà dưới 40k gần trường quận 5", "trà sữa nào gần nvc dưới 35k"])
def test_live_near_campus_is_not_radius(message):
    d = chat(message)
    assert d["radius_m"] is None and d["campus"] == "q5"
