"""Chống trùng quán + rate limit DB + độ tin cậy (không cần DB thật: dùng cursor giả)."""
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
        self.db, self._rows, self.lastrowid = db, [], None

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
