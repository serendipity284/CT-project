"""Bước 5: raw/google_maps_results.json -> google_alley_places.json (định dạng sync_places.py đọc).

    python test_data/build_google_places.py

raw/google_maps_results.json: kết quả tìm kiếm Google Maps theo món quanh từng cơ sở (đã lọc: địa chỉ có số hẻm
"331/10 ..." hoặc "Hẻm ...", bỏ chuỗi / lẩu / nướng / quán giá > 100k / quá xa). Mỗi dòng:
[tên, lat, lng, rating, số review, loại quán trên Google, địa chỉ, campus]
source_ref = "gmaps:" + md5(tên@lat 4 số lẻ)[:10] -> cố định, sync_places.py nhận ra quán cũ và giữ nguyên ID.
"""
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
AMENITY = {"Quán cà phê": "cafe", "Tiệm bánh": "bakery", "Trà trân châu": "tea", "Cửa hàng sandwich": "fast_food"}

raw = json.load(open(HERE / "raw" / "google_maps_results.json", encoding="utf-8"))
out = []
for name, lat, lng, rating, reviews, category, addr, campus in raw:
    m = re.match(r"^(\d+[A-Za-z]?(?:/\d+[A-Za-z]?)+)\s+(.*)$", addr)
    hn, street = (m[1], m[2]) if m else ("", addr)
    out.append({"osm": "gmaps:" + hashlib.md5(f"{name}@{lat:.4f}".encode()).hexdigest()[:10],
                "source": "google_maps", "campus": campus, "name": name, "lat": lat, "lng": lng,
                "amenity": AMENITY.get(category, "restaurant"), "cuisine": "", "gmaps_category": category,
                "gmaps_rating": rating, "gmaps_reviews": reviews, "address_raw": addr, "hn": hn, "street": street,
                "opening_hours": "", "alley": True,
                "reasons": [f"địa chỉ Google Maps có số nhà hẻm/‘Hẻm’: {addr}"],
                "main_road": "", "d_main": 999, "gmaps_verified": True})
json.dump(out, open(HERE / "google_alley_places.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{len(out)} quán -> google_alley_places.json")
