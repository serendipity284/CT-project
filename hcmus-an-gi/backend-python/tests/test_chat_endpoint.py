"""
tests/test_chat_endpoint.py

Kiểm tra API endpoint /chat của FastAPI:
- Nhận diện ngân sách 200000 và các định dạng qua fallback regex & normalizer
- Các trường hợp cảm xúc (Sadness, Stress, Tiredness, Happiness, Celebration, Boredom, Comfort)
- Ngữ cảnh đa lượt (Multi-turn context management)
- Không ghi đè ngân sách hợp lệ
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from app import app
from input_understanding.schemas import ExtractedIntent, EmotionInfo

client = TestClient(app)


@pytest.mark.parametrize("offline", [True, False])
def test_any_dish_search_clears_dish_filters(offline):
    model = ExtractedIntent(campus="q5", food_name="mọi món")
    with patch("app.extract_intent", return_value=model, side_effect=RuntimeError("offline") if offline else None):
        data = client.post("/chat", json={
            "message": "tôi có thể ăn mọi món ở quận 5",
            "food_name": "phở bò", "suggested_foods": ["bún bò"], "budget": 40000,
        }).json()
    assert data["ready"] and data["campus"] == "q5"
    assert data["food_name"] is None and data["suggested_foods"] == []
    assert data["budget"] == 40000 and "mọi món" not in data["reply"]


def test_named_place_after_campus_question():
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        first = client.post("/chat", json={"message": "tôi muốn ăn cơm tấm"}).json()
        assert not first["ready"]
        second = client.post("/chat", json={**first, "message": "ở quán cơm tấm 123"}).json()
    assert second["ready"] and second["campus"] is None
    assert second["place_name"] == "cơm tấm 123"
    assert second["food_name"] == "cơm tấm"
    assert second["budget"] == first["budget"]


@pytest.mark.parametrize("message, expected_name, asks_campus", [
    ("Tìm quán Cô Ba", "Cô Ba", False),
    ("Muốn ăn mừng ở quán Cô Ba", "Cô Ba", False),
    ("Tìm quán bán bánh mì que", None, True),
])
def test_campus_prompt_depends_on_named_place(message, expected_name, asks_campus):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        response = client.post("/chat", json={"message": message})
    assert response.status_code == 200
    data = response.json()
    assert data["campus"] is None
    assert data["place_name"] == expected_name
    assert ("cơ sở" in data["reply"].lower()) == asks_campus


# ---------------------------------------------------------------------------
# PHẦN 1: TEST BUDGET RECOGNITION QUA /chat
# ---------------------------------------------------------------------------

class TestChatBudgetRecognition:
    """Kiểm tra nhận diện ngân sách qua endpoint /chat."""

    @pytest.mark.parametrize("msg,expected_budget", [
        ("ngân sách 200000", 200000),
        ("quận 5, dưới 200000, 500m", 200000),
        ("dưới 200k", 200000),
        ("dưới 200 K", 200000),
        ("ăn dưới 200.000đ", 200000),
        ("tầm 200,000 VND", 200000),
        ("khoảng 200 nghìn", 200000),
        ("khoảng 0.2 triệu", 200000),
        ("dưới 1 triệu", 1000000),
        ("ăn tầm 1.5 triệu", 1500000),
    ])
    def test_budget_formats_via_fallback(self, msg, expected_budget):
        """Khi Gemini không khả dụng (hoặc lỗi), fallback regex dùng normalizer nhận diện chính xác."""
        with patch("app.extract_intent", side_effect=Exception("No API key / network")):
            res = client.post("/chat", json={"message": msg, "campus": "q5", "radius_m": 500})
            assert res.status_code == 200
            data = res.json()
            assert data["budget"] == expected_budget

    def test_plain_200000_input(self):
        """Tin nhắn chỉ có đúng '200000'."""
        with patch("app.extract_intent", side_effect=Exception("No API key")):
            res = client.post("/chat", json={"message": "200000", "campus": "q5"})
            assert res.status_code == 200
            data = res.json()
            assert data["budget"] == 200000

    def test_existing_budget_not_overwritten_by_unrelated(self):
        """Ngân sách cũ không bị ghi đè bởi tin nhắn không chứa ngân sách."""
        with patch("app.extract_intent", side_effect=Exception("No API key")):
            res = client.post("/chat", json={
                "message": "quán nào gần trường?",
                "campus": "q5",
                "budget": 200000,
                "radius_m": 500
            })
            assert res.status_code == 200
            data = res.json()
            assert data["budget"] == 200000


# ---------------------------------------------------------------------------
# PHẦN 2: TEST EMOTION RECOGNITION QUA /chat
# ---------------------------------------------------------------------------

class TestChatEmotionCases:
    """Kiểm tra các trường hợp cảm xúc theo Case A - E."""

    def test_case_a_sadness_with_food_intent(self):
        """Case A: Buồn + muốn ăn gì đó → gợi ý món ấm áp, empathetic."""
        mock_intent = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="sadness", confidence=0.92, wants_food_suggestion=True)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Hôm nay tôi buồn quá, muốn ăn gì đó cho vui."})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"]["category"] == "sadness"
            assert "buồn" in data["reply"].lower() or "cháo" in data["reply"].lower() or "ấm áp" in data["reply"].lower()
            assert data["ready"] is False  # Chưa chọn cơ sở / ngân sách

    def test_case_b_stress_food_intent(self):
        """Case B: Stress vì deadline → gợi ý nhẹ nhàng nạp năng lượng."""
        mock_intent = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="stress", confidence=0.90, wants_food_suggestion=True)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Tôi đang stress vì deadline, muốn ăn gì đó."})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"]["category"] == "stress"
            assert "deadline" in data["reply"].lower() or "stress" in data["reply"].lower()

    def test_case_c_celebration_happiness(self):
        """Case C: Thi xong muốn tự thưởng → gợi ý ăn ngon."""
        mock_intent = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="celebration", confidence=0.95, wants_food_suggestion=True)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Tôi vừa hoàn thành bài thi, muốn tự thưởng."})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"]["category"] == "celebration"
            assert "chúc mừng" in data["reply"].lower() or "đặc sản" in data["reply"].lower() or "xứng đáng" in data["reply"].lower()

    def test_case_d_emotion_without_explicit_food_intent(self):
        """Case D: Cảm xúc thuần túy không nhắc đến đồ ăn → đồng cảm, hỏi thăm nhẹ nhàng."""
        mock_intent = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="sadness", confidence=0.88, wants_food_suggestion=False)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Hôm nay tôi buồn quá."})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"]["category"] == "sadness"
            assert data["ready"] is False
            # Phản hồi nhẹ nhàng, không bắt ép tìm quán ngay
            assert "buồn" in data["reply"].lower()

    def test_case_e_explicit_search_combined_with_emotion(self):
        """Case E: Yêu cầu tìm quán cụ thể kèm cảm xúc → ưu tiên tìm quán và ready khi đủ thông tin."""
        mock_intent = ExtractedIntent(
            intent="search_food",
            campus="q5",
            budget=40000,
            radius_m=800,
            cuisine="cháo",
            keywords=["cháo"],
            emotion=EmotionInfo(category="tiredness", confidence=0.85, wants_food_suggestion=False)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={
                "message": "Tôi đang mệt, tìm cho tôi một quán cháo gần trường dưới 40k."
            })
            assert res.status_code == 200
            data = res.json()
            assert data["ready"] is True
            assert data["campus"] == "q5"
            assert data["budget"] == 40000
            assert data["radius_m"] == 800
            assert data["emotion"]["category"] == "tiredness"

    def test_boredom_case(self):
        """Chán ăn cơm, muốn đổi món."""
        mock_intent = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="boredom", confidence=0.90, wants_food_suggestion=True)
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Tôi chán ăn cơm rồi, muốn đổi món."})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"]["category"] == "boredom"
            assert "đổi" in data["reply"].lower() or "chán" in data["reply"].lower() or "bún" in data["reply"].lower()

    def test_neutral_message(self):
        """Tin nhắn trung tính, không cảm xúc."""
        mock_intent = ExtractedIntent(
            intent="search_food",
            campus="q5",
            budget=50000,
            radius_m=500,
            emotion=None
        )
        with patch("app.extract_intent", return_value=mock_intent):
            res = client.post("/chat", json={"message": "Quận 5, dưới 50k, 500m"})
            assert res.status_code == 200
            data = res.json()
            assert data["emotion"] is None
            assert data["ready"] is True


# ---------------------------------------------------------------------------
# PHẦN 3: TEST MULTI-TURN CONTEXT MANAGEMENT QUA /chat
# ---------------------------------------------------------------------------

class TestChatMultiTurnContext:
    """Kiểm tra quản lý ngữ cảnh qua nhiều lượt hội thoại liên tiếp."""

    def test_three_turn_flow(self):
        """
        Lượt 1: User: "Hôm nay tôi stress quá."
        Lượt 2: User: "Gợi ý cho tôi món gì ăn đi."
        Lượt 3: User: "Tìm quán cháo dưới 40k ở Quận 5 trong 500m."
        """
        # Turn 1
        mock_turn1 = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="stress", confidence=0.92, wants_food_suggestion=False)
        )
        with patch("app.extract_intent", return_value=mock_turn1):
            res1 = client.post("/chat", json={"message": "Hôm nay tôi stress quá."})
            data1 = res1.json()
            assert data1["emotion"]["category"] == "stress"
            assert data1["ready"] is False

        # Turn 2: Frontend gửi lại emotion từ Turn 1
        mock_turn2 = ExtractedIntent(
            intent="emotion_based_food_suggestion",
            emotion=EmotionInfo(category="stress", confidence=0.92, wants_food_suggestion=True)
        )
        with patch("app.extract_intent", return_value=mock_turn2):
            res2 = client.post("/chat", json={
                "message": "Gợi ý cho tôi món gì ăn đi.",
                "emotion": data1["emotion"],
                "emotion_turn": data1["emotion_turn"],
                "turn_count": data1["turn_count"],
            })
            data2 = res2.json()
            assert data2["emotion"]["category"] == "stress"
            assert data2["ready"] is False

        # Turn 3: User cung cấp đầy đủ thông tin tìm kiếm
        mock_turn3 = ExtractedIntent(
            intent="search_food",
            campus="q5",
            budget=40000,
            radius_m=500,
            cuisine="cháo",
            keywords=["cháo"],
            emotion=None  # không nhắc lại cảm xúc
        )
        with patch("app.extract_intent", return_value=mock_turn3):
            res3 = client.post("/chat", json={
                "message": "Tìm quán cháo dưới 40k ở Quận 5 trong 500m.",
                "emotion": data2["emotion"],
                "emotion_turn": data2["emotion_turn"],
                "turn_count": data2["turn_count"],
            })
            data3 = res3.json()
            assert data3["ready"] is True
            assert data3["campus"] == "q5"
            assert data3["budget"] == 40000
            assert data3["radius_m"] == 500
            # Cảm xúc stress vẫn được lưu giữ trong background context
            assert data3["emotion"] is not None
            assert data3["emotion"]["category"] == "stress"


@pytest.mark.parametrize("offline", [True, False])
def test_unlimited_filters_survive_followups_and_can_be_replaced(offline):
    def send(message, previous, **slots):
        with patch("app.extract_intent", side_effect=RuntimeError("offline") if offline else None,
                   return_value=ExtractedIntent(**slots)):
            response = client.post("/chat", json={**previous, "message": message})
        assert response.status_code == 200
        return response.json()

    first = send("Hôm nay tôi muốn ăn mì", {}, food_name="mì")
    both = send("Ở Quận 5, không quan tâm về giá cả hay khoảng cách gì hết", first, campus="q5")
    assert both["ready"] and both["food_name"] == "mì"
    assert both["budget"] is None and both["radius_m"] is None
    assert both["budget_unlimited"] and both["radius_unlimited"]
    priced = send("Dưới 40k thôi", both, budget=40000)
    assert priced["budget"] == 40000 and not priced["budget_unlimited"]
    assert priced["radius_m"] is None and priced["radius_unlimited"]
    nearby = send("Giá nào cũng được nhưng trong 500m", priced, radius_m=500)
    assert nearby["radius_m"] == 500 and not nearby["radius_unlimited"]
    assert nearby["budget"] is None and nearby["budget_unlimited"]
    assert nearby["food_name"] == "mì" and nearby["campus"] == "q5"


@pytest.mark.parametrize("message, low, high", [
    ("Tìm cơm tấm tối đa 45k", None, 45000),
    ("Tìm cơm tấm tối thiểu 30k", 30000, None),
    ("ít nhất 35.000đ", 35000, None),
    ("50 nghìn trở lên", 50000, None),
    ("ở quán Cô Ba từ 30 đến 50 nghìn", 30000, 50000),
    ("30–50k trong 500m", 30000, 50000),
    ("trong khoảng 500m", None, None),
])
def test_chat_budget_bounds(message, low, high):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        result = client.post("/chat", json={"message": message, "campus": "q5"}).json()
        assert result["ready"]
        assert (result["budget_min"], result["budget"]) == (low, high)
        followup = client.post("/chat", json={**result, "message": "bán kính 1km"}).json()
        assert (followup["budget_min"], followup["budget"]) == (low, high)
        cleared = client.post("/chat", json={**followup, "message": "bỏ giới hạn giá"}).json()
        assert cleared["budget_unlimited"] and cleared["budget_min"] is None and cleared["budget"] is None



@pytest.mark.parametrize("answer", ["có", "muốn", "ừ nhé", "ok"])
def test_emotion_offer_continues_search(answer):
    generated = "Thi xong rồi, ăn một tô phở nóng nghe cũng hợp đó."
    extraction = ExtractedIntent(
        intent="emotion_based_food_suggestion", reply=generated, suggested_foods=["phở"],
        emotion=EmotionInfo(category="stress", confidence=0.9, wants_food_suggestion=True),
    )
    with patch("app.extract_intent", return_value=extraction) as model:
        offer = client.post("/chat", json={"message": "Thi xong stress quá, ăn gì đây?"}).json()
        assert offer["reply"].startswith(generated) and offer["pending_action"]
        accepted = client.post("/chat", json={**offer, "message": answer}).json()
        assert offer["suggested_foods"] == accepted["suggested_foods"] == ["phở"]
        assert model.call_count == 1
    assert not accepted["ready"] and not accepted["pending_action"]
    assert "cơ sở" in accepted["reply"] and not accepted["food_name"]
    with patch("app.extract_intent", side_effect=ValueError("offline")):
        result = client.post("/chat", json={**accepted, "message": "Q5"}).json()
    assert result["ready"] and result["campus"] == "q5"
    assert result["suggested_foods"] == ["phở"]


def test_offline_offer_decline_and_accept_with_details():
    with patch("app.extract_intent", side_effect=ValueError("offline")):
        offer = client.post("/chat", json={"message": "Mình buồn, nên ăn gì?"}).json()
        assert offer["pending_action"] and "phở" in offer["reply"]
        declined = client.post("/chat", json={**offer, "message": "không muốn"}).json()
        assert offer["suggested_foods"] == ["phở", "súp"]
        assert not declined["suggested_foods"]
        assert not declined["pending_action"] and not declined["ready"]
        result = client.post("/chat", json={**offer, "message": "Có, tìm phở dưới 50k ở Q5"}).json()
        assert result["ready"] and not result["pending_action"]
        assert not result["suggested_foods"]
        assert (result["food_name"], result["budget"], result["campus"]) == ("phở", 50000, "q5")



@pytest.mark.parametrize("message,low,high", [
    ("có, dưới 50k", None, 50000),
    ("có dưới 50k", None, 50000),
    ("có 50k", None, 50000),
    ("có từ 30k đến 50k", 30000, 50000),
    ("có trên 40k", 40000, None),
])
def test_accept_offer_with_budget(message, low, high):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        result = client.post("/chat", json={
            "message": message, "pending_action": "confirm_emotion_search",
            "suggested_foods": ["cháo", "phở"], "campus": "q5",
        }).json()
    assert result["ready"] and result["food_name"] is None
    assert result["suggested_foods"] == ["cháo", "phở"]
    assert (result["budget_min"], result["budget"]) == (low, high)



@pytest.mark.parametrize("message,previous,expected", [
    ("Q5", {"pending_action": "confirm_emotion_search", "suggested_foods": ["phở", "súp"]},
     {"campus": "q5", "suggested_foods": ["phở", "súp"], "ready": True}),
    ("món thứ hai", {"suggested_foods": ["phở", "súp"]}, {"food_name": "súp"}),
    ("Tìm phở hoặc bún bò ở Q5", {}, {"food_name": None, "suggested_foods": ["phở", "bún bò"]}),
    ("Tìm phở rẻ nhất ở Q5", {}, {"food_name": "phở", "sort_order": "price_asc"}),
    ("Tìm quán mắc nhất ở Q5", {}, {"food_name": None, "sort_order": "price_desc"}),
    ("Quán còn mở lúc 22h ở Q5", {}, {"open_at": 1320, "food_name": None}),
    ("Tôi không buồn, tìm phở ở Q5", {}, {"food_name": "phở", "pending_action": None, "ready": True}),
    ("150k cho 3 người ở Q5", {}, {"budget": 50000, "campus": "q5"}),
    ("Gần hơn chút", {"food_name": "phở", "budget": 50000, "campus": "q5"},
     {"sort_order": "near", "food_name": "phở", "budget": 50000, "ready": True}),
    ("Tìm món không cay ở Q5", {}, {"food_name": None, "preference": "khong_cay"}),
    ("Tìm phở ở Q5 trong 500m đi bộ", {}, {"food_name": "phở", "radius_m": 500, "distance_mode": "walking"}),
    ("Hôm nay trời có mưa không?", {"campus": "q5"}, {"ready": False}),
])
def test_search_modifiers_offline(message, previous, expected):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        data = client.post("/chat", json={**previous, "message": message}).json()
    for key, value in expected.items():
        assert data[key] == value, (key, data)


def test_model_options_and_time_reach_next_turn():
    extraction = ExtractedIntent(food_options=["phở", "bún"], open_at=1170, sort_order="price_asc")
    with patch("app.extract_intent", return_value=extraction):
        first = client.post("/chat", json={"message": "Phở hay bún cũng được, muốn ăn lúc bảy rưỡi tối"}).json()
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        second = client.post("/chat", json={**first, "message": "Q5"}).json()
    assert second["ready"] and second["open_at"] == 1170
    assert second["suggested_foods"] == ["phở", "bún"] and second["sort_order"] == "price_asc"



@pytest.mark.parametrize("message, radius, food, keep", [
    ("có trong 500m", 500, None, True),
    ("có, trong vòng 1,5 km", 1500, None, True),
    ("có 1km", 1000, None, True),
    ("có với khoảng cách 1km", 1000, None, True),
    ("bán kính 800 mét", 800, None, True),
    ("có, bánh mì trong 500m", 500, "bánh mì", False),
    ("không, tìm bánh mì trong 500m", 500, "bánh mì", False),
    ("k", None, None, False),
])
def test_emotion_offer_radius_or_replacement(message, radius, food, keep):
    dishes = ["phở", "súp"]
    generated = ExtractedIntent(intent="emotion_based_food_suggestion", reply="Bạn thử phở hoặc súp nhé.",
        emotion=EmotionInfo(category="sadness", confidence=0.95, wants_food_suggestion=True),
        suggested_foods=dishes)
    with patch("app.extract_intent", return_value=generated):
        offer = client.post("/chat", json={"message": "Hơi buồn, nên ăn gì?"}).json()
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        reply = client.post("/chat", json={**offer, "message": message}).json()
        assert reply["radius_m"] == radius and reply["food_name"] == food
        assert reply["suggested_foods"] == (dishes if keep else [])
        if radius:
            result = client.post("/chat", json={**reply, "message": "Q5"}).json()
            assert result["ready"] and result["radius_m"] == radius
            assert result["food_name"] == food and result["suggested_foods"] == reply["suggested_foods"]



@pytest.mark.parametrize("source", ["offline", "empathy_only", "generated"])
def test_boredom_alone_offers_dishes_before_confirmation(source):
    extracted = ExtractedIntent(
        intent="emotion_based_food_suggestion",
        emotion=EmotionInfo(category="boredom", confidence=0.92, wants_food_suggestion=False),
        reply="Bạn thử bánh cuốn nhé." if source == "generated" else "Có vẻ bạn muốn đổi gió.",
        suggested_foods=["bánh cuốn"] if source == "generated" else [],
    )
    with patch("app.extract_intent", return_value=extracted,
               side_effect=RuntimeError("offline") if source == "offline" else None):
        offer = client.post("/chat", json={"message": "tôi chán"}).json()
        accepted = client.post("/chat", json={**offer, "message": "được"}).json()
    expected = ["bánh cuốn"] if source == "generated" else ["bánh mì", "bún"]
    assert offer["suggested_foods"] == accepted["suggested_foods"] == expected
    assert all(food in offer["reply"] and food in accepted["reply"] for food in expected)
    assert offer["pending_action"] and not accepted["pending_action"]



def test_translated_regex_uses_original_names_and_amounts():
    from types import SimpleNamespace

    with patch.dict("app._catalog_names", {"q5": ("phở",)}), \
         patch("app.extract_intent", side_effect=RuntimeError("offline")) as model, \
         patch("input_understanding.translation._translate") as translator:
        # _translate (Google Cloud Translation -> MyMemory) trả (ngôn ngữ nguồn, bản dịch)
        translator.return_value = ("en", "Tìm ZXQ0QXZ ở ZXQ1QXZ ít nhất ZXQ2QXZ")
        data = client.post("/chat", json={"message": "Find phở near Q5 for at least 50k"}).json()
        translator.assert_called_once_with("Find ZXQ0QXZ near ZXQ1QXZ for at least ZXQ2QXZ")
    model.assert_called_once()
    assert data["ready"] and data["campus"] == "q5" and data["food_name"] == "phở"
    assert data["budget_min"] == 50000 and data["budget"] is None


def test_translation_failure_keeps_numeric_minimum():
    with patch("app.extract_intent", side_effect=RuntimeError("offline")), \
         patch("input_understanding.translation._translate", side_effect=TimeoutError):
        data = client.post("/chat", json={"message": "at least 50k", "campus": "q5"}).json()
    assert data["budget_min"] == 50000 and data["budget"] is None


@pytest.mark.parametrize("message, expected", [("yes, 500m", 500), ("no", None)])
def test_english_offer_decision_is_local(message, expected):
    with patch("app.extract_intent") as model, patch("app.translate_for_regex") as translation:
        data = client.post("/chat", json={"message": message, "pending_action": "confirm_emotion_search",
            "suggested_foods": ["phở", "súp"], "campus": "q5"}).json()
    model.assert_not_called()
    translation.assert_not_called()
    assert data["radius_m"] == expected
    assert data["suggested_foods"] == (["phở", "súp"] if expected else [])
