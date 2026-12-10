"""
tests/test_chat_edge.py

/chat ở chế độ offline (regex dự phòng): đổi món nhiều lượt, giữ/xoá chế độ cay–chay,
biên ngân sách / bán kính, gõ không dấu, từ na ná nhau.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def chat(*messages, state=None):
    data = dict(state or {})
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        for m in messages:
            data = client.post("/chat", json={**data, "message": m}).json()
    return data


# ---------------------------------------------------------------- nhận món
@pytest.mark.parametrize("message, food", [
    ("tôi muốn ăn phở", "phở"),
    ("cho tôi cơm tấm đi", "cơm tấm"),
    ("cho mình bún bò nhé", "bún bò"),
    ("thèm bánh mì quá", "bánh mì"),
    ("ăn hủ tiếu thôi", "hủ tiếu"),
    ("tìm quán bún chả nào ngon", "bún chả"),
    ("muon an com ga", "com ga"),
    ("tôi muốn ăn bánh canh cua ở quận 5", "bánh canh cua"),
    ("ăn phở dưới 50k", "phở"),
    ("ăn phở 40k", "phở"),
    ("ăn mì quảng nhen", "mì quảng"),
    ("tui muốn ăn bò bía", "bò bía"),
])
def test_food_extracted(message, food):
    assert (chat(message)["food_name"] or "").lower() == food


@pytest.mark.parametrize("message", [
    "đi bộ tới quán phở",        # 'đi' không phải trợ từ cuối ở đây
    "ăn phở đi bộ được không",
])
def test_di_bo_not_cut_as_particle(message):
    food = (chat(message)["food_name"] or "").lower()
    assert food.startswith("phở")
    assert food != "phở đi"


@pytest.mark.parametrize("message, bad", [
    ("thôi ăn chay đi", "đi"),
    ("ăn gì cũng được", "gì"),
    ("tôi dị ứng tôm, muốn ăn bún", "tôm"),
])
def test_food_not_garbage(message, bad):
    assert (chat(message)["food_name"] or "") != bad


def test_allergy_clause_not_food():
    d = chat("tôi bị dị ứng đậu phộng, muốn ăn bún ở quận 5")
    assert (d["food_name"] or "").lower() == "bún"
    assert any("đậu phộng" in a for a in d["allergies"])


# ---------------------------------------------------------------- đổi món nhiều lượt
def test_switch_food_resets_spicy():
    d = chat("tôi muốn ăn mì cay", "quận 5", "cho tôi cơm tấm đi")
    assert (d["food_name"] or "").lower() == "cơm tấm"
    assert d["preference"] != "cay"


def test_switch_food_keeps_spicy_when_restated():
    d = chat("tôi muốn ăn mì cay", "quận 5", "đổi sang bún bò cay")
    assert d["preference"] == "cay"


def test_switch_food_keeps_vegetarian():
    d = chat("tôi ăn chay", "quận 5", "ăn bún đi")
    assert d["preference"] == "chay"


def test_switch_food_resets_khong_cay():
    d = chat("ăn bún bò không cay ở quận 5", "cho tôi phở đi")
    assert d["preference"] != "khong_cay"


def test_same_food_keeps_spicy():
    d = chat("ăn mì cay ở quận 5", "dưới 50k")
    assert d["preference"] == "cay"


def test_three_switches_last_wins():
    d = chat("ăn phở ở quận 5", "cho tôi cơm tấm đi", "thôi ăn bún chả")
    assert (d["food_name"] or "").lower() == "bún chả"


def test_campus_kept_when_switching_food():
    d = chat("ăn phở ở làng đại học", "cho tôi cơm tấm đi")
    assert d["campus"] == "lang"


def test_budget_kept_when_switching_food():
    d = chat("ăn phở ở quận 5 dưới 40k", "cho tôi cơm tấm đi")
    assert d["budget"] == 40000


# ---------------------------------------------------------------- cay vs cây số vs chay
@pytest.mark.parametrize("message, pref", [
    ("ăn mì cay ở quận 5", "cay"),
    ("ăn bún không cay ở quận 5", "khong_cay"),
    ("ăn bún ít cay ở quận 5", "it_cay"),
    ("ăn chay ở quận 5", "chay"),
    ("an chay o quan 5", "chay"),
    ("ăn phở trong 2 cây số ở quận 5", None),
    ("ăn phở gần cây xăng ở quận 5", None),
])
def test_preference_similar_words(message, pref):
    assert chat(message)["preference"] == pref


# ---------------------------------------------------------------- biên ngân sách / bán kính
@pytest.mark.parametrize("message, budget", [
    ("ăn phở ở quận 5 dưới 1 xị", 100000),
    ("ăn phở ở quận 5 dưới nửa xị", 50000),
    ("ăn phở ở quận 5 dưới 2 chục", 20000),
    ("ăn phở ở quận 5 dưới 45k", 45000),
    ("ăn phở ở quận 5 dưới 45.000đ", 45000),
    ("ăn phở ở quận 5 dưới 45 nghìn", 45000),
])
def test_budget_formats(message, budget):
    assert chat(message)["budget"] == budget


@pytest.mark.parametrize("message, radius", [
    ("ăn phở ở quận 5 trong 500m", 500),
    ("ăn phở ở quận 5 trong 1km", 1000),
    ("ăn phở ở quận 5 trong 1.5km", 1500),
    ("ăn phở ở quận 5 trong nửa cây số", 500),
    ("ăn phở ở quận 5 trong 2 cây", 2000),
])
def test_radius_formats(message, radius):
    assert chat(message)["radius_m"] == radius


@pytest.mark.parametrize("message", [
    "ăn phở ở quận 5 dưới 0k",
    "ăn phở ở quận 5 trong 0m",
    "ăn phở ở quận 5 dưới 999999999k",
    "ăn phở ở quận 5 trong 99999km",
])
def test_extreme_values_do_not_crash(message):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        r = client.post("/chat", json={"message": message})
    assert r.status_code == 200
    d = r.json()
    assert d["budget"] is None or d["budget"] > 0
    assert d["radius_m"] is None or d["radius_m"] > 0


def test_budget_range():
    d = chat("ăn phở ở quận 5 từ 30k đến 50k")
    assert d["budget_min"] == 30000 and d["budget"] == 50000


def test_budget_range_reversed():
    d = chat("ăn phở ở quận 5 từ 50k đến 30k")
    assert d["budget_min"] is None or d["budget_min"] <= d["budget"]


# ---------------------------------------------------------------- cơ sở
@pytest.mark.parametrize("message, campus", [
    ("ăn phở ở quận 5", "q5"),
    ("ăn phở ở q5", "q5"),
    ("ăn phở ở cs1", "q5"),
    ("ăn phở ở nguyễn văn cừ", "q5"),
    ("ăn phở ở làng đại học", "lang"),
    ("ăn phở ở cs2", "lang"),
    ("ăn phở ở thủ đức", "lang"),
    ("an pho o quan 5", "q5"),
])
def test_campus_variants(message, campus):
    assert chat(message)["campus"] == campus


@pytest.mark.parametrize("message", ["ăn phở ở quận 10", "ăn phở ở quận 50", "ăn phở ở q15"])
def test_other_district_not_q5(message):
    assert chat(message)["campus"] != "q5"


# ---------------------------------------------------------------- input lạ
@pytest.mark.parametrize("message", ["", " ", "???", "🍜🍜🍜", "a" * 2000, "<script>alert(1)</script>",
                                     "'; DROP TABLE places; --"])
def test_weird_input_no_crash(message):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        r = client.post("/chat", json={"message": message})
    assert r.status_code in (200, 422)


# ---------------------------------------------------------------- lỗi tìm ra nhờ bộ 137 quán thật (10/12/2026)
@pytest.mark.parametrize("message", [
    "nhóm 3 đứa có 120k ăn cơm tấm",      # "120k ăn" từng bị đọc thành "k ăn" = không ăn -> dị ứng "cơm tấm"
    "có 50k ăn phở",
    "tầm 40k ăn gì gần trường",
])
def test_money_k_not_allergy(message):
    assert chat(message)["allergies"] == []


@pytest.mark.parametrize("message, allergy", [
    ("tôi k ăn hành, cho tôi phở", "hành"),
    ("mình không ăn được tôm, ăn hủ tiếu", "tôm"),
    ("ko ăn hải sản nha, cho bún", "hải sản"),
])
def test_real_negation_still_allergy(message, allergy):
    assert allergy in chat(message)["allergies"]


@pytest.mark.parametrize("message, food", [
    ("ăn bánh canh mà mình dị ứng cua", "bánh canh"),
    ("ăn bánh canh nhưng dị ứng cua", "bánh canh"),
    ("ăn phở mà không có hành", "phở"),
    ("tìm quán chè gần thôi", "chè"),
])
def test_food_stops_at_clause(message, food):
    assert (chat(message)["food_name"] or "").lower().strip() == food


@pytest.mark.parametrize("message, radius", [
    ("cho mình cơm gà dưới 40k gần trường quận 5", None),  # "gần trường" = chỉ cơ sở
    ("trà sữa nào gần nvc dưới 35k", None),
    ("ăn phở gần trường thôi", 500),
    ("tìm quán chè gần thôi", 500),
])
def test_near_campus_is_not_radius(message, radius):
    assert chat(message)["radius_m"] == radius
