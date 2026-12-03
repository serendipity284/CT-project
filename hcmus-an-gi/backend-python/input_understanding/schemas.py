from typing import Optional, Literal
from pydantic import BaseModel, Field


class EmotionInfo(BaseModel):
    """Thông tin cảm xúc được nhận diện từ tin nhắn của người dùng."""

    category: Optional[Literal[
        "sadness",       # buồn, thất vọng, cô đơn
        "stress",        # căng thẳng, áp lực, deadline
        "tiredness",     # mệt mỏi, kiệt sức
        "happiness",     # vui vẻ, phấn khích
        "celebration",   # muốn tự thưởng, ăn mừng
        "boredom",       # chán, muốn đổi món
        "comfort",       # muốn ăn gì đó ấm áp, dễ chịu
        "neutral",       # không rõ hoặc không có cảm xúc đặc biệt
    ]] = None

    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    # True nếu người dùng có ý muốn được gợi ý món ăn dựa trên cảm xúc
    wants_food_suggestion: bool = False


class ExtractedIntent(BaseModel):
    intent: Literal[
        "search_food",                    # tìm kiếm quán/món cụ thể
        "refine_search",                  # tinh chỉnh tìm kiếm đang có
        "recommendation",                 # gợi ý chung
        "emotion_based_food_suggestion",  # gợi ý dựa trên cảm xúc
        "other"                           # không rõ ý định
    ] = "search_food"

    campus: Optional[Literal["q5", "lang"]] = None

    sort_order: Optional[Literal["price_asc", "price_desc", "near"]] = None
    open_at: Optional[int] = Field(default=None, ge=0, lt=1440)
    food_options: list[str] = Field(default_factory=list)

    # Ngân sách (VND)
    budget: Optional[int] = None  # Upper bound in VND
    budget_min: Optional[int] = None
    budget_unlimited: bool = False
    budget_is_default: bool = False

    # Khoảng cách (mét)
    radius_m: Optional[int] = None
    radius_unlimited: bool = False
    radius_is_default: bool = False

    # Food Understanding
    food_name: Optional[str] = None
    place_name: Optional[str] = None
    preference: Optional[str] = None     # sở thích (cay, khong_cay, chay, thanh_dam)

    cuisine: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)

    # Cảm xúc
    emotion: Optional[EmotionInfo] = None
    reply: Optional[str] = None
    suggested_foods: list[str] = Field(default_factory=list)
    emotion_turn: Optional[int] = None

    allergies: list[str] = Field(default_factory=list)

    allergy_warning: Optional[str] = None
