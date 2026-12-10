"""Admin xóa quán an toàn: lọc theo ID / tên / điều kiện -> xem trước -> xác nhận bằng mã -> xóa.

Hai mức xóa:
- "soft" (mặc định): ẩn quán (is_active=0, review_status='deleted'), giữ nguyên dữ liệu, khôi phục được.
- "hard": xóa hẳn khỏi DB. Chỉ áp dụng cho quán ĐÃ bị ẩn / từ chối (phải xóa mềm trước), có lưu bản chụp
  vào bảng place_deletions để còn tra lại.

Mã xác nhận (confirm_token) do server ký bằng JWT_SECRET, gắn với đúng danh sách ID + admin + chế độ xóa,
hết hạn sau 10 phút -> không thể xóa nhầm do gõ sai ID hay bấm lại request cũ.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Iterable, Optional

MAX_PER_REQUEST = 100
TOKEN_TTL = 600  # giây

# Bảng con có cột place_id: xóa cứng thì dọn theo (không trông vào FOREIGN KEY vì DB cũ có thể thiếu ràng buộc)
CHILD_TABLES_DELETE = (
    "dishes", "reviews", "saves", "collection_places", "place_walk_distance", "place_sources",
    "curated_reviews", "place_reports", "place_updates", "menu_changes",
)
CHILD_TABLES_NULLIFY = ("alley_nodes",)  # nút hẻm vẫn giữ (dùng cho chỉ đường), chỉ bỏ liên kết quán


def ensure_place_admin_schema(conn) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_deletions ("
            "id INT AUTO_INCREMENT PRIMARY KEY, place_id INT NOT NULL, place_name VARCHAR(180) NOT NULL, "
            "mode VARCHAR(10) NOT NULL, reason VARCHAR(300) NULL, snapshot LONGTEXT NULL, "
            "deleted_by VARCHAR(64) NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "KEY ix_pd_place (place_id), KEY ix_pd_time (created_at)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        conn.commit()
    finally:
        cur.close()


# ---------------------------------------------------------------------------
# Lọc quán
# ---------------------------------------------------------------------------

def build_filter(
    ids: Optional[list[int]] = None,
    name: Optional[str] = None,
    name_mode: str = "contains",
    campus: Optional[str] = None,
    status: Optional[list[str]] = None,
    no_dishes: bool = False,
    no_reviews: bool = False,
    older_than_days: Optional[int] = None,
) -> tuple[str, list[Any]]:
    """-> (mệnh đề WHERE, tham số). Bắt buộc có ít nhất 1 điều kiện thu hẹp (không cho "xóa tất cả")."""
    where: list[str] = []
    params: list[Any] = []
    narrowing = False
    if ids:
        ids = sorted({int(i) for i in ids})
        where.append(f"p.id IN ({','.join(['%s'] * len(ids))})")
        params += ids
        narrowing = True
    if name and name.strip():
        if name_mode == "exact":
            where.append("LOWER(p.name) = LOWER(%s)")
            params.append(name.strip())
        else:
            if len(name.strip()) < 2:
                raise ValueError("Tên quán cần ít nhất 2 ký tự")
            where.append("LOWER(p.name) LIKE LOWER(%s)")
            params.append("%" + name.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        narrowing = True
    if status:
        where.append(f"p.review_status IN ({','.join(['%s'] * len(status))})")
        params += list(status)
        narrowing = True
    if no_dishes:
        where.append("NOT EXISTS (SELECT 1 FROM dishes d WHERE d.place_id = p.id)")
        narrowing = True
    if no_reviews:
        where.append("NOT EXISTS (SELECT 1 FROM reviews r WHERE r.place_id = p.id)")
        narrowing = True
    if older_than_days:
        where.append("p.created_at < CURRENT_TIMESTAMP - INTERVAL %s DAY")
        params.append(int(older_than_days))
        narrowing = True
    if campus:
        where.append("p.campus = %s")
        params.append(campus)
    if not narrowing:
        raise ValueError("Chọn ít nhất 1 điều kiện (ID, tên quán, trạng thái, không có menu…). "
                         "Không cho phép xóa theo cơ sở mà không có điều kiện khác.")
    return " AND ".join(where), params


def find_places(cur, where: str, params: list[Any], limit: int = 200) -> list[dict]:
    cur.execute(
        "SELECT p.id, p.name, p.campus, p.address, p.cuisine, p.is_active, p.review_status, p.created_at, "
        "(SELECT COUNT(*) FROM dishes d WHERE d.place_id = p.id) AS dish_count, "
        "(SELECT COUNT(*) FROM reviews r WHERE r.place_id = p.id) AS review_count "
        f"FROM places p WHERE {where} ORDER BY p.id LIMIT {int(limit)}",
        params,
    )
    rows = cur.fetchall()
    for r in rows:
        r["created_at"] = r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else r.get("created_at")
        r["is_active"] = bool(r["is_active"])
    return rows


# ---------------------------------------------------------------------------
# Mã xác nhận
# ---------------------------------------------------------------------------

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_confirm_token(secret: str, admin_id: str, ids: Iterable[int], mode: str, now: Optional[float] = None) -> str:
    payload = {"a": admin_id, "i": sorted({int(i) for i in ids}), "m": mode, "e": int((now or time.time()) + TOKEN_TTL)}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    return f"{_b64(raw)}.{_b64(sig)}"


def check_confirm_token(secret: str, token: str, admin_id: str, ids: Iterable[int], mode: str,
                        now: Optional[float] = None) -> Optional[str]:
    """None nếu hợp lệ; ngược lại trả về lý do. ids được phép là TẬP CON của danh sách đã xem trước."""
    try:
        raw_b64, sig_b64 = token.split(".", 1)
        raw = base64.urlsafe_b64decode(raw_b64 + "=" * (-len(raw_b64) % 4))
        sig = base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
    except (ValueError, TypeError):
        return "Mã xác nhận không hợp lệ"
    if not hmac.compare_digest(sig, hmac.new(secret.encode(), raw, hashlib.sha256).digest()):
        return "Mã xác nhận không hợp lệ"
    p = json.loads(raw)
    if p.get("a") != admin_id:
        return "Mã xác nhận thuộc về admin khác"
    if p.get("m") != mode:
        return "Mã xác nhận không đúng chế độ xóa"
    if (now or time.time()) > p.get("e", 0):
        return "Mã xác nhận đã hết hạn (10 phút), hãy xem trước lại"
    if not set(int(i) for i in ids) <= set(p.get("i", [])):
        return "Danh sách quán khác với lúc xem trước"
    return None


# ---------------------------------------------------------------------------
# Xóa / khôi phục
# ---------------------------------------------------------------------------

def _existing_tables(cur, database: str, names: Iterable[str]) -> set[str]:
    names = list(names)
    cur.execute(
        "SELECT TABLE_NAME AS t FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND COLUMN_NAME='place_id' "
        f"AND TABLE_NAME IN ({','.join(['%s'] * len(names))})",
        (database, *names),
    )
    return {(r["t"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}


def soft_delete(cur, places: list[dict], admin_id: str, reason: Optional[str]) -> int:
    ids = [p["id"] for p in places]
    if not ids:
        return 0
    cur.execute(
        "UPDATE places SET is_active=0, review_status='deleted', review_note=%s, reviewed_by=%s, "
        f"reviewed_at=CURRENT_TIMESTAMP WHERE id IN ({','.join(['%s'] * len(ids))})",
        (reason or None, admin_id, *ids),
    )
    for p in places:
        cur.execute(
            "INSERT INTO place_deletions (place_id, place_name, mode, reason, snapshot, deleted_by) "
            "VALUES (%s,%s,'soft',%s,%s,%s)",
            (p["id"], p["name"][:180], reason or None,
             json.dumps({"review_status": p.get("review_status"), "is_active": p.get("is_active")}), admin_id),
        )
    return len(ids)


def hard_delete(cur, database: str, places: list[dict], admin_id: str, reason: Optional[str]) -> int:
    """Xóa hẳn. Gọi trong 1 transaction; lỗi giữa chừng -> rollback ở nơi gọi."""
    ids = [p["id"] for p in places]
    if not ids:
        return 0
    marks = ",".join(["%s"] * len(ids))
    # bản chụp quán + thực đơn để còn tra cứu sau khi xóa
    cur.execute(f"SELECT * FROM places WHERE id IN ({marks})", ids)
    rows = {r["id"]: r for r in cur.fetchall()}
    cur.execute(f"SELECT place_id, name, price FROM dishes WHERE place_id IN ({marks})", ids)
    menu: dict[int, list] = {}
    for d in cur.fetchall():
        menu.setdefault(d["place_id"], []).append({"name": d["name"], "price": d["price"]})
    for pid in ids:
        snap = {**rows.get(pid, {}), "dishes": menu.get(pid, [])}
        cur.execute(
            "INSERT INTO place_deletions (place_id, place_name, mode, reason, snapshot, deleted_by) "
            "VALUES (%s,%s,'hard',%s,%s,%s)",
            (pid, str(snap.get("name", ""))[:180], reason or None,
             json.dumps(snap, ensure_ascii=False, default=str), admin_id),
        )
    tables = _existing_tables(cur, database, (*CHILD_TABLES_DELETE, *CHILD_TABLES_NULLIFY))
    for t in CHILD_TABLES_NULLIFY:
        if t in tables:
            cur.execute(f"UPDATE {t} SET place_id=NULL WHERE place_id IN ({marks})", ids)
    for t in CHILD_TABLES_DELETE:
        if t in tables:
            cur.execute(f"DELETE FROM {t} WHERE place_id IN ({marks})", ids)
    cur.execute(f"DELETE FROM places WHERE id IN ({marks})", ids)
    return cur.rowcount
