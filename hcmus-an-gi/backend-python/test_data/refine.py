"""Bước 3: lọc chặt (bỏ chuỗi, lẩu/nướng, phố Tây, căng tin, trùng...). raw/classified.json -> raw/selected.json."""
import json, re, collections
from pathlib import Path
RAW = Path(__file__).resolve().parent / "raw"
rows = json.load(open(RAW / "classified.json", encoding="utf-8"))
TOURIST = re.compile(r"bùi viện|bui vien|đề thám|de tham|phạm ngũ lão|pham ngu lao|đỗ quang đẩu", re.I)
FOREIGN = {"indian", "mexican", "western", "international", "american", "mediterranean", "middle_eastern",
           "spanish", "german", "greek", "turkish", "burger", "pizza", "steak_house", "french", "italian"}
CAMPUS_INSIDE = re.compile(r"^(nhà ăn|nha an|canteen|căn tin|can tin)\b|\b(ktx|kí túc|ký túc|dormitory)\b|\b[a-h]{1,2}\d{1,2}\b", re.I)
CHAIN = re.compile(r"kfc|lotteria|jollibee|mcdonald|burger king|popeyes|highlands|phúc long|phuc long|starbucks|the coffee house|katinat|gong ?cha|ding tea|tocotoco|koi th|circle k|ministop|family ?mart|7-eleven|texas chicken|domino|pizza hut|trung nguyên|cộng cà phê|cong caphe|passio|bobapop|royaltea|mixue", re.I)
PRICEY2 = re.compile(r"lẩu|lau\b|phòng trà|bít tết|beefsteak|steak|nướng|hải sản|club|câu lạc bộ", re.I)
sel, drop = [], collections.Counter()
for r in rows:
    if not r["alley"] or r["pricey"]: drop["không hẻm/đắt"] += 1; continue
    strong = any(x.startswith(("số nhà", "đường")) for x in r["reasons"])
    road_ok = any(re.search(r"\((service|residential|living_street|track)", x) for x in r["reasons"])
    if not (strong or road_ok): drop["chỉ sát lối đi bộ nội khu"] += 1; continue
    if not strong and r["d_main"] < 40: drop["bằng chứng yếu (<40 m tới đường lớn)"] += 1; continue
    if CHAIN.search(r["name"] + " " + r["brand"]): drop["chuỗi (thường ở mặt tiền/TTTM)"] += 1; continue
    if PRICEY2.search(r["name"]) or "hot_pot" in r["cuisine"]: drop["lẩu/phòng trà/bít tết (>75k)"] += 1; continue
    if TOURIST.search(r["street"] + " " + r["main_road"] + " " + " ".join(r["reasons"])): drop["phố Tây (giá du lịch)"] += 1; continue
    if any(c in FOREIGN for c in r["cuisine"].split(";")): drop["ẩm thực ngoại (thường >75k)"] += 1; continue
    if CAMPUS_INSIDE.search(r["name"]): drop["căng tin trong KTX/trường"] += 1; continue
    if re.fullmatch(r"(bếp|phòng khách|quán|cafe|coffee|nhà chế biến.*|kitchen)", r["name"].strip(), re.I):
        drop["tên chung chung / không phải quán"] += 1; continue
    key = re.sub(r"\W+", "", r["name"].lower())
    if any(re.sub(r"\W+", "", s2["name"].lower()) == key and abs(s2["lat"] - r["lat"]) < 0.002 and abs(s2["lng"] - r["lng"]) < 0.002 for s2 in sel):
        drop["trùng"] += 1; continue
    sel.append(r)
json.dump(sel, open(RAW / "selected.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(drop); print(collections.Counter(r["campus"] for r in sel), len(sel))
import math
for r in sel[::5]: print(" ", r["campus"], "|", r["name"], "|", r["cuisine"], "|", "; ".join(r["reasons"])[:55])
