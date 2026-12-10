"""Regression test cho các lỗi đọc input đã sửa ngày 10/12/2026."""
import pytest

from input_understanding.extractor import _extract_allergies_fallback
from input_understanding.food import fallback_extract_food


@pytest.mark.parametrize("msg,expected", [
    # không phải dị ứng: vị, chế độ ăn, bữa ăn, khoảng cách
    ("không ăn chay, tìm cơm tấm", []),
    ("tôi không ăn cay", []),
    ("mình k ăn sáng, tìm cơm trưa", []),
    ("tránh xa trường nha, tìm phở", []),
    ("không ăn ở quán đông người", []),
    ("120k ăn cơm tấm", []),
    # dị ứng thật, cắt đúng chỗ
    ("dị ứng tôm nhưng muốn ăn bún", ["tôm"]),
    ("tìm bún bò dưới 40k mà mình dị ứng cua", ["cua"]),
    ("kiêng ăn đồ chiên rán trong 1km", ["đồ chiên rán"]),
    ("không ăn được hải sản và đậu phộng nhé", ["hải sản", "đậu phộng"]),
    ("ko ăn hành", ["hành"]),
    ("tìm quán không ăn bột ngọt", ["bột ngọt"]),
])
def test_allergy_fallback(msg, expected):
    assert _extract_allergies_fallback(msg) == expected


@pytest.mark.parametrize("msg,food", [
    ("phở bò gần trường quận 5", "phở bò"),
    ("cơm gà q5", "cơm gà"),
    ("phở bò ở làng đại học", "phở bò"),
    ("tăng bán kính 1km", None),
    ("bán kính 2km", None),
    ("tìm phở trong bán kính 1km", "phở"),
    ("tìm quán bán bánh mì que", "bánh mì que"),
    ("quận 5", None),
    ("hôm nay tôi buồn", None),
    ("ok, tôi muốn rẻ hơn", None),
])
def test_food_fallback(msg, food):
    assert fallback_extract_food(msg).food_name == food


def test_allergy_drops_conflicting_food_from_context():
    """Lượt trước tìm 'cơm', lượt này khai 'dị ứng với cơm' -> bỏ món 'cơm' (trước đây ra 0 quán)."""
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from app import app
    from input_understanding.schemas import ExtractedIntent

    mock = ExtractedIntent(intent="recommendation", campus="q5", allergies=["cơm"])
    with patch("app.extract_intent", return_value=mock):
        res = TestClient(app).post("/chat", json={
            "message": "tôi mới nhớ ra là mình bị dị ứng với cơm, hãy gợi ý cho tôi 5 món ăn khác",
            "campus": "q5", "food_name": "cơm",
        })
    assert res.status_code == 200
    data = res.json()
    assert data["food_name"] is None
    assert "cơm" in data["allergies"]


def _post_chat(body, mock=None, raise_exc=False):
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from app import app
    kw = {"side_effect": Exception("offline")} if raise_exc else {"return_value": mock}
    with patch("app.extract_intent", **kw):
        return TestClient(app).post("/chat", json=body).json()


def test_dish_ideas_skip_allergy_and_previous_food():
    import app as appmod
    from input_understanding.schemas import ExtractedIntent
    appmod._catalog_names.pop("q5", None)  # chưa nạp thực đơn -> giữ nguyên món Gemini gợi ý
    mock = ExtractedIntent(intent="recommendation", campus="q5", allergies=["cơm"], wants_dish_ideas=True,
                           suggested_foods=["cơm tấm", "phở bò", "bún bò Huế", "hủ tiếu", "bánh mì", "mì xào"])
    data = _post_chat({"message": "mình dị ứng với cơm, gợi ý cho tôi 5 món khác", "campus": "q5",
                       "food_name": "cơm", "budget_unlimited": True, "radius_unlimited": True}, mock)
    assert data["food_name"] is None
    assert data["suggested_foods"] == ["phở bò", "bún bò Huế", "hủ tiếu", "bánh mì", "mì xào"]
    assert data["reply"].startswith("Bạn thử 5 món")
    assert data["ready"] is True


def test_dish_ideas_grounded_in_menu():
    import app as appmod
    from input_understanding.schemas import ExtractedIntent
    appmod._catalog_names["q5"] = ("Phở bò tái", "Bún bò Huế đặc biệt", "Cơm tấm sườn", "Hủ tiếu Nam Vang", "Quán Cô Ba")
    try:
        mock = ExtractedIntent(intent="recommendation", campus="q5", allergies=["cơm"], wants_dish_ideas=True,
                               dish_count=3, suggested_foods=["phở bò", "bánh xèo"])
        data = _post_chat({"message": "gợi ý 3 món", "campus": "q5", "budget_unlimited": True,
                           "radius_unlimited": True}, mock)
        # "bánh xèo" không quán nào bán -> bỏ; bù bằng món có thật, không có cơm
        assert data["suggested_foods"] == ["phở bò", "bún bò", "hủ tiếu"]
    finally:
        appmod._catalog_names.pop("q5", None)


def test_dish_ideas_regex_fallback():
    import app as appmod
    appmod._catalog_names["q5"] = ("Phở bò tái", "Bún bò Huế", "Cơm tấm sườn", "Hủ tiếu Nam Vang")
    try:
        data = _post_chat({"message": "gợi ý cho tôi 2 món khác", "campus": "q5", "food_name": "phở bò",
                           "budget_unlimited": True, "radius_unlimited": True}, raise_exc=True)
        assert data["suggested_foods"] == ["bún bò", "cơm tấm"]
    finally:
        appmod._catalog_names.pop("q5", None)


@pytest.mark.parametrize("gemini", [True, False])
def test_result_limit(gemini):
    from input_understanding.schemas import ExtractedIntent
    body = {"message": "gợi ý còn lại 5 quán thôi, nhiều quá khó chọn", "campus": "q5", "food_name": "phở",
            "budget": 40000, "radius_m": 1000}
    mock = ExtractedIntent(intent="refine_search")  # Gemini bỏ trống -> regex bổ sung
    data = _post_chat(body, mock) if gemini else _post_chat(body, raise_exc=True)
    assert data["result_limit"] == 5
    assert data["food_name"] == "phở"  # giữ món cũ, không lấy "gợi ý còn lại" làm tên món
    assert data["ready"] is True
    assert "5 quán" in data["reply"]


def test_result_limit_not_campus():
    data = _post_chat({"message": "cơm dưới 40k quận 5 trong 1km", "campus": "q5"}, raise_exc=True)
    assert data.get("result_limit") is None
