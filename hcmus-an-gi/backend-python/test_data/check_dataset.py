"""Kiểm tra semantic + chức năng trên bộ quán test (137 quán trong hẻm, giá ≤ 75k).

Gọi API ĐANG CHẠY (uvicorn :8000) và so với "đáp án" tự tính độc lập từ MySQL.
    PYTHONUTF8=1 .venv/Scripts/python test_data/check_dataset.py            # bỏ qua phần Gemini
    PYTHONUTF8=1 .venv/Scripts/python test_data/check_dataset.py --gemini   # thêm phần chat qua Gemini thật

Các nhóm kiểm tra:
  A. Tìm theo món (/api/heana/search, /places?food=): đúng từ, đúng dấu, không lẫn từ na ná, không sót quán.
  B. Ngân sách / bán kính: không quán nào vượt.
  C. Dị ứng + món chay.
  D. Quãng đi bộ: quãng đi bộ ≥ đường chim bay, tỉ lệ hợp lý, đủ quán có quãng thật (OSRM).
  E. (--gemini) Chat thật -> intent -> search: món / giá / bán kính khớp câu hỏi.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import CAMPUSES, CAMPUS_GATES, get_conn  # noqa: E402

API = "http://localhost:8000"
FAIL: list[str] = []
N_OK = 0


def post(path, body, timeout=90):
    r = urllib.request.Request(API + path, json.dumps(body).encode(), {"content-type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=timeout))


def get(path, timeout=180):
    return json.load(urllib.request.urlopen(API + path, timeout=timeout))


def check(cond, msg):
    global N_OK
    if cond:
        N_OK += 1
    else:
        FAIL.append(msg)
        print("  ✗", msg)


def fold(s):
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def has_marks(s):
    return fold(s) != (s or "").lower()


# ---- oracle độc lập (KHÔNG dùng services/dish_match.py) ----
# Cụm từ cố định: gõ một phần cụm thì không được tính là khớp (vd "mì" không khớp "bánh mì").
LOCKED = ["bánh mì", "bột mì", "bò bía", "ga tô", "phô mai", "bánh canh", "bánh căn", "sữa chua", "cà phê",
          "cà ri", "bánh bò", "mì căn"]


def oracle_match(q, text):
    q, text = q.lower().strip(), (text or "").lower()
    if not (has_marks(q) and has_marks(text)):
        q, text = fold(q), fold(text)
        locked = [fold(x) for x in LOCKED]
    else:
        locked = LOCKED
    for m in re.finditer(rf"(?<!\w){re.escape(q)}(?!\w)", text):
        a, b = m.span()
        bad = False
        for c in locked:
            for mc in re.finditer(rf"(?<!\w){re.escape(c)}(?!\w)", text):
                ca, cb = mc.span()
                if a < cb and b > ca and not (a <= ca and b >= cb):  # chạm cụm nhưng không phủ trọn cụm
                    bad = True
        if not bad:
            return True
    return False


def load_db():
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, name, campus, cuisine, price_min, lat, lng FROM places WHERE is_active=1")
    places = {r["id"]: r for r in cur.fetchall()}
    cur.execute("SELECT id, place_id, name, price, ingredients FROM dishes WHERE is_available=1")
    for d in cur.fetchall():
        d["ingredients"] = json.loads(d["ingredients"] or "[]") if isinstance(d["ingredients"], str) else (d["ingredients"] or [])
        if d["place_id"] in places:
            places[d["place_id"]].setdefault("dishes", []).append(d)
    cur.close()
    conn.close()
    return places


def search(campus, dish=None, budget=None, radius=None, allergies=(), pref=None, budget_min=None):
    o = CAMPUSES[campus]
    return post("/api/heana/search", {"campus": campus, "user_lat": o["lat"], "user_lng": o["lng"],
                                      "budget": budget, "budget_min": budget_min, "radius_m": radius,
                                      "required_dish": dish, "allergies": list(allergies), "preference": pref,
                                      "all_candidates": True})


# ======================================================================= A. tìm theo món
QUERIES = ["phở", "pho", "bún bò", "bun bo", "bún", "mì", "bánh mì", "banh mi", "cơm gà", "cơm tấm", "com tam",
           "cơm", "xôi", "chè", "hủ tiếu", "hu tieu", "bánh canh", "canh", "bánh xèo", "bún riêu", "bún chả",
           "trà sữa", "cà phê", "bò", "gà", "chay", "bánh cuốn", "mì cay", "xối mỡ", "cà"]
# Cặp từ na ná: (truy vấn, chuỗi KHÔNG được xuất hiện là lý do khớp duy nhất)
LOOKALIKE = [("phở", "phô"), ("mì", "bánh mì"), ("xôi", "xối"), ("chè", "chả"), ("cơm", "cốm"),
             ("canh", "bánh canh"), ("bò", "bò bía"), ("cà", "cà phê"), ("chay", "cháy"), ("bún", "bùn")]


def section_a(places):
    print("\nA. Tìm theo món")
    for campus in ("q5", "lang"):
        pool = [p for p in places.values() if p["campus"] == campus]
        for q in QUERIES:
            res = search(campus, dish=q)
            got = {r["place_id"] for r in res["places"]} if not res.get("relaxation") else set()
            if fold(q) in {"chay", "man"}:  # ranking cố ý bỏ required_dish này (đó là preference, không phải tên món)
                expect = {p["id"] for p in pool}
            else:
              expect = {p["id"] for p in pool if any(oracle_match(q, d["name"]) for d in p.get("dishes", []))
                      or (not p.get("dishes") and (oracle_match(q, p["name"]) or oracle_match(q, p["cuisine"])))}
            for r in res["places"]:
                for d in r.get("matched_dishes") or []:
                    check(fold(q) in {"chay", "man"} or oracle_match(q, d["dish_name"]),
                          f"[{campus}] '{q}': món '{d['dish_name']}' ({r['name']}) không chứa đúng từ '{q}'")
            extra, miss = got - expect, expect - got
            check(not extra, f"[{campus}] '{q}': thừa {[places[i]['name'] for i in extra][:4]}")
            check(not miss, f"[{campus}] '{q}': sót {[places[i]['name'] for i in miss][:4]}")
            print(f"  [{campus}] {q!r:12} -> {len(got):3} quán (đáp án {len(expect)})"
                  + (f"  relaxation={res['relaxation']}" if res.get("relaxation") else ""))
        # /places?food= cũng phải khớp đúng từ (trên tên quán / loại / thực đơn)
        for q, bad in LOOKALIKE:
            rows = get(f"/places?campus={campus}&food={urllib.parse.quote(q)}")
            for r in rows:
                hay = [r["name"], r["cuisine"] or "", *r["dish_names"]]
                check(any(oracle_match(q, h) for h in hay),
                      f"[{campus}] /places?food={q}: '{r['name']}' chỉ khớp nhờ '{bad}' ({r['dish_names']})")


# ======================================================================= B. ngân sách / bán kính
def section_b(places):
    print("\nB. Ngân sách / bán kính")
    for campus in ("q5", "lang"):
        for budget in (15000, 20000, 25000, 30000, 40000, 50000, 75000):
            res = search(campus, budget=budget)
            if res.get("relaxation"):
                print(f"  [{campus}] budget {budget}: relaxation {res['relaxation']}")
                continue
            for r in res["places"]:
                prices = [d["price"] for d in r.get("matched_dishes") or []]
                check(all(p <= budget for p in prices) and (r["price_min"] or 0) <= budget,
                      f"[{campus}] budget {budget}: {r['name']} giá {prices or r['price_min']}")
            expect = sum(1 for p in places.values() if p["campus"] == campus
                         and any(d["price"] <= budget for d in p.get("dishes", [])))
            check(len(res["places"]) == expect, f"[{campus}] budget {budget}: ra {len(res['places'])}, đáp án {expect}")
            print(f"  [{campus}] ≤{budget:>6}đ -> {len(res['places'])} quán (đáp án {expect})")
        # budget_min..budget
        res = search(campus, budget_min=40000, budget=50000)
        for r in res["places"]:
            prices = [d["price"] for d in r.get("matched_dishes") or []]
            check(all(40000 <= p <= 50000 for p in prices), f"[{campus}] 40-50k: {r['name']} {prices}")
        for radius in (300, 500, 800, 1000, 1500, 2000):
            res = search(campus, radius=radius)
            if res.get("relaxation"):
                print(f"  [{campus}] radius {radius}: relaxation {res['relaxation']}")
                continue
            check(all(r["distance_m"] <= radius for r in res["places"]),
                  f"[{campus}] radius {radius}: có quán xa hơn {max(r['distance_m'] for r in res['places'])} m")
            print(f"  [{campus}] ≤{radius:>5} m -> {len(res['places'])} quán, xa nhất "
                  f"{max((r['distance_m'] for r in res['places']), default=0):.0f} m")
        # combo món + giá + bán kính
        res = search(campus, dish="cơm", budget=40000, radius=1500)
        if not res.get("relaxation"):
            for r in res["places"]:
                check(r["distance_m"] <= 1500 and all(d["price"] <= 40000 and oracle_match("cơm", d["dish_name"])
                                                      for d in r["matched_dishes"]),
                      f"[{campus}] cơm ≤40k ≤1.5km: {r['name']} {r['distance_m']} {r['matched_dishes']}")
            print(f"  [{campus}] cơm + ≤40k + ≤1.5km -> {len(res['places'])} quán")


# ======================================================================= C. dị ứng + chay
def section_c(places):
    print("\nC. Dị ứng / chay")
    for campus in ("q5", "lang"):
        for dish, allergen in (("hủ tiếu", "tôm"), ("bánh canh", "cua"), ("bún bò", "thịt bò"), ("", "đậu phộng"),
                               ("cơm", "trứng"), ("bánh mì", "trứng")):
            res = search(campus, dish=dish or None, allergies=[allergen])
            bad = [(r["name"], d["dish_name"]) for r in res["places"] for d in r.get("matched_dishes") or []
                   if any(allergen in i.lower() for i in d.get("ingredients") or [])]
            warned = [r["name"] for r in res["places"] if r.get("allergy_warning")]
            check(not bad, f"[{campus}] {dish or '(mọi món)'} + dị ứng {allergen}: vẫn gợi ý {bad[:3]}")
            print(f"  [{campus}] {dish or '(mọi món)':10} dị ứng {allergen:9} -> {len(res['places'])} quán, "
                  f"món chứa {allergen}: {len(bad)}, có cảnh báo: {len(warned)}")
        res = search(campus, pref="chay")
        meat = ("thịt", "gà", "bò", "heo", "tôm", "cua", "cá", "sườn", "chả", "trứng", "ghẹ", "ốc", "mắm", "gan", "lòng")
        bad = [(r["name"], d["dish_name"]) for r in res["places"] for d in r.get("matched_dishes") or []
               if any(m in " ".join(d.get("ingredients") or []).lower() for m in meat)]
        check(not bad, f"[{campus}] chay: món mặn lọt vào {bad[:3]}")
        print(f"  [{campus}] chay -> {len(res['places'])} quán, món mặn lọt: {len(bad)}")


# ======================================================================= D. quãng đi bộ
def hav(a, b, c, d):
    R = 6371000
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(x))


def section_d(places):
    print("\nD. Quãng đi bộ (/places, OSRM + cache)")
    for campus in ("q5", "lang"):
        t = time.time()
        rows = get(f"/places?campus={campus}")
        kinds = {}
        ratios = []
        for r in rows:
            kinds[r["distance_kind"]] = kinds.get(r["distance_kind"], 0) + 1
            gates = CAMPUS_GATES[campus]
            g = next((g for g in gates if g.get("id") == r["gate_id"]), None)
            straight = hav(g["lat"], g["lng"], r["lat"], r["lng"]) if g else \
                min(hav(g["lat"], g["lng"], r["lat"], r["lng"]) for g in gates)
            if r["distance_kind"] != "straight" and straight > 50:
                ratios.append(r["meters"] / straight)
                check(r["meters"] >= straight * 0.97,
                      f"[{campus}] {r['name']}: đi bộ {r['meters']} m < chim bay {straight:.0f} m")
                check(r["meters"] <= straight * 3.5 + 300,
                      f"[{campus}] {r['name']}: đi bộ {r['meters']} m quá vòng (chim bay {straight:.0f} m)")
        ratios.sort()
        med = ratios[len(ratios) // 2] if ratios else 0
        real = len(rows) - kinds.get("straight", 0)
        check(real >= 0.9 * len(rows), f"[{campus}] chỉ {real}/{len(rows)} quán có quãng đi bộ thật")
        print(f"  [{campus}] {len(rows)} quán, kiểu {kinds}, tỉ lệ đi bộ/chim bay: min {ratios[0]:.2f} "
              f"trung vị {med:.2f} max {ratios[-1]:.2f}  ({time.time() - t:.1f}s)" if ratios else f"  [{campus}] {kinds}")


# ======================================================================= E. chat Gemini -> search
CHATS = [
    ("cho mình cơm gà dưới 40k gần trường quận 5", dict(campus="q5", food="cơm gà", budget=40000)),
    ("thèm phở quá, tầm 1 xị đổ lại", dict(food="phở", budget=100000)),
    ("có quán bánh mì nào trong 500m không", dict(food="bánh mì", radius=500)),
    ("ăn bún bò ở làng đại học, 50 nghìn thôi", dict(campus="lang", food="bún bò", budget=50000)),
    ("kiếm chỗ ăn chay rẻ rẻ ở cs2", dict(campus="lang", pref="chay")),
    ("muốn ăn xôi, ko phải xối mỡ nha", dict(food="xôi")),
    ("trà sữa nào gần nvc dưới 35k", dict(campus="q5", food="trà sữa", budget=35000)),
    ("hu tieu nam vang 45k quan 5", dict(campus="q5", food="hủ tiếu nam vang", budget=45000)),
    ("nhóm 3 đứa có 120k ăn cơm tấm", dict(food="cơm tấm", budget=40000)),
    ("ăn bánh canh mà mình dị ứng cua", dict(food="bánh canh", allergy="cua")),
    ("tìm quán chè gần thôi", dict(food="chè", radius=500)),
    ("ăn mì cay ở làng đại học", dict(campus="lang", food="mì cay")),
]


def section_e(places):
    print("\nE. Chat Gemini -> search")
    for msg, exp in CHATS:
        time.sleep(4)
        intent = post("/chat", {"message": msg, "campus": "q5"})
        campus = intent.get("campus") or "q5"
        food = (intent.get("food_name") or "").lower()
        line = (f"  {msg!r}\n     -> campus={campus} food={food!r} budget={intent.get('budget')} "
                f"radius={intent.get('radius_m')} pref={intent.get('preference')} allergies={intent.get('allergies')}")
        if "campus" in exp:
            check(campus == exp["campus"], f"chat '{msg}': campus {campus} ≠ {exp['campus']}")
        if "food" in exp:
            check(fold(food) == fold(exp["food"]), f"chat '{msg}': món {food!r} ≠ {exp['food']!r}")
        if "budget" in exp:
            check(intent.get("budget") == exp["budget"], f"chat '{msg}': budget {intent.get('budget')} ≠ {exp['budget']}")
        if "radius" in exp:
            check(intent.get("radius_m") == exp["radius"], f"chat '{msg}': radius {intent.get('radius_m')} ≠ {exp['radius']}")
        if "pref" in exp:
            check(intent.get("preference") == exp["pref"], f"chat '{msg}': pref {intent.get('preference')} ≠ {exp['pref']}")
        allergies = list(intent.get("allergies") or [])
        if "allergy" in exp:
            check(any(exp["allergy"] in a.lower() for a in allergies), f"chat '{msg}': thiếu dị ứng {exp['allergy']}")
        res = search(campus, dish=intent.get("food_name"), budget=None if intent.get("budget_unlimited") else intent.get("budget"),
                     radius=None if intent.get("radius_unlimited") else intent.get("radius_m"),
                     allergies=allergies, pref=intent.get("preference"), budget_min=intent.get("budget_min"))
        top = [f"{r['name']} ({', '.join(d['dish_name'] + ' ' + str(d['price'] // 1000) + 'k' for d in r['matched_dishes'][:2])}, "
               f"{r['distance_m']:.0f}m)" for r in res["places"][:3]]
        if intent.get("food_name") and not res.get("relaxation"):
            for r in res["places"]:
                for d in r["matched_dishes"]:
                    check(oracle_match(intent["food_name"], d["dish_name"]),
                          f"chat '{msg}': kết quả '{d['dish_name']}' không khớp '{intent['food_name']}'")
        print(line + f"\n     -> {res['total']} quán" + (f" (relaxation {res['relaxation']})" if res.get("relaxation") else "")
              + (": " + " | ".join(top) if top else ""))


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    db = load_db()
    print(f"DB: {sum(p['campus'] == 'q5' for p in db.values())} quán q5, {sum(p['campus'] == 'lang' for p in db.values())} quán lang, "
          f"{sum(len(p.get('dishes', [])) for p in db.values())} món")
    section_a(db)
    section_b(db)
    section_c(db)
    section_d(db)
    if "--gemini" in sys.argv:
        section_e(db)
    print(f"\n==> {N_OK} kiểm tra đạt, {len(FAIL)} lỗi")
    for f in FAIL:
        print("   -", f)
