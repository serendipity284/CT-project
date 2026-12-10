"""Food and place name extraction and database search helpers."""

import re
import unicodedata
from typing import Optional, NamedTuple

from .context import UNLIMITED_PATTERNS


class FoodExtractionResult(NamedTuple):
    food_name: Optional[str]
    place_name: Optional[str]
    preference: Optional[str]


def remove_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def slugify_food(food_name: Optional[str]) -> Optional[str]:
    """
    Chuyển đổi động bất kỳ tên món ăn nào thành canonical slug chuẩn hóa dạng snake_case.

    Ví dụ:
        "Cơm tấm"              -> "com_tam"
        "Cơm tấm sườn bì chả"  -> "com_tam_suon_bi_cha"
        "Phở bò"               -> "pho_bo"
        "Bánh mì chảo"         -> "banh_mi_chao"
        "Mì cay 7 cấp độ"      -> "mi_cay_7_cap_do"
        "Takoyaki"             -> "takoyaki"
    """
    if not food_name:
        return None

    cleaned = food_name.strip()
    if not cleaned:
        return None

    # Bỏ dấu tiếng Việt và chuyển chữ thường
    no_accents = remove_accents(cleaned).lower()

    # Thay thế các ký tự không phải chữ/số thành gạch dưới
    slug = re.sub(r"[^a-z0-9]+", "_", no_accents)

    # Xóa gạch dưới thừa ở đầu/cuối/liên tiếp
    slug = re.sub(r"_+", "_", slug).strip("_")

    return slug or None


def extract_search_keywords(food_name: Optional[str], slug: Optional[str] = None):
    """
    Trả về (exact_phrases, fallback_tokens):
    - exact_phrases: cụm từ đầy đủ (VD: ['bún bò'])
    - fallback_tokens: các từ đơn tách ra khi không khớp cụm gốc (VD: ['bún', 'bò'])
    """
    if not food_name:
        return [], []
    cleaned = " ".join(food_name.strip().lower().split())
    if not cleaned:
        return [], []

    exact_phrases = [cleaned]
    tokens = [t for t in cleaned.split(" ") if len(t) >= 2 and t not in {"món", "quán", "ăn", "đồ"}]
    fallback_tokens = tokens if len(tokens) > 1 else []
    return exact_phrases, fallback_tokens


# ---------------------------------------------------------------------------
# Fallback trích xuất món ăn cơ bản khi Gemini gặp sự cố (Offline / Không có API Key)
# Dựa trên cấu trúc ngữ pháp tiếng Việt: "ăn <món>", "quán <món>", "thèm <món>"
# ---------------------------------------------------------------------------

# Match boundaries on the original text so names retain accents and punctuation.
_BOUNDARY = re.compile(
    r"[,;!?]|\s+(?:ở|tại|gần|gan|(?:từ|tu|trên|tren|trong|tối thiểu|toi thieu|tối đa|toi da|ít nhất|it nhat)\s+(?=\d)|dưới|duoi|trong bán kính|ngân sách|ngan sach|"
    r"cho (?:tôi|mình)|giúp tôi|được không|được ko|quanh|ngon ở|giá|gia|không cay|khong cay|nhé|nha|giúp mình|quận\s+\d+|q\d+|"
    # mệnh đề phụ / dị ứng: "bánh canh mà mình dị ứng cua", "phở nhưng không hành" -> chỉ giữ tên món
    r"mà|nhưng|nhung|vì|bởi vì|tại vì|nếu|trừ|ngoại trừ|(?:bị\s+)?dị\s*ứng|(?:bi\s+)?di\s*ung|kiêng|kieng|"
    r"không có|khong co|không ăn|khong an|ko ăn|ko an)\b"
    # trợ từ cuối câu: "cơm tấm đi", "phở thôi", "bún nhen" (không cắt "đi bộ")
    r"|\s+(?:đi|di|thôi|thoi|nhen|nghen|nhá|ha|quá|qua|lắm|lam)(?=\s*(?:$|[,.!?]))"
    r"|\s+(?:nào|nao)(?=\s*(?:$|[,.!?]|ngon|rẻ|re|gần|gan|ok|được|duoc))"
    r"|\s+(?:(?:tầm|khoảng|tam|khoang)\s+)?\d+(?:[.,]\d+)?\s*(?:k|đ|nghìn|ngàn|km|m)\b", re.I
)
_VENUE = re.compile(r"\b(?:(ở|tại|o|tai)\s+)?(quán|quan|tiệm|tiem|nhà hàng|nha hang)\s+", re.I)
_FOOD = re.compile(
    r"\b(?:muốn ăn|muon an|cho (?:tôi|toi|mình|minh|em|tui)(?: (?:ăn|an|món|mon|xin))?|ăn|an|thèm|them|đổi sang|doi sang|gợi ý món|goi y mon|"
    r"tìm|tim|bán|ban)\s+(?!(?:kính|kinh)\b)(?:(?:quán|quan|món|mon)\s+)?(?:(?:bán|ban)\s+)?", re.I
)


def _name(fragment: str) -> Optional[str]:
    value = _BOUNDARY.split(" " + fragment.strip(), maxsplit=1)[0].strip(" \t\n.,!?")
    return value or None


# Match an affirmative, unrestricted choice followed by an optional search filter.
# Anchoring the clause keeps negations and qualified dishes like "mọi món chay" distinct.
_ANY_DISH = re.compile(
    r"^(?:(?:toi|minh|em)\s+)?(?:(?:co the|muon)\s+)?(?:an\s+)?"
    r"(?:(?:moi|tat ca cac|tat ca) mon(?: an)?|(?:bat ky|bat ki) mon(?: an)? nao|"
    r"mon (?:gi|nao) (?:cung (?:duoc|ok)|cung an duoc)|gi cung duoc)"
    r"(?: deu duoc| cung duoc)?(?=$|[,.!?]|\s+(?:o|tai|gan|quan 5|q5|duoi|trong|ngan sach|ban kinh|nhe|nha)\b)"
)


def accepts_any_dish(normalized_message: str) -> bool:
    return bool(_ANY_DISH.match(normalized_message.strip()))

_MAN_FOOD_TERMS = {"man", "an man", "mon man", "do man", "thuc an man", "mon an man"}
_CHAY_FOOD_TERMS = {"chay", "an chay", "mon chay", "do chay", "thuc an chay", "mon an chay"}
_GENERIC_FOOD_TERMS = {"mon an", "do an", "thuc an"}

_GENERIC_TURN = re.compile(
    r"\b(?:hôm nay|mình|tôi|buồn|vui|stress|mệt|deadline|ngân sách|bán kính|"
    r"tăng|giảm|quận|làng|xin chào|cảm ơn|không|muốn|đang|tìm|tim|tại|tai|chỉ|khong|thu duc|linh trung|nguyễn văn cừ|q\d+)\b",
    re.I,
)


_CAMPUS_FILTER = re.compile(
    r"\b(?:quận|quan)\s*\d+\b|\bq\.?\s*\d+\b|\b(?:làng|lang)\s+(?:đại học|dai hoc|đh|dh)\b", re.I
)


def fallback_extract_food(text: str) -> FoodExtractionResult:
    text = unicodedata.normalize("NFC", text.strip())
    # Remove filter clauses before extracting a dish or venue from the same turn.
    normalized = remove_accents(text).lower()
    spans = [match.span() for pattern in UNLIMITED_PATTERNS.values()
             for match in pattern.finditer(normalized)]
    if spans:
        chars = list(text)
        for start, end in spans:
            chars[start:end] = "," * (end - start)
        text = "".join(chars)
    lower = text.lower()

    # Nhận diện sở thích cơ bản nếu có trong câu
    preference = None
    if "không cay" in lower or "khong cay" in lower:
        preference = "khong_cay"
    elif re.search(r"(?<!\w)cay(?!\w)", lower) and not re.search(r"(?<!\w)cay\s+so(?!\w)", lower):
        preference = "cay"
    elif re.search(r"\b(?:an\s+chay|do\s+chay|mon\s+chay|quan\s+chay|thuan\s+chay|chay)\b", normalized):
        preference = "chay"
    elif re.search(r"\b(?:an\s+man|do\s+man|mon\s+man|khong\s+an\s+chay)\b", normalized):
        preference = "man"
    elif "thanh đạm" in lower or "thanh dam" in lower:
        preference = "thanh_dam"

    place_name = None
    for marker in _VENUE.finditer(text):
        tail = text[marker.end():]
        sale = re.search(r"\s+(?:bán|ban|có bán)\s+", tail, re.I)
        candidate = _name(tail[:sale.start()] if sale else tail)
        if not candidate or candidate[0].isdigit() or re.match(r"(?:bán|ban)\b", candidate, re.I):
            continue
        if marker[1] or candidate[0].isupper() or sale:
            place_name = candidate
            text = text[:marker.start()] + (" bán " + tail[sale.end():] if sale else "")
            break

    cue = _FOOD.search(text)
    food_name = _name(text[cue.end():]) if cue else None
    if not cue and not place_name:
        # "quán cơm gà nào ngon" / "quan com ga nao re" -> món là phần giữa "quán" và "nào/ngon/rẻ"
        m = re.search(r"\b(?:quán|quan|tiệm|tiem)\s+(.+?)\s+(?:nào|nao|ngon|rẻ|re|gần|gan|ở|o)\b", text, re.I)
        if m and not re.match(r"(?:ăn|an|gì|gi|nào|nao)\b", m[1], re.I):
            food_name = m[1].strip()
    if not cue:
        # Accept short standalone names, but exclude conversational and filter updates.
        # Cụm chỉ cơ sở ("quận 5", "q5", "làng đại học") là điều kiện lọc, không làm câu thành câu chung chung:
        # "phở bò gần trường quận 5" -> vẫn lấy "phở bò"
        checked = _CAMPUS_FILTER.sub(" ", text)
        if not _GENERIC_TURN.search(checked) and text[:1].isalpha() and not text.rstrip().endswith("?"):
            food_name = _name(text)
    if food_name:
        food_name = re.sub(r"^(?:(?:tới|đến|ra|toi|den)\s+)?(?:quán|quan|tiệm|tiem)\s+(?!(?:gì|gi|nào|nao|ăn|an)\b)",
                           "", food_name, flags=re.I) or None
    if food_name and re.match(
        r"^(?:gì|gi|quán|quan|trong bán kính|trường|ở đâu|ngon|gần đây|chỗ ăn)\b", food_name, re.I
    ):
        food_name = None

    # Chặn các từ chỉ chế độ ăn chay/mặn bị bắt nhầm thành tên món
    if food_name:
        fn_norm = remove_accents(food_name).strip().lower()
        if fn_norm in _MAN_FOOD_TERMS:
            food_name = None
            preference = preference or "man"
        elif fn_norm in _CHAY_FOOD_TERMS:
            food_name = None
            preference = preference or "chay"
        elif fn_norm in _GENERIC_FOOD_TERMS:
            food_name = None

    return FoodExtractionResult(food_name, place_name, preference)
