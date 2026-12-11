"""Đóng góp quán: schema bổ sung, chống trùng, rate limit lưu DB, báo sai / xác nhận, độ tin cậy."""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Optional

from rate_limit import COOLDOWN_SEC, IP_HOURLY_MAX, USER_DAILY_MAX

# ---------------------------------------------------------------------------
# Schema (tự thêm khi server khởi động, giống các ensure_* khác trong app.py)
# ---------------------------------------------------------------------------

REPORT_KINDS = {
    "confirm": "Thông tin vẫn đúng",
    "closed": "Quán đã đóng cửa / chuyển chỗ",
    "price": "Giá đã thay đổi",
    "hours": "Giờ mở cửa sai",
    "location": "Vị trí trên bản đồ sai",
    "menu": "Thực đơn sai / thiếu món",
    "other": "Khác",
}


def ensure_contribution_schema(conn, database: str) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='places'",
            (database,),
        )
        have = {r[0].lower() for r in cur.fetchall()}
        if not have:
            return
        if "note" not in have:  # ghi chú tách khỏi địa chỉ (trước đây nối "địa chỉ | ghi chú")
            cur.execute("ALTER TABLE places ADD COLUMN note VARCHAR(500) NULL")
        if "contributed_by" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN contributed_by VARCHAR(64) NULL")
        # duyệt quán: quán cũ coi như đã duyệt; quán mới đóng góp = pending (ẩn) tới khi admin duyệt
        if "review_status" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN review_status VARCHAR(16) NOT NULL DEFAULT 'approved'")
        if "review_note" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN review_note VARCHAR(300) NULL")
        if "reviewed_by" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN reviewed_by VARCHAR(64) NULL")
        if "reviewed_at" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN reviewed_at TIMESTAMP NULL")
        cur.execute(
            "CREATE TABLE IF NOT EXISTS contribute_events ("
            "id BIGINT AUTO_INCREMENT PRIMARY KEY, user_id VARCHAR(64) NOT NULL, ip VARCHAR(64) NOT NULL, "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "KEY ix_ce_user (user_id, created_at), KEY ix_ce_ip (ip, created_at)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_reports ("
            "id INT AUTO_INCREMENT PRIMARY KEY, place_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
            "kind VARCHAR(20) NOT NULL, detail VARCHAR(500) NULL, "
            "status VARCHAR(20) NOT NULL DEFAULT 'open', "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "resolved_by VARCHAR(64) NULL, resolved_at TIMESTAMP NULL, "
            "KEY ix_pr_place (place_id, status), "
            "CONSTRAINT fk_pr_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        # thông báo công khai trên trang quán: admin đã sửa gì, theo nguồn nào
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_updates ("
            "id INT AUTO_INCREMENT PRIMARY KEY, place_id INT NOT NULL, kind VARCHAR(20) NOT NULL, "
            "summary VARCHAR(600) NOT NULL, source VARCHAR(200) NULL, actor VARCHAR(64) NULL, "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "KEY ix_pu_place (place_id, created_at), "
            "CONSTRAINT fk_pu_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        # nhật ký bổ sung menu: để admin xem lại và hoàn tác nếu sai
        cur.execute(
            "CREATE TABLE IF NOT EXISTS menu_changes ("
            "id INT AUTO_INCREMENT PRIMARY KEY, place_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
            "added_ids TEXT NULL, updated_items TEXT NULL, "
            "status VARCHAR(16) NOT NULL DEFAULT 'open', "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "reviewed_by VARCHAR(64) NULL, reviewed_at TIMESTAMP NULL, "
            "KEY ix_mc_status (status, created_at), "
            "CONSTRAINT fk_mc_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        conn.commit()
    finally:
        cur.close()


# ---------------------------------------------------------------------------
# Rate limit lưu trong DB: dùng chung giữa mọi máy chạy backend, không mất khi khởi động lại
# ---------------------------------------------------------------------------

def check_rate_db(cur, user_id: str, ip: str) -> Optional[str]:
    """Trả về thông báo lỗi nếu vượt giới hạn, None nếu được phép."""
    cur.execute(
        "SELECT TIMESTAMPDIFF(SECOND, MAX(created_at), CURRENT_TIMESTAMP) AS ago, "
        "SUM(created_at > CURRENT_TIMESTAMP - INTERVAL 1 DAY) AS day_n "
        "FROM contribute_events WHERE user_id=%s",
        (user_id,),
    )
    row = _row(cur.fetchone(), ("ago", "day_n"))
    if row["ago"] is not None and int(row["ago"]) < COOLDOWN_SEC:
        return f"Bạn gửi hơi nhanh, thử lại sau {COOLDOWN_SEC - int(row['ago'])} giây nhé (chống spam)."
    if int(row["day_n"] or 0) >= USER_DAILY_MAX:
        return f"Mỗi tài khoản đóng góp tối đa {USER_DAILY_MAX} quán mỗi ngày. Hẹn bạn ngày mai nhé!"
    cur.execute(
        "SELECT COUNT(*) AS n FROM contribute_events WHERE ip=%s AND created_at > CURRENT_TIMESTAMP - INTERVAL 1 HOUR",
        (ip,),
    )
    if int(_row(cur.fetchone(), ("n",))["n"] or 0) >= IP_HOURLY_MAX:
        return f"Mạng này đã gửi quá {IP_HOURLY_MAX} lần trong 1 giờ. Thử lại sau nhé."
    return None


def record_rate_db(cur, user_id: str, ip: str) -> None:
    cur.execute("INSERT INTO contribute_events (user_id, ip) VALUES (%s, %s)", (user_id, ip))


def _row(r: Any, keys: tuple[str, ...]) -> dict:
    """cursor thường trả tuple, cursor(dictionary=True) trả dict -> đưa về dict."""
    if r is None:
        return {k: None for k in keys}
    return r if isinstance(r, dict) else dict(zip(keys, r))


# ---------------------------------------------------------------------------
# Chống trùng: tên bỏ dấu + khoảng cách
# ---------------------------------------------------------------------------

_GENERIC = {"quan", "tiem", "nha", "hang", "com", "bun", "pho", "banh", "mi", "an", "va", "cua", "co", "chu", "ba"}


def norm_name(text: str) -> str:
    t = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    t = re.sub(r"^(?:quan|tiem|nha hang)\s+", "", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def _meters(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def find_duplicates(rows: list[dict], name: str, lat: Optional[float], lng: Optional[float],
                    near_m: float = 30.0) -> list[dict]:
    """rows: các quán cùng cơ sở {id, name, address, lat, lng}. Trả về quán nghi trùng, gần nhất trước.

    - Tên giống hệt sau khi bỏ dấu / bỏ chữ "quán" -> trùng (dù ở đâu trong cơ sở).
    - Cách nhau <= near_m mét -> nghi trùng (có thể là cùng quán đặt tên khác).
    - Tên này chứa tên kia (đủ đặc trưng) và cách nhau < 300 m -> nghi trùng ("Cô Năm" / "Cơm tấm Cô Năm").
    """
    # lat/lng lấy thẳng từ DB là Decimal -> đổi sang float (float - Decimal báo TypeError)
    lat = float(lat) if lat is not None else None
    lng = float(lng) if lng is not None else None
    target = norm_name(name)
    target_words = set(target.split()) - _GENERIC
    out = []
    for r in rows:
        other = norm_name(r["name"])
        dist = None
        if lat is not None and lng is not None and r.get("lat") is not None:
            dist = _meters(lat, lng, float(r["lat"]), float(r["lng"]))
        reason = None
        if other and other == target:
            reason = "same_name"
        elif dist is not None and dist <= near_m:
            reason = "same_spot"
        elif dist is not None and dist < 300 and other and target and (
                (other in target or target in other) and len(target_words & (set(other.split()) - _GENERIC)) >= 1):
            reason = "similar_name"
        if reason:
            out.append({
                "id": r["id"], "name": r["name"], "address": r.get("address") or "",
                "distance_m": None if dist is None else round(dist), "reason": reason,
            })
    out.sort(key=lambda d: (d["reason"] != "same_name", d["distance_m"] if d["distance_m"] is not None else 1e9))
    return out[:3]


# ---------------------------------------------------------------------------
# Độ tin cậy của thông tin quán
# ---------------------------------------------------------------------------

def place_trust(cur, place_id: int, include_reports: bool = False) -> dict:
    cur.execute(
        "SELECT p.created_at, p.updated_at, p.contributed_by, u.name AS contributor "
        "FROM places p LEFT JOIN users u ON u.id = p.contributed_by WHERE p.id=%s",
        (place_id,),
    )
    p = _row(cur.fetchone(), ("created_at", "updated_at", "contributed_by", "contributor"))
    cur.execute(
        "SELECT COUNT(DISTINCT user_id) AS n, MAX(created_at) AS last_at FROM place_reports "
        "WHERE place_id=%s AND kind='confirm' AND created_at > CURRENT_TIMESTAMP - INTERVAL 180 DAY",
        (place_id,),
    )
    c = _row(cur.fetchone(), ("n", "last_at"))
    cur.execute(
        "SELECT kind, COUNT(*) AS n FROM place_reports WHERE place_id=%s AND kind<>'confirm' AND status='open' "
        "GROUP BY kind ORDER BY n DESC",
        (place_id,),
    )
    open_reports = [
        {"kind": r["kind"], "label": REPORT_KINDS.get(r["kind"], r["kind"]), "count": int(r["n"])}
        for r in (_row(x, ("kind", "n")) for x in cur.fetchall())
    ]
    cur.execute(
        "SELECT kind, summary, source, created_at FROM place_updates WHERE place_id=%s "
        "AND created_at > CURRENT_TIMESTAMP - INTERVAL 90 DAY ORDER BY created_at DESC, id DESC LIMIT 5",
        (place_id,),
    )
    updates = [
        {"kind": u["kind"], "summary": u["summary"], "source": u["source"], "created_at": _iso(u["created_at"])}
        for u in (_row(x, ("kind", "summary", "source", "created_at")) for x in cur.fetchall())
    ]
    out: dict[str, Any] = {
        "updates": updates,
        "contributor": p["contributor"],
        "created_at": _iso(p["created_at"]),
        "updated_at": _iso(p["updated_at"]),
        "confirmations": int(c["n"] or 0),
        "last_confirmed_at": _iso(c["last_at"]),
        "open_reports": open_reports,
    }
    if include_reports:
        cur.execute(
            "SELECT r.id, r.kind, r.detail, r.created_at, u.name AS author FROM place_reports r "
            "LEFT JOIN users u ON u.id = r.user_id "
            "WHERE r.place_id=%s AND r.kind<>'confirm' AND r.status='open' ORDER BY r.created_at DESC LIMIT 30",
            (place_id,),
        )
        out["reports"] = [
            {"id": r["id"], "kind": r["kind"], "label": REPORT_KINDS.get(r["kind"], r["kind"]),
             "detail": r["detail"], "author": r["author"], "created_at": _iso(r["created_at"])}
            for r in (_row(x, ("id", "kind", "detail", "created_at", "author")) for x in cur.fetchall())
        ]
    return out


# ---------------------------------------------------------------------------
# Thông báo cập nhật trên trang quán
# ---------------------------------------------------------------------------

EDIT_LABELS = {
    "name": "Tên quán", "cuisine": "Loại món", "address": "Địa chỉ", "hours_text": "Giờ mở",
    "price": "Giá", "note": "Ghi chú",
}


def _k(v: Any) -> str:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return str(v)
    if n <= 0:
        return "?"
    return f"{n / 1000:g}k" if n >= 1000 else f"{n}đ"


def _price_text(lo: Any, hi: Any) -> str:
    lo, hi = int(lo or 0), int(hi or 0)
    if not lo and not hi:
        return "chưa rõ"
    return _k(lo or hi) if not hi or hi == lo else f"{_k(lo)}–{_k(hi)}"


def describe_edits(before: dict, after: dict) -> list[str]:
    """So thông tin quán trước / sau khi sửa -> ["Giờ mở: 6:00–14:00 → 6:00–13:00", "Giá: 30k–35k → 30k–40k"]."""
    out: list[str] = []
    for col in ("name", "cuisine", "address", "hours_text", "note"):
        if col in after and (after[col] or "") != (before.get(col) or ""):
            out.append(f"{EDIT_LABELS[col]}: {before.get(col) or 'trống'} → {after[col] or 'trống'}")
    if "price_min" in after or "price_max" in after:
        lo = after.get("price_min", before.get("price_min"))
        hi = after.get("price_max", before.get("price_max"))
        old, new = _price_text(before.get("price_min"), before.get("price_max")), _price_text(lo, hi)
        if old != new:
            out.append(f"Giá: {old} → {new}")
    return out


def log_update(cur, place_id: int, kind: str, summary: str, source: Optional[str], actor: Optional[str]) -> None:
    cur.execute(
        "INSERT INTO place_updates (place_id, kind, summary, source, actor) VALUES (%s,%s,%s,%s,%s)",
        (place_id, kind, summary[:600], (source or "")[:200] or None, actor),
    )


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v else None)
