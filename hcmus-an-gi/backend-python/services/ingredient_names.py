"""Shared Vietnamese ingredient vocabulary for menus, inference and search."""
import json
import unicodedata
import re

# Prefer labels already used in dishes. Only group names for the same food.
_GROUPS = {
    "thịt heo": ("thịt lợn", "pork"),
    "thịt bò": ("beef",),
    "thịt gà": ("gà", "chicken"),
    "lạc": ("đậu phộng", "đậu phụng", "peanut", "peanuts"),
    "dưa chuột": ("dưa leo", "cucumber"),
    "rau mùi": ("ngò", "ngò rí", "rau ngò rí", "cilantro", "coriander leaves"),
    "hành lá": ("hành hoa", "scallion", "green onion"),
    "mè": ("vừng", "hạt vừng", "hạt mè", "sesame seeds"),
    "đậu phụ": ("đậu hũ", "đậu khuôn", "tofu"),
    "chả lụa": ("giò lụa",),
    "giò heo": ("chân giò heo", "chân giò lợn",),
    "pate": ("pâté", "pa tê", "pa-tê",),
    "ngô": ("bắp", "corn", "maize"),
    "dứa": ("trái thơm", "quả dứa", "pineapple"),
    "mộc nhĩ": ("nấm mèo",),
    "xà lách": ("rau xà lách", "lettuce"),
    "cà chua": ("tomato", "tomatoes"),
    "bột ngọt": ("mì chính",),
    "nước tương": ("xì dầu",),
}
_ALIASES = {alias: name for name, aliases in _GROUPS.items() for alias in aliases}


def normalize_ingredient(value: str) -> str:
    name = unicodedata.normalize("NFC", " ".join(value.casefold().split()))
    return _ALIASES.get(name, name)


def canonical_ingredients(values: list[str], catalog: dict[str, str] | None = None) -> list[str]:
    names = (normalize_ingredient(value) for value in values)
    if catalog:
        names = (catalog.get(name, name) for name in names)
    return list(dict.fromkeys(name for name in names if name))


def stored_vocabulary(conn) -> list[str]:
    """Read unique stored labels for Gemini to reuse for additional synonyms."""
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT ingredients FROM dishes WHERE ingredients IS NOT NULL")
        names = set()
        for (raw,) in cur:
            values = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
            if isinstance(values, list):
                names.update(canonical_ingredients(values))
    return sorted(names)


def normalize_existing_dishes(conn) -> int:
    """Normalize existing lists atomically, retaining ingredient order."""
    from services.ingredient_catalog import resolve_names

    mapping = resolve_names(stored_vocabulary(conn))
    changed = 0
    with conn.cursor() as cur:
        cur.execute("SELECT id, ingredients FROM dishes WHERE ingredients IS NOT NULL FOR UPDATE")
        for dish_id, raw in cur.fetchall():
            values = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
            if not isinstance(values, list):
                continue
            normalized = canonical_ingredients(values, mapping)
            if normalized != values:
                cur.execute("UPDATE dishes SET ingredients = %s WHERE id = %s",
                            (json.dumps(normalized, ensure_ascii=False), dish_id))
                changed += 1
    conn.commit()
    return changed


if __name__ == "__main__":
    import mysql.connector
    from db_config import MYSQL

    with mysql.connector.connect(**MYSQL) as conn:
        print(f"Updated dishes: {normalize_existing_dishes(conn)}")


INGREDIENT_SYNONYMS: dict[str, str] = {
    "thịt" : "thịt heo",
    "heo": "thịt heo",
    "thit heo": "thịt heo",
    "thịt lợn": "thịt heo",
    "thit lon": "thịt heo",
    "lợn": "thịt heo",
    "thịt heo băm": "thịt heo",
    "thịt heo xay": "thịt heo",
    "thịt ba chỉ": "thịt heo",
    "sườn": "thịt heo",
    "suon": "thịt heo",
    "sườn nướng": "thịt heo",
    "sườn bì": "thịt heo",
    "sườn chả": "thịt heo",
    "sườn cốt lết": "thịt heo",
    "bì": "thịt heo",
    "bi": "thịt heo",
    "bì heo": "thịt heo",
    "chả": "thịt heo",
    "cha": "thịt heo",
    "chả heo": "thịt heo",
    "chả nguội": "thịt heo",
    "cha nguoi": "thịt heo",
    "chả lụa": "thịt heo",
    "giò lụa": "thịt heo",
    "thịt nguội": "thịt heo",
    "thit nguoi": "thịt heo",
    "pate": "thịt heo",
    "pa tê": "thịt heo",
    "pâté": "thịt heo",
    "pa-tê": "thịt heo",
    "xúc xích": "thịt heo",
    "xuc xich": "thịt heo",
    "lạp xưởng": "thịt heo",
    "lap xuong": "thịt heo",
    "ba rọi": "thịt heo",
    "ba chỉ": "thịt heo",
    "thịt bằm": "thịt heo",
    "thịt xay": "thịt heo",
    "nem nướng": "thịt heo",
    "nem chua": "thịt heo",
    "nem": "thịt heo",
    "xá xíu": "thịt heo",
    "heo quay": "thịt heo",
    # Nhóm đậu phộng
    "lạc": "đậu phộng",
    "lac": "đậu phộng",
    "dau phong": "đậu phộng",
    "đậu phộng": "đậu phộng",
    "bơ đậu phộng": "đậu phộng",
    # Nhóm hải sản / tôm / cua
    "tép": "tôm",
    "tep": "tôm",
    "tôm": "tôm",
    "tom": "tôm",
    "tôm khô": "tôm",
    "mắm tôm": "tôm",
    "mắm ruốc": "tôm",
    "cua": "cua",
    "ghẹ": "cua",
    "riêu cua": "cua",
    "hải sản": "hải sản",
    "hai san": "hải sản",
    "mực": "mực",
    "muc": "mực",
    "bạch tuộc": "mực",
    "nghêu": "nghêu",
    "sò": "nghêu",
    "ốc": "ốc",
    # Nhóm trứng / sữa / đậu nành / mè
    "trứng": "trứng",
    "trung": "trứng",
    "trứng ốp la": "trứng",
    "trứng cút": "trứng",
    "trứng vịt lộn": "trứng",
    "sữa": "sữa",
    "sua": "sữa",
    "sữa đặc": "sữa",
    "phô mai": "sữa",
    "pho mai": "sữa",
    "bơ": "sữa",
    "đậu nành": "đậu nành",
    "dau nanh": "đậu nành",
    "đậu hũ": "đậu nành",
    "tàu hũ": "đậu nành",
    "nước tương": "đậu nành",
    "mè": "mè",
    "vừng": "mè",
    # Nhóm bò / gà / cá
    "bò": "thịt bò",
    "thit bo": "thịt bò",
    "thịt bò": "thịt bò",
    "bò viên": "thịt bò",
    "gầu": "thịt bò",
    "nạm": "thịt bò",
    "gân": "thịt bò",
    "gà": "thịt gà",
    "thit ga": "thịt gà",
    "thịt gà": "thịt gà",
    "cá": "cá",
    "chả cá": "cá",
    "nước mắm": "cá",
    # Cụm cụ thể phải thắng từ chung ("chả cua" là cua, không phải chả heo)
    "chả cua": "cua",
    "gạch cua": "cua",
    "chả tôm": "tôm",
    "chả mực": "mực",
    "xì dầu": "đậu nành",
    "đậu phụ": "đậu nành",
    "thịt vịt": "thịt vịt",
    "vịt": "thịt vịt",
    # gõ không dấu (chỉ khớp khi cả chuỗi không dấu, xem ingredient_groups)
    "ca": "cá",
    "ga": "thịt gà",
    "bo": "thịt bò",
    "oc": "ốc",
    "cha ca": "cá",
    "cha cua": "cua",
    "dau hu": "đậu nành",
    "nuoc mam": "cá",
}

# "Hải sản" là nhóm: dị ứng hải sản phải chặn cả tôm, cua, mực, nghêu/sò, ốc.
# (Cá để riêng: dị ứng cá và dị ứng hải sản có vỏ là hai loại khác nhau, nước mắm có ở hầu hết món.)
ALLERGEN_GROUP_MEMBERS: dict[str, tuple[str, ...]] = {
    "hải sản": ("tôm", "cua", "mực", "nghêu", "ốc"),
}

# Danh sách vi lượng / phụ gia công nghiệp không thể kiểm chứng qua thực đơn quán bình dân
UNVERIFIABLE_MICRO_ALLERGENS: set[str] = {
    "msg",
    "bột ngọt",
    "bot ngot",
    "mì chính",
    "mi chinh",
    "glucose",
    "fructose",
    "sucrose",
    "lactose",
    "gluten",
    "lipid",
    "protein",
    "carbohydrate",
    "natri",
    "sodium",
    "cholesterol",
    "histamine",
    "sulfite",
    "chất bảo quản",
    "phẩm màu",
}


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def canonical_ingredient(raw: str) -> str:
    """Chuẩn hóa tên nguyên liệu về nhóm gốc (VD: 'sườn nướng' -> 'thịt heo')."""
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    # Bỏ tiền tố "với / món" do người dùng gõ: "với cơm" -> "cơm"
    cleaned = re.sub(r"^(?:với|voi|món|mon)\s+", "", cleaned)
    if not cleaned:
        return ""
    if cleaned in INGREDIENT_SYNONYMS:
        return INGREDIENT_SYNONYMS[cleaned]
    no_accent = strip_accents(cleaned)
    # Chỉ so bản bỏ dấu khi người dùng GÕ KHÔNG DẤU ("tom" -> tôm); "cả" không được thành "cá"
    if no_accent == cleaned and no_accent in INGREDIENT_SYNONYMS:
        return INGREDIENT_SYNONYMS[no_accent]
    groups = ingredient_groups(cleaned)
    if len(groups) == 1:
        return next(iter(groups))
    for k, v in INGREDIENT_SYNONYMS.items():
        if no_accent != cleaned and k in _FOLDED_OF_ACCENTED:
            continue
        if len(k) >= 3 and re.search(rf"\b{re.escape(k)}\b", cleaned):
            return v
    return cleaned

def _has_marks(text: str) -> bool:
    return strip_accents(text) != text


def _synonym_patterns() -> list[tuple[re.Pattern, str]]:
    """Từ khoá dài trước, để "thịt gà xé" khớp "thịt gà" thay vì "thịt" (-> thịt heo)."""
    keys = sorted(INGREDIENT_SYNONYMS, key=len, reverse=True)
    return [(re.compile(rf"(?<!\w){re.escape(k)}(?!\w)"), k) for k in keys]


_SYN_PATTERNS = _synonym_patterns()
# Từ khoá không dấu là bản bỏ dấu của một từ khoá có dấu -> chỉ dùng cho chuỗi gõ không dấu
_FOLDED_OF_ACCENTED = {strip_accents(k) for k in INGREDIENT_SYNONYMS if _has_marks(k)}


def ingredient_groups(raw: str) -> set[str]:
    """Mọi nhóm dị ứng có trong một chuỗi nguyên liệu / tên món.

    - Khớp nguyên từ, từ khoá dài thắng trước, phần đã khớp không bị khớp lại:
      "thịt gà xé" -> {thịt gà}; "chả cua" -> {cua}; "cá viên chiên" -> {cá}.
    - Chuỗi CÓ dấu chỉ so với từ khoá có dấu ("cà phê" không thành "cá");
      chuỗi gõ KHÔNG dấu mới so với từ khoá không dấu.
    """
    if not raw:
        return set()
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFC", raw).strip().lower())
    text = re.sub(r"^(?:với|voi|món|mon)\s+", "", text)
    if not text:
        return set()
    accented = _has_marks(text)
    found: set[str] = set()
    taken = [False] * len(text)
    for pattern, key in _SYN_PATTERNS:
        if accented and key in _FOLDED_OF_ACCENTED:
            continue  # chuỗi có dấu: bỏ qua dạng bỏ dấu của từ khác ("ca" của cá, "bo" của bò, "tom" của tôm)
        if not accented and _has_marks(key):
            continue
        for m in pattern.finditer(text):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            found.add(INGREDIENT_SYNONYMS[key])
    return found


def expand_allergen_groups(allergies) -> set[str]:
    """Thêm các thành viên của nhóm (vd "hải sản" -> tôm, cua, mực, nghêu, ốc)."""
    out = set(allergies or ())
    for a in list(out):
        out.update(ALLERGEN_GROUP_MEMBERS.get(a, ()))
    return out


def canonical_allergen_list(items: list[str] | None) -> list[str]:
    if not items:
        return []
    seen: list[str] = []
    for item in items:
        c = canonical_ingredient(item)
        if c and c not in seen:
            seen.append(c)
    return seen


def find_unverifiable_allergens(items: list[str] | None) -> list[str]:
    """Trả về danh sách các chất vi lượng/phụ gia nằm trong Guardrail."""
    if not items:
        return []
    blocked: list[str] = []
    for item in items:
        low = item.strip().lower()
        no_acc = strip_accents(low)
        if low in UNVERIFIABLE_MICRO_ALLERGENS or no_acc in UNVERIFIABLE_MICRO_ALLERGENS:
            blocked.append(item.strip())
    return blocked