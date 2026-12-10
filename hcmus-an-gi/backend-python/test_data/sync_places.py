"""Đồng bộ quán ăn TRONG HẺM có thật (OpenStreetMap + Google Maps) vào MySQL. KHÔNG BAO GIỜ XOÁ QUÁN.

    PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py

Chạy bao nhiêu lần cũng được ("cập nhật tại chỗ"):
  - Quán chưa có trong DB  -> thêm mới.
  - Quán đã có             -> GIỮ NGUYÊN ID (review / lượt lưu / lịch sử không ảnh hưởng), chỉ cập nhật
                              tên, địa chỉ, toạ độ, giờ mở cửa theo file JSON.
  - Mỗi quán được nhận diện bằng mã nguồn cố định (bảng place_sources.source_ref):
      OSM: "node/123" / "way/456"      Google Maps: "gmaps:<10 ký tự>"

Nguồn dữ liệu:
  osm_alley_places.json     70 quán OSM đã đối chiếu khớp trên Google Maps (tên khớp, cách ≤ 150 m)
  google_alley_places.json  67 quán lấy từ kết quả tìm kiếm Google Maps, địa chỉ có số hẻm ("331/10 ...") hoặc "Hẻm ..."
  real_menus.json           THỰC ĐƠN THẬT do nhóm nhập (xem MENU_GIA_LAP.md)

Thực đơn:
  - Quán có trong real_menus.json -> dùng thực đơn thật, đánh dấu synthetic_menu=0, không bao giờ bị giả lập đè lại.
  - Quán chưa có thực đơn thật     -> thực đơn GIẢ LẬP suy từ tên quán (giá ≤ 75.000đ), synthetic_menu=1.
  - Quán giả lập mà có món lạ (không thuộc bộ món giả lập, vd thêm qua app) -> coi là đã có thực đơn thật,
    tự chuyển synthetic_menu=0 và không đụng vào nữa.
  - Món không còn đúng không bị xoá, chỉ ẩn (is_available=0).
Sau mỗi lần chạy, MENU_GIA_LAP.md được viết lại: danh sách quán còn thực đơn giả lập.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app import get_conn  # noqa: E402

MAX_PRICE = 75000
NOTE = HERE / "MENU_GIA_LAP.md"
REAL = HERE / "real_menus.json"

# (regex trên tên quán không dấu, nhãn cuisine, [(món, giá, nguyên liệu)])
MENUS: list[tuple[str, str, list[tuple[str, int, list[str]]]]] = [
    (r"\bchay\b|vegan|bodhi|an nhien", "Chay", [
        ("Cơm chay thập cẩm", 30000, ["cơm", "đậu hũ", "nấm", "rau"]),
        ("Bún chay", 30000, ["bún", "đậu hũ", "nấm"]),
        ("Mì xào chay", 35000, ["mì", "nấm", "rau", "đậu hũ"])]),
    (r"\bpho\b", "Phở", [
        ("Phở bò tái", 45000, ["bánh phở", "thịt bò", "hành"]),
        ("Phở bò viên", 40000, ["bánh phở", "bò viên", "hành"]),
        ("Phở gà", 40000, ["bánh phở", "thịt gà", "hành"])]),
    (r"bun bo", "Bún", [
        ("Bún bò Huế", 45000, ["bún", "thịt bò", "giò heo", "chả", "mắm ruốc"]),
        ("Bún bò giò heo", 50000, ["bún", "thịt bò", "giò heo"])]),
    (r"bun dau", "Bún", [
        ("Bún đậu mắm tôm", 45000, ["bún", "đậu hũ", "thịt heo", "mắm tôm"]),
        ("Bún đậu đầy đủ", 65000, ["bún", "đậu hũ", "thịt heo", "chả cốm", "mắm tôm"])]),
    (r"bun mam", "Bún", [("Bún mắm", 55000, ["bún", "mắm cá", "tôm", "mực", "thịt heo"])]),
    (r"bun ca|cha ca", "Bún", [("Bún cá", 40000, ["bún", "cá", "chả cá"]), ("Bún chả cá", 45000, ["bún", "chả cá"])]),
    (r"bun cha\b", "Bún", [("Bún chả Hà Nội", 45000, ["bún", "thịt heo", "chả", "rau sống"])]),
    (r"banh cuon", "Bánh cuốn", [("Bánh cuốn chả lụa", 30000, ["bột gạo", "thịt heo", "mộc nhĩ", "chả lụa"])]),
    (r"bun rieu", "Bún", [("Bún riêu cua", 40000, ["bún", "cua", "đậu hũ", "cà chua"])]),
    (r"hu tieu|hu tiu", "Hủ tiếu", [
        ("Hủ tiếu nam vang", 45000, ["hủ tiếu", "thịt heo", "tôm", "gan"]),
        ("Hủ tiếu sườn", 50000, ["hủ tiếu", "sườn heo"])]),
    (r"hoanh thanh|mi xao|(?<!banh )\bmi\b|ramen|udon", "Mì", [
        ("Mì hoành thánh", 40000, ["mì", "hoành thánh", "thịt heo", "tôm"]),
        ("Mì xào bò", 45000, ["mì", "thịt bò", "rau"]),
        ("Mì cay", 45000, ["mì", "ớt", "bò viên", "trứng"])]),
    (r"com tam", "Cơm", [
        ("Cơm tấm sườn", 40000, ["cơm", "sườn heo", "đồ chua"]),
        ("Cơm tấm sườn bì chả", 50000, ["cơm", "sườn heo", "bì", "chả", "trứng"])]),
    (r"com ga", "Cơm", [("Cơm gà xối mỡ", 40000, ["cơm", "thịt gà"]), ("Cơm gà luộc", 40000, ["cơm", "thịt gà"])]),
    (r"banh canh", "Bánh canh", [
        ("Bánh canh cua", 45000, ["bánh canh", "cua", "chả cua"]),
        ("Bánh canh ghẹ", 65000, ["bánh canh", "ghẹ"])]),
    (r"banh xeo", "Bánh xèo", [("Bánh xèo tôm thịt", 40000, ["bột gạo", "tôm", "thịt heo", "giá"])]),
    (r"banh mi", "Bánh mì", [
        ("Bánh mì thịt", 20000, ["bánh mì", "thịt heo", "pate"]),
        ("Bánh mì ốp la", 18000, ["bánh mì", "trứng"])]),
    (r"goi cuon", "Gỏi cuốn", [
        ("Gỏi cuốn tôm thịt", 25000, ["bánh tráng", "tôm", "thịt heo", "bún"]),
        ("Bò bía", 20000, ["bánh tráng", "lạp xưởng", "trứng", "củ sắn"])]),
    (r"bo ne", "Bò né", [("Bò né", 55000, ["thịt bò", "trứng", "pate", "bánh mì"])]),
    (r"\boc\b", "Ốc", [("Ốc len xào dừa", 55000, ["ốc", "nước cốt dừa"]), ("Ốc hương xào bơ", 70000, ["ốc", "bơ"])]),
    (r"chao", "Cháo", [("Cháo lòng", 30000, ["gạo", "lòng heo"]), ("Cháo gà", 30000, ["gạo", "thịt gà"])]),
    (r"\bxoi\b(?! mo\b)", "Xôi", [("Xôi gà", 25000, ["nếp", "thịt gà"]), ("Xôi mặn", 20000, ["nếp", "chả", "trứng cút"])]),
    (r"\bche\b", "Chè", [("Chè Thái", 25000, ["sầu riêng", "thạch", "nước cốt dừa"]), ("Chè đậu xanh", 15000, ["đậu xanh", "nước cốt dừa"])]),
    (r"\bkem\b|ice cream|gelato", "Kem", [("Kem dừa", 30000, ["kem", "dừa", "sữa"]), ("Kem chuối", 15000, ["kem", "chuối", "đậu phộng"])]),
    (r"tra sua|milk ?tea|boba|bubble|\btea\b|\btra\b", "Trà sữa", [
        ("Trà sữa trân châu", 30000, ["sữa", "trà", "trân châu"]),
        ("Trà đào cam sả", 35000, ["trà", "đào", "cam", "sả"])]),
    (r"banh(?! (?:mi|xeo|canh|cuon|can)\b)|bakery|cake", "Bánh ngọt", [
        ("Bánh bông lan trứng muối", 25000, ["bột mì", "trứng", "sữa"]), ("Bánh flan", 12000, ["trứng", "sữa"])]),
    (r"ga ran|chicken|fried", "Gà rán", [("Gà rán giòn", 39000, ["thịt gà", "bột chiên"]), ("Khoai tây chiên", 25000, ["khoai tây"])]),
]
CAFE = ("Cà phê", [
    ("Cà phê sữa đá", 25000, ["cà phê", "sữa đặc"]), ("Bạc xỉu", 29000, ["cà phê", "sữa"]),
    ("Trà đào cam sả", 39000, ["trà", "đào", "cam", "sả"]), ("Sinh tố bơ", 40000, ["bơ", "sữa"])])
RESTAURANT = ("Cơm", [
    ("Cơm sườn nướng", 40000, ["cơm", "sườn heo"]), ("Cơm gà kho gừng", 40000, ["cơm", "thịt gà", "gừng"]),
    ("Canh chua cá", 35000, ["cá", "cà chua", "thơm"]), ("Bún thịt nướng", 40000, ["bún", "thịt heo", "đậu phộng"])])
FAST = ("Ăn vặt", [("Gà rán giòn", 39000, ["thịt gà", "bột chiên"]), ("Xúc xích chiên", 20000, ["xúc xích"]),
                   ("Khoai tây chiên", 25000, ["khoai tây"])])
# Mọi tên món mà bộ giả lập có thể sinh ra -> món ngoài tập này là món thật (nhập tay / qua app)
SYNTH_NAMES = {n for _, _, items in MENUS for n, _, _ in items} | {n for _, items in (CAFE, RESTAURANT, FAST) for n, _, _ in items}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def jitter(key: str, price: int) -> int:
    """Giá lệch ±5k cố định theo quán (để các quán cùng loại không giống hệt nhau), tối đa 75k."""
    h = int(hashlib.md5(key.encode()).hexdigest(), 16)
    return min(MAX_PRICE, max(10000, price + ((h % 11) - 5) * 1000))


def menu_for(p: dict) -> tuple[str, list[tuple[str, int, list[str]]]]:
    name = fold(p["name"]) + " " + fold(p.get("cuisine", "").replace("_", " ").replace(";", " "))
    dishes, label = [], None
    for pattern, lab, items in MENUS:
        if re.search(pattern, name):
            label = label or lab
            dishes += [d for d in items if d[0] not in {x[0] for x in dishes}]
        if label == "Chay" or len(dishes) >= 4:  # quán chay: chỉ món chay
            break
    if not dishes:
        by_label = {lab: (lab, items) for _, lab, items in MENUS}
        label, dishes = {"cafe": CAFE, "fast_food": FAST, "ice_cream": by_label["Kem"],
                         "bakery": by_label["Bánh ngọt"], "beverages": by_label["Trà sữa"],
                         "tea": by_label["Trà sữa"]}.get(p["amenity"], RESTAURANT)
    return label, [(n, jitter(p["osm"] + n, pr), ing) for n, pr, ing in dishes]


def hours(p: dict):
    oh = p.get("opening_hours", "")
    m = re.fullmatch(r"(?:Mo-Su\s+)?(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})", oh.strip())
    if not m:
        return None, None, oh[:80] or None
    a, b = f"{int(m[1]):02d}:{m[2]}:00", f"{int(m[3]) % 24:02d}:{m[4]}:00"
    return a, b, f"{int(m[1])}:{m[2]}–{int(m[3])}:{m[4]}"


def address(p: dict) -> str:
    area = "TP.HCM" if p["campus"] == "q5" else "Thủ Đức / Dĩ An"
    if p["hn"] and p["street"]:
        return f"{p['hn']} {p['street']}, {area}"
    if p["street"]:
        return f"{p['street']}, {area}"
    if p["main_road"]:
        return f"Hẻm gần {p['main_road']}, {area}"
    return f"Trong hẻm, {area}"


def ensure_tables(cur):
    cur.execute("SHOW TABLES LIKE 'test_seed_places'")
    old = cur.fetchone()
    cur.execute("SHOW TABLES LIKE 'place_sources'")
    new = cur.fetchone()
    if old and not new:  # bảng đánh dấu cũ -> đổi tên, giữ nguyên dữ liệu
        cur.execute("RENAME TABLE test_seed_places TO place_sources")
        cur.execute("ALTER TABLE place_sources CHANGE osm_ref source_ref VARCHAR(40) NOT NULL, "
                    "ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'osm' AFTER source_ref, "
                    "ADD COLUMN real_menu_at TIMESTAMP NULL, ADD UNIQUE KEY uq_source_ref (source_ref)")
        cur.execute("UPDATE place_sources SET source='google_maps' WHERE source_ref LIKE 'gmaps:%'")
    elif not new:
        cur.execute("""CREATE TABLE place_sources (
            place_id INT PRIMARY KEY, source_ref VARCHAR(40) NOT NULL, source VARCHAR(20) NOT NULL DEFAULT 'osm',
            alley_reason VARCHAR(255) NOT NULL, synthetic_menu TINYINT(1) NOT NULL DEFAULT 1,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, real_menu_at TIMESTAMP NULL,
            UNIQUE KEY uq_source_ref (source_ref),
            CONSTRAINT fk_source_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""")


def load_real_menus() -> dict[str, list[dict]]:
    if not REAL.exists():
        REAL.write_text(json.dumps({
            "_huong_dan": "Thêm thực đơn thật vào 'menus', khoá = source_ref trong MENU_GIA_LAP.md. "
                          "Mỗi món: name, price (đồng), ingredients (danh sách, dùng cho lọc dị ứng/chay). "
                          "Rồi chạy: PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py",
            "vi_du": {"node/123456789": [{"name": "Bún bò Huế", "price": 40000,
                                          "ingredients": ["bún", "thịt bò", "giò heo", "mắm ruốc"]}]},
            "menus": {}}, ensure_ascii=False, indent=2), encoding="utf-8")
    return json.loads(REAL.read_text(encoding="utf-8")).get("menus", {})


def sync_dishes(cur, pid: int, wanted: list[tuple[str, int, list[str]]], real: bool) -> tuple[int, int]:
    """Cập nhật tại chỗ theo tên món: có rồi -> sửa giá/nguyên liệu, chưa có -> thêm, thừa -> ẩn (không xoá)."""
    cur.execute("SELECT id, name, price, ingredients, is_available FROM dishes WHERE place_id=%s", (pid,))
    have = {r[1]: r for r in cur.fetchall()}
    added = hidden = 0
    names = {n for n, _, _ in wanted}
    for n, price, ing in wanted:
        ing_js = json.dumps(ing, ensure_ascii=False)
        if n in have:
            r = have[n]
            if r[2] != price or json.loads(r[3]) != ing or not r[4]:
                cur.execute("UPDATE dishes SET price=%s, ingredients=%s, is_available=1 WHERE id=%s", (price, ing_js, r[0]))
        else:
            cur.execute("INSERT INTO dishes (place_id, name, price, ingredients) VALUES (%s,%s,%s,%s)", (pid, n, price, ing_js))
            added += 1
    for n, r in have.items():
        # thực đơn thật: ẩn mọi món không có trong danh sách; giả lập: chỉ ẩn món giả lập cũ
        if n not in names and r[4] and (real or n in SYNTH_NAMES):
            cur.execute("UPDATE dishes SET is_available=0 WHERE id=%s", (r[0],))
            hidden += 1
    cur.execute("SELECT MIN(price), MAX(price) FROM dishes WHERE place_id=%s AND is_available=1", (pid,))
    lo, hi = cur.fetchone()
    if lo is not None:
        cur.execute("UPDATE places SET price_min=%s, price_max=%s WHERE id=%s", (lo, hi, pid))
    return added, hidden


def write_note(cur):
    cur.execute("""SELECT p.id, p.campus, p.name, p.address, s.source_ref, s.source,
                          GROUP_CONCAT(CONCAT(d.name, ' ', d.price DIV 1000, 'k') ORDER BY d.price SEPARATOR ', ')
                   FROM place_sources s JOIN places p ON p.id = s.place_id
                   LEFT JOIN dishes d ON d.place_id = p.id AND d.is_available = 1
                   WHERE s.synthetic_menu = 1 GROUP BY p.id ORDER BY p.campus DESC, p.name""")
    rows = cur.fetchall()
    cur.execute("SELECT COUNT(*), SUM(synthetic_menu=0) FROM place_sources")
    total, real = cur.fetchone()
    out = [
        "# Quán có THỰC ĐƠN & GIÁ GIẢ LẬP",
        "",
        f"_Tự sinh bởi `test_data/sync_places.py` lúc {datetime.now():%d/%m/%Y %H:%M}, đừng sửa tay file này._",
        "",
        f"Tổng {total} quán (OSM + Google Maps): **{len(rows)} quán còn giả lập**, {int(real or 0)} quán đã có thực đơn thật.",
        "",
        "Tên quán, toạ độ và địa chỉ là **thật**. Thực đơn và giá là **giả lập**: suy từ tên/loại quán,",
        "mỗi món ≤ 75.000đ, giá lệch ±5k giữa các quán. Rating = 0 (chưa có review).",
        "",
        "## Khi có thực đơn thật",
        "",
        "1. Mở `test_data/real_menus.json` và thêm vào `menus`, dùng khoá là **source_ref** ở bảng dưới:",
        "   ```json",
        '   "menus": {',
        '     "gmaps:1a2b3c4d5e": [',
        '       {"name": "Bún bò Huế", "price": 40000, "ingredients": ["bún", "thịt bò", "giò heo", "mắm ruốc"]},',
        '       {"name": "Bún bò chả cua", "price": 45000, "ingredients": ["bún", "thịt bò", "chả cua"]}',
        "     ]",
        "   }",
        "   ```",
        "   `ingredients` nên điền đủ: hệ thống dùng nó để lọc dị ứng và món chay.",
        "2. Chạy `PYTHONUTF8=1 .venv/Scripts/python test_data/sync_places.py` trong `backend-python`.",
        "3. Quán đó giữ nguyên ID (review, lượt lưu không mất). Món giả lập bị **ẩn** (is_available=0, không xoá),",
        "   món thật được thêm, giá min/max của quán cập nhật theo. Quán tự biến khỏi danh sách này.",
        "",
        "Cách khác: nhập món qua app (đóng góp thực đơn / quét menu). Lần chạy sync sau thấy quán có món lạ",
        "(ngoài bộ giả lập) sẽ tự coi là thực đơn thật và không giả lập đè lên nữa. Khi đó nên tự ẩn",
        "các món giả lập còn lại của quán đó.",
        "",
    ]
    for campus, title in (("q5", "Cơ sở Quận 5 (Nguyễn Văn Cừ)"), ("lang", "Làng Đại học (Thủ Đức / Dĩ An)")):
        part = [r for r in rows if r[1] == campus]
        out += [f"## {title}: {len(part)} quán", "",
                "| ID | Quán | Địa chỉ | source_ref | Nguồn | Món giả lập |", "|---|---|---|---|---|---|"]
        for pid, _, name, addr, ref, src, menu in part:
            cell = lambda s: (s or "").replace("|", "/")
            out.append(f"| {pid} | {cell(name)} | {cell(addr)} | `{ref}` | {'Google Maps' if src == 'google_maps' else 'OSM'} | {cell(menu)} |")
        out.append("")
    NOTE.write_text("\n".join(out), encoding="utf-8")
    return len(rows)


def main():
    conn = get_conn()
    cur = conn.cursor()
    try:
        ensure_tables(cur)
        osm = json.load(open(HERE / "osm_alley_places.json", encoding="utf-8"))
        gm = json.load(open(HERE / "google_alley_places.json", encoding="utf-8"))
        real_menus = load_real_menus()
        stats = dict(new=0, updated=0, dish_added=0, dish_hidden=0, to_real=0)
        for p in osm + gm:
            ref, src = p["osm"], p.get("source", "osm")
            label, synth = menu_for(p)
            o, c, htxt = hours(p)
            e = p.get("entry") if p.get("d_main", 999) <= 250 else None
            fields = (p["name"][:180], p["campus"], address(p)[:255], round(p["lat"], 6), round(p["lng"], 6),
                      round(e[0], 6) if e else None, round(e[1], 6) if e else None, o, c, htxt)
            cur.execute("SELECT place_id, synthetic_menu FROM place_sources WHERE source_ref=%s", (ref,))
            row = cur.fetchone()
            if row:
                pid, is_synth = row
                cur.execute("UPDATE places SET name=%s, campus=%s, address=%s, lat=%s, lng=%s, alley_entrance_lat=%s, "
                            "alley_entrance_lng=%s, open_time=%s, close_time=%s, hours_text=%s WHERE id=%s", (*fields, pid))
                stats["updated"] += 1
            else:
                prices = [d[1] for d in synth]
                cur.execute(
                    "INSERT INTO places (name, campus, address, lat, lng, alley_entrance_lat, alley_entrance_lng, "
                    "open_time, close_time, hours_text, price_min, price_max, cuisine, rating_avg, rating_count, is_active) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,0,1)", (*fields, min(prices), max(prices), label))
                pid, is_synth = cur.lastrowid, 1
                cur.execute("INSERT INTO place_sources (place_id, source_ref, source, alley_reason) VALUES (%s,%s,%s,%s)",
                            (pid, ref, src, "; ".join(p["reasons"])[:255]))
                stats["new"] += 1
            if ref in real_menus:
                wanted = [(d["name"][:120], int(d["price"]), list(d.get("ingredients") or [])) for d in real_menus[ref]]
                a, h = sync_dishes(cur, pid, wanted, real=True)
                if is_synth:
                    cur.execute("UPDATE place_sources SET synthetic_menu=0, real_menu_at=NOW() WHERE place_id=%s", (pid,))
                    stats["to_real"] += 1
            elif is_synth:
                cur.execute("SELECT name FROM dishes WHERE place_id=%s AND is_available=1", (pid,))
                foreign = [r[0] for r in cur.fetchall() if r[0] not in SYNTH_NAMES]
                if foreign:  # đã có món thật (nhập qua app) -> thôi giả lập
                    cur.execute("UPDATE place_sources SET synthetic_menu=0, real_menu_at=NOW() WHERE place_id=%s", (pid,))
                    stats["to_real"] += 1
                    print(f"  • {p['name']}: có món thật {foreign[:3]} -> ngừng giả lập")
                    continue
                cur.execute("UPDATE places SET cuisine=%s WHERE id=%s", (label, pid))
                a, h = sync_dishes(cur, pid, synth, real=False)
            else:
                continue
            stats["dish_added"] += a
            stats["dish_hidden"] += h
        conn.commit()
        n_synth = write_note(cur)
        print(f"{len(osm) + len(gm)} quán ({len(osm)} OSM + {len(gm)} Google Maps): thêm mới {stats['new']}, "
              f"cập nhật {stats['updated']}; món thêm {stats['dish_added']}, món ẩn {stats['dish_hidden']}; "
              f"chuyển sang thực đơn thật {stats['to_real']}. Còn {n_synth} quán giả lập -> {NOTE.name}")
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
