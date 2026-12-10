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
    r"|(?:\s+(?:đi|di|thôi|thoi|nhen|nghen|nhá|ha|quá|qua|lắm|lam|hong|hông|hem|hok|ko|không|khong|nè|ne|ạ|à|á|"
    r"vậy|zậy|nha bạn|nhé bạn|với|luôn|lun))+(?=\s*(?:$|[,.!?]))"
    r"|\s+(?:o|tai)\s+(?=(?:lang|làng|q\d|quan|quận|cs|co so|cơ sở|gan|gần|truong|trường|ktx|dai hoc|đại học))"
    r"|\s+(?:cách|cach)\s+"
    r"|\s+\d+\s*(?:người|nguoi|ng|đứa|dua|bạn|ban)\b"
    r"|\s+[-~]?\d+(?:[.,]\d+)?\s*(?:triệu|trieu|tr|cành|canh|xị|xi|lít|lit|chục|chuc|củ|cu)\b"
    r"|\s+(?:nào|nao)(?=\s*(?:$|[,.!?]|ngon|rẻ|re|gần|gan|ok|được|duoc))"
    r"|\s+(?:(?:tầm|khoảng|(?<!com )(?<!cơm )tam|khoang|cỡ|không quá|khong qua|chưa tới|chua toi|chưa đến)\s+)?[-~]?\d+(?:[.,]\d+)?"
    r"\s*(?:k|đ|nghìn|ngàn|ngan|nghin|km|m)?\s*(?:[-–~]|đến|tới|den|toi)\s*\d"   # khoảng giá "40-50k"
    r"|\s+(?:(?:tầm|khoảng|(?<!com )(?<!cơm )tam|khoang|cỡ|không quá|khong qua|chưa tới|chua toi|chưa đến)\s+)?[-~]?\d+(?:[.,]\d+)?\s*(?:k|đ|nghìn|ngàn|ngan|nghin|km|m)\b"
    r"|\s+(?:không quá|khong qua|chưa tới|chua toi|chưa đến|cỡ)\s+(?=\d)"
    r"|\s+trong\s+(?:vòng|vong|phạm vi|pham vi|khoảng|khoang)\b"
    r"|\s+(?:làng|lang)\s+(?:đại học|dai hoc|đh|dh)\b|\s+(?:cs|cơ sở|co so)\s*\d|\s+(?:nvc|ldh|lđh|ktx)\b", re.I
)
_VENUE = re.compile(r"\b(?:(ở|tại|o|tai)\s+)?(quán|quan|tiệm|tiem|nhà hàng|nha hang)\s+", re.I)
_FOOD = re.compile(
    r"\b(?:muốn ăn|muon an|cho (?:tôi|toi|mình|minh|em|tui|anh|chị|chi)(?: (?:ăn|an|món|mon|xin|hỏi|hoi))?|cho xin|xin|"
    r"ăn|an|thèm|them|uống|uong|đổi sang|doi sang|gợi ý món|goi y mon|"
    r"tìm|tim|bán|ban)\s+(?!(?:kính|kinh)\b)(?:(?:quán|quan|món|mon)\s+)?(?:(?:bán|ban)\s+)?", re.I
)


# Đầu món / nguyên liệu phổ biến (bỏ dấu). Dùng để phân biệt tên món với câu lạc đề khi Gemini lỗi
# ("hello", "bạn là ai", "mua iphone" không phải món). App bổ sung thêm tên món thật trong DB.
# Viết CÓ dấu. Câu gõ có dấu so có dấu ("của" ≠ "cua", "giờ" ≠ "giò", "chào" ≠ "cháo");
# câu gõ không dấu mới so bản bỏ dấu.
_FOOD_WORDS = {
    "phở", "bún", "cơm", "mì", "miến", "hủ", "tiếu", "tíu", "bánh", "cháo", "xôi", "chè", "trà", "cafe",
    "coffee", "kem", "nướng", "ốc", "gà", "bò", "heo", "vịt", "tôm", "cua", "mực", "ếch", "nem", "gỏi",
    "súp", "bắp", "khoai", "pizza", "burger", "hamburger", "kfc", "lotteria", "jollibee", "mcdonald", "sushi",
    "ramen", "tokbokki", "tteokbokki", "kimbap", "gimbap", "bia", "xiên", "xúc", "xích", "chả", "giò", "thịt",
    "sườn", "trứng", "rau", "salad", "pasta", "spaghetti", "steak", "takoyaki", "dimsum", "sữa", "yogurt",
    "dừa", "dưa", "xoài", "buffet", "nhậu", "cuốn", "xèo", "khọt", "bèo", "chiên", "xào", "kho", "hấp",
    "luộc", "trộn", "mắm", "riêu", "quảng", "chanh", "vải", "matcha", "tea", "milk", "bingsu", "hotpot",
    "nui", "udon", "soba", "curry", "cari", "chicken", "beef", "pork", "rice", "noodle", "noodles", "bread",
    "cake", "kebab", "doner", "taco", "sandwich", "snack", "nếp", "phá", "lấu", "huyết", "pate", "ruốc",
    "lagu", "chim", "lợn", "dê", "cá", "lẩu", "cà", "nấm", "đậu", "tàu", "bơ",
    "gạo", "bột", "cút", "lòng", "bì", "mít", "bưởi",
    "cam", "ổi", "chuối", "socola", "chocolate", "kem", "flan", "rau", "bắp", "ngô", "hến", "nghêu", "sò",
}
_FOOD_WORDS_FOLDED = {remove_accents(w) for w in _FOOD_WORDS} - {"ca", "pha", "lon", "de", "bi"}
_FOOD_PHRASES = {
    "sinh to", "trai cay", "hoa qua", "hai san", "an vat", "banh bao", "dau hu", "dau phu", "tau hu", "ca ri",
    "hoanh thanh", "sui cao", "ha cao", "bot chien", "tra dao", "tra sua", "ca phe", "nuoc ep", "nuoc mia",
    "do an", "mon an", "ca kho", "bun ca", "chao ca", "banh canh", "hu tieu", "nuoc ngot", "bit tet",
}
# Từ đệm / thời gian / lời nói: cụm chỉ gồm các từ này không phải tên món
_FILLER_WORDS = {
    "j", "gi", "ko", "k", "khong", "hong", "hem", "hok", "trua", "sang", "toi", "chieu", "khuya", "dem",
    "re", "ngon", "nhanh", "do", "cai", "thu", "chut", "xiu", "it", "nhieu", "no", "qua", "bao", "xa", "hon",
    "nao", "day", "dau", "vay", "ha", "ok", "oke", "okay", "di", "thoi", "luon", "gio", "nay", "chua", "roi",
    "duoc", "dc", "vs", "voi", "nha", "nhe", "a", "ne", "u", "uh", "ua", "e", "oi", "mot", "hai", "ba",
    "dang", "con", "cung", "nua", "lam", "that", "ghe", "vl", "xiu", "mon", "quan", "sao", "gi",
}
_EXTRA_FOOD_PHRASES: set[str] = set()   # tên món thật trong DB (bỏ dấu), app.py nạp lúc khởi động
_BAD_START = re.compile(r"^(?:với|voi|cùng|cung|ở|o|tại|tai|trong|khi|lúc|luc|xong|rồi|roi|bằng|bang|cho|giúp|giup)\b", re.I)
_QUESTION = re.compile(
    r"\b(?:bao nhieu|calo|la gi|la sao|the nao|nhu nao|cong thuc|cach nau|nau|tai sao|vi sao|ai la|may gio|o dau|"
    r"bao gio|co phai|phai khong|duoc khong|dc ko)\b")


def register_food_names(names) -> None:
    """Nạp thêm tên món có trong thực đơn (để nhận cả món lạ như 'takoyaki', 'bánh căn')."""
    for n in names or ():
        folded = " ".join(remove_accents(str(n)).lower().split())
        if folded:
            _EXTRA_FOOD_PHRASES.add(folded)


def looks_like_food(name: Optional[str]) -> bool:
    """Có ít nhất một từ thuộc từ vựng món ăn (hoặc trùng tên món trong DB)."""
    if not name:
        return False
    folded = " ".join(re.sub(r"[^a-z0-9 ]", " ", remove_accents(name).lower()).split())
    if not folded or _QUESTION.search(folded):
        return False
    words = folded.split()
    raw_words = re.findall(r"\w+", unicodedata.normalize("NFC", name).lower())
    if remove_accents(" ".join(raw_words)) != " ".join(raw_words):   # gõ có dấu
        if any(w in _FOOD_WORDS for w in raw_words):
            return True
    elif any(w in _FOOD_WORDS_FOLDED for w in words):
        return True
    if any(w in _EXTRA_FOOD_PHRASES for w in words):
        return True
    if any(re.search(rf"\b{re.escape(p)}\b", folded) for p in _FOOD_PHRASES):
        return True
    return any(re.search(rf"\b{re.escape(p)}\b", folded) or (len(folded) >= 4 and re.search(rf"\b{re.escape(folded)}\b", p))
               for p in _EXTRA_FOOD_PHRASES if len(p) >= 4)


def _only_filler(name: str) -> bool:
    words = re.sub(r"[^a-z0-9 ]", " ", remove_accents(name).lower()).split()
    return not words or all(w in _FILLER_WORDS or w.isdigit() for w in words)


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
    if re.search(r"\b(?:khong|ko|k|hong) (?:an )?(?:(?:duoc|dc|noi) )?cay\b|\ban cay (?:khong|ko|k) (?:duoc|dc|noi)\b", normalized):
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
    if food_name and cue:
        cue_word = remove_accents(cue.group(0)).lower().split()
        strong = bool(set(cue_word) & {"an", "them", "uong"})  # "ăn/thèm/uống <món>": tin người dùng
        if (_only_filler(food_name) or _BAD_START.match(food_name)
                or (not strong and not looks_like_food(food_name))
                or (strong and _QUESTION.search(remove_accents(food_name).lower()))):
            food_name = None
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
        # "phở không quá 35k": "không" ở đây là điều kiện giá, không làm câu thành câu chung chung
        checked = re.sub(r"\b(?:không|khong|ko)\s+(?:quá|qua)\s+\d", " ", checked, flags=re.I)
        if not _GENERIC_TURN.search(checked) and text[:1].isalpha() and not text.rstrip().endswith("?"):
            food_name = _name(text)
            # Câu không có "ăn/thèm/tìm...": chỉ nhận khi trông giống tên món ("hello", "bạn tên gì" thì không)
            if food_name and (not looks_like_food(food_name) or _only_filler(food_name)):
                food_name = None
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
