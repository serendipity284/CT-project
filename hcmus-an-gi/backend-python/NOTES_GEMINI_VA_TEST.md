# Ghi chú: Gemini hiểu câu chat, regex làm dự phòng, và bộ test

> Ghi chú này chỉ có ở máy local, chưa commit lên git.
> Viết ngày 10/12/2026.

---

## 1. Gemini API key: ĐÃ CÀI (10/12/2026)

- Key đã được thêm vào `backend-python/.env` theo yêu cầu, kèm `GEMINI_MODEL=gemini-3.5-flash-lite`.
- **Model cũ không dùng được nữa:** gemini-2.5-flash, gemini-2.5-flash-lite và gemini-2.0-flash trả lỗi 404 "no longer available to new users".
  - Đã đổi sang `gemini-3.5-flash-lite`, dự phòng là `gemini-3.8-flash`. Sửa trong `extractor.py`, phần kiểm duyệt review trong `app.py` và `.env.example`.
  - `menu_scan.py` vẫn còn `gemini-2.5-flash` ở cuối danh sách dự phòng. Không ảnh hưởng, vì 2 model đứng trước vẫn chạy.
- **Lỗi có sẵn từ trước, đã sửa:** schema `open_at` dùng `lt=1440`.
  - Gemini không nhận ràng buộc `exclusiveMaximum`, nên **mọi** lượt gọi Gemini đều lỗi và rơi về regex. Tức là trước đây nhánh Gemini chưa bao giờ chạy được, kể cả khi có key.
  - Đã đổi thành `le=1439`.
- **Thử lại khi lỗi tạm thời:** model trả 503 (quá tải) hoặc 429 (vượt nhịp) thì chờ 1,5 giây rồi thử lại 1 lần, sau đó mới chuyển model khác, rồi mới rơi về regex.
  - Thông báo lỗi giờ liệt kê lỗi của **từng** model.
- **Tốc độ:** mỗi lượt gọi Gemini mất khoảng 3 giây, lúc Google quá tải có thể tới 8 giây.
- Nhánh regex vẫn giữ làm dự phòng khi hết quota hoặc mất mạng.

## 2. Luồng xử lý một tin nhắn chat (`POST /chat`)

```
tin nhắn
  │
  ├─ CÓ GEMINI_API_KEY và Gemini trả lời được
  │     → extract_intent()  (input_understanding/extractor.py)
  │         Gemini đọc NGUYÊN câu và trả về JSON theo schema ExtractedIntent:
  │         món, quán, cơ sở, ngân sách, bán kính, cay/chay, sắp xếp,
  │         đi bộ/chim bay, số người, dị ứng, cảm xúc
  │     → regex chỉ BỔ SUNG chỗ Gemini bỏ trống (xem mục 3)
  │
  └─ KHÔNG có key / Gemini lỗi / hết quota
        → _chat_turn(regex_only=True)
            normalize_slang()     xị, chục, cây số, cs1/cs2...   (input_understanding/slang.py)
            search_modifiers()    cay/chay, rẻ nhất, đi bộ, giờ mở, nhóm người
            fallback_extract_food()  tách tên món                  (input_understanding/food.py)
            parse_budget_bounds(), parse_radius(), CAMPUS_Q5/CAMPUS_LANG
```

---

## 3. Thay đổi lần này: khi có Gemini, regex không chen vào nữa

| Trước | Sau |
|---|---|
| `search_modifiers()` chạy trên **mọi** tin nhắn, kể cả khi có Gemini. Nó tự đặt cay/chay, rẻ nhất, đi bộ… và **cắt các cụm đó khỏi câu** rồi mới gửi cho Gemini. | Chỉ chạy ở nhánh regex. Có Gemini thì Gemini nhận **nguyên câu**. |
| Ngân sách do regex tính **ghi đè** số của Gemini. | Regex chỉ **điền vào** khi Gemini bỏ trống ngân sách. |
| Khi đổi món, quyết định xoá "cay" dựa vào regex dò chữ "cay" trong câu. | Có Gemini thì dựa vào việc Gemini có trả `preference` cho lượt này không. Prompt yêu cầu Gemini chỉ điền `preference` khi tin nhắn hiện tại có nhắc tới. |
| Schema không có chế độ đi bộ/chim bay, không có số người. `preference` là chuỗi tự do. | Thêm `distance_mode` (walking/radius) và `group_size` (1–50). `preference` chỉ nhận cay / khong_cay / it_cay / chay / man / thanh_dam. |

**Prompt Gemini** (`extractor.py`) được bổ sung:
- **Tiếng lóng:**
  - tiền: xị, nửa xị, chục, lít, củ;
  - khoảng cách: cây số, nửa cây, gần thôi;
  - cơ sở: cs1/cs2;
  - "quận 10", "quận 50" không phải Q5.
- **Tên món:**
  - Bỏ trợ từ: "cho tôi cơm tấm **đi**", "thèm bánh mì **quá**", "bún chả **nào ngon**", "**tới quán** phở".
  - Món bị dị ứng không phải tên món.
  - Giữ đúng chữ và dấu người dùng gõ, không đổi sang món na ná: phở/phô mai, cơm/cốm, gà/ga tô, bò/bò bía/bơ, chả/cháo, bánh canh/bánh căn, lẩu/lâu, mì/bánh mì.
- **Từ na ná không phải sở thích:** "cây" ≠ cay, "cháy" ≠ chay, "hơi mặn" ≠ chế độ mặn.
- **Đi nhóm:** "đi 3 người 150k" → group_size = 3, backend tự chia thành 50k mỗi người.
- **Số vô lý** (0đ, 0m) → null. Khoảng giá đảo ngược ("từ 50k đến 30k") thì tự sửa lại cho đúng.

**Những chỗ regex vẫn chạy trên nhánh Gemini**, cố ý giữ vì là lưới an toàn:
- **Dị ứng:** gộp thêm dị ứng regex bắt được (`_extract_allergies_fallback`). Thà lọc dư còn hơn bỏ sót.
- **Tên món, tên quán:**
  - Gemini rút gọn tên ("bánh mì" thay cho "bánh mì que") thì lấy lại tên đầy đủ.
  - Gemini bỏ trống tên quán thì điền từ regex.
- **Cụm "không giới hạn"** (`unlimited_patterns.json`): hai bên cùng đặt `*_unlimited = true`, không ghi đè số.
- **Khi có gợi ý món** (`suggested_foods`), bán kính trong câu trả lời được tách riêng bằng regex. Lý do: để "trong vòng 1km" không bị hiểu thành món thay thế.

### File đã sửa
- `input_understanding/schemas.py`: thêm `distance_mode`, `group_size`; `preference` chuyển thành Literal.
- `input_understanding/extractor.py`: prompt mới; regex ngân sách chuyển sang chế độ "chỉ bổ sung".
- `app.py` (`_chat_turn`): `search_modifiers` chỉ chạy khi `regex_only`; nhận `distance_mode` và `group_size` từ Gemini; biến `pref_mentioned` cho luật xoá "cay".

### Sửa thêm ở nhánh regex (phát hiện nhờ test edge)
- "gần **cây** xăng" bị hiểu là cay. Giờ chỉ nhận chữ `cay` đúng nguyên dạng, "cây" có dấu thì không tính (`food.py`, `search_modifiers.py`).
- "quận 50", "q15" bị nhận là Q5. Đã thêm ranh giới số (`CAMPUS_Q5`).
- "trong 0m" cho bán kính 0. Giờ bỏ qua (`parse_radius`).
- Tên món dính "quá", "lắm", "nào ngon": đã thêm vào danh sách trợ từ cuối câu (`_BOUNDARY`).
- "tới quán phở" → giờ ra "phở".

---

## 4. Bộ test

| File | Gọi Gemini? | Kiểm tra gì |
|---|---|---|
| `tests/test_chat_edge.py` | Không. Giả lập Gemini lỗi để ép đi nhánh regex. | Nhánh dự phòng: nhận món, đổi món nhiều lượt, cay/cây/chay, ngân sách và bán kính đủ kiểu viết, cơ sở, input lạ (emoji, 2000 ký tự, SQL injection). |
| `tests/test_slang_edge.py` | Không | `normalize_slang` (xị, chục, cây số, cs1/cs2) và `fallback_emotion` (không bắt nhầm "duoi 35k", "500 met", "không buồn"). |
| `tests/test_chat_gemini_path.py` | Gemini **giả lập**: không tốn quota, kết quả cố định | Chứng minh khi có Gemini thì regex không chen vào: câu gửi đi còn nguyên; preference, distance_mode, group_size lấy từ Gemini; luật xoá "cay" khi đổi món; ngân sách regex không ghi đè số của Gemini; Gemini lỗi thì rơi về regex. |
| `tests/test_chat_gemini_live.py` | Gemini **thật**: tốn quota, đánh dấu `@pytest.mark.gemini` | Cùng bộ câu na ná, tiếng lóng, đổi món như `test_chat_edge.py`, nhưng cho Gemini xử lý. Tự **bỏ qua** khi chưa có key. Gemini lỗi thì test **skip** kèm lý do, không âm thầm rơi về regex. |
| `tests/test_dish_search.py` | Không (không dùng DB, không dùng OSRM) | Tìm theo món: đúng món, từ na ná, giá đúng bằng ngân sách, bán kính đúng bằng giới hạn, dị ứng, chay/mặn, quán chưa có thực đơn. |
| `tests/test_moderation_walking.py` | Không | Kiểm duyệt review (ngu/ngủ, lon/lồn, cac/các…, viết che, spam) và tính quãng đi bộ với OSRM giả lập. |

### Lệnh chạy (trong `backend-python`)
```bash
# toàn bộ test, không gọi Gemini thật
PYTHONUTF8=1 .venv/Scripts/python -m pytest -q tests -m "not gemini"

# chỉ test Gemini thật (cần key; ~40 lượt gọi, mặc định cách nhau 4s ≈ 3 phút)
PYTHONUTF8=1 .venv/Scripts/python -m pytest -v -m gemini tests/test_chat_gemini_live.py

# giãn nhịp chậm hơn nếu hay bị lỗi hết quota (429)
GEMINI_TEST_DELAY=8 PYTHONUTF8=1 .venv/Scripts/python -m pytest -v -m gemini tests/test_chat_gemini_live.py
```

### Kết quả hiện tại (10/12/2026)
- **433 passed, 39 skipped** (38 test Gemini thật bị bỏ qua vì chưa có key + 1 test cố ý skip), **14 failed**:
  - **11 lỗi ở `test_dish_search.py`**: lỗi thật, xem mục 5.
  - **3 lỗi ở `test_food.py::TestExtractSearchKeywords`**: đã fail từ trước, có sẵn trong repo, không liên quan lần sửa này.
- **Test Gemini thật (`-m gemini`): 38/38 pass.**
  - Lần chạy đầu có 1 test bị skip do Google trả 503 quá tải. Sau khi thêm cơ chế thử lại, chạy lại thì pass.
  - Cả bộ mất khoảng 6–7 phút.
- **Kiểm tra trực tiếp trên backend thật** với kịch bản lỗi cũ trong ảnh chụp màn hình:
  1. "tôi muốn ăn mì cay" → mì cay, cay
  2. "quận 5" → mì cay, Quận 5, cay
  3. "cho tôi cơm tấm đi" → cơm tấm, **không còn cay**
  4. "đi 2 người tổng 1 xị thôi" → ngân sách **50.000đ/người**

  Cả 4 lượt đều do Gemini xử lý, không rơi về regex.
- Câu nào Gemini trả sai thì chỉnh prompt trong `extractor.py`.
  Kết quả của Gemini có thể dao động nhẹ giữa các lần chạy, dù đã để temperature 0.1.

---

## 5. Tìm món khớp nhầm từ na ná: ĐÃ SỬA (10/12/2026)

Trước đây `services/ranking.py` bỏ dấu rồi tìm chuỗi con, nên "phở" ra "Bánh phô mai", "mì" ra "Bánh mì", "bò" ra "Sinh tố bơ"...
Nay mọi chỗ dùng chung `services/dish_match.py` (Python) và `src/lib/dish-match.ts` (frontend, cùng luật, đã so 957 cặp: 0 khác):

1. So **nguyên từ**.
2. Gõ **có dấu** và tên món có dấu thì so có dấu ("xôi" ≠ "xối", "chè" ≠ "chả"). Gõ không dấu thì so không dấu.
3. **Món ghép** khoá từ ngắn: "mì" không khớp "bánh mì", "canh" không khớp "bánh canh", "bò" không khớp "bò bía", "cà" không khớp "cà phê"... trừ khi gõ đủ tên món ghép.
4. Áp cho thực đơn, tên quán/loại quán khi chưa có thực đơn, `/places?food=` và chat search ở frontend.

Lưu ý: `required_dish` = "chay" / "mặn" bị ranking bỏ qua có chủ đích (đó là chế độ ăn, đi qua `preference`).

## 6. Bộ dữ liệu quán thật trong hẻm (137 quán, ≤ 75.000đ)

| | Quận 5 | Làng ĐH | Nguồn |
|---|---|---|---|
| `test_data/osm_alley_places.json` | 66 | 4 | OpenStreetMap, chỉ giữ quán đối chiếu khớp trên Google Maps (tên khớp, cách ≤ 150 m). 30 quán không khớp đã bỏ hẳn. |
| `test_data/google_alley_places.json` | 40 | 27 | Lấy thẳng từ kết quả tìm kiếm Google Maps theo món quanh từng cơ sở; chỉ giữ địa chỉ có số hẻm ("331/10 ...") hoặc "Hẻm ...", bỏ chuỗi, lẩu/nướng, quán giá > 100k, quá xa (Q5 > 2,5 km, Làng ĐH > 4 km). |

- **Thật:** tên, toạ độ, địa chỉ, giờ mở cửa (nếu OSM có). **Giả lập:** thực đơn + giá (≤ 75k), rating = 0.
- Danh sách quán còn thực đơn giả lập + cách nhập thực đơn thật: **`test_data/MENU_GIA_LAP.md`** (tự sinh lại mỗi lần sync).
- Thực đơn thật nhập vào `test_data/real_menus.json`, khoá là `source_ref`.
- Đồng bộ vào MySQL (**không bao giờ xoá quán**, giữ nguyên ID; món sai chỉ bị ẩn `is_available=0`):
  ```
  PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py
  ```
  Nguồn của từng quán ghi ở bảng `place_sources` (`source_ref`, `source`, `synthetic_menu`, `real_menu_at`).

### Kiểm tra semantic + chức năng trên bộ dữ liệu
```
PYTHONUTF8=1 .venv/Scripts/python test_data/check_dataset.py            # cần backend đang chạy ở :8000
PYTHONUTF8=1 .venv/Scripts/python test_data/check_dataset.py --gemini   # thêm 12 câu chat qua Gemini thật
```
So kết quả API với đáp án tự tính độc lập từ MySQL. Kết quả 10/12/2026: **2251/2252 đạt**.
- Tìm theo 30 từ khoá × 2 cơ sở (gồm cặp na ná phở/phô, xôi/xối, chè/chả, bò/bơ, mì/bánh mì, canh/bánh canh, cà/cà phê): đúng hết, không thừa không sót.
- Ngân sách 15k–75k, khoảng giá 40–50k, bán kính 300 m–2 km, combo món+giá+bán kính: đúng hết.
- Dị ứng (tôm, cua, thịt bò, đậu phộng, trứng) và chế độ chay: không lọt món chứa chất dị ứng / món mặn.
- Quãng đi bộ: 142/142 quán có quãng đi bộ thật (OSRM); đi bộ/chim bay trung vị 1,33 (Q5), 1,41 (Làng ĐH), không quán nào ngắn hơn đường chim bay.
- Chat qua Gemini: xem mục 7.

## 7. Lỗi chat phát hiện nhờ bộ dữ liệu: ĐÃ SỬA (10/12/2026)

| Câu chat | Trước | Nguyên nhân | Sửa |
|---|---|---|---|
| "nhóm 3 đứa có 120k ăn cơm tấm" | dị ứng = ["cơm tấm"] -> 0 quán | regex dị ứng `(không\|ko\|k) ăn` không chặn biên từ: chữ "k" của "120**k ăn**" bị đọc là "không ăn" | thêm `(?<!\w)` (extractor.py + 2 chỗ trong app.py) |
| "ăn bánh canh mà mình dị ứng cua" | món = "bánh canh mà mình dị ứng cua" -> 0 quán | `fallback_extract_food` không dừng ở từ nối; extractor lấy tên dài này đè lên "bánh canh" Gemini trả đúng | `_BOUNDARY` (food.py) dừng ở: mà, nhưng, vì, nếu, trừ, dị ứng, kiêng, không có, không ăn… và "trong + số" |
| "cơm gà dưới 40k gần trường quận 5", "trà sữa gần nvc" | bán kính 500 m -> 0 quán | prompt (do mình viết trước đó) ghi "gần trường" = 500; nhánh regex (slang.py) cũng vậy | prompt: "gần trường / nvc / cs1…" chỉ là cơ sở, kèm ví dụ; chốt chặn `_near_campus_only` sau Gemini (vì Gemini trả lúc 500 lúc null); slang.py chỉ đổi "gần thôi / gần gần / gần trường thôi" thành 500 m |

**Lỗi ẩn sửa kèm:** 4 chỗ trong code có ký tự backspace thay vì `` trong regex (lỗi escape khi sửa file):
- `extractor.py`: mẫu nhận lỗi 503/429 không bao giờ khớp, nên **cơ chế thử lại khi Gemini quá tải chưa từng chạy**. Nay đã chạy.
- `food.py` (luật bỏ chữ "quán"), `slang.py`, `test_data/refine.py`.

**Còn lại (giới hạn đã biết):** nhánh regex (chỉ dùng khi Gemini lỗi) chưa chia ngân sách theo số người
("nhóm 3 đứa có 120k" -> 120k). Nhánh Gemini chia đúng (40k).

Test thêm: `test_chat_edge.py` (13 ca), `test_slang_edge.py` (sửa 1 ca theo luật mới), `test_chat_gemini_path.py` (8 ca `_near_campus_only`),
`test_chat_gemini_live.py` (4 ca). Kết quả: offline **469 passed**, Gemini thật **42/42**.
