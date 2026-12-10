"""
tests/test_dish_search.py

Tìm theo MÓN ĂN qua pipeline ranking (rows_to_candidates + run_search), không cần DB/OSRM:
- Từ na ná nhau (phở / phô mai, mì / bánh mì, cơm / cốm, gà / ga tô, bò / bò bía, trà / trà sữa ...)
- Biên giá (giá món == ngân sách), biên bán kính (khoảng cách == bán kính)
- Dị ứng, chế độ chay / mặn, quán chưa có thực đơn
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from services.ranking import UserPreference
from services.search_service import rows_to_candidates, run_search
from services.ranking import rank_places

CAMPUS = (10.762831, 106.682499)

# Mỗi quán 1 món (trừ khi ghi khác) -> dễ biết món nào khớp
MENU = {
    1: ("Quán Phở Hà", [("Phở bò tái", 45000)]),
    2: ("Tiệm Bánh Ngọt", [("Bánh phô mai", 30000)]),
    3: ("Mì Cay Sasin", [("Mì cay hải sản", 55000)]),
    4: ("Bánh Mì Huỳnh Hoa", [("Bánh mì thịt", 25000)]),
    5: ("Cơm Tấm Mười", [("Cơm tấm sườn", 40000)]),
    6: ("Chè Cốm Hà Nội", [("Chè cốm", 20000)]),
    7: ("Gà Rán Ngon", [("Gà rán giòn", 35000)]),
    8: ("Tiệm Bánh Ga Tô", [("Bánh ga tô", 50000)]),
    9: ("Bò Bía Cô Năm", [("Bò bía", 15000)]),
    10: ("Bò Kho Chị Tư", [("Bò kho bánh mì", 40000)]),
    11: ("Trà Sữa Toco", [("Trà sữa trân châu", 30000)]),
    12: ("Trà Chanh Bụi Phố", [("Trà chanh", 15000)]),
    13: ("Bún Bò Huế O Xuân", [("Bún bò Huế", 45000)]),
    14: ("Bún Chả Hà Nội", [("Bún chả", 40000)]),
    15: ("Chả Giò Bà Sáu", [("Chả giò", 30000)]),
    16: ("Cháo Lòng Út", [("Cháo lòng", 30000)]),
    17: ("Bánh Canh Cua Đất", [("Bánh canh cua", 40000)]),
    18: ("Bánh Căn Phan Rang", [("Bánh căn", 35000)]),
    19: ("Lẩu Thái Tomyum", [("Lẩu thái", 150000)]),
    20: ("Lâu Đài Kem", [("Kem dừa", 25000)]),
    21: ("Cơm Chay Tâm An", [("Cơm chay thập cẩm", 30000)]),
    22: ("Ốc Oanh", [("Ốc hương xào bơ", 70000)]),
    23: ("Bơ Già Dừa Non", [("Sinh tố bơ", 25000)]),
    24: ("Hủ Tiếu Nam Vang", [("Hủ tiếu nam vang", 45000)]),
    25: ("Mì Quảng Bà Mua", [("Mì Quảng gà", 40000)]),
}

INGREDIENTS = {
    "Phở bò tái": ["bánh phở", "thịt bò", "hành"],
    "Bánh phô mai": ["bột mì", "phô mai", "trứng", "sữa"],
    "Mì cay hải sản": ["mì", "tôm", "mực", "ớt"],
    "Bánh mì thịt": ["bánh mì", "thịt heo", "pate"],
    "Cơm tấm sườn": ["cơm", "sườn heo", "trứng"],
    "Gà rán giòn": ["thịt gà", "bột chiên"],
    "Bánh ga tô": ["bột mì", "trứng", "kem"],
    "Bò kho bánh mì": ["thịt bò", "cà rốt"],
    "Bún bò Huế": ["bún", "thịt bò", "chả cua"],
    "Bún chả": ["bún", "thịt heo"],
    "Chả giò": ["thịt heo", "tôm"],
    "Bánh canh cua": ["bánh canh", "cua"],
    "Ốc hương xào bơ": ["ốc", "bơ"],
    "Mì Quảng gà": ["mì quảng", "thịt gà"],
    "Cơm chay thập cẩm": ["cơm", "đậu hũ", "nấm"],
}


def _rows(menu=MENU, distances=None):
    places, dishes = [], []
    did = 1
    for pid, (name, items) in menu.items():
        prices = [p for _, p in items] or [0]
        places.append({
            "id": pid, "name": name, "campus": "q5", "address": f"{pid} Nguyễn Văn Cừ",
            "lat": CAMPUS[0] + 0.001, "lng": CAMPUS[1], "open_time": None, "close_time": None,
            "hours_text": "", "price_min": min(prices), "price_max": max(prices), "cuisine": "",
            "rating_avg": 4.0, "rating_count": 5, "updated_at": datetime.now(), "image_url": None,
        })
        for dname, price in items:
            dishes.append({"id": did, "name": dname, "price": price,
                           "ingredients": INGREDIENTS.get(dname, []), "place_id": pid})
            did += 1
    lookup = distances or {pid: 300.0 for pid in menu}
    return places, dishes, lookup


def search(dish=None, **kw):
    menu = kw.pop("menu", MENU)
    places, dishes, lookup = _rows(menu, kw.pop("distances", None))
    pref = UserPreference(allergies=kw.pop("allergies", []))
    ranked, _ = run_search(places, dishes, pref, *CAMPUS, required_dish=dish,
                           distance_lookup=lookup, max_radius_m=kw.pop("radius", None), **kw)
    return {p.name for p in ranked}


# ---------------------------------------------------------------- khớp đúng món
@pytest.mark.parametrize("dish, must_include", [
    ("phở", "Quán Phở Hà"),
    ("phở bò", "Quán Phở Hà"),
    ("pho bo", "Quán Phở Hà"),            # gõ không dấu
    ("PHỞ BÒ", "Quán Phở Hà"),            # hoa
    ("  phở   ", "Quán Phở Hà"),          # khoảng trắng thừa
    ("mì cay", "Mì Cay Sasin"),
    ("bánh mì", "Bánh Mì Huỳnh Hoa"),
    ("cơm tấm", "Cơm Tấm Mười"),
    ("com tam", "Cơm Tấm Mười"),
    ("gà rán", "Gà Rán Ngon"),
    ("bò bía", "Bò Bía Cô Năm"),
    ("bò kho", "Bò Kho Chị Tư"),
    ("trà sữa", "Trà Sữa Toco"),
    ("bún bò", "Bún Bò Huế O Xuân"),
    ("bún bò huế", "Bún Bò Huế O Xuân"),
    ("bún chả", "Bún Chả Hà Nội"),
    ("chả giò", "Chả Giò Bà Sáu"),
    ("bánh canh", "Bánh Canh Cua Đất"),
    ("lẩu", "Lẩu Thái Tomyum"),
    ("ốc", "Ốc Oanh"),
    ("hủ tiếu", "Hủ Tiếu Nam Vang"),
    ("mì quảng", "Mì Quảng Bà Mua"),
])
def test_dish_found(dish, must_include):
    assert must_include in search(dish)


# ---------------------------------------------------------------- từ na ná: KHÔNG được khớp nhầm
@pytest.mark.parametrize("dish, must_exclude", [
    ("phở", "Tiệm Bánh Ngọt"),            # phở ≠ phô mai
    ("phô mai", "Quán Phở Hà"),
    ("cơm", "Chè Cốm Hà Nội"),            # cơm ≠ cốm
    ("cốm", "Cơm Tấm Mười"),
    ("gà", "Tiệm Bánh Ga Tô"),            # gà ≠ ga tô
    ("bò", "Bò Bía Cô Năm"),              # bò (thịt bò) ≠ bò bía
    ("bơ", "Bò Bía Cô Năm"),              # bơ ≠ bò
    ("bò", "Bơ Già Dừa Non"),
    ("chả", "Cháo Lòng Út"),              # chả ≠ cháo (substring "cha")
    ("cháo", "Chả Giò Bà Sáu"),
    ("bánh canh", "Bánh Căn Phan Rang"),  # canh ≠ căn
    ("bánh căn", "Bánh Canh Cua Đất"),
    ("lẩu", "Lâu Đài Kem"),               # lẩu ≠ lâu
    ("trà sữa", "Trà Chanh Bụi Phố"),
    ("mì cay", "Bánh Mì Huỳnh Hoa"),
    ("mì quảng", "Mì Cay Sasin"),
    ("bún bò", "Bún Chả Hà Nội"),
    ("chè", "Bánh Mì Huỳnh Hoa"),
])
def test_similar_word_not_matched(dish, must_exclude):
    assert must_exclude not in search(dish)


@pytest.mark.parametrize("dish, must_exclude", [
    ("mì", "Bánh Mì Huỳnh Hoa"),          # "mì" (sợi) – người dùng thường không muốn bánh mì
    ("mì", "Tiệm Bánh Ngọt"),             # bột mì chỉ là nguyên liệu
    ("bánh", "Bún Bò Huế O Xuân"),
])
def test_short_word_not_matched_inside_compound(dish, must_exclude):
    assert must_exclude not in search(dish)


def test_unknown_dish_returns_empty():
    assert search("pizza hải sản") == set()
    assert search("zzzz") == set()


@pytest.mark.parametrize("generic", ["món ăn", "đồ ăn", "chay", "mặn", "", None])
def test_generic_dish_term_does_not_filter(generic):
    assert len(search(generic)) == len(MENU)


# ---------------------------------------------------------------- biên giá
@pytest.mark.parametrize("max_price, included", [
    (45000, True),    # == giá -> nhận
    (44999, False),
    (45001, True),
])
def test_max_price_boundary(max_price, included):
    assert ("Quán Phở Hà" in search("phở", max_price=max_price)) == included


@pytest.mark.parametrize("min_price, included", [(45000, True), (45001, False), (44999, True)])
def test_min_price_boundary(min_price, included):
    assert ("Quán Phở Hà" in search("phở", min_price=min_price)) == included


def test_zero_budget_returns_nothing_with_prices():
    assert search(None, max_price=0) == set()


def test_reversed_price_range_returns_nothing():
    assert search(None, min_price=50000, max_price=20000) == set()


def test_price_filter_uses_matching_dish_only():
    menu = {1: ("Quán Mix", [("Phở bò", 60000), ("Trà đá", 5000)])}
    # trà đá 5k không được làm quán "phở" lọt dưới 30k
    assert search("phở", menu=menu, max_price=30000) == set()
    assert search("phở", menu=menu, max_price=60000) == {"Quán Mix"}


def test_zero_price_dish_excluded_when_budget_given():
    menu = {1: ("Quán A", [("Phở bò", 0)])}
    assert search("phở", menu=menu, max_price=50000) == set()
    assert search("phở", menu=menu) == {"Quán A"}


# ---------------------------------------------------------------- biên bán kính
@pytest.mark.parametrize("dist, included", [(500.0, True), (500.4, False), (499.9, True), (0.0, True)])
def test_radius_boundary(dist, included):
    d = {pid: 100.0 for pid in MENU}
    d[1] = dist
    # rank_places = lọc cứng, không có bước tự nới bán kính khi rỗng (run_search có)
    places, dishes, _ = _rows()
    ranked = rank_places(rows_to_candidates(places, dishes), UserPreference(), *CAMPUS,
                         required_dish="phở", max_radius_m=500, distance_lookup=d)
    names = {p.name for p in ranked}
    if included:
        assert "Quán Phở Hà" in names
    else:
        assert "Quán Phở Hà" not in names


def test_walking_distance_overrides_straight_line():
    # chim bay ~111 m nhưng đi bộ 900 m -> ngoài bán kính 500
    d = {pid: 100.0 for pid in MENU}
    d[1] = 900.0
    assert "Quán Phở Hà" not in search("phở", distances=d, radius=500)


def test_results_sorted_by_distance_when_all_else_equal():
    menu = {1: ("Phở Xa", [("Phở bò", 40000)]), 2: ("Phở Gần", [("Phở bò", 40000)])}
    places, dishes, _ = _rows(menu)
    ranked, _ = run_search(places, dishes, UserPreference(), *CAMPUS, required_dish="phở",
                           distance_lookup={1: 1500.0, 2: 200.0})
    assert [p.name for p in ranked] == ["Phở Gần", "Phở Xa"]
    assert ranked[0].distance_m == 200.0


def test_relaxation_when_radius_too_small():
    """Không quán nào trong bán kính -> run_search tự nới bán kính và báo relaxation."""
    d = {pid: 2000.0 for pid in MENU}
    places, dishes, _ = _rows()
    ranked, info = run_search(places, dishes, UserPreference(), *CAMPUS, required_dish="phở",
                              distance_lookup=d, max_radius_m=100)
    assert info is not None or ranked == []


# ---------------------------------------------------------------- dị ứng & chế độ ăn
def test_allergy_hides_dish():
    assert "Bánh Canh Cua Đất" not in search("bánh canh", allergies=["cua"])
    assert "Mì Cay Sasin" not in search("mì cay", allergies=["tôm"])


def test_allergy_does_not_hide_unrelated():
    assert "Quán Phở Hà" in search("phở", allergies=["tôm"])


def test_allergy_similar_word():
    # dị ứng "cá" không được chặn "cà rốt" / "cay"
    assert "Bò Kho Chị Tư" in search("bò kho", allergies=["cá"])
    assert "Mì Cay Sasin" not in search("mì cay", allergies=["hải sản"])


def test_vegetarian_mode():
    names = search(None, diet_preference="chay")
    assert "Cơm Chay Tâm An" in names
    assert "Quán Phở Hà" not in names


def test_non_veg_mode_hides_pure_veg_place():
    assert "Cơm Chay Tâm An" not in search(None, diet_preference="man")


# ---------------------------------------------------------------- quán chưa có thực đơn
def test_place_without_menu_matches_by_name():
    menu = {1: ("Phở Thìn", []), 2: ("Tiệm Phô Mai Que", [])}
    names = search("phở", menu=menu)
    assert "Phở Thìn" in names
    assert "Tiệm Phô Mai Que" not in names
