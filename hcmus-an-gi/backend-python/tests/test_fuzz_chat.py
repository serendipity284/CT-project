"""
tests/test_fuzz_chat.py

Sinh tự động câu chat ghép từ nhiều mảnh như người dùng hay gõ (lời mở đầu, món, ngân sách, cơ sở,
khoảng cách, trợ từ cuối câu, dị ứng nhiều món, câu phủ định) rồi kiểm tra nhánh regex (Gemini lỗi)
hiểu đúng từng thành phần. Seed cố định nên kết quả lặp lại được; đổi FUZZ_SEED / FUZZ_N để quét thêm.
"""
import os
import random
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient

from app import app
from input_understanding.food import remove_accents
from services.ingredient_names import canonical_allergen_list

client = TestClient(app)
SEED = int(os.getenv("FUZZ_SEED", "7"))
N = int(os.getenv("FUZZ_N", "300"))

PRE = ["", "tôi muốn ăn", "thèm", "cho mình", "tìm quán", "ăn", "muon an", "e muốn ăn", "đi ăn", "cho tui ăn"]
DISHES = ["phở bò", "cơm tấm", "bún bò huế", "bánh mì", "hủ tiếu", "mì cay", "bánh xèo", "trà sữa", "cơm gà",
          "bún riêu", "lẩu thái", "xôi", "chè", "gỏi cuốn", "bánh canh cua", "ốc", "pizza", "cà phê", "bò bía",
          "mì quảng", "com tam", "bun cha"]
BUDGET = [("", None), ("dưới 40k", 40000), ("40 nghìn", 40000), ("tầm 3 chục", 30000), ("1 xị", 100000),
          ("40-50k", 50000), ("không quá 35k", 35000), ("50 ngàn", 50000)]
CAMPUS = [("", None), ("ở q5", "q5"), ("cs1", "q5"), ("làng đh", "lang"), ("ở cs2", "lang"), ("quận 5", "q5"),
          ("gần nvc", "q5")]
RADIUS = [("", None), ("trong 1km", 1000), ("500m", 500), ("nửa cây số", 500), ("trong vòng 2 km", 2000)]
SUFFIX = ["", "nha", "đi", "nhé bạn", "hong", "ạ", "với", "thôi", "nhen"]

VERBS = ["dị ứng", "bị dị ứng với", "mình dị ứng", "ko ăn được", "không ăn đc", "kiêng", "tránh", "em bị dị ứng"]
ITEMS = ["tôm", "cua", "hải sản", "đậu phộng", "trứng", "sữa", "thịt bò", "mực", "hành", "tỏi", "đậu nành", "mè",
         "cá", "thịt gà", "nấm", "ốc"]
JOINS = [", ", " và ", " với ", " hoặc ", ","]
TAILS = ["", " nha", " nhé", " ạ", " đó", " luôn"]
NEGATIONS = ["tôi không dị ứng gì cả", "mình không bị dị ứng gì đâu", "hết dị ứng rồi", "không kiêng gì hết",
             "chả dị ứng gì", "ko dị ứng gì nha", "tui không có dị ứng"]


def _search_cases():
    rnd = random.Random(SEED)
    for _ in range(N):
        p, d, b, c, r, s = (rnd.choice(PRE), rnd.choice(DISHES), rnd.choice(BUDGET), rnd.choice(CAMPUS),
                            rnd.choice(RADIUS), rnd.choice(SUFFIX))
        yield " ".join(x for x in (p, d, b[0], c[0], r[0], s) if x), d, b[1], c[1], r[1]


def _allergy_cases():
    rnd = random.Random(SEED + 1)
    for _ in range(N):
        items = rnd.sample(ITEMS, rnd.randint(1, 3))
        clause = f"{rnd.choice(VERBS)} {rnd.choice(JOINS).join(items)}{rnd.choice(TAILS)}"
        dish = rnd.choice(["phở", "bún riêu", "cơm tấm", "bánh mì", "hủ tiếu", "mì cay", "cơm gà", "bánh canh"])
        form = rnd.randint(0, 3)
        msg = [clause, f"ăn {dish} mà {clause}", f"{clause}, tìm {dish} ở q5 40k", f"tìm {dish} ở q5 nhưng {clause}"][form]
        yield msg, items, dish if form else None


def _chat(message, **state):
    with patch("app.extract_intent", side_effect=RuntimeError("offline")):
        return client.post("/chat", json={**state, "message": message}).json()


@pytest.mark.parametrize("msg, dish, budget, campus, radius", list(_search_cases()))
def test_fuzz_search_sentence(msg, dish, budget, campus, radius):
    d = _chat(msg)
    assert remove_accents((d["food_name"] or "").lower()) == remove_accents(dish)
    if budget:
        assert d["budget"] == budget
    if campus:
        assert d["campus"] == campus
    if radius:
        assert d["radius_m"] == radius
    assert d["allergies"] == []


@pytest.mark.parametrize("msg, items, dish", list(_allergy_cases()))
def test_fuzz_allergy_sentence(msg, items, dish):
    d = _chat(msg)
    assert set(d["allergies"]) == set(canonical_allergen_list(items))
    if dish:
        assert (d["food_name"] or "").lower() == dish


@pytest.mark.parametrize("msg", NEGATIONS)
@pytest.mark.parametrize("before", [[], ["tôm"]])
def test_fuzz_negation_clears(msg, before):
    assert _chat(msg, allergies=before)["allergies"] == []
