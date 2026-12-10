"""Admin xóa quán: bộ lọc, mã xác nhận, luồng xem trước -> xóa (DB giả)."""
import pytest
from fastapi.testclient import TestClient

from services.place_admin import build_filter, check_confirm_token, make_confirm_token


# ---------------------------------------------------------------- bộ lọc
def test_filter_requires_narrowing_condition():
    with pytest.raises(ValueError):
        build_filter()
    with pytest.raises(ValueError):
        build_filter(campus="q5")  # chỉ có cơ sở = quá rộng


def test_filter_ids_name_conditions():
    where, params = build_filter(ids=[3, 1, 3], name="Cơm 100%", campus="q5", no_dishes=True)
    assert "p.id IN (%s,%s)" in where and params[:2] == [1, 3]
    assert "LIKE LOWER(%s)" in where and params[2] == "%Cơm 100\\%%"   # % trong tên được escape
    assert "NOT EXISTS (SELECT 1 FROM dishes" in where and params[-1] == "q5"
    where, params = build_filter(name="Phở Hòa", name_mode="exact")
    assert "LOWER(p.name) = LOWER(%s)" in where and params == ["Phở Hòa"]


# ---------------------------------------------------------------- mã xác nhận
def test_token_bound_to_admin_ids_mode_and_time():
    t = make_confirm_token("s3cret", "a1", [5, 2, 9], "soft", now=1000)
    assert check_confirm_token("s3cret", t, "a1", [2, 9], "soft", now=1100) is None      # tập con: OK
    assert check_confirm_token("s3cret", t, "a1", [2, 7], "soft", now=1100)               # thêm ID lạ
    assert check_confirm_token("s3cret", t, "a2", [2], "soft", now=1100)                  # admin khác
    assert check_confirm_token("s3cret", t, "a1", [2], "hard", now=1100)                  # đổi chế độ
    assert check_confirm_token("s3cret", t, "a1", [2], "soft", now=1000 + 601)            # hết hạn
    assert check_confirm_token("other", t, "a1", [2], "soft", now=1100)                   # sai chữ ký
    assert check_confirm_token("s3cret", "rac", "a1", [2], "soft")


# ---------------------------------------------------------------- endpoint với DB giả
PLACES = {
    1: {"id": 1, "name": "Cơm Tấm Mười", "is_active": 1, "review_status": "approved"},
    2: {"id": 2, "name": "Quán test", "is_active": 0, "review_status": "deleted"},
}


class Cur:
    def __init__(self, db):
        self.db, self.rows, self.rowcount = db, [], 0

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        self.db["log"].append((s, tuple(params)))
        if s.startswith("SELECT p.id, p.name, p.campus"):
            ids = [p for p in params if isinstance(p, int) and p in PLACES]
            self.rows = [dict(PLACES[i], campus="q5", address="", cuisine="", created_at=None, dish_count=0,
                              review_count=0) for i in ids]
        elif s.startswith("SELECT id, name, is_active, review_status FROM places"):
            self.rows = [dict(PLACES[i]) for i in params if i in PLACES]
        elif s.startswith("SELECT * FROM places"):
            self.rows = [dict(PLACES[i]) for i in params if i in PLACES]
        elif s.startswith("SELECT place_id, name, price FROM dishes"):
            self.rows = [{"place_id": 2, "name": "Món A", "price": 10000}]
        elif s.startswith("SELECT TABLE_NAME"):
            self.rows = [{"t": t} for t in ("dishes", "reviews", "alley_nodes")]
        elif s.startswith("DELETE FROM places") or s.startswith("UPDATE places"):
            self.rowcount = len([p for p in params if isinstance(p, int)])
        else:
            self.rows = []

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def close(self):
        pass


class Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self, dictionary=False):
        return Cur(self.db)

    def commit(self):
        self.db["commit"] = True

    def rollback(self):
        self.db["rollback"] = True

    def close(self):
        pass


@pytest.fixture()
def admin(monkeypatch):
    import app as appmod
    db = {"log": []}
    monkeypatch.setattr(appmod, "get_conn", lambda: Conn(db))
    appmod.app.dependency_overrides[appmod.admin_user] = lambda: {"id": "a1", "email": "ad@x.vn", "name": "Ad"}
    yield TestClient(appmod.app), db
    appmod.app.dependency_overrides.clear()


def test_preview_then_soft_delete(admin):
    client, db = admin
    pv = client.post("/admin/places/delete/preview", json={"ids": [1, 99]}).json()
    assert [p["id"] for p in pv["places"]] == [1] and "99" in pv["warnings"][0]
    assert not any(s.startswith(("UPDATE", "DELETE")) for s, _ in db["log"])   # xem trước không ghi gì
    r = client.post("/admin/places/delete", json={"ids": [1], "mode": "soft", "confirm_token": pv["confirm_token"],
                                                   "reason": "Quán đóng cửa"})
    assert r.status_code == 200 and r.json()["deleted"] == 1
    assert any(s.startswith("UPDATE places SET is_active=0, review_status='deleted'") for s, _ in db["log"])
    assert db.get("commit")


def test_delete_rejects_ids_not_in_preview(admin):
    client, _ = admin
    pv = client.post("/admin/places/delete/preview", json={"ids": [1]}).json()
    r = client.post("/admin/places/delete", json={"ids": [1, 2], "mode": "soft", "confirm_token": pv["confirm_token"]})
    assert r.status_code == 409


def test_hard_delete_only_hidden_places(admin):
    client, db = admin
    pv = client.post("/admin/places/delete/preview", json={"ids": [1, 2], "mode": "hard"}).json()
    assert [p["id"] for p in pv["places"]] == [2] and any("phải ẩn" in w for w in pv["warnings"])
    r = client.post("/admin/places/delete", json={"ids": [2], "mode": "hard", "confirm_token": pv["confirm_token"]})
    assert r.status_code == 200, r.text
    sqls = [s for s, _ in db["log"]]
    assert any(s.startswith("INSERT INTO place_deletions") for s in sqls)          # lưu bản chụp trước khi xóa
    assert any(s.startswith("UPDATE alley_nodes SET place_id=NULL") for s in sqls)
    assert any(s.startswith("DELETE FROM dishes") for s in sqls) and any(s.startswith("DELETE FROM places") for s in sqls)
    assert sqls.index(next(s for s in sqls if s.startswith("DELETE FROM dishes"))) < \
        sqls.index(next(s for s in sqls if s.startswith("DELETE FROM places")))


def test_preview_needs_condition(admin):
    client, _ = admin
    assert client.post("/admin/places/delete/preview", json={"campus": "q5"}).status_code == 400


def test_non_admin_blocked():
    import app as appmod
    appmod.app.dependency_overrides.clear()
    c = TestClient(appmod.app)
    assert c.post("/admin/places/delete/preview", json={"ids": [1]}).status_code in (401, 403)
    assert c.post("/admin/places/delete", json={"ids": [1], "confirm_token": "x" * 20}).status_code in (401, 403)
