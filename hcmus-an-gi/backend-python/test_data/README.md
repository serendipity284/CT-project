# Dữ liệu quán thật trong hẻm (137 quán, giá ≤ 75.000đ)

Thư mục này chứa **nguồn** của 137 quán quanh 2 cơ sở và toàn bộ script để tái lập.
Bản đã nạp sẵn vào MySQL nằm ở `../../database/hcmus_an_gi_full.sql` (người mới chỉ cần import file đó, xem `SETUP_TU_DAU.md`).

## File

| File | Là gì |
|---|---|
| `osm_alley_places.json` | 70 quán từ OpenStreetMap, đã đối chiếu khớp trên Google Maps (`gmaps_verified=true`) |
| `google_alley_places.json` | 67 quán lấy từ kết quả tìm kiếm Google Maps |
| `real_menus.json` | **thực đơn thật** do nhóm nhập (đang trống) |
| `MENU_GIA_LAP.md` | danh sách quán còn thực đơn giả lập (tự sinh, đừng sửa tay) |
| `sync_places.py` | nạp / cập nhật quán vào MySQL, **không bao giờ xoá**, giữ nguyên ID |
| `check_dataset.py` | kiểm tra semantic + chức năng của API trên bộ dữ liệu này |
| `raw/` | ảnh chụp dữ liệu thô lúc thu thập (10/12/2026) để tái lập mà không cần tải lại |
| `ovp.py`, `classify.py`, `refine.py`, `build_google_places.py` | pipeline tạo 2 file JSON ở trên |

## Dùng hằng ngày

```bat
cd backend-python
python test_data\sync_places.py          :: nạp/cập nhật 137 quán (chạy lại bao nhiêu lần cũng được)
python test_data\check_dataset.py        :: cần backend đang chạy; thêm --gemini để thử chat thật
python ..\database\export_db.py          :: xuất DB ra database/hcmus_an_gi_full.sql để commit cho team
```

**Thật:** tên quán, toạ độ, địa chỉ, giờ mở cửa (nếu OSM có), rating/review Google (lưu trong JSON, chưa đưa vào DB).
**Giả lập:** thực đơn + giá (mỗi món ≤ 75k, suy từ tên/loại quán), rating trong DB = 0.

## Pipeline (cách 137 quán được chọn)

### A. 70 quán từ OpenStreetMap

1. **Tải dữ liệu OSM** (`ovp.py`, Overpass API). Tâm: Q5 `10.762831,106.682499` bán kính 2500 m; Làng ĐH `10.875324,106.798900` bán kính 4000 m.
   ```
   python ovp.py "[out:json][timeout:180];(nwr[amenity~\"^(restaurant|fast_food|cafe|food_court|ice_cream)$\"][name](around:2500,10.762831,106.682499);nwr[shop~\"^(bakery|beverages|tea)$\"][name](around:2500,10.762831,106.682499););out center tags;" raw/food_q5.json
   python ovp.py "[out:json][timeout:300];way[highway](around:2700,10.762831,106.682499);out tags geom;" raw/roads_q5.json
   ```
   (Làng ĐH: thay toạ độ, bán kính 4000 / 4200, file `_lang`.) Ảnh chụp đã có sẵn trong `raw/*.json.gz`; tải lại thì gzip rồi thay vào.
2. **Phân loại** `python classify.py` → `raw/classified.json`. Một quán được coi là **trong hẻm** khi:
   số nhà có "/" (vd `12/3`), hoặc tên đường bắt đầu bằng Hẻm/Ngõ/Kiệt, hoặc nằm ≤ 25 m từ đường hẻm (service/residential/living_street…) và xa đường lớn hơn.
3. **Lọc chặt** `python refine.py` → `raw/selected.json`: bỏ quán chỉ sát lối đi nội khu, bằng chứng yếu (< 40 m tới đường lớn),
   chuỗi (KFC, Highlands, Phúc Long…), lẩu/nướng/bít tết, phố Tây, ẩm thực ngoại đắt, căng tin KTX, tên chung chung, trùng.
4. **Đối chiếu Google Maps** (làm tay qua trình duyệt): tìm từng quán trên Google Maps, giữ quán **tên khớp và cách ≤ 150 m**
   → `gmaps_verified=true`. 30 quán không khớp đã bỏ hẳn. Kết quả: `osm_alley_places.json`.

### B. 67 quán từ Google Maps

5. **Tìm trên Google Maps** (làm tay qua trình duyệt) theo món quanh từng cơ sở: cơm tấm, bún bò, phở, hủ tiếu, bánh mì, cơm chay,
   cơm gà, bún riêu, bánh canh, cơm bình dân, bún thịt nướng, quán ăn sinh viên, xôi, chè, mì cay, trà sữa, bánh xèo…
   Giữ quán có **địa chỉ số hẻm** (`331/10 …`) hoặc "Hẻm …", trong bán kính (Q5 2,5 km, Làng ĐH 4 km); bỏ chuỗi, lẩu/nướng,
   quán có mức giá Google > 100k, quán trùng với 70 quán OSM, địa chỉ mơ hồ (vd "Đường 10/14" là tên đường, không phải hẻm).
   Kết quả: `raw/google_maps_results.json`.
6. `python build_google_places.py` → `google_alley_places.json`.

### C. Vào database

7. `python sync_places.py` → MySQL (bảng `places`, `dishes`, `place_sources`), sinh lại `MENU_GIA_LAP.md`.
8. `python ..\..\database\export_db.py` → `database/hcmus_an_gi_full.sql`.
