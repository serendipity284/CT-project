"""Chống trùng quán + rate limit DB + độ tin cậy (không cần DB thật: dùng cursor giả)."""
import json

from services.contribution import find_duplicates, norm_name

ROWS = [
    {"id": 1, "name": "Cơm Tấm Cô Năm", "address": "12 Trần Bình Trọng", "lat": 10.7600, "lng": 106.6800},
    {"id": 2, "name": "Bún Bò Huế O Xuân", "address": "30 An Dương Vương", "lat": 10.7620, "lng": 106.6830},
]


def test_norm_name():
    assert norm_name("Quán Cơm Tấm Cô Năm") == "com tam co nam"
    assert norm_name("COM TAM co nam!!") == "com tam co nam"


def test_same_name_without_accents_anywhere():
    d = find_duplicates(ROWS, "Com tam co Nam", 10.7700, 106.6900)  # cách ~1,5 km
    assert d and d[0]["id"] == 1 and d[0]["reason"] == "same_name"


def test_same_spot_different_name():
    d = find_duplicates(ROWS, "Bún bò Huế mới", 10.76201, 106.68301)
    assert d and d[0]["id"] == 2 and d[0]["reason"] == "same_spot"


def test_similar_name_nearby():
    d = find_duplicates(ROWS, "Cô Năm", 10.7605, 106.6805)  # ~75 m
    assert d and d[0]["id"] == 1 and d[0]["reason"] == "similar_name"


def test_generic_words_not_similar():
    # "Cơm gà" chứa chữ "cơm" như quán 1 nhưng không chung từ đặc trưng -> không trùng
    assert find_duplicates(ROWS, "Cơm gà", 10.7605, 106.6805) == []


def test_far_and_different():
    assert find_duplicates(ROWS, "Phở Lý Quốc Sư", 10.7700, 106.6900) == []


# ---------------------------------------------------------------------------
# Endpoint với DB giả: kiểm tra luồng, không kiểm tra SQL thật
# ---------------------------------------------------------------------------
import pytest
from fastapi.testclient import TestClient


class FakeCursor:
    def __init__(self, db):
        self.db, self._rows, self.lastrowid, self.rowcount = db, [], None, 0

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        self.db["log"].append(s)
        if s.startswith("SELECT TIMESTAMPDIFF"):
            self._rows = [{"ago": self.db.get("ago"), "day_n": self.db.get("day_n", 0)}]
        elif s.startswith("SELECT COUNT(*) AS n FROM contribute_events"):
            self._rows = [{"n": 0}]
        elif s.startswith("SELECT id, name, address, lat, lng FROM places"):
            self._rows = list(self.db["places"])
        elif s.startswith("INSERT INTO places"):
            self.db["inserted"] = params
            self.lastrowid = 99
        elif s.startswith("INSERT INTO dishes"):
            self.db.setdefault("dishes", []).append(params)
            self.lastrowid = 500 + len(self.db["dishes"])
        elif s.startswith("SELECT place_id, COUNT(*) AS n FROM dishes"):
            self._rows = [{"place_id": 1, "n": 4}]
        elif s.startswith("SELECT id, phone, menu_notes"):
            self._rows = ([{"id": params[0], "phone": None, "menu_notes": None, "review_status": "approved"}]
                          if params[0] in (1, 2) else [])
        elif s.startswith("SELECT price, ingredients FROM dishes"):
            self._rows = [{"price": 30000, "ingredients": '["sườn"]'}]
        elif s.startswith("INSERT INTO menu_changes"):
            self.db["menu_change"] = params
        elif s.startswith("SELECT id, place_id, added_ids, updated_items, status FROM menu_changes"):
            self._rows = [{"id": 5, "place_id": 1, "added_ids": "[501, 502]",
                           "updated_items": '[{"id": 10, "old_price": 30000, "old_ingredients": ["sườn"]}]',
                           "status": self.db.get("mc_status", "open")}]
        elif s.startswith("SELECT p.id, p.review_status"):
            self._rows = ([{"id": 1, "review_status": self.db.get("status", "pending"), "name": "Cơm Tấm Cô Năm",
                            "cuisine": "Cơm", "address": "12 TBT", "hours_text": "6:00–14:00", "price_min": 30000,
                            "price_max": 35000, "note": None, "contributor": "An"}] if params[0] == 1 else [])
        elif s.startswith("SELECT r.place_id, r.kind"):
            self._rows = [{"place_id": 1, "kind": "price", "author": "Minh"}] if params[0] == 31 else []
        elif s.startswith("SELECT name, cuisine, address, hours_text, price_min, price_max, note FROM places"):
            self._rows = [{"name": "Cơm Tấm Cô Năm", "cuisine": "Cơm", "address": "12 TBT", "hours_text": "6:00–14:00",
                           "price_min": 30000, "price_max": 35000, "note": None}]
        elif s.startswith("INSERT INTO place_updates"):
            self.db.setdefault("place_updates", []).append(params)
        elif s.startswith("SELECT name FROM dishes WHERE id IN"):
            self._rows = [{"name": "Bún bò giò heo"}]
        elif s.startswith("SELECT name FROM users WHERE id=(SELECT user_id FROM menu_changes"):
            self._rows = [{"name": "Lan"}]
        elif s.startswith("SELECT place_id FROM reviews"):
            self._rows = [{"place_id": 1}] if params[0] == 3 else []
        elif s.startswith("SELECT ROUND(AVG"):
            self._rows = [{"avg": 4.5, "n": 2}]
        elif s.startswith("DELETE"):
            self.db.setdefault("deletes", []).append((s, params))
        elif s.startswith(("SELECT id, name, price FROM dishes", "SELECT id, name, price, ingredients, is_available FROM dishes")):
            self._rows = [{"id": 10, "name": "Cơm sườn", "price": 30000}]
        elif s.startswith("SELECT MIN(price)"):
            self._rows = [{"lo": 30000, "hi": 50000}]
        elif s.startswith("UPDATE"):
            self.db.setdefault("updates", []).append((s, params))
            self.rowcount = 0 if (params and params[-1] == 999) else 1
        elif s.startswith("SELECT id FROM places WHERE id"):
            self._rows = [{"id": params[0]}]
        elif s.startswith("SELECT id FROM place_reports"):
            self._rows = []
        elif s.startswith("SELECT p.created_at"):
            self._rows = [{"created_at": None, "updated_at": None, "contributed_by": "u1", "contributor": "An"}]
        elif s.startswith("SELECT COUNT(DISTINCT user_id)"):
            self._rows = [{"n": 2, "last_at": None}]
        else:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def close(self):
        pass


class FakeConn:
    def __init__(self, db):
        self.db = db

    def cursor(self, dictionary=False):
        return FakeCursor(self.db)

    def commit(self):
        self.db["committed"] = True

    def close(self):
        pass


@pytest.fixture()
def api(monkeypatch):
    import app as appmod
    db = {"log": [], "places": [dict(r) for r in ROWS]}
    monkeypatch.setattr(appmod, "get_conn", lambda: FakeConn(db))
    monkeypatch.setattr(appmod, "resolve_location", lambda *a, **k: (a[1] or 10.75, a[2] or 106.67, False, "client"))
    user = {"id": "u1", "email": "a@student.hcmus.edu.vn", "name": "An"}
    appmod.app.dependency_overrides[appmod.verified_user] = lambda: user
    yield TestClient(appmod.app), db
    appmod.app.dependency_overrides.clear()


BASE = {"campus": "q5", "cuisine": "Phở", "address": "1 Nguyễn Văn Cừ", "lat": 10.7700, "lng": 106.6900}


def test_contribute_saves_note_and_contributor(api):
    client, db = api
    r = client.post("/places/contribute-with-menu", json={
        **BASE, "name": "Phở Lý Quốc Sư", "note": "Nước dùng ngon", "hours": "",
        "dishes": [{"name": "Phở tái", "price": 45000}, {"name": "   ", "price": None}],
    })
    assert r.status_code == 200, r.text
    ins = db["inserted"]
    assert ins[7] == "1 Nguyễn Văn Cừ"      # địa chỉ không còn bị nối ghi chú
    assert ins[8] == "Nước dùng ngon"       # ghi chú ở cột riêng
    assert ins[9] is None                   # bỏ trống giờ mở -> NULL, không ghi "Chua ro"
    assert ins[12] == "u1"                  # người đóng góp
    assert len(db["dishes"]) == 1           # dòng món trống bị bỏ, không làm hỏng lần gửi
    assert any(s.startswith("INSERT INTO contribute_events") for s in db["log"])


def test_contribute_duplicate_same_name_blocked(api):
    client, _ = api
    r = client.post("/places/contribute", json={**BASE, "name": "com tam co nam", "force": True})
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["code"] == "duplicate" and d["can_force"] is False and d["candidates"][0]["id"] == 1


def test_contribute_near_duplicate_can_force(api):
    client, db = api
    body = {**BASE, "name": "Bún bò mới", "lat": 10.76201, "lng": 106.68301}
    r = client.post("/places/contribute", json=body)
    assert r.status_code == 409 and r.json()["detail"]["can_force"] is True
    r = client.post("/places/contribute", json={**body, "force": True})
    assert r.status_code == 200 and db["inserted"][0] == "Bún bò mới"


def test_contribute_rate_limited_from_db(api):
    client, db = api
    db["ago"] = 10  # vừa đóng góp 10 giây trước
    r = client.post("/places/contribute", json={**BASE, "name": "Quán mới toanh"})
    assert r.status_code == 429 and "giây" in r.json()["detail"]


def test_report_and_trust(api):
    client, _ = api
    r = client.post("/places/1/reports", json={"kind": "price", "detail": "Giờ 40k rồi"})
    assert r.status_code == 200
    assert r.json()["trust"]["contributor"] == "An" and r.json()["trust"]["confirmations"] == 2
    assert client.post("/places/1/reports", json={"kind": "other"}).status_code == 400


def test_chat_rate_limit(monkeypatch):
    import app as appmod
    from unittest.mock import patch
    monkeypatch.setattr(appmod, "CHAT_PER_MINUTE", 2)
    appmod._chat_events.clear()
    client = TestClient(appmod.app)
    with patch("app.extract_intent", side_effect=Exception("offline")):
        codes = [client.post("/chat", json={"message": "phở", "campus": "q5"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    appmod._chat_events.clear()


def test_menu_scan_rate_limit(monkeypatch):
    import app as appmod
    monkeypatch.setattr(appmod, "SCAN_PER_HOUR", 1)
    appmod._scan_events.clear()
    assert appmod._scan_allowed("u9")[0] is True
    assert appmod._scan_allowed("u9")[0] is False
    appmod._scan_events.clear()


def test_check_duplicate_early(api):
    client, _ = api
    r = client.post("/places/check-duplicate", json={"campus": "q5", "name": "Cô Năm", "lat": 10.7605, "lng": 106.6805})
    assert r.status_code == 200
    d = r.json()
    assert d["candidates"][0]["id"] == 1 and d["candidates"][0]["dish_count"] == 4 and d["can_force"] is True
    r = client.post("/places/check-duplicate", json={"campus": "q5", "name": "Phở Lý Quốc Sư", "lat": 10.77, "lng": 106.69})
    assert r.json() == {"candidates": [], "can_force": True}


def test_add_menu_merges_by_name(api):
    client, db = api
    r = client.post("/places/1/menu", json={"dishes": [
        {"name": "com suon", "price": 35000},          # trùng "Cơm sườn" (bỏ dấu) -> cập nhật giá
        {"name": "Cơm gà xối mỡ", "price": 40000},     # món mới
        {"name": "  ", "price": 10000},                # dòng trống -> bỏ
    ], "menu_meta": {"phone": "0909"}})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "added": 1, "updated": 1, "deleted": 0, "unchanged": 0}
    assert len(db["dishes"]) == 1 and db["dishes"][0][1] == "Cơm gà xối mỡ"
    ups = [u for u, _ in db["updates"]]
    assert any(u.startswith("UPDATE dishes SET price=") for u in ups)
    assert any("price_min=%s" in u and "phone=%s" in u for u in ups)
    assert any(x.startswith("INSERT INTO contribute_events") for x in db["log"])


def test_add_menu_unknown_place(api):
    client, _ = api
    assert client.post("/places/999/menu", json={"dishes": [{"name": "Phở"}]}).status_code == 404



def test_contribute_goes_to_pending(api):
    client, db = api
    r = client.post("/places/contribute", json={**BASE, "name": "Quán chờ duyệt"})
    assert r.status_code == 200 and r.json()["review_status"] == "pending"
    sql = next(x for x in db["log"] if x.startswith("INSERT INTO places"))
    assert "0,'pending'" in sql  # ẩn (is_active=0) tới khi admin duyệt


def test_add_menu_logs_change_for_admin(api):
    client, db = api
    client.post("/places/1/menu", json={"dishes": [{"name": "com suon", "price": 35000}, {"name": "Cơm gà", "price": 40000}]})
    added_ids, updated = db["menu_change"][2], db["menu_change"][3]
    assert len(json.loads(added_ids)) == 1
    assert json.loads(updated)[0]["old_price"] == 30000


def test_edit_and_delete_existing_dish(api):
    client, db = api
    r = client.post("/places/1/menu", json={"dishes": [{"id": 10, "name": "Cơm sườn bì", "price": 32000}]})
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 1 and r.json()["added"] == 0
    sql, params = next((u, p) for u, p in db["updates"] if u.startswith("UPDATE dishes SET"))
    assert "price=%s" in sql and "name=%s" in sql and 32000 in params and "Cơm sườn bì" in params
    item = json.loads(db["menu_change"][3])[0]
    assert item["old_name"] == "Cơm sườn" and item["name"] == "Cơm sườn bì" and item["old_price"] == 30000

    r = client.post("/places/1/menu", json={"delete_ids": [10]})
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == 1
    assert any(u.startswith("UPDATE dishes SET is_available=0") and p == (10, 1) for u, p in db["updates"])
    assert json.loads(db["menu_change"][3])[0]["deleted"] is True


def test_edit_delete_rejects_foreign_or_empty(api):
    client, _ = api
    assert client.post("/places/1/menu", json={"delete_ids": [999]}).status_code == 404
    assert client.post("/places/1/menu", json={"dishes": [{"id": 999, "name": "X"}]}).status_code == 404
    assert client.post("/places/1/menu", json={"dishes": [], "delete_ids": []}).status_code == 400


@pytest.fixture()
def admin_api(api, monkeypatch):
    import app as appmod
    client, db = api
    appmod.app.dependency_overrides[appmod.admin_user] = lambda: {"id": "admin1", "email": "ad@x.vn", "name": "Admin"}
    return client, db


def test_admin_approve_with_edits(admin_api):
    client, db = admin_api
    r = client.post("/admin/places/1/approve", json={"name": "Cơm Tấm Cô Năm 2", "hours": "6:00–14:00"})
    assert r.status_code == 200
    sql, params = db["updates"][-1]
    assert "is_active=1" in sql and "review_status='approved'" in sql and "name=%s" in sql and "hours_text=%s" in sql
    assert params[0] == "admin1" and "Cơm Tấm Cô Năm 2" in params and params[-1] == 1
    assert client.post("/admin/places/2/approve", json={}).status_code == 404


def test_admin_reject(admin_api):
    client, db = admin_api
    assert client.post("/admin/places/1/reject", json={"reason": "Quán không có thật"}).status_code == 200
    assert "review_status='rejected'" in db["updates"][-1][0]
    assert client.post("/admin/places/999/reject", json={"reason": "abc"}).status_code == 404


def test_admin_review_restore_and_delete(admin_api):
    client, db = admin_api
    assert client.post("/admin/reviews/3/restore").status_code == 200
    assert any("moderation_status='clean'" in u for u, _ in db["updates"])
    assert any(u.startswith("UPDATE places SET rating_avg") for u, _ in db["updates"])  # tính lại điểm
    assert client.delete("/admin/reviews/3").status_code == 200
    assert client.post("/admin/reviews/4/restore").status_code == 404


def test_admin_menu_revert(admin_api):
    client, db = admin_api
    assert client.post("/admin/menu-changes/5/revert").status_code == 200
    dels = [d for d in db["deletes"] if d[0].startswith("DELETE FROM dishes")]
    assert dels and dels[0][1] == (1, 501, 502)  # xoá đúng món vừa thêm, đúng quán
    assert any(u.startswith("UPDATE dishes SET price=%s, ingredients=%s") and p[0] == 30000 for u, p in db["updates"])
    db["mc_status"] = "reverted"
    assert client.post("/admin/menu-changes/5/accept").status_code == 409


def test_admin_endpoints_need_admin(api):
    client, _ = api
    assert client.get("/admin/queue").status_code in (401, 403)



def test_describe_edits():
    from services.contribution import describe_edits
    before = {"hours_text": "6:00–14:00", "price_min": 30000, "price_max": 35000, "name": "A"}
    assert describe_edits(before, {"hours_text": "6:00–13:00", "price_max": 40000, "name": "A"}) == [
        "Giờ mở: 6:00–14:00 → 6:00–13:00", "Giá: 30k–35k → 30k–40k"]
    assert describe_edits(before, {}) == []


def test_approve_logs_public_update(admin_api):
    client, db = admin_api
    client.post("/admin/places/1/approve", json={"hours": "6:00–13:00"})
    kind, summary, source = db["place_updates"][-1][1:4]
    assert kind == "approved" and "Giờ mở: 6:00–14:00 → 6:00–13:00" in summary and source == "Đóng góp của An"


def test_resolve_report_with_edits_logs_update(admin_api):
    client, db = admin_api
    r = client.post("/reports/31/resolve", json={"action": "fixed", "edits": {"price_max": 40000}})
    assert r.status_code == 200, r.text
    _, kind, summary, source, actor = db["place_updates"][-1]
    assert kind == "report" and summary == "Giá: 30k–35k → 30k–40k"
    assert source == "Báo sai “Giá đã thay đổi” của Minh" and actor == "admin1"
    assert any(u.startswith("UPDATE places SET price_max=%s") for u, _ in db["updates"])


def test_menu_accept_logs_update(admin_api):
    client, db = admin_api
    db.pop("mc_status", None)
    assert client.post("/admin/menu-changes/5/accept").status_code == 200
    _, kind, summary, source, _ = db["place_updates"][-1]
    assert kind == "menu" and summary.startswith("Thêm 1 món: Bún bò giò heo") and "Đổi giá" in summary
    assert source == "Bổ sung menu của Lan"
