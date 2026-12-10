"""Bước 2: phân loại quán OSM (trong hẻm? đắt?) từ ảnh chụp dữ liệu thô raw/food_*.json.gz + raw/roads_*.json.gz.
Ra raw/classified.json. Xem test_data/README.md."""
import gzip, json, math, re, sys
from pathlib import Path
RAW = Path(__file__).resolve().parent / "raw"
def load(name):
    f = RAW / name
    return json.load(gzip.open(f, "rt", encoding="utf-8") if f.suffix == ".gz" else open(f, encoding="utf-8"))
CAMPUS = {"q5": (10.762831, 106.682499, 2500), "lang": (10.875324, 106.798900, 4000)}
ALLEY_HW = {"service", "footway", "path", "living_street", "pedestrian", "steps", "track"}
MAIN_HW = {"primary", "secondary", "tertiary", "trunk", "primary_link", "secondary_link", "tertiary_link", "unclassified", "residential"}
PRICEY = re.compile(r"nhà hàng|restaurant|buffet|steak|bbq|nướng hàn|gogi|manwah|haidilao|sumo|king bbq|pizza 4|starbucks|hotel|khách sạn|sushi|beer|bia|pub|bar\b|lounge|wine|kichi|hutong|dookki|ashima|lẩu nấm", re.I)
PRICEY_CUISINE = {"steak_house", "sushi", "french", "italian", "buffet", "barbecue", "seafood", "fine_dining", "wine", "bar"}
def hav(a, b, c, d):
    R = 6371000; p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(x))
def seg_proj(lat, lng, a, b):
    kx = math.cos(math.radians(lat)) * 111320; ky = 110540
    ax, ay = (a["lon"] - lng) * kx, (a["lat"] - lat) * ky
    bx, by = (b["lon"] - lng) * kx, (b["lat"] - lat) * ky
    dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, -(ax * dx + ay * dy) / L))
    px, py = ax + t * dx, ay + t * dy
    return math.hypot(px, py), (lat + py / ky, lng + px / kx)
def nearest(lat, lng, ways):
    best = (1e9, None, None)
    for w in ways:
        g = w.get("geometry") or []
        for a, b in zip(g, g[1:]):
            d, pt = seg_proj(lat, lng, a, b)
            if d < best[0]: best = (d, w, pt)
    return best
out = []
for camp, (clat, clng, rad) in CAMPUS.items():
    food = load(f"food_{camp}.json.gz")["elements"]
    roads = [w for w in load(f"roads_{camp}.json.gz")["elements"] if w.get("geometry")]
    for w in roads:
        t = w["tags"]; nm = t.get("name", "")
        w["_alley"] = t["highway"] in ALLEY_HW or re.match(r"(hẻm|hem|ngõ|ngách|kiệt)\b", nm, re.I) is not None or (t["highway"] == "residential" and not nm)
    alley_roads = [w for w in roads if w["_alley"]]
    main_roads = [w for w in roads if not w["_alley"] and w["tags"]["highway"] in MAIN_HW]
    for e in food:
        t = e.get("tags", {}); c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        lat, lng = c["lat"], c["lon"]; name = t["name"].strip()
        if hav(clat, clng, lat, lng) > rad: continue
        hn, st = t.get("addr:housenumber", ""), t.get("addr:street", "")
        da, wa, _ = nearest(lat, lng, alley_roads)
        dm, wm, entry = nearest(lat, lng, main_roads)
        reasons = []
        if "/" in hn: reasons.append(f"số nhà {hn}")
        if re.match(r"(hẻm|hem|ngõ|kiệt)\b", st, re.I): reasons.append(f"đường {st}")
        if wa is not None and da <= 25 and dm >= 25 and da < dm: reasons.append(f"sát hẻm ({wa['tags']['highway']}, {da:.0f} m), cách đường lớn {dm:.0f} m")
        cuis = t.get("cuisine", "")
        pricey = bool(PRICEY.search(name)) or any(x in PRICEY_CUISINE for x in cuis.split(";"))
        out.append({"osm": f"{e['type']}/{e['id']}", "campus": camp, "name": name, "lat": lat, "lng": lng,
                    "amenity": t.get("amenity") or t.get("shop"), "cuisine": cuis, "hn": hn, "street": st,
                    "opening_hours": t.get("opening_hours", ""), "alley": bool(reasons), "reasons": reasons,
                    "pricey": pricey, "main_road": (wm or {}).get("tags", {}).get("name", ""), "entry": entry, "d_main": round(dm),
                    "brand": t.get("brand", "")})
json.dump(out, open(RAW / "classified.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
for camp in CAMPUS:
    rows = [r for r in out if r["campus"] == camp]
    ok = [r for r in rows if r["alley"] and not r["pricey"]]
    print(camp, "in radius", len(rows), "alley", sum(r["alley"] for r in rows), "alley&cheap", len(ok))
