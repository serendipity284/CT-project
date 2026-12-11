import os
import time
import re 
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .food import fallback_extract_food, remove_accents
from .normalizer import parse_budget_bounds
from .schemas import ExtractedIntent

# Đọc file .env nằm trong backend-python
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH, override=True)


def extract_intent(message: str, previous: dict):
    """
    Gửi tin nhắn của người dùng (và ngữ cảnh hội thoại trước đó) đến Gemini
    để trích xuất ý định, món ăn, ngân sách, cảm xúc và các thông tin tìm kiếm.

    Returns ExtractedIntent đã được parse từ JSON của Gemini.
    """

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "Không tìm thấy GEMINI_API_KEY trong file .env"
        )

    configured_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Danh sách model thử nghiệm theo thứ tự ưu tiên
    candidate_models = [configured_model]
    for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash"):
        if m not in candidate_models:
            candidate_models.append(m)

    # Khởi tạo client khi thực sự cần gọi Gemini
    client = genai.Client(api_key=api_key)

    prompt = f"""
Bạn là module Input Understanding của hệ thống trợ lý tìm quán ăn sinh viên HCMUS.

## NHIỆM VỤ CHÍNH
Phân tích tin nhắn bằng tiếng Việt hoặc ngôn ngữ khác (kể cả tiếng lóng, viết tắt) và trả về JSON theo schema cho sẵn.

## TRÍCH XUẤT Ý ĐỊNH (intent)
- "search_food": người dùng muốn tìm quán / món ăn cụ thể
- "refine_search": tinh chỉnh lại tìm kiếm đang có
- "recommendation": chỉ hỏi gợi ý chung, chưa có yêu cầu cụ thể
- "emotion_based_food_suggestion": người dùng bày tỏ cảm xúc kèm mong muốn được gợi ý món ăn
- "other": tin nhắn không liên quan đến ăn uống

## TÊN MÓN VÀ TÊN QUÁN
- food_name: xác định món người dùng nêu trong tin nhắn hiện tại, kể cả biến thể, topping và tên lạ, rồi trả tên món bằng tiếng Việt có dấu.
  Nếu người dùng viết tên món bằng tiếng Anh hoặc ngôn ngữ khác, hãy dịch sang tên tiếng Việt thông dụng, tự nhiên để hệ thống tìm thực đơn.
  Giữ nguyên số, cấp độ, kích cỡ và topping có ý nghĩa; không đổi sang món gần giống, không tự thêm nguyên liệu hoặc cách nấu.
  Nếu không có tên tiếng Việt thông dụng, dùng cách phiên âm/diễn đạt ngắn gọn bằng tiếng Việt và giữ định danh món gốc.
- place_name: chép tên riêng của quán. Phân biệt "tìm quán bán bánh mì que" (chỉ có món) với "tìm quán Cô Ba" (chỉ có tên quán).
- "Tìm bánh mì que ở quán Cô Ba dưới 30k" -> food_name = "bánh mì que", place_name = "Cô Ba".
- Nếu chỉ gửi "bánh mì que", food_name = "bánh mì que". Nếu không nhắc tên ở lượt này, trường tương ứng là null.
- food_name KHÔNG chứa trợ từ / lời đệm / điều kiện: "cho tôi cơm tấm đi" -> "cơm tấm"; "thèm bánh mì quá" -> "bánh mì";
  "tìm quán bún chả nào ngon" -> "bún chả"; "đi bộ tới quán phở" -> "phở"; "thôi ăn chay đi" -> null (preference=chay).
- Món dị ứng / kiêng không phải food_name: "dị ứng tôm, muốn ăn bún" -> food_name="bún", allergies=["tôm"].
- Phân biệt chính xác món được nhắc, không đổi sang món na ná: "phở" ≠ "phô mai", "cơm" ≠ "cốm", "gà" ≠ "ga tô",
  "bò" ≠ "bò bía" ≠ "bơ", "chả" ≠ "cháo", "bánh canh" ≠ "bánh căn", "lẩu" ≠ "lâu", "mì" ≠ "bánh mì".
  Tên món tiếng Việt không dấu thì chuẩn hóa thành tiếng Việt có dấu khi nhận diện chắc chắn ("com ga" -> "cơm gà");
  tên món bằng ngôn ngữ khác thì dịch sang tiếng Việt theo quy tắc trên.

**preference**: CHỈ điền khi TIN NHẮN HIỆN TẠI nhắc tới (không chép lại từ ngữ cảnh cũ; không nhắc -> null):
   - "cay": cay, nhiều cay, ăn cay, "mì cay" (vừa là tên món vừa là cay)
   - "khong_cay": không cay
   - "it_cay": ít cay, bớt cay
   - "chay": thuần chay, ăn chay, đồ chay, quán chay
   - "man": ăn mặn, đồ mặn, món mặn, không ăn chay
   - "thanh_dam": thanh đạm, ít dầu mỡ, nhẹ nhàng
- TỪ NA NÁ KHÔNG PHẢI SỞ THÍCH: "cây" (cây số, 2 cây, cây xăng, cây kem) ≠ "cay"; "cháy" (cơm cháy) ≠ "chay";
  "mặn" khi chê vị ("hơi mặn", "đừng mặn quá") ≠ chế độ "man".
- LƯU Ý QUAN TRỌNG: Các từ chỉ chế độ ăn như "ăn mặn", "món mặn", "đồ mặn", "ăn chay", "món chay", "đồ chay" chỉ điền vào `preference` ("man" hoặc "chay"), TUYỆT ĐỐI để `food_name = null`.
## TRÍCH XUẤT CƠ SỞ (campus)
- "q5": Cơ sở Quận 5 / Nguyễn Văn Cừ / NVC
- "lang": Làng Đại học / Linh Trung / Thủ Đức / làng ĐH / LĐH
- Viết tắt: "cs1", "cơ sở 1", "campus 1" = q5; "cs2", "cơ sở 2" = lang.
- Quận khác ("quận 10", "q15", "quận 50", "quận 1") KHÔNG phải q5 -> campus null.

Chỉ trích xuất thay đổi trong tin nhắn hiện tại cho budget và radius_m.
Nếu người dùng yêu cầu bỏ giới hạn, đặt budget_unlimited hoặc radius_unlimited = true
cho đúng tiêu chí và để giá trị tương ứng null. Nếu không nhắc tiêu chí, để null và cờ false.

## TRÍCH XUẤT NGÂN SÁCH (budget)
budget là giá tối đa, budget_min là giá tối thiểu. Hai cận tính cả mức đã nêu.
- "tối đa 50k" hoặc "50k": budget=50000, budget_min=null.
- "ít nhất 30k", "trên 30k": budget_min=30000, budget=null.
- "từ 30 đến 50 nghìn": budget_min=30000, budget=50000.
Luôn trả về số nguyên VND:
- "35k" = 35000, "35K" = 35000, "35 K" = 35000
- "35.000" = 35000, "35,000" = 35000
- "35 nghìn" = 35000, "35 ngàn" = 35000
- "0.5 triệu" = 500000, "1 triệu" = 1000000, "1.5tr" = 1500000
- "200000" = 200000
- Tiếng lóng: "1 xị" = 100000, "nửa xị" = 50000, "1 xị rưỡi" = 150000, "2 chục" = 20000, "chục ngàn" = 10000,
  "1 lít" = 100000, "1 củ" = 1000000.
- Số vô lý (0đ, âm) -> null. "từ 50k đến 30k" (đảo ngược) -> budget_min=30000, budget=50000.
- Đi nhóm: "đi 3 người 150k", "nhóm 4 người tầm 200k" -> group_size=3/4 và budget là TỔNG tiền như người dùng nói
  (backend tự chia theo đầu người). "mỗi người 40k", "40k/người" -> group_size=null, budget=40000.
CHÚ Ý: Nếu người dùng không nhắc ngân sách, để null (giữ giới hạn người dùng đã đặt, nếu chưa có thì không giới hạn).

## TRÍCH XUẤT BÁN KÍNH (radius_m)
- "500m" = 500, "1km" = 1000, "3km" = 3000, "1.5km" = 1500
- Tiếng lóng: "nửa cây số" / "nửa cây" = 500, "1 cây số" = 1000, "2 cây" = 2000, "cây rưỡi" = 1500.
- "gần thôi", "gần gần", "gần đây thôi", "đi bộ được", "không muốn đi xa" (không kèm số) = 500. "0m" hoặc số vô lý -> null.
- "gần trường", "gần trường quận 5", "gần nvc", "gần cs1/cs2", "gần làng đại học", "gần KTX" CHỈ cho biết cơ sở/khu vực
  (điền campus), KHÔNG phải bán kính -> radius_m = null. Chỉ khi có thêm từ nhấn mạnh như "gần trường thôi",
  "sát trường", "ngay cổng trường" mới = 500.
  Ví dụ: "cơm gà dưới 40k gần trường quận 5" -> campus=q5, radius_m=null. "trà sữa gần nvc" -> campus=q5, radius_m=null.
  "phở gần trường thôi" -> radius_m=500.
- distance_mode: "đi bộ", "đường đi bộ" -> "walking"; "đường chim bay" -> "radius"; không nhắc -> null.
CHÚ Ý: Nếu người dùng không nhắc khoảng cách, để null (giữ giới hạn người dùng đã đặt, nếu chưa có thì không giới hạn).

## NHẬN DIỆN CẢM XÚC (emotion)
- "sadness", "stress", "tiredness", "happiness", "celebration", "boredom", "comfort", "neutral"

Nếu người dùng chia sẻ tâm trạng hoặc muốn gợi ý món theo tâm trạng, dùng emotion_based_food_suggestion.
Nếu họ yêu cầu tìm quán cụ thể, ưu tiên search_food. Chỉ dùng cảm xúc cũ khi câu hiện tại tiếp nối chủ đề đó.
- wants_food_suggestion: true khi người dùng muốn gợi ý món, false nếu chỉ chia sẻ cảm xúc.
- reply: với emotion_based_food_suggestion, viết 1–2 câu tiếng Việt tự nhiên, ngắn gọn,
  bám sát điều người dùng vừa kể và gợi ý 1–2 món cụ thể phù hợp với sở thích và ràng buộc đã biết.
  Kể cả khi người dùng chỉ nói “tôi chán”, hãy nêu tên món trước khi backend mời tìm quán.
  Không viết câu hỏi hoặc lời mời tìm quán (backend sẽ thêm), không đưa tên quán, giá,
  khẳng định có món trong thực đơn hoặc hứa hẹn tác dụng sức khỏe.
  Chỉ điền food_name nếu người dùng nêu món, không dùng món tự gợi ý làm bộ lọc.
  suggested_foods: liệt kê đúng 1–2 tên món cụ thể bằng tiếng Việt được đề xuất trong reply.
  Không liệt kê món người dùng chán, muốn tránh hoặc chỉ nhắc để so sánh.
  Nếu không đề xuất món cụ thể, trả danh sách rỗng. Với intent khác, để reply là null.

## NHỜ GỢI Ý MÓN (không kèm cảm xúc)
- Khi người dùng nhờ gợi ý MÓN ĂN ("gợi ý cho tôi 5 món khác", "nên ăn gì", "đổi món khác đi", "có món nào ngon không"):
  wants_dish_ideas = true, dish_count = số món người dùng nêu (không nêu -> null), intent = "recommendation".
- suggested_foods: liệt kê đúng số món đó (mặc định 5) là TÊN MÓN CỤ THỂ, phổ biến ở quán bình dân sinh viên
  (vd "phở bò", "bún bò Huế", "hủ tiếu", "bánh mì", "mì xào"). Mỗi món khác loại nhau.
- TUYỆT ĐỐI không đề xuất món chứa thứ người dùng dị ứng / kiêng (xem allergies trong tin nhắn và ngữ cảnh),
  không đề xuất lại món người dùng vừa chán, vừa tìm hoặc muốn tránh. Dị ứng "cơm" -> không có cơm tấm, cơm gà...
- food_name = null (món đề xuất KHÔNG phải món người dùng chọn). reply = null (backend tự viết câu trả lời).
- Trường hợp có cảm xúc ("buồn quá, ăn gì") vẫn theo phần NHẬN DIỆN CẢM XÚC, wants_dish_ideas = false.

## SỐ QUÁN MUỐN XEM (result_limit)
- Người dùng giới hạn số QUÁN hiện ra: "chỉ 5 quán thôi", "gợi ý còn lại 5 quán", "top 3 quán", "cho mình 4 quán",
  "nhiều quá, 5 quán thôi" -> result_limit = số đó, intent = "refine_search". Không nhắc -> null.
- Phân biệt với SỐ MÓN ("gợi ý 5 món" -> dish_count, không phải result_limit) và "quận 5" (cơ sở, không phải số quán).

## ĐIỀU KIỆN TÌM KIẾM
- Nếu người dùng đưa ra nhiều món thay thế nhau, liệt kê các món trong food_options và để food_name null.
- sort_order chỉ điền khi có yêu cầu xếp theo giá tăng, giảm hoặc gần nhất.
- open_at là số phút từ 00:00 khi người dùng hỏi quán còn mở tại một giờ cụ thể.
- Với câu cập nhật địa điểm, giá, thứ tự hoặc khoảng cách, để tên món và tên quán null trừ khi người dùng nêu tên mới.
- Ưu tiên yêu cầu tìm quán khi cảm xúc bị phủ định. Không nhầm điều kiện tìm kiếm với tên món.

## QUY TẮC CHUNG
- Không tự suy đoán thông tin chưa được cung cấp — để null
- Giữ thông tin cũ nếu người dùng không thay đổi

## NGỮ CẢNH HỘI THOẠI TRƯỚC ĐÓ
{previous}

## TIN NHẮN NGƯỜI DÙNG
{message}
"""

    errors = []
    # Mỗi model thử tối đa 2 lần; lần 2 chỉ khi lỗi tạm thời (503 quá tải / 429 vượt nhịp)
    attempts = [(m, n) for m in candidate_models for n in (1, 2)]
    for model_name, attempt in attempts:
        if attempt == 2:
            if not errors or not re.search(r"\b(?:503|429)\b", errors[-1]):
                continue
            time.sleep(1.5)
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ExtractedIntent,
                    temperature=0.1
                )
            )
            if response.text:
                extracted = ExtractedIntent.model_validate_json(response.text)
                budget_text = message
                if extracted.place_name:
                    budget_text = budget_text.replace(extracted.place_name, "", 1)
                parsed_min, parsed_max = parse_budget_bounds(
                    remove_accents(budget_text).casefold()
                )
                # Gemini là nguồn chính; regex chỉ bổ sung khi Gemini bỏ trống ngân sách
                gemini_has_budget = extracted.budget is not None or extracted.budget_min is not None or extracted.budget_unlimited
                if not gemini_has_budget and (parsed_min is not None or parsed_max is not None):
                    extracted.budget_min = parsed_min
                    extracted.budget = parsed_max
                    extracted.budget_unlimited = False

                # Gemini đôi khi vẫn coi "gần trường / gần nvc" là bán kính 500m (không ổn định giữa các lần gọi).
                # Câu chỉ nêu cơ sở, không có số khoảng cách và không có từ nhấn mạnh -> bỏ bán kính đó.
                if extracted.radius_m == 500 and _near_campus_only(message):
                    extracted.radius_m = None

                # Gộp thêm dị ứng bắt được bằng regex
                merged_allergies = list(extracted.allergies or [])
                for a in _extract_allergies_fallback(message):
                    if a not in merged_allergies:
                        merged_allergies.append(a)
                extracted.allergies = merged_allergies
                # Recover the original spelling and modifiers if the model shortens a name.
                fallback = fallback_extract_food(message)
                if not extracted.place_name and not extracted.food_name:
                    extracted.place_name = fallback.place_name
                elif extracted.place_name and fallback.place_name:
                    # Preserve the full venue when the model returns only its suffix.
                    full_name = remove_accents(fallback.place_name).casefold()
                    suffix = remove_accents(extracted.place_name).casefold().strip()
                    if full_name.endswith(" " + suffix):
                        extracted.place_name = fallback.place_name
                candidate = fallback.food_name
                if candidate and extracted.food_name:
                    model_words = remove_accents(extracted.food_name).casefold().replace("_", " ").split()
                    source_words = remove_accents(candidate).casefold().split()
                    if model_words and source_words[:len(model_words)] == model_words:
                        extracted.food_name = candidate
                if extracted.food_name:
                 fn_norm = remove_accents(extracted.food_name).strip().lower()
                 if fn_norm in {"man", "an man", "mon man", "do man", "thuc an man", "mon an man"}:
                     extracted.food_name = None
                     if not extracted.preference:
                         extracted.preference = "man"
                 elif fn_norm in {"chay", "an chay", "mon chay", "do chay", "thuc an chay", "mon an chay"}:
                     extracted.food_name = None
                     if not extracted.preference:
                         extracted.preference = "chay"
                 elif fn_norm in {"mon an", "do an", "thuc an"}:
                     extracted.food_name = None
                return extracted
        except Exception as e:
            errors.append(f"{model_name}: {str(e)[:160]}")
            continue

    raise ValueError("Tất cả các model Gemini đều thất bại: " + " | ".join(errors))

_NEAR_CAMPUS = re.compile(
    r"(?<!\w)gan\s+(?:truong|nvc|nguyen van cu|cs\s*[12]|co so|lang dai hoc|lang dh|ldh|ktx|ki tuc|ky tuc)(?!\w)")
_NEAR_EMPHASIS = re.compile(
    r"(?<!\w)(?:thoi|thui|sat|ngay cong|di bo duoc|(?:khong|ko) muon di xa|gan gan|gan day)(?!\w)"
    r"|\d+(?:[.,]\d+)?\s*(?:m|km|met|cay)(?!\w)")


def _near_campus_only(text: str) -> bool:
    """'gần trường quận 5' -> True (chỉ nêu cơ sở). 'gần trường thôi', 'trong 500m gần trường' -> False."""
    low = remove_accents(text).casefold()
    return bool(_NEAR_CAMPUS.search(low)) and not _NEAR_EMPHASIS.search(low)


_LIST = r"([^.!?;\n]+)"
_ALLERGY_PATTERNS = [
    # (mẫu, có cần kiểm tra phủ định đứng trước không)
    (r"(?:bị\s+)?dị\s*ứng\s+(?:với\s+)?(?:món\s+|đồ\s+)?" + _LIST, True),
    (r"(?<!\w)(?:không|ko|k|hông|hong)\s+ăn\s+(?:được\s+|đc\s+|dc\s+)?" + _LIST, False),
    (r"kiêng\s+(?:ăn\s+)?" + _LIST, True),
    (r"tránh\s+(?:món\s+có\s+|đồ\s+có\s+|món\s+|đồ\s+)?" + _LIST, True),
    (r"(?<!\w)(?:ngoại\s+trừ|trừ)\s+(?:món\s+|đồ\s+)?" + _LIST, False),
]
# Gõ không dấu: "di ung tom", "ko an duoc hai san"
_ALLERGY_PATTERNS_FOLDED = [
    (r"(?<!\w)(?:bi\s+)?di\s*ung\s+(?:voi\s+)?(?:mon\s+|do\s+)?" + _LIST, True),
    (r"(?<!\w)(?:khong|ko|k|hong)\s+an\s+(?:duoc\s+|dc\s+)?" + _LIST, False),
    (r"(?<!\w)kieng\s+(?:an\s+)?" + _LIST, True),
]
# "không dị ứng", "hết dị ứng", "bỏ dị ứng", "chưa từng dị ứng" -> không phải khai dị ứng
_NEGATED_BEFORE = re.compile(
    r"(?:không|ko|k|chẳng|chả|chưa|hết|hông|hong|đâu có|bỏ|xoá|xóa|huỷ|hủy|gỡ|khong|chang|chua|het|bo|xoa|huy|go)"
    r"(?:\s+(?:còn|có|bị|từng|con|co|bi|tung))*\s*$"
)
# Cắt mệnh đề dị ứng tại từ nối / điều kiện tìm kiếm: "dị ứng tôm nhưng muốn ăn bún" -> "tôm"
_ALLERGY_STOP = re.compile(
    r"\s+(?:nhưng|nhung|mà|ma|trong|ở|o|tại|tai|tìm|tim|muốn|muon|thèm|them|dưới|duoi|trên|tren|gần|gan|quanh|"
    r"cho|giúp|giup|nên|nen|vì|vi|thì|thi|quận|quan|làng|lang|q\d+|cs\d)(?:\s|$).*"
)
_LEAD = re.compile(r"^(?:(?:được|đc|dc|duoc|ăn|an|các|cac|những|nhung|mấy|may|cái|cai|bị|bi|với|voi)\s+)+")
_TRAIL = re.compile(
    r"(?:\s+(?:nhé|nhe|nha|ạ|á|à|đâu|dau|hết|het|nào|nao|gì|gi|j|cả|rồi|roi|nữa|nua|lắm|lam|luôn|luon|"
    r"được|đc|dc|duoc|nhen|nghen|ha|hen|hén|thôi|thoi|lun|á|nè|ne|đó|đi|di))+$"
)
# Không phải nguyên liệu: vị, chế độ ăn, bữa ăn, từ đệm ("không ăn cay", "k ăn sáng", "không dị ứng gì cả")
_NOT_ALLERGEN = {"cay", "chay", "mặn", "ngọt", "sáng", "trưa", "tối", "khuya", "xa", "nhiều", "ít", "no",
                 "đồ chay", "đồ mặn", "món chay", "món mặn", "gì", "gi", "j", "cả", "rồi", "roi",
                 "được", "đc", "dc", "duoc", "hết", "het", "thì thôi", "thôi", "luôn", "nổi", "noi",
                 "cay duoc", "đồ cay", "món cay", "đồ ngọt", "đồ mặn", "do cay", "mon cay", "man", "ngot", "sang", "trua", "nhieu", "mọi thứ"}
_NOT_FIRST = {"xa", "ở", "tại", "quán", "quan", "giờ", "gio", "bữa", "bua", "tối", "trưa", "sáng", "chiều", "khuya",
              "hôm", "hom", "mai", "nay", "thì", "thi", "lúc", "luc", "chủ", "cái", "ai", "người", "bạn", "ban",
              "tiền", "tien", "chỗ", "cho", "ngoài", "ngoai", "đường", "duong", "khi", "lâu", "lau"}


def _clean_item(p: str) -> str:
    p = " ".join(p.split())
    for _ in range(2):
        p = _LEAD.sub("", p).strip()
        p = _TRAIL.sub("", " " + p).strip()
    return p


def _allergy_items(chunk: str) -> list[str]:
    chunk = _ALLERGY_STOP.sub("", " " + chunk).strip()
    out = []
    for raw in re.split(r"\s*(?:,|/|\+|&|\bvà\b|\bva\b|\bvới\b|\bvoi\b|\bhay\b|\bhoặc\b|\bhoac\b|\bcùng\b)\s*", chunk):
        if re.search(r"\d", raw):
            break  # "dị ứng tôm, 50k, q5" -> hết danh sách
        p = _clean_item(raw)
        if not p or p in _NOT_ALLERGEN or p.split()[0] in _NOT_FIRST:
            continue
        if len(p.split()) > 4 or len(p) > 30:
            break
        out.append(p)
    return out


def _scan(text: str, patterns) -> list[str]:
    found: list[str] = []
    for pat, check_negation in patterns:
        for m in re.finditer(pat, text):
            if check_negation and _NEGATED_BEFORE.search(text[max(0, m.start() - 25):m.start()]):
                continue
            for p in _allergy_items(m.group(1)):
                if p not in found:
                    found.append(p)
    return found


def _extract_allergies_fallback(text: str) -> list[str]:
    """Lưới an toàn bắt dị ứng bằng regex (dùng cho cả nhánh Gemini lẫn nhánh regex của /chat)."""
    import unicodedata
    low = unicodedata.normalize("NFC", text).lower()
    found = _scan(low, _ALLERGY_PATTERNS)
    if remove_accents(low) == low:  # gõ không dấu hoàn toàn
        for p in _scan(low, _ALLERGY_PATTERNS_FOLDED):
            if p not in found:
                found.append(p)
    return found


_REMOVE_PATTERNS = [
    # "bỏ dị ứng tôm", "xoá kiêng hành"
    r"(?<!\w)(?:bỏ|xoá|xóa|huỷ|hủy|gỡ|bo|xoa|huy|go)\s+(?:dị\s*ứng|di\s*ung|kiêng|kieng)(?:\s+(?:với|voi))?\s*([^.!?;\n]*)",
    # "hết dị ứng rồi", "không còn dị ứng tôm", "mình không dị ứng gì cả"
    r"(?<!\w)(?:hết|het|không còn|ko còn|k còn|khong con|không|ko|k|khong|chưa|chua|chả|chẳng|cha|chang)"
    r"\s+(?:có\s+|co\s+)?(?:bị\s+|bi\s+)?(?:dị\s*ứng|di\s*ung)(?:\s+(?:với|voi))?\s*([^.!?;\n]*)",
    # "không kiêng gì"
    r"(?<!\w)(?:không|ko|k|khong|hết|het)\s+(?:kiêng|kieng)\s*([^.!?;\n]*)",
]


def extract_allergy_removals(text: str) -> tuple[list[str], bool]:
    """Người dùng rút lại dị ứng. Trả về (các món bỏ khỏi danh sách, bỏ hết?)."""
    import unicodedata
    low = unicodedata.normalize("NFC", text).lower()
    items: list[str] = []
    clear_all = False
    for pat in _REMOVE_PATTERNS:
        for m in re.finditer(pat, low):
            got = _allergy_items(m.group(1))
            if got:
                items.extend(g for g in got if g not in items)
            else:
                clear_all = True
    return items, clear_all
