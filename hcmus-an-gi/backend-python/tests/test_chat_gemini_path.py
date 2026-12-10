"""
tests/test_chat_gemini_path.py

Nhánh CÓ Gemini, nhưng Gemini được GIẢ LẬP (không tốn quota, chạy offline, kết quả cố định).
Mục tiêu: chứng minh khi có Gemini thì Gemini là nguồn quyết định, regex không chen vào:
- câu gửi cho Gemini còn nguyên (không bị cắt "cay", "đi bộ", "rẻ nhất"...)
- preference / distance_mode / group_size lấy từ Gemini
- đổi món: xoá "cay" dựa trên việc Gemini thấy lượt này có nhắc sở thích hay không
- ngân sách: regex chỉ bổ sung khi Gemini bỏ trống, không ghi đè số của Gemini
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app import app
from input_understanding import extractor
from input_understanding.schemas import ExtractedIntent

client = TestClient(app)


def turn(message, model, state=None):
    with patch("app.extract_intent", return_value=model) as spy:
        data = client.post("/chat", json={**(state or {}), "message": message}).json()
    return data, spy


# ---------------------------------------------------------------- regex không cắt câu
def test_full_message_reaches_gemini():
    msg = "mì cay đi bộ rẻ nhất ở quận 5"
    _, spy = turn(msg, ExtractedIntent(food_name="mì cay", preference="cay", campus="q5", sort_order="price_asc"))
    sent = spy.call_args[0][0]
    assert "cay" in sent and "đi bộ" in sent and "rẻ nhất" in sent


def test_gemini_preference_not_overridden_by_regex():
    # regex cũ thấy chữ "cay" -> đặt cay; Gemini hiểu "ớt cay quá thì thôi" là KHÔNG cay
    d, _ = turn("ăn bún bò, cay quá thì thôi nha, quận 5",
                ExtractedIntent(food_name="bún bò", campus="q5", preference="khong_cay"))
    assert d["preference"] == "khong_cay"


def test_gemini_no_preference_for_cay_lookalike():
    d, _ = turn("ăn phở gần cây xăng quận 5", ExtractedIntent(food_name="phở", campus="q5"))
    assert d["preference"] is None


def test_distance_mode_from_gemini():
    d, _ = turn("tính theo đường chim bay nhé", ExtractedIntent(distance_mode="radius"),
                state={"campus": "q5", "food_name": "phở"})
    assert d["distance_mode"] == "radius"


def test_distance_mode_kept_when_gemini_silent():
    d, _ = turn("ăn phở quận 5", ExtractedIntent(food_name="phở", campus="q5"),
                state={"distance_mode": "radius"})
    assert d["distance_mode"] == "radius"


def test_sort_order_from_gemini():
    d, _ = turn("quán nào rẻ nhất", ExtractedIntent(sort_order="price_asc"),
                state={"campus": "q5", "food_name": "phở"})
    assert d["sort_order"] == "price_asc"


@pytest.mark.parametrize("size, total, per_person", [(3, 150000, 50000), (4, 100000, 25000), (1, 40000, 40000)])
def test_group_budget_divided(size, total, per_person):
    d, _ = turn(f"đi {size} người {total // 1000}k quận 5",
                ExtractedIntent(campus="q5", group_size=size, budget=total))
    assert d["budget"] == per_person


# ---------------------------------------------------------------- đổi món & sở thích
def test_switch_food_clears_cay_when_gemini_sees_no_preference():
    d1, _ = turn("ăn mì cay quận 5", ExtractedIntent(food_name="mì cay", preference="cay", campus="q5"))
    d2, _ = turn("cho tôi cơm tấm đi", ExtractedIntent(food_name="cơm tấm"), state=d1)
    assert d2["food_name"] == "cơm tấm" and d2["preference"] is None


def test_switch_food_keeps_cay_when_gemini_says_cay():
    d1, _ = turn("ăn mì cay quận 5", ExtractedIntent(food_name="mì cay", preference="cay", campus="q5"))
    d2, _ = turn("đổi sang bún bò cay", ExtractedIntent(food_name="bún bò", preference="cay"), state=d1)
    assert d2["preference"] == "cay"


def test_switch_food_keeps_vegetarian():
    d1, _ = turn("ăn chay quận 5", ExtractedIntent(preference="chay", campus="q5"))
    d2, _ = turn("ăn bún đi", ExtractedIntent(food_name="bún"), state=d1)
    assert d2["preference"] == "chay"


def test_same_food_keeps_cay():
    d1, _ = turn("ăn mì cay quận 5", ExtractedIntent(food_name="mì cay", preference="cay", campus="q5"))
    d2, _ = turn("dưới 50k", ExtractedIntent(budget=50000), state=d1)
    assert d2["preference"] == "cay" and d2["budget"] == 50000


def test_gemini_failure_falls_back_to_regex():
    with patch("app.extract_intent", side_effect=RuntimeError("quota")):
        d = client.post("/chat", json={"message": "ăn phở quận 5 dưới 1 xị"}).json()
    assert d["campus"] == "q5" and d["budget"] == 100000


# ---------------------------------------------------------------- extract_intent: regex chỉ bổ sung
def _fake_gemini(json_text, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    fake = MagicMock()
    fake.models.generate_content.return_value = SimpleNamespace(text=json_text)
    return patch.object(extractor.genai, "Client", return_value=fake)


def test_regex_does_not_override_gemini_budget(monkeypatch):
    with _fake_gemini('{"food_name": "phở", "budget": 45000}', monkeypatch):
        out = extractor.extract_intent("phở tầm 40-50k, tốt nhất 45k", {})
    assert out.budget == 45000


def test_regex_fills_budget_gemini_missed(monkeypatch):
    with _fake_gemini('{"food_name": "phở"}', monkeypatch):
        out = extractor.extract_intent("phở dưới 50k", {})
    assert out.budget == 50000


def test_regex_keeps_full_food_name_when_gemini_shortens(monkeypatch):
    with _fake_gemini('{"food_name": "bánh mì"}', monkeypatch):
        out = extractor.extract_intent("ăn bánh mì que", {})
    assert out.food_name == "bánh mì que"


def test_invalid_preference_from_gemini_rejected(monkeypatch):
    # schema chỉ nhận cay/khong_cay/it_cay/chay/man/thanh_dam -> thử model kế tiếp rồi báo lỗi
    with _fake_gemini('{"food_name": "phở", "preference": "spicy"}', monkeypatch):
        with pytest.raises(ValueError):
            extractor.extract_intent("phở cay", {})


# ---------------------------------------------------------------- "gần trường" chỉ nêu cơ sở (10/12/2026)
import pytest as _pytest  # noqa: E402
from input_understanding.extractor import _near_campus_only  # noqa: E402


@_pytest.mark.parametrize("message, expected", [
    ("cho mình cơm gà dưới 40k gần trường quận 5", True),
    ("trà sữa nào gần nvc dưới 35k", True),
    ("ăn phở gần cs2", True),
    ("ăn phở gần trường thôi", False),
    ("quán sát trường gần trường", False),
    ("gần trường trong 800m", False),
    ("tìm quán chè gần thôi", False),
    ("ăn phở ở quận 5", False),
])
def test_near_campus_only(message, expected):
    assert _near_campus_only(message) is expected
