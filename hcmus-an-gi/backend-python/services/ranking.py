"""
HEANA - Hard Constraint Filter + Personalized Soft Ranking
Compliant with Problem Specification sections 1.4 & PAT-01 / PAT-02
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Optional
import re
from services.ingredient_names import (
    canonical_allergen_list,
    canonical_ingredient,
    expand_allergen_groups,
    ingredient_groups,
)
from services.dish_match import any_dish_matches, dish_matches

import unicodedata
# ------------------------------------------------------------
# Core Cuisine -> Allergen Map (Tầng 1: Tên quán chuyên biệt)
# ------------------------------------------------------------

CORE_CUISINE_ALLERGEN_MAP: dict[str, list[str]] = {
    "thịt heo": [
        "sườn bì chả", "cơm sườn", "bún thịt nướng", "bánh mì thịt",
        "heo quay", "xá xíu", "cháo lòng", "bún đậu mắm tôm", "nem nướng",
        "bánh cuốn", "hủ tiếu nam vang",
    ],
    "thịt bò": ["phở bò", "bún bò", "bò né", "bò kho", "bò lá lốt", "lẩu bò"],
    "thịt gà": ["cơm gà", "phở gà", "cháo gà", "gà rán", "gà nướng"],
    "hải sản": ["hải sản", "bún riêu", "bánh canh cua", "bún thái", "ốc"],
    "tôm": ["bún đậu mắm tôm", "bánh xèo", "gỏi cuốn", "bún thái"],
    "cua": ["bánh canh cua", "bún riêu cua", "miến cua"],
    "cá": ["bún cá", "cháo cá", "cá viên", "bánh canh cá"],
}

VEGETARIAN_EXCLUDED_ALLERGENS: list[str] = [
    "thịt heo", "thịt bò", "thịt gà", "hải sản", "tôm", "cua", "cá", "trứng", "mắm tôm", "mắm ruốc"
]

def _is_vegetarian_label(text: str) -> bool:
    """Nhận diện nhãn 'chay' (VD: 'Cơm sườn chay', 'Quán chay Tâm Đức', 'Vegan') để tránh lọc nhầm."""
    norm = _norm_text(text)
    return bool(re.search(r"\b(chay|vegan|vegetarian)\b", norm))
# ------------------------------------------------------------
# Data structures
# ------------------------------------------------------------

@dataclass
class UserPreference:
    w_price: float = 0.30
    w_distance: float = 0.30
    w_quality: float = 0.30
    w_freshness: float = 0.10
    allergies: list[str] = field(default_factory=list)

    def normalized_weights(self) -> tuple[float, float, float, float]:
        total = self.w_price + self.w_distance + self.w_quality + self.w_freshness
        if total <= 0:
            return 0.25, 0.25, 0.25, 0.25
        return (
            self.w_price / total,
            self.w_distance / total,
            self.w_quality / total,
            self.w_freshness / total,
        )


@dataclass
class DishCandidate:
    dish_id: int
    dish_name: str
    price: int
    ingredients: list[str]
    place_id: int
    role: str = "main"  # main | side | drink | topping


@dataclass
class PlaceCandidate:
    place_id: int
    name: str
    campus: str
    address: str
    lat: float
    lng: float
    alley_entrance_lat: Optional[float]
    alley_entrance_lng: Optional[float]
    open_time: Optional[time]
    close_time: Optional[time]
    hours_text: str
    price_min: int
    price_max: int
    cuisine: str
    rating_avg: float
    rating_count: int
    updated_at: datetime
    image_url: Optional[str]
    matched_dishes: list[DishCandidate] = field(default_factory=list)
    # Computed
    distance_m: float = 0.0
    score: float = 0.0
    s_feedback: float = 0.0
    s_price: float = 0.0
    s_distance: float = 0.0
    s_freshness: float = 0.0
    allergy_penalty: float = 1.0
    allergy_warning: Optional[str] = None


# ------------------------------------------------------------
# Utility functions
# ------------------------------------------------------------

def _distance(place: "PlaceCandidate", user_lat: float, user_lng: float,
              lookup: Optional[dict[int, float]]) -> float:
    """Quãng đi bộ đã tính sẵn nếu có; không thì đường chim bay tới cổng hẻm/quán."""
    if lookup and place.place_id in lookup:
        return float(lookup[place.place_id])
    tlat = place.alley_entrance_lat if place.alley_entrance_lat is not None else place.lat
    tlng = place.alley_entrance_lng if place.alley_entrance_lng is not None else place.lng
    return haversine(user_lat, user_lng, tlat, tlng)


def haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Khoảng cách đường chim bay (mét)."""
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))

def _norm_text(s: str) -> str:
    s = (s or "").lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").strip()

def normalize_ingredient(s: str) -> str:
    """Chuẩn hóa tên thành phần về nhóm gốc để so khớp dị ứng."""
    return canonical_ingredient(s)


def _contains_word(hay: str, needle: str) -> bool:
    return bool(needle) and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", hay) is not None


def find_dish_allergen_hits(dish: DishCandidate, canon_allergies: set[str]) -> set[str]:
    """
    Trả về tập các chất dị ứng trùng khớp trong thành phần hoặc tên món ăn.
    """
    if not canon_allergies:
        return set()

    canon_allergies = expand_allergen_groups(canon_allergies)
    pieces = [str(x) for x in (dish.ingredients or []) if x]
    if dish.dish_name:
        pieces.append(str(dish.dish_name))
    dish_tokens: set[str] = set()
    for piece in pieces:
        groups = ingredient_groups(piece)
        dish_tokens |= groups
        if not groups:
            dish_tokens.add(canonical_ingredient(piece))
        # Chất dị ứng ngoài từ điển ("hành", "nấm", "dừa"...): tìm nguyên từ trong chuỗi
        low = unicodedata.normalize("NFC", piece).lower()
        accented = _norm_text(low) != low.strip()
        for a in canon_allergies:
            a_low = unicodedata.normalize("NFC", a.lower())
            if _contains_word(low, a_low) or (not accented and _contains_word(low, _norm_text(a_low))):
                dish_tokens.add(a)

    return dish_tokens.intersection(canon_allergies)


def has_allergy_conflict(
    ingredients: list[str],
    allergies: list[str],
    dish_name: str = "",
) -> bool:
    """
    Hard Filter - Allergy Rule (Spec 1.4 & PAT-01)
    Trả về True nếu có giao giữa (ingredients + dish_name) và allergies (bị cấm).
    """
    canon_allergies = set(canonical_allergen_list(allergies))
    if not canon_allergies:
        return False
    dummy = DishCandidate(
        dish_id=0,
        dish_name=dish_name,
        price=0,
        ingredients=ingredients,
        place_id=0,
    )
    return len(find_dish_allergen_hits(dummy, canon_allergies)) > 0




def is_core_cuisine_allergic(place, canon_allergies):
    """Tên quán / loại quán lộ rõ chất dị ứng ("Bún Cá Châu Đốc" với dị ứng cá).

    So CÓ dấu khi tên quán có dấu: dị ứng "cá" không chặn "Cà Phê ...", "Cơm Tấm Ca Dao".
    """
    if not canon_allergies:
        return False
    canon_allergies = expand_allergen_groups(canon_allergies)
    raw = unicodedata.normalize("NFC", f"{place.name or ''} {place.cuisine or ''}").lower()
    accented = _norm_text(raw) != raw.strip()
    for allergen in canon_allergies:
        a = unicodedata.normalize("NFC", (allergen or "").lower().strip())
        if not a:
            continue
        if _contains_word(raw, a) or (not accented and _contains_word(raw, _norm_text(a))):
            return True
        if allergen in ingredient_groups(raw):
            return True
        for kw in CORE_CUISINE_ALLERGEN_MAP.get(allergen, []):
            if _contains_word(raw, kw):
                return True
    return False


def is_open_now(
    open_time: Optional[time],
    close_time: Optional[time],
    now: Optional[datetime] = None,
) -> bool:
    """
    Hard Filter - Opening Hours Rule (Spec 1.4)
    Hỗ trợ trường hợp qua đêm (close < open).
    """
    if open_time is None or close_time is None:
        return True

    now = now or datetime.now()
    current = now.time()

    if open_time <= close_time:
        return open_time <= current <= close_time
    else:
        return current >= open_time or current <= close_time


def bayesian_rating(avg: float, count: int, prior_avg: float = 3.5, prior_count: int = 10) -> float:
    """
    Bayesian average để tránh quán ít review bị đánh giá quá cao/thấp.
    """
    if count + prior_count == 0:
        return prior_avg
    return (prior_avg * prior_count + avg * count) / (prior_count + count)


def linear_freshness(updated_at: datetime, max_days: int = 120) -> float:
    """
    S_freshness: Linear decay trong 120 ngày (Spec 1.4).
    Trả về giá trị [0, 1].
    """
    if updated_at.tzinfo is not None:
        updated_at = updated_at.replace(tzinfo=None)
    days = (datetime.now() - updated_at).days
    if days <= 0:
        return 1.0
    return max(0.0, 1.0 - days / max_days)


# ------------------------------------------------------------
# Core Pipeline
# ------------------------------------------------------------

# 2. Cập nhật hàm hard_filter và rank_places:
def hard_filter(
    candidates: list[PlaceCandidate],
    allergies: list[str],
    required_dish: Optional[str] = None,
    place_name: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    user_lat: Optional[float] = None,
    user_lng: Optional[float] = None,
    max_radius_m: Optional[float] = None,
    preference: Optional[str] = None,
    now: Optional[datetime] = None,
    distance_lookup: Optional[dict[int, float]] = None,
) -> list[PlaceCandidate]:
    result: list[PlaceCandidate] = []
    req_norm = _norm_text(required_dish or "")
    if req_norm in {"man", "an man", "mon man", "chay", "an chay", "mon chay", "mon an", "do an"}:
        req_norm = ""
    place_norm = _norm_text(place_name or "")

    is_veg_mode = (preference == "chay")
    is_non_veg_mode = (preference == "man")

    # Nếu ăn chay: gộp dị ứng cá nhân + nhóm động vật ("thịt heo", "thịt bò", "thịt gà", "hải sản"...)
    effective_allergies = list(allergies or [])
    if is_veg_mode:
        effective_allergies.extend(VEGETARIAN_EXCLUDED_ALLERGENS)
    canon_allergies = set(canonical_allergen_list(effective_allergies))
    personal_canon_allergies = set(canonical_allergen_list(allergies or []))

    for place in candidates:
        place.allergy_penalty = 1.0
        place.allergy_warning = None
        place_is_veg = _is_vegetarian_label(f"{place.name} {place.cuisine}")

        # Case "Ăn mặn": Không lọc nguyên liệu mặn, nhưng ẩn các quán thuần chay
        if is_non_veg_mode and place_is_veg:
            continue

        # 0. Lọc theo tên quán nếu có
        if place_norm and place_norm not in _norm_text(place.name):
            continue

        # 0B. Tính khoảng cách và lọc theo bán kính (nếu có giới hạn)
        if user_lat is not None and user_lng is not None:
            place.distance_m = _distance(place, user_lat, user_lng, distance_lookup)
            if max_radius_m is not None and place.distance_m > max_radius_m:
                continue

        # 1A. Tầng 1 dị ứng / chế độ ăn:
        # Nếu là quán thuần chay -> chỉ kiểm tra dị ứng cá nhân, bỏ qua rule loại quán mặn
        tier1_allergies = personal_canon_allergies if (is_veg_mode and place_is_veg) else canon_allergies
        if is_core_cuisine_allergic(place, tier1_allergies):
            continue

        # 2. Quán chưa có thực đơn chi tiết -> fallback theo thông tin tổng quan của quán
        if not place.matched_dishes:
            if req_norm and not any_dish_matches(required_dish, [place.name, place.cuisine]):
                continue
            if min_price is not None and place.price_max > 0 and place.price_max < min_price:
                continue
            if max_price is not None and place.price_min > 0 and place.price_min > max_price:
                continue
            if is_veg_mode and not place_is_veg:
                place.allergy_penalty = 0.75
                place.allergy_warning = "Chế độ ăn chay: Quán chưa có thực đơn chi tiết, vui lòng hỏi kỹ quán trước khi dùng."
            elif personal_canon_allergies:
                allergen_str = ", ".join(sorted(personal_canon_allergies))
                place.allergy_penalty = 0.75
                place.allergy_warning = (
                    f"Lưu ý dị ứng ({allergen_str}): Quán chưa có thực đơn chi tiết, "
                    "vui lòng hỏi kỹ người bán trước khi dùng."
                )
            place.matched_dishes = []
            result.append(place)
            continue

        # 1B. Lọc từng món trong thực đơn
        total_menu_dishes = len(place.matched_dishes)
        allergy_safe_dishes: list[DishCandidate] = []
        unsafe_dish_count = 0
        matched_allergens_in_menu: set[str] = set()

        for dish in place.matched_dishes:
            dish_is_veg = place_is_veg or _is_vegetarian_label(dish.dish_name)
            # Món có chữ "chay" (VD: "Bún bò chay") -> chỉ lọc theo dị ứng cá nhân, không bị chặn bởi từ khóa "bò/sườn/chả"
            check_set = personal_canon_allergies if (is_veg_mode and dish_is_veg) else canon_allergies
            hits = find_dish_allergen_hits(dish, check_set)
            if hits:
                unsafe_dish_count += 1
                matched_allergens_in_menu.update(hits)
            else:
                allergy_safe_dishes.append(dish)

        if canon_allergies and len(allergy_safe_dishes) == 0:
            continue

        if unsafe_dish_count > 0:
            safe_ratio = len(allergy_safe_dishes) / total_menu_dishes
            place.allergy_penalty = max(0.4, round(safe_ratio, 2))
            if is_veg_mode and not personal_canon_allergies:
                place.allergy_warning = f"Đã ẩn {unsafe_dish_count} món mặn theo chế độ ăn chay"
            else:
                hit_str = ", ".join(sorted(matched_allergens_in_menu))
                place.allergy_warning = f"Đã ẩn {unsafe_dish_count} món không phù hợp ({hit_str})"

        # 3. Lọc theo tên món & khoảng giá [min_price, max_price] trên tập món an toàn
        valid_dishes: list[DishCandidate] = []
        # Không tìm món cụ thể -> chỉ xét MÓN CHÍNH: ly trà đá 3k / topping 5k không làm quán "vừa túi tiền".
        # Có tên món (VD "trà sữa") -> xét mọi món để vẫn tìm được đồ uống / món phụ.
        price_pool = allergy_safe_dishes
        if not req_norm:
            mains = [d for d in allergy_safe_dishes if d.role == "main"]
            if mains:
                price_pool = mains
        for dish in price_pool:
            if req_norm and not dish_matches(required_dish, dish.dish_name):
                continue
            if min_price is not None or max_price is not None:
                if dish.price <= 0:
                    continue
                if min_price is not None and dish.price < min_price:
                    continue
                if max_price is not None and dish.price > max_price:
                    continue
            valid_dishes.append(dish)

        if (req_norm or min_price is not None or max_price is not None) and not valid_dishes:
            continue

        place.matched_dishes = valid_dishes
        prices = [d.price for d in valid_dishes if d.price > 0]
        if prices:
            place.price_min = min(prices)
            place.price_max = max(prices)
        result.append(place)

    return result


def compute_soft_scores(
    places: list[PlaceCandidate],
    preference: UserPreference,
    user_lat: float,
    user_lng: float,
    max_radius_m: Optional[float] = 2000.0,
    distance_lookup: Optional[dict[int, float]] = None,
) -> list[PlaceCandidate]:
    """
    Personalized Soft Ranking:
    S = (w1*S_feedback + w2*S_price + w3*S_distance + w4*S_freshness) * allergy_penalty
    """
    if not places:
        return []

    w_price, w_dist, w_qual, w_fresh = preference.normalized_weights()

    prices = []
    distances = []
    for p in places:
        # Tính giá trung bình từ chính các món khớp điều kiện (VD: các món bánh mì > 30k)
        if p.matched_dishes:
            avg_price = sum(d.price for d in p.matched_dishes) / len(p.matched_dishes)
        else:
            avg_price = (p.price_min + p.price_max) / 2
        prices.append(avg_price)

        dist = _distance(p, user_lat, user_lng, distance_lookup)
        p.distance_m = dist
        distances.append(dist)

    min_price, max_price = min(prices), max(prices)
    price_range = max(max_price - min_price, 1.0)

    min_dist, max_dist = min(distances), max(distances)
    upper_dist = max(max_dist, max_radius_m) if max_radius_m is not None else max_dist
    dist_range = max(upper_dist - min_dist, 1.0)

    for i, p in enumerate(places):
        bayes = bayesian_rating(p.rating_avg, p.rating_count)
        p.s_feedback = max(0.0, min(1.0, (bayes - 1.0) / 4.0))

        p.s_price = 1.0 - (prices[i] - min_price) / price_range

        p.s_distance = 1.0 - (p.distance_m - min_dist) / dist_range
        if max_radius_m is not None and p.distance_m > max_radius_m:
            p.s_distance *= 0.3

        p.s_freshness = linear_freshness(p.updated_at)

        base_score = (
            w_qual * p.s_feedback
            + w_price * p.s_price
            + w_dist * p.s_distance
            + w_fresh * p.s_freshness
        )
        p.score = base_score * p.allergy_penalty

    places.sort(key=lambda x: x.score, reverse=True)
    return places


def rank_places(
    candidates: list[PlaceCandidate],
    preference: UserPreference,
    user_lat: float,
    user_lng: float,
    required_dish: Optional[str] = None,
    place_name: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    max_radius_m: Optional[float] = 2000.0,
    top_k: int = 50,
    diet_preference: Optional[str] = None,
    now: Optional[datetime] = None,
    distance_lookup: Optional[dict[int, float]] = None,
) -> list[PlaceCandidate]:
    """
    Full pipeline: Hard Filter -> Soft Ranking -> Top-K
    distance_lookup: place_id -> quãng ĐI BỘ (m). Thiếu quán nào thì quán đó dùng đường chim bay.
    """
    filtered = hard_filter(
        candidates=candidates,
        allergies=preference.allergies,
        required_dish=required_dish,
        place_name=place_name,
        min_price=min_price,
        max_price=max_price,
        user_lat=user_lat,
        user_lng=user_lng,
        max_radius_m=max_radius_m,
        preference=diet_preference,
        now=now,
        distance_lookup=distance_lookup,
    )
    scored = compute_soft_scores(
        places=filtered,
        preference=preference,
        user_lat=user_lat,
        user_lng=user_lng,
        max_radius_m=max_radius_m,
        distance_lookup=distance_lookup,
    )
    return scored[:top_k]


# ------------------------------------------------------------
# Constraint Relaxation (PAT-03)
# ------------------------------------------------------------

def suggest_relaxation(
    original_count: int,
    required_dish: Optional[str],
    max_price: Optional[int],
    allergies: list[str],
) -> dict[str, Any]:
    """
    Khi kết quả rỗng, gợi ý nới lỏng điều kiện (Spec 1.5 - Giai đoạn 2C).
    """
    suggestions = []
    if required_dish:
        suggestions.append({
            "type": "remove_dish",
            "message": f"Thử bỏ yêu cầu món «{required_dish}» để xem thêm quán khác.",
        })
    if max_price is not None and max_price < 80000:
        suggestions.append({
            "type": "increase_budget",
            "message": f"Thử tăng ngân sách lên {max_price + 15000:,}đ trở lên.",
            "new_budget": max_price + 15000,
        })
    if allergies:
        suggestions.append({
            "type": "review_allergies",
            "message": "Một số quán bị loại do chứa thành phần dị ứng. Bạn có muốn xem lại danh sách dị ứng không?",
        })
    suggestions.append({
        "type": "increase_radius",
        "message": "Thử mở rộng bán kính tìm kiếm thêm 500m–1km.",
    })
    return {
        "has_results": original_count > 0,
        "suggestions": suggestions,
    }

