# Thay đổi local so với GitHub (`main` @ `c9e8a6f`, PR #86)

> Trạng thái 10/12/2026: **chưa commit**. 26 file sửa + ~30 file mới (gồm database dump và hướng dẫn init).
> GitHub `main` đã có thêm 2 commit (#87 personalization). Thử merge khô: 4 file tự gộp được,
> **`backend-python/app.py` sẽ xung đột**, phải gộp tay khi tạo PR.

Mục lục: [1. Cách chạy](#1-cách-chạy) · [2. Test](#2-bộ-test) · [3. Thay đổi theo chức năng](#3-thay-đổi-theo-chức-năng) ·
[4. Database](#4-database) · [5. Danh sách file](#5-danh-sách-file) · [6. Lưu ý khi tạo PR](#6-lưu-ý-khi-tạo-pr)

---

## 1. Cách chạy

```bash
cd backend-python
pip install -r requirements.txt                 # requirements.txt đã viết lại, xem mục 3.8
cp .env.example .env                            # điền GEMINI_API_KEY (bắt buộc cho chat), DB...
.venv/Scripts/python -m uvicorn app:app --port 8000
PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py   # nạp 137 quán thật trong hẻm (không xoá gì)
```

---

## 2. Bộ test

### 2.1 Unit / integration test (pytest): 512 test (470 offline + 42 gọi Gemini thật)

| File | Số test | Mới / sửa | Kiểm tra gì |
|---|---|---|---|
| `tests/test_chat_edge.py` | 82 | **mới** | `/chat` nhánh regex (khi Gemini lỗi): nhận món, đổi món nhiều lượt, giữ/xoá cay–chay, biên ngân sách & bán kính, gõ không dấu, từ na ná, cơ sở, chia tiền theo nhóm, "120k ăn" không phải dị ứng, tên món dừng ở "mà/nhưng/dị ứng", "gần trường" không phải bán kính |
| `tests/test_slang_edge.py` | 63 | **mới** | tiếng lóng: "1 xị", "2 chục", "lít", "củ", "nửa cây số", "cs1/cs2", "gần thôi"; nhận cảm xúc theo từ |
| `tests/test_dish_search.py` | 73 | **mới** | tìm theo món trên thực đơn 25 quán: phở≠phô mai, mì≠bánh mì, cơm≠cốm, bò≠bò bía/bơ…; biên giá & bán kính; dị ứng; chay; quán chưa có thực đơn |
| `tests/test_moderation_walking.py` | 48 | **mới** | kiểm duyệt review (từ tục, viết tắt, che dấu `đ*`), quãng đi bộ: cổng gần nhất, cache, fallback chim bay |
| `tests/test_chat_gemini_path.py` | 26 | **mới** | nhánh Gemini với Gemini **giả lập** (mock): Gemini quyết định, regex không chen vào; chốt chặn "gần trường" |
| `tests/test_chat_gemini_live.py` | 42 | **mới** | gọi **Gemini thật** (marker `gemini`, tự skip nếu không có key, mặc định cách nhau 4 s) |
| `tests/conftest.py` | – | **mới** | đăng ký marker `gemini` |
| `tests/test_food.py` | 34 | sửa | 3 test cũ sai kỳ vọng: `extract_search_keywords` trả tuple, không phải list |
| `tests/test_chat_endpoint.py` | 73 | sửa | mock bộ dịch mới (`_translate`, đồng bộ) thay cho googletrans |
| các file khác | 71 | giữ nguyên | |

```bash
PYTHONUTF8=1 .venv/Scripts/python -m pytest -m "not gemini" tests        # 469 passed, 1 skipped (~15 s)
PYTHONUTF8=1 .venv/Scripts/python -m pytest -m gemini tests/test_chat_gemini_live.py   # 42 passed (~5 phút, tốn quota)
```

### 2.2 Kiểm tra trên dữ liệu thật: `test_data/check_dataset.py`

Gọi **API đang chạy** (:8000) và so với đáp án tự tính độc lập từ MySQL, trên 142 quán (137 quán thật trong hẻm).

| Nhóm | Nội dung |
|---|---|
| A. Tìm theo món | 30 từ khoá × 2 cơ sở, gồm cặp na ná phở/phô, xôi/xối, chè/chả, bò/bơ, mì/bánh mì, canh/bánh canh, cà/cà phê: không thừa, không sót, món trả về phải chứa đúng từ |
| B. Ngân sách / bán kính | ≤15k…75k, khoảng 40–50k, bán kính 300 m–2 km, combo món + giá + bán kính |
| C. Dị ứng / chay | tôm, cua, thịt bò, đậu phộng, trứng; chế độ chay không lọt món mặn |
| D. Quãng đi bộ | mọi quán có quãng đi bộ thật (OSRM), đi bộ ≥ chim bay, không vòng vô lý |
| E. Chat Gemini → search (`--gemini`) | 12 câu tự nhiên: món, giá, bán kính, cơ sở, dị ứng, chay khớp câu hỏi |

```bash
PYTHONUTF8=1 .venv/Scripts/python test_data/check_dataset.py --gemini     # 10/12/2026: 2279/2279 đạt
```

---

## 3. Thay đổi theo chức năng

### 3.1 Chat: Gemini là nguồn chính, regex chỉ dự phòng
- Gemini có mặt → **Gemini quyết định** món / giá / bán kính / sở thích; regex không ghi đè (trước đây regex chen vào và sửa sai kết quả Gemini). Gemini lỗi → rơi về nhánh regex (`_chat_turn(regex_only=True)`).
- **Model:** `gemini-3.5-flash-lite`, dự phòng `gemini-3.8-flash` (các model 2.x trả 404 với key mới). Thử lại 1 lần sau 1,5 s khi 503/429.
- **Schema Gemini (`input_understanding/schemas.py`):** thêm `distance_mode`, `group_size`; `preference` thành Literal; `open_at` đổi `lt=1440` → `le=1439`. **Đây là bug cũ làm MỌI lời gọi Gemini thất bại** (Gemini không hỗ trợ `exclusiveMaximum`), nên chat luôn chạy bằng regex mà không ai biết.
- **Prompt (`extractor.py`):** bỏ trợ từ khỏi tên món; phở≠phô mai; sở thích chỉ tính trong tin nhắn hiện tại (cây≠cay, cháy≠chay); lóng cơ sở (cs1/cs2), "quận 10" ≠ q5; lóng tiền (xị, chục, lít, củ); chia tiền theo nhóm; lóng khoảng cách; "gần trường / gần nvc" chỉ là cơ sở, không phải bán kính.
- **Sửa lỗi (phát hiện nhờ dữ liệu thật):**
  - "120**k ăn** cơm tấm" bị hiểu là "không ăn" → dị ứng "cơm tấm". Thêm biên từ `(?<!\w)` (extractor.py + 2 chỗ app.py).
  - "bánh canh **mà mình dị ứng cua**" bị lấy làm tên món. `_BOUNDARY` (food.py) dừng ở từ nối / mệnh đề dị ứng.
  - Gemini lúc trả 500 m lúc null cho "gần trường quận 5". Thêm chốt chặn `_near_campus_only`.
  - 4 regex có ký tự backspace thay vì `\b` (extractor.py: **cơ chế thử lại 503/429 chưa từng chạy**; food.py; slang.py; refine.py).
- **Nhánh regex:** file mới `input_understanding/slang.py` (`normalize_slang`, `fallback_emotion`); `search_modifiers.py`: "cây số / cây xăng" không phải vị cay; `parse_radius` trả None khi ≤ 0; nhận q5 chặt hơn ("quận 50" không phải q5).
- **Dịch dự phòng (`translation.py`):** bỏ `googletrans` (xung đột phiên bản httpx), dùng Google Cloud Translation nếu có `GOOGLE_TRANSLATE_API_KEY`, không thì MyMemory miễn phí.

### 3.2 Tìm theo món: khớp theo nguyên từ, tôn trọng dấu
- File mới **`services/dish_match.py`** và **`src/lib/dish-match.ts`** (cùng luật; đã so 957 cặp, 0 khác biệt):
  1. so **nguyên từ**; 2. cả hai có dấu thì so có dấu, không thì so không dấu;
  3. **món ghép** khoá từ ngắn: bánh mì, bột mì, bò bía, ga tô, phô mai, bánh canh, bánh căn, sữa chua, cà phê, cà ri, bánh bò, mì căn.
- Áp dụng ở: `services/ranking.py` (`hard_filter`: thực đơn + quán chưa có thực đơn), `app.py` `/places?food=` (tên quán, loại, thực đơn), `src/lib/chat-search.ts`, `src/App.tsx`.
- Đánh đổi: muốn bò bía phải gõ đủ "bò bía". `required_dish` = "chay"/"mặn" vẫn bị bỏ qua có chủ đích (đi qua `preference`).

### 3.3 Khoảng cách = quãng ĐI BỘ thật
- File mới **`services/walking.py`**: OSRM table (profile foot, FOSSGIS), 1 request cho cả danh sách; xuất phát từ **cổng trường gần nhất** (cổng lấy từ OSM) hoặc GPS; cộng đoạn snap; đi qua cổng hẻm nếu có; cache vào bảng `place_walk_distance`; OSRM lỗi → chim bay, đánh dấu `kind="straight"`.
- API mới: `GET /campuses` (danh sách cổng), `POST /distances`. `/places` và `/api/heana/search` (`routers/heana.py`, `search_service.py`, `ranking.py`) dùng quãng đi bộ để lọc bán kính và xếp hạng.
- Chỉ đường (`routers/heana.py`, `models/schemas.py`): trả `start_label`, `start_lat/lng`, `total_distance_m`, `distance_kind`; dùng server OSRM foot (server cũ chỉ có profile ô tô).
- Frontend: file mới `src/lib/walking.ts`; `campuses.ts` (danh sách cổng), `routing.ts` (cộng đoạn snap cho khớp danh sách), `ChatHome.tsx`, `PlacePage.tsx`, `AlleyDirections.tsx`, `App.tsx` hiển thị "≈" khi là chim bay; thử lại 3 lần khi OSRM lỗi.

### 3.4 Đóng góp quán: định vị chính xác hơn
- `app.py`: geocode theo thứ tự Google (nếu có key) → Nominatim, chấm điểm theo độ chính xác (số nhà > đường > khu vực), loại kết quả cách trường > 3 km; `POST /geocode` (xem trước); địa chỉ chỉ chính xác tới đường thì trả `422 needs_pin` để người dùng ghim.
- Frontend: component mới **`src/components/LocationPicker.tsx`** (ghim đúng cửa quán trên bản đồ), `api.ts` (`ApiError`, `geocodePreview`).

### 3.5 Kiểm duyệt review
- `classify_review_moderation`: thêm danh sách từ tục luôn chặn, cụm từ, dạng che (`đ*`, `f*ck`…), từ chỉ tục khi viết có dấu ("ngu", "cút"); model mặc định `gemini-3.5-flash-lite`.

### 3.6 Dữ liệu: 137 quán thật trong hẻm (≤ 75.000đ)
- `test_data/osm_alley_places.json`: 70 quán OSM đã đối chiếu khớp Google Maps (tên khớp, cách ≤ 150 m).
- `test_data/google_alley_places.json`: 67 quán lấy từ Google Maps, địa chỉ có số hẻm ("331/10 …") hoặc "Hẻm …".
- **Thật:** tên, toạ độ, địa chỉ, giờ mở cửa. **Giả lập:** thực đơn + giá (≤ 75k), rating 0. Danh sách quán giả lập: `test_data/MENU_GIA_LAP.md`.
- `test_data/sync_places.py`: **cập nhật tại chỗ, không bao giờ xoá quán**, giữ nguyên ID; thực đơn thật nhập vào `test_data/real_menus.json`; món sai chỉ bị ẩn (`is_available=0`).
- `classify.py`, `refine.py`, `ovp.py`: pipeline lọc quán từ OSM (giữ lại để tái lập).

### 3.7 Init từ đầu: mọi thứ nằm trong repo
- **`SETUP_TU_DAU.md`**: hướng dẫn cài từ đầu (XAMPP là cách chính, Docker tuỳ chọn), link từ `README.md`.
- **`database/hcmus_an_gi_full.sql`**: toàn bộ DB (cấu trúc + 142 quán, 396 món, cache quãng đi bộ, `place_sources`), giữ nguyên ID.
  Đã chuẩn hoá để import được vào cả MySQL 8 lẫn MariaDB (XAMPP); đã thử import vào DB trống: khớp 100%.
- **`database/export_db.py`**: xuất lại DB (XAMPP hoặc `--docker`) sau khi sửa dữ liệu, để commit cho team.
- **`docker-compose.yml`**: MySQL 8.4 tự nạp dump ở lần chạy đầu (đã thử ở cổng 3307).
- **`backend-python/scripts/make_dev_service_account.py`**: tạo `serviceAccount.json` giả để backend khởi động được khi chưa có file Firebase thật.
- **`backend-python/test_data/README.md`** + **`raw/`** (ảnh chụp dữ liệu OSM nén + kết quả Google Maps, ~1,5 MB) +
  `build_google_places.py`: tái lập được 2 file quán; đã kiểm: ra đúng 100 quán OSM ban đầu và đúng y `google_alley_places.json`.

### 3.8 Ghi chú
- `backend-python/NOTES_GEMINI_VA_TEST.md`: ghi chú chi tiết luồng Gemini/regex, các lỗi đã sửa, bộ test, bộ dữ liệu.

### 3.9 Cấu hình / phụ thuộc
- `requirements.txt` **viết lại**: bản cũ là `pip freeze` dạng UTF-16 có phiên bản xung đột (httpx, idna) nên không cài được; nay là UTF-8, chỉ gói cần thiết, bỏ `googletrans`.
- `.env.example`: thêm `GOOGLE_TRANSLATE_API_KEY` (tuỳ chọn), `OSRM_FOOT_URL` (tuỳ chọn); `GEMINI_MODEL=gemini-3.5-flash-lite`.

---

## 4. Database

| Thay đổi | Cách áp dụng |
|---|---|
| Bảng mới `place_walk_distance` (cache quãng đi bộ) | có trong `heana_schema.sql`; backend tự tạo nếu thiếu |
| Bảng mới `place_sources` (nguồn của quán: `source_ref`, `source`, `synthetic_menu`, `real_menu_at`) | `sync_places.py` tự tạo |
| +137 quán, 396 món | **import `database/hcmus_an_gi_full.sql`** (máy mới), hoặc chạy `test_data/sync_places.py` (an toàn khi chạy lại) |
| Bảng `place_sources` thêm vào `heana_schema.sql` | cho ai init chỉ bằng schema |

Không đổi cấu trúc bảng cũ nào.

---

## 5. Danh sách file

**Sửa (25):**
```
backend-python/.env.example                    backend-python/routers/heana.py
backend-python/app.py              ⚠ xung đột  backend-python/services/ranking.py
backend-python/input_understanding/extractor.py backend-python/services/search_service.py
backend-python/input_understanding/food.py     backend-python/tests/test_chat_endpoint.py
backend-python/input_understanding/schemas.py  backend-python/tests/test_food.py
backend-python/input_understanding/search_modifiers.py
backend-python/input_understanding/translation.py
backend-python/models/schemas.py               backend-python/requirements.txt
heana_schema.sql   (+ place_walk_distance, place_sources)   package-lock.json   (chỉ do npm install, nên bỏ)
src/App.tsx                                    src/lib/alleyApi.ts
src/components/AlleyDirections.tsx             src/lib/api.ts
src/components/ChatHome.tsx                    src/lib/campuses.ts
src/components/PlacePage.tsx                   src/lib/chat-search.ts
                                               src/lib/routing.ts
```

**Mới:**
```
backend-python/NOTES_GEMINI_VA_TEST.md
backend-python/input_understanding/slang.py
backend-python/services/dish_match.py
backend-python/services/walking.py
backend-python/test_data/  (sync_places.py, check_dataset.py, *_alley_places.json, real_menus.json,
                            MENU_GIA_LAP.md, classify.py, refine.py, ovp.py)
backend-python/tests/conftest.py, test_chat_edge.py, test_chat_gemini_live.py, test_chat_gemini_path.py,
                     test_dish_search.py, test_moderation_walking.py, test_slang_edge.py
src/components/LocationPicker.tsx
src/lib/dish-match.ts
src/lib/walking.ts
CHANGES_LOCAL.md  (file này)
SETUP_TU_DAU.md
docker-compose.yml
database/hcmus_an_gi_full.sql, database/export_db.py
backend-python/scripts/make_dev_service_account.py
backend-python/test_data/README.md, build_google_places.py, raw/ (food_*.json.gz, roads_*.json.gz, google_maps_results.json, selected.json)
```

---

## 6. Lưu ý khi tạo PR

1. **Gộp tay `app.py`** với #87 (personalization) trước khi mở PR.
2. **Không commit:** `backend-python/.env`, `serviceAccount.json`, `test_data/__pycache__/`. Nên bỏ thay đổi `package-lock.json` (chỉ đổi `devOptional` → `dev` do npm local).
3. Nên tách PR cho dễ review: (a) Gemini + regex + test chat; (b) dish match; (c) quãng đi bộ; (d) định vị đóng góp + kiểm duyệt; (e) bộ dữ liệu + `sync_places.py`.
4. **Giới hạn đã biết:** nhánh regex (khi Gemini lỗi) chưa chia ngân sách theo số người; thực đơn 137 quán còn giả lập.

---

## 7. Đợt sửa 11/12/2026: test kiểu người dùng thật (dị ứng, câu lạc đề)

Kết quả: **1282 passed** (`pytest -m "not gemini"`, chạy trên Windows), **Gemini thật 72/72** (`-m gemini`), `tsc --noEmit` sạch. Test mới: `tests/test_user_like_inputs.py` (136 ca),
`tests/test_fuzz_chat.py` (~620 câu ghép tự động, seed cố định; `FUZZ_SEED=… FUZZ_N=…` để quét thêm).

| Lỗi | Sửa (file) |
|---|---|
| "thịt gà xé", "thịt bò xào", "chả cua" bị quy thành thịt heo → người dị ứng gà/bò/cua vẫn thấy món | `ingredient_groups()`: khớp nguyên từ, từ khoá dài thắng trước, tôn trọng dấu (`services/ingredient_names.py`, `services/ranking.py`) |
| "Dị ứng hải sản" không chặn tôm, cua, mực, nghêu, ốc | Nhóm `ALLERGEN_GROUP_MEMBERS` (cá để riêng, không chặn mọi món có nước mắm); frontend đồng bộ |
| Dị ứng "cá" chặn "Cà Phê…", "Cơm Tấm Ca Dao"; "nấm" chặn "nam vang"; "đậu nành" chặn "cháo" | So có dấu khi văn bản có dấu (backend `is_core_cuisine_allergic`, frontend `textHasAllergen`) |
| "không dị ứng gì cả" → dị ứng "cả"; "hết dị ứng rồi" → "rồi"; "không ăn cay được" → dị ứng "cay được" + sở thích **cay** | `_extract_allergies_fallback`: bắt phủ định, bỏ từ đệm, "không ăn cay" = `khong_cay` (`extractor.py`, `search_modifiers.py`, `food.py`) |
| "dị ứng tôm, mực, cá" chỉ ra tôm; "di ung tom" không ra gì | Nhận danh sách có dấu phẩy, nhận câu không dấu |
| Không rút lại được dị ứng | `extract_allergy_removals()` ("bỏ dị ứng tôm", "hết dị ứng", "không dị ứng gì") cho cả 2 nhánh; frontend lấy danh sách từ server |
| Nhánh regex: "hello", "bạn là ai", "mua iphone"… thành tên món; "bạn tên gì" sau khi đủ thông tin thì tìm món "bạn tên gì" | `looks_like_food()` + trả lời lạc đề khi câu không chứa gì để tìm (`food.py`, `app.py`) |
| Tên món dính chữ thừa ("bánh xèo hong", "phở 1 triệu", "cơm gà 40-50k", "trà sữa Làng Đại học", "com tam 50 ngàn" → "com") | Thêm ranh giới trong `_BOUNDARY` |
| "11h đêm" = 11:00; "từ 50k đến 30k" mất ngân sách; "cái thứ 2" không chọn được; "1 xị nửa cây số" = 150k | `search_modifiers.py`, `normalizer.py`, `slang.py` |
| Tin nhắn không giới hạn độ dài; ngân sách/bán kính âm hoặc 10²³đ được nhận | `/chat` cắt 1000 ký tự, bỏ số vô lý (`app.py`) |
| Kiểm duyệt: "trứng cút" bị chặn, "cút" một mình lọt; "d e o", "c*t", "inbox zalo 0909xxxx" lọt | `classify_review_moderation` (`app.py`) |
| Nhánh dự phòng gửi câu tiếng Việt có "á", "è", "ô"… đi dịch như tiếng Anh ("tránh mè nha" → "tránh mẹ nha") | Nhận dấu bằng NFD thay cho khoảng `[ạ-ỹ]` (`translation.py`) |

Chạy lại nhanh trên Windows: bấm đúp `backend-python/run_tests_gemini.bat` (Gemini thật, ~13 phút) hoặc `run_tests_offline.bat`; kết quả ghi vào `test_results_*.txt`.

---

## 8. Đợt sửa 11/12/2026: "Bổ sung menu" sửa / xóa được món đang có

Trước đây nút "Bổ sung menu" ở trang quán chỉ thêm món mới (hoặc cập nhật giá khi trùng tên). Giờ form tải menu hiện tại lên, người dùng sửa **tên / giá / thành phần** hoặc bấm **Xóa** từng món, rồi gửi chung với món mới.

| Phần | Thay đổi |
|---|---|
| `POST /places/{id}/menu` (`app.py`) | `dishes[].id` = sửa món đó (đổi tên bị chặn nếu trùng món khác, 409); `delete_ids` = ẩn món (`is_available=0`, không xoá thật); trả thêm `deleted`. Khoảng giá quán chỉ tính món còn bán |
| Admin hoàn tác (`/admin/menu-changes/{id}/revert`) | Trả lại tên cũ, hiện lại món bị xóa. Log công khai khi duyệt có thêm "Đổi tên: …", "Bỏ N món: …" |
| DB | Không đổi schema: món bị xóa lưu trong `menu_changes.updated_items` với `deleted: true`, đổi tên có `old_name` |
| Frontend | `AddMenuPanel.tsx` (danh sách món đang có, ô tìm khi > 8 món, đánh dấu "đã sửa"/"sẽ xóa"), `AdminPage.tsx` (hiện món xóa/đổi tên), `api.ts`, `contribute-ui.css` |
| Test | `tests/test_contribution.py`: `test_edit_and_delete_existing_dish`, `test_edit_delete_rejects_foreign_or_empty` — 29/29 pass; `tsc --noEmit` sạch |

---

## Bổ sung 11/12/2026 — Khoảng giá chỉ tính món chính

- **DB** (tự thêm lúc backend khởi động): `dishes.dish_role` (`main|side|drink|topping`), `dishes.role_source` (`user|ai|rule`), `places.extra_price_min/extra_price_max`.
- **`services/dish_roles.py`** (mới): luật từ khóa `guess_role`, `split_price_ranges`, `recompute_place_prices`, Gemini phân loại cả menu 1 lần gọi (`classify_place_ai`), chạy nền `classify_place_background` và backfill lúc khởi động (`backfill_loop`, dùng chung bộ giới hạn quota `ingredient_quota`).
- **`menu_scan.py`**: prompt yêu cầu thêm `role` cho từng món; thiếu thì đoán theo luật.
- **`app.py`**: `price_min/price_max` = min/max **món chính**; món phụ / nước / topping vào `extra_price_*`. Áp dụng cho thêm quán, bổ sung menu, admin duyệt/hoàn tác menu. `DishIn.role`; menu trả về `role` + `category` = nhãn vai trò, sắp món chính lên đầu. Danh sách quán + quán đã lưu trả thêm `extra_price_*`.
- **`services/ranking.py`**: lọc theo ngân sách khi không hỏi món cụ thể chỉ xét món chính (ly trà đá 3k không làm quán cơm "vừa túi tiền").
- **Frontend**: ô "Loại" (Món chính / Món phụ / Nước uống / Topping) trong `MenuEditor`; `PlaceDetail` + panel thông tin quán hiện "Món phụ / nước" riêng.
- Bản sao file trước khi sửa: `_backup_mon_chinh/`.

---

## Bổ sung 11/12/2026 — Admin đổi tên quán

- **Backend** `PATCH /admin/places/{id}/name` (`app.py`, chỉ admin): gộp khoảng trắng, 2–180 ký tự; ghi lịch sử công khai `place_updates` ("Tên quán: cũ → mới", nguồn "Admin cập nhật"); xoá cache review Google của quán. Trùng tên với quán khác cùng cơ sở thì vẫn cho đổi nhưng trả `warning`. Không đổi schema.
- **Frontend**: `PlacePage.tsx` thêm `PlaceTitle` — admin thấy nút ✏️ cạnh tên quán, sửa tại chỗ (Enter lưu, Esc hủy); `api.ts` thêm `renamePlaceAdmin`; `App.tsx` cập nhật tên trong danh sách ngay (`onNameChange`); CSS trong `chat-ui.css`.
- Bản sao file trước khi sửa: `_backup_doi_ten_quan/`.
