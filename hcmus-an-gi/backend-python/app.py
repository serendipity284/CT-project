"""
HCMUS An Gi — FastAPI + MySQL
Chay: uvicorn app:app --reload --port 8000
"""

from __future__ import annotations

import sys

# Console Windows mặc định cp1252: print() có tiếng Việt làm request lỗi 500
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import httpx
import unicodedata
import math
import os
import re
import uuid
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Literal, Optional
from pathlib import Path
from threading import Event, Thread

import mysql.connector
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from jose import jwt
import bcrypt
from pydantic import BaseModel, EmailStr, Field
from datetime import date

import io
import base64
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from menu_scan import scan_menu_images
from services.ingredient_analyzer import analyze_dishes_background, poll_missing_ingredients
from services.dish_roles import (
    ROLE_LABELS, backfill_loop as dish_role_backfill, classify_place_background, ensure_schema as ensure_dish_role_schema,
    normalize_role, recompute_place_prices, split_price_ranges,
)
from starlette.concurrency import run_in_threadpool
from rate_limit import (
    queue_enter,
    queue_leave,
    queue_stats,
)

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV_PATH, override=True)

from auth_deps import current_user, verified_user
from input_understanding.translation import translate_for_regex
from input_understanding.slang import fallback_emotion, normalize_slang
from input_understanding.search_modifiers import search_modifiers, ordinal_choice
from input_understanding.schemas import ExtractedIntent
from input_understanding.extractor import extract_intent, _extract_allergies_fallback, extract_allergy_removals
from input_understanding.validator import validate_intent
from input_understanding.context import UNLIMITED_PATTERNS, merge_context, merge_limits
from input_understanding.normalizer import parse_budget_bounds
from input_understanding.food import accepts_any_dish, extract_search_keywords, fallback_extract_food, register_food_names

import firebase_admin
from firebase_admin import credentials, auth as fb_auth

from services.ingredient_names import (
    canonical_allergen_list,
    find_unverifiable_allergens,
)
_sa = (os.getenv("FIREBASE_SERVICE_ACCOUNT") or "").strip().strip('"').strip("'")
if not firebase_admin._apps:
    if not _sa:
        # Khong chan ca server: chi dang nhap Firebase bi tat (pytest / may thanh vien chua co file JSON)
        print("[FIREBASE] Thieu FIREBASE_SERVICE_ACCOUNT trong .env -> tat dang nhap Firebase")
    else:
        _sa_path = Path(_sa)
        if not _sa_path.is_absolute():
            _sa_path = Path(__file__).resolve().parent / _sa_path   # tinh theo thu muc cua app.py
        if not _sa_path.exists():
            raise RuntimeError(f"Khong thay file Firebase JSON tai: {_sa_path}")
        firebase_admin.initialize_app(credentials.Certificate(str(_sa_path)))


load_dotenv()

from db_config import MYSQL

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
def hash_password(password: str) -> str:
    pwd_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        pwd_bytes = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(pwd_bytes, hashed_password.encode("utf-8"))
    except Exception:
        return False

app = FastAPI(title="HCMUS An Gi API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
from routers.heana import router as heana_router
app.include_router(heana_router, prefix="/api/heana")
from routers.alley import router as alley_router
app.include_router(alley_router, prefix="/api/heana")

# ---------------------------------------------------------------- avatar
UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
AVATAR_DIR = UPLOAD_DIR / "avatars"
AVATAR_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


@app.on_event("startup")
def ensure_review_moderation_column():
    """Tự thêm cột reviews.moderation_status nếu DB chưa có."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='reviews' AND COLUMN_NAME='moderation_status'",
            (MYSQL["database"],),
        )
        if cur.fetchone()[0] == 0:
            cur.execute(
                "ALTER TABLE reviews ADD COLUMN moderation_status VARCHAR(20) NOT NULL DEFAULT 'clean' AFTER body"
            )
            conn.commit()
    finally:
        cur.close()
        conn.close()


@app.on_event("startup")
def ensure_place_photos_table():
    """Ảnh quán lưu thẳng trong DB dùng chung (không lưu file trên từng máy)."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_photos ("
            "place_id INT NOT NULL PRIMARY KEY, mime VARCHAR(40) NOT NULL DEFAULT 'image/jpeg', "
            "data MEDIUMBLOB NOT NULL, uploaded_by VARCHAR(64) DEFAULT NULL, "
            "updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
            "CONSTRAINT fk_photo_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        # ảnh người dùng gửi -> chờ admin duyệt
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_photo_submissions ("
            "id INT AUTO_INCREMENT PRIMARY KEY, place_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, "
            "mime VARCHAR(40) NOT NULL DEFAULT 'image/jpeg', data MEDIUMBLOB NOT NULL, "
            "status VARCHAR(12) NOT NULL DEFAULT 'pending', review_note VARCHAR(300) DEFAULT NULL, "
            "reviewed_by VARCHAR(64) DEFAULT NULL, reviewed_at TIMESTAMP NULL DEFAULT NULL, "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "KEY ix_pps_status (status, created_at), KEY ix_pps_user (user_id, status), "
            "CONSTRAINT fk_pps_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        conn.commit()
    except mysql.connector.Error as exc:
        print(f"[PLACE_PHOTOS] {exc}")
    finally:
        cur.close()
        conn.close()


@app.on_event("startup")
def ensure_collection_tables():
    """Tự tạo bảng danh sách con nếu DB chưa có."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS collections ("
            "id INT AUTO_INCREMENT PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
            "name VARCHAR(80) NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "UNIQUE KEY uk_col_user_name (user_id, name), "
            "CONSTRAINT fk_col_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        cur.execute(
            "CREATE TABLE IF NOT EXISTS collection_places ("
            "collection_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, place_id INT NOT NULL, "
            "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "PRIMARY KEY (collection_id, place_id), "
            "CONSTRAINT fk_cp_col FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE, "
            "CONSTRAINT fk_cp_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


@app.on_event("startup")
def start_ingredient_scan():
    stop = Event()
    worker = Thread(target=poll_missing_ingredients, args=(stop,), daemon=True,
                    name="ingredient-scan")
    app.state.ingredient_scan_stop = stop
    app.state.ingredient_scan_worker = worker
    worker.start()

@app.on_event("startup")
def ensure_curated_review_sources():
    """curated_reviews.source: ENUM cũ -> VARCHAR (thêm nguồn mới khỏi phải ALTER nữa) + cột source_name."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT COLUMN_NAME, DATA_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='curated_reviews'",
            (MYSQL["database"],),
        )
        cols = {r[0].lower(): str(r[1]).lower() for r in cur.fetchall()}
        if not cols:
            return
        if cols.get("source") == "enum":
            cur.execute("ALTER TABLE curated_reviews MODIFY source VARCHAR(30) NOT NULL DEFAULT 'other'")
        if "source_name" not in cols:
            cur.execute("ALTER TABLE curated_reviews ADD COLUMN source_name VARCHAR(60) NULL AFTER source")
        conn.commit()
    except mysql.connector.Error as e:
        print("[curated_reviews migrate]", e)
    finally:
        cur.close()
        conn.close()


@app.on_event("startup")
def ensure_place_menu_columns():
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='places'",
            (MYSQL["database"],),
        )
        have = {r[0].lower() for r in cur.fetchall()}
        if not have:
            return
        if "phone" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN phone VARCHAR(60) NULL")
        if "menu_notes" not in have:
            cur.execute("ALTER TABLE places ADD COLUMN menu_notes TEXT NULL")
        conn.commit()
    finally:
        cur.close()
        conn.close()
@app.on_event("startup")
def ensure_dish_roles():
    """Cột dishes.dish_role/role_source + places.extra_price_*; rồi chạy nền phân loại món cũ
    (món chính / phụ / nước / topping) và tính lại khoảng giá chỉ theo món chính."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    try:
        ensure_dish_role_schema(conn, MYSQL["database"])
    except mysql.connector.Error as e:
        print("[dish_roles schema]", e)
        return
    finally:
        conn.close()
    stop = Event()
    app.state.dish_role_stop = stop
    Thread(target=dish_role_backfill, args=(stop,), daemon=True, name="dish-roles").start()


@app.on_event("startup")
def ensure_contribution_tables():
    """Cột places.note / contributed_by, bảng contribute_events (rate limit), place_reports (báo sai)."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    try:
        ensure_contribution_schema(conn, MYSQL["database"])
        ensure_place_admin_schema(conn)
    except mysql.connector.Error as e:
        print("[CONTRIBUTION SCHEMA]", e)
    finally:
        conn.close()


@app.on_event("shutdown")
def stop_ingredient_scan():
    app.state.ingredient_scan_stop.set()
    app.state.ingredient_scan_worker.join()


def _public_user(row: dict) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "avatar_url": row.get("avatar_url"),
    }


def _save_avatar_file(raw: bytes, user_id: str) -> str:
    """Mở lại bằng Pillow (chặn file giả ảnh), cắt vuông 256x256, lưu JPEG."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, (256, 256), Image.LANCZOS)
    name = f"{user_id}_{int(time.time())}.jpg"
    img.save(AVATAR_DIR / name, "JPEG", quality=88)
    return f"/uploads/avatars/{name}"


def _delete_avatar_file(url: Optional[str]):
    if url and url.startswith("/uploads/avatars/"):
        try:
            (AVATAR_DIR / Path(url).name).unlink(missing_ok=True)
        except OSError:
            pass



@app.get("/users/me")
def get_me(user: dict = Depends(current_user)):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, email, name, avatar_url FROM users WHERE id=%s", (user["id"],))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Khong tim thay tai khoan")
        return {**_public_user(row), "is_admin": row["email"].lower() in ADMIN_EMAILS}
    finally:
        cur.close()
        conn.close()


@app.post("/users/me/avatar")
async def upload_avatar(file: UploadFile = File(...), user: dict = Depends(current_user)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Chi nhan file anh")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "File anh rong")
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(400, "Anh toi da 5MB")
    try:
        new_url = await run_in_threadpool(_save_avatar_file, raw, user["id"])
    except Exception:
        raise HTTPException(400, "Khong doc duoc file anh (jpeg/png/webp)")

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT avatar_url FROM users WHERE id=%s", (user["id"],))
        old = (cur.fetchone() or {}).get("avatar_url")
        cur.execute("UPDATE users SET avatar_url=%s WHERE id=%s", (new_url, user["id"]))
        conn.commit()
        cur.execute("SELECT id, email, name, avatar_url FROM users WHERE id=%s", (user["id"],))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    _delete_avatar_file(old)
    return {"ok": True, "user": _public_user(row)}


@app.delete("/users/me/avatar")
def reset_avatar(user: dict = Depends(current_user)):
    """Về avatar mặc định."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT avatar_url FROM users WHERE id=%s", (user["id"],))
        old = (cur.fetchone() or {}).get("avatar_url")
        cur.execute("UPDATE users SET avatar_url=NULL WHERE id=%s", (user["id"],))
        conn.commit()
        cur.execute("SELECT id, email, name, avatar_url FROM users WHERE id=%s", (user["id"],))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    _delete_avatar_file(old)
    return {"ok": True, "user": _public_user(row)}

class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@app.patch("/users/me")
def update_me(body: NameIn, user: dict = Depends(current_user)):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Ten khong duoc de trong")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("UPDATE users SET name=%s WHERE id=%s", (name, user["id"]))
        conn.commit()
        cur.execute("SELECT id, email, name, avatar_url FROM users WHERE id=%s", (user["id"],))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Khong tim thay tai khoan")
        return {"ok": True, "user": _public_user(row)}
    finally:
        cur.close()
        conn.close()

# ---------------------------------------------------------------- dinh vi dia chi
GEO_UA = "hcmus-an-gi/1.0 (student project)"


# Độ chính xác: house = tới số nhà/toà nhà; street = chỉ tới tuyến đường; area = phường/quận (rất lệch)
PRECISION_RANK = {"house": 3, "street": 2, "area": 1}
MAX_PLACE_FROM_CAMPUS_M = 3000  # quán cách cổng trường xa hơn -> kết quả định vị sai


def _near_campus(lat: float, lng: float, campus: Optional[str]) -> bool:
    gates = CAMPUS_GATES.get(campus or "", []) or [g for gs in CAMPUS_GATES.values() for g in gs]
    return any(haversine(lat, lng, g["lat"], g["lng"]) <= MAX_PLACE_FROM_CAMPUS_M for g in gates)


def _google_geocode(address: str) -> list[dict]:
    """Google Geocoding API (chỉ khi có GOOGLE_MAPS_API_KEY trong .env server)."""
    key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
    if not key:
        return []
    import requests

    r = requests.get(
        "https://maps.googleapis.com/maps/api/geocode/json",
        params={"address": address, "key": key, "region": "vn", "language": "vi",
                "bounds": "10.3,106.3|11.2,107.1"},
        timeout=8,
    )
    data = r.json()
    if data.get("status") not in ("OK", "ZERO_RESULTS"):
        print(f"[GEOCODE] Google status={data.get('status')}")
        return []
    level = {"ROOFTOP": "house", "RANGE_INTERPOLATED": "house", "GEOMETRIC_CENTER": "street", "APPROXIMATE": "area"}
    out = []
    for res in data.get("results", []):
        loc = res["geometry"]["location"]
        prec = level.get(res["geometry"].get("location_type"), "area")
        if prec == "street" and "route" not in res.get("types", []) and "street_address" not in res.get("types", []):
            prec = "area"
        out.append({"lat": loc["lat"], "lng": loc["lng"], "precision": prec, "provider": "google",
                    "label": res.get("formatted_address", "")})
    return out


_last_nominatim = [0.0]


_GENERIC_ADDR = {"hem", "ngo", "ngach", "kiet", "duong", "pho", "so", "phuong", "quan", "huyen", "thanh", "thanh pho",
                 "tp", "ho", "chi", "minh", "hcm", "tphcm", "khu", "viet", "nam", "q", "p", "f"}


def _addr_tokens(text: str) -> set[str]:
    folded = unicodedata.normalize("NFD", text.lower())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn").replace("đ", "d")
    return {t for t in re.findall(r"[a-z0-9]+", folded) if t not in _GENERIC_ADDR and not t.isdigit()}


def _nominatim(q: str, original: Optional[str] = None) -> list[dict]:
    """Nominatim (OSM), tối đa 1 request/giây theo chính sách sử dụng."""
    import requests

    wait = 1.1 - (time.time() - _last_nominatim[0])
    if wait > 0:
        time.sleep(wait)
    _last_nominatim[0] = time.time()
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"format": "jsonv2", "limit": 3, "countrycodes": "vn", "q": q, "addressdetails": 1,
                "viewbox": "106.3,11.2,107.1,10.3", "bounded": 1},
        headers={"User-Agent": GEO_UA, "Accept-Language": "vi"},
        timeout=8,
    )
    r.raise_for_status()
    out = []
    for d in r.json():
        addr = d.get("address") or {}
        kind = d.get("addresstype") or d.get("type") or ""
        if addr.get("house_number"):
            prec = "house"
        elif kind in ("building", "house", "amenity", "shop", "restaurant", "cafe", "fast_food", "tourism", "leisure"):
            # Điểm POI có tên: chỉ tin khi tên POI trùng phần lớn từ khoá người dùng nhập
            # (tránh "Ký túc xá khu A" khớp nhầm "Đình thần Linh Trung")
            want = _addr_tokens((original or q).split(",")[0])
            got_name = _addr_tokens(d.get("name") or "")
            prec = "house" if want and len(want & got_name) >= max(1, (len(want) + 1) // 2) else "area"
        elif kind in ("road", "street", "residential", "pedestrian", "footway", "service", "path", "living_street"):
            prec = "street"
        else:
            prec = "area"
        # Tên đường kết quả phải trùng tên đường người dùng nhập (vd "Phường 4" không được coi là số nhà 4)
        first = (original or q).split(",")[0]
        street_q = _addr_tokens(re.sub(r"^\s*(?:hẻm|hem|ngõ|ngách|kiệt)?\s*[\d/a-zA-Z]*\d[\d/a-zA-Z]*\s*", "", first, flags=re.I))
        road = _addr_tokens(addr.get("road") or "")
        if prec != "area" and street_q and road and not (street_q & road):
            prec = "area"
        out.append({"lat": float(d["lat"]), "lng": float(d["lon"]), "precision": prec, "provider": "nominatim",
                    "label": d.get("display_name", "")})
    return out


def geocode_address(address: str, campus: Optional[str] = None) -> Optional[dict]:
    """Địa chỉ -> {lat, lng, precision, provider, label} tốt nhất gần trường, hoặc None.
    Thứ tự: Google Geocoding (nếu có key) -> Nominatim (đầy đủ, rồi rút gọn số hẻm/ngách).
    Kết quả rút gọn bị hạ độ chính xác. Raise 503 nếu không gọi được dịch vụ nào."""
    import requests

    base = " ".join(address.split())
    low = base.lower()
    has_city = any(k in low for k in ("hồ chí minh", "ho chi minh", "hcm", "tphcm", "sài gòn", "sai gon"))
    full = base + ("" if has_city else ", Thành phố Hồ Chí Minh")

    candidates: list[dict] = []
    net_errors = 0
    try:
        candidates += _google_geocode(full)
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"[GEOCODE] Google lỗi: {exc}")

    if not any(c["precision"] == "house" and _near_campus(c["lat"], c["lng"], campus) for c in candidates):
        cleaned = re.sub(r"\b(\d+)[A-Za-z]?(?:\s*[/\\]\s*\d+[A-Za-z]?)+", r"\1", base)  # 12/3/4 -> 12
        suffix = "" if has_city else ", Thành phố Hồ Chí Minh"
        tries = [(full, False)]
        if cleaned != base:
            tries.append((cleaned + suffix, True))
        # rút gọn dần (bỏ số nhà/hẻm ở đầu) để vẫn có vị trí GỢI Ý cho bước ghim bản đồ
        parts = [x.strip() for x in cleaned.split(",") if x.strip()]
        for i in (1, 2):
            if len(parts) > i:
                tries.append((", ".join(parts[i:]) + suffix, True))
        for q, reduced in tries:
            try:
                got = _nominatim(q, base)
            except (requests.RequestException, ValueError) as exc:
                print(f"[GEOCODE] Nominatim lỗi: {exc}")
                net_errors += 1
                continue
            for c in got:
                if reduced and c["precision"] == "house":
                    c["precision"] = "street"  # đã bỏ số hẻm -> chỉ còn đúng tới đường
                candidates.append(c)
            if any(c["precision"] == "house" for c in got) or any(_near_campus(c["lat"], c["lng"], campus) for c in candidates):
                break
        if net_errors == len(tries) and not candidates:
            raise HTTPException(503, "Không gọi được dịch vụ định vị địa chỉ. Kiểm tra mạng.")

    near = [c for c in candidates if _near_campus(c["lat"], c["lng"], campus)]
    if not near:
        return None
    return max(near, key=lambda c: (PRECISION_RANK[c["precision"]], c["provider"] == "google"))


_GOOGLE_HOST = re.compile(r"(^|\.)google\.[a-z.]+$")
_SHORT_HOSTS = ("maps.app.goo.gl", "goo.gl")
_COORD_PATTERNS = [
    r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)",  # ghim cua dia diem (chinh xac nhat)
    r"@(-?\d+\.\d+),(-?\d+\.\d+)",
    r"[?&](?:q|ll|query|destination|center)=(-?\d+\.\d+),\s*(-?\d+\.\d+)",
]


def _is_google_host(host: Optional[str]) -> bool:
    h = (host or "").lower()
    return h in _SHORT_HOSTS or bool(_GOOGLE_HOST.search(h))


def _parse_coords(url: str):
    text = urllib.parse.unquote(url)
    for pat in _COORD_PATTERNS:
        m = re.search(pat, text)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if 8 <= lat <= 24 and 102 <= lng <= 110:  # trong khoang Viet Nam
                return lat, lng
    return None


def coords_from_maps_url(url: str):
    """Link Google Maps (day du hoac rut gon maps.app.goo.gl) -> (lat, lng) hoac None."""
    url = url.strip()
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not _is_google_host(u.hostname):
        return None
    got = _parse_coords(url)
    if got:
        return got
    if (u.hostname or "").lower() in _SHORT_HOSTS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 hcmus-an-gi"})
            with urllib.request.urlopen(req, timeout=8) as r:
                final = r.geturl()
            if _is_google_host(urllib.parse.urlparse(final).hostname):
                return _parse_coords(final)
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None
    return None




def resolve_location(address: str, lat, lng, maps_url: Optional[str] = None, campus: Optional[str] = None):
    """Trả về (lat, lng, approx, source). Ưu tiên: ghim trên bản đồ > link Google Maps > địa chỉ.
    Địa chỉ chỉ định vị được tới tuyến đường/khu vực -> 422 code=needs_pin kèm vị trí gợi ý,
    frontend mở bản đồ để người dùng ghim đúng chỗ (không lưu toạ độ gần đúng)."""
    def check(la: float, ln: float, what: str):
        if not _near_campus(la, ln, campus):
            raise HTTPException(422, f"Vị trí {what} cách trường hơn {MAX_PLACE_FROM_CAMPUS_M // 1000} km — kiểm tra lại.")

    if lat is not None and lng is not None:
        check(lat, lng, "đã ghim")
        return lat, lng, False, "client"
    if maps_url and maps_url.strip():
        got = coords_from_maps_url(maps_url)
        if not got:
            raise HTTPException(
                422,
                "Không đọc được toạ độ từ link Google Maps. Hãy dán link đầy đủ của quán "
                "(Chia sẻ > Sao chép liên kết) hoặc ghim vị trí trên bản đồ.",
            )
        check(got[0], got[1], "trong link Google Maps")
        return got[0], got[1], False, "maps_link"
    got = geocode_address(address, campus)
    if not got:
        raise HTTPException(
            422,
            {"code": "needs_pin", "message": "Không định vị được địa chỉ này gần trường. "
             "Hãy ghim vị trí quán trên bản đồ hoặc dán link Google Maps.", "lat": None, "lng": None,
             "precision": None},
        )
    if got["precision"] != "house":
        raise HTTPException(
            422,
            {"code": "needs_pin",
             "message": ("Địa chỉ chỉ định vị được tới tuyến đường" if got["precision"] == "street"
                         else "Địa chỉ chỉ định vị được tới phường/quận")
             + " — vị trí có thể lệch vài trăm mét. Hãy ghim đúng cửa quán trên bản đồ (đã đặt sẵn ở vị trí gợi ý).",
             "lat": got["lat"], "lng": got["lng"], "precision": got["precision"]},
        )
    return got["lat"], got["lng"], False, f"address:{got['provider']}"


class GeocodeIn(BaseModel):
    address: str = Field(min_length=4, max_length=255)
    campus: Literal["q5", "lang"]


@app.post("/geocode")
def geocode_preview(body: GeocodeIn):
    """Xem trước vị trí của địa chỉ (để người dùng kiểm tra/ghim lại trước khi gửi)."""
    got = geocode_address(body.address, body.campus)
    if not got:
        return {"found": False}
    return {"found": True, **got}


def derive_prices(pmin, pmax, dishes, cuisine=None, place_name=None):
    """Bo trong gia -> lay min/max tu gia MON CHINH (bo nuoc uong / topping / mon phu).
    Tra (lo, hi, extra_lo, extra_hi); 0 = chua ro."""
    pr = split_price_ranges(dishes, cuisine, place_name)
    lo = pmin if pmin is not None else pr["main_lo"]
    hi = pmax if pmax is not None else (pr["main_hi"] or lo)
    return lo, max(hi, lo), pr["extra_lo"], pr["extra_hi"]

def _parse_ings(v) -> list[str]:
    if not v:
        return []
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []


def _clean_ings(items) -> list[str]:
    seen, out = set(), []
    for x in items or []:
        s = str(x).strip().lower()[:60]
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out[:20]

def fetch_menu(cur, place_ids):
    """Load menu rows from the canonical dishes table."""
    dishes: dict[int, list] = {}
    meta: dict[int, dict] = {}
    if not place_ids:
        return dishes, meta
    fmt = ",".join(["%s"] * len(place_ids))
    try:
        cur.execute(
            f"SELECT id, place_id, name, price, description, image_url, ingredients, dish_role "
            f"FROM dishes WHERE place_id IN ({fmt}) AND is_available = 1 "
            f"ORDER BY FIELD(COALESCE(dish_role,'main'),'main','side','drink','topping'), id",
            list(place_ids),
        )
        for d in cur.fetchall():
            dishes.setdefault(d["place_id"], []).append(
                {
                    "id": d["id"],
                    "name": d["name"],
                    "category": ROLE_LABELS.get(d.get("dish_role") or "main"),
                    "role": d.get("dish_role") or "main",
                    "price": d["price"],
                    "note": d["description"],
                    "ingredients": _parse_ings(d["ingredients"]),
                    "image_url": d["image_url"],
                }
            )
    except Exception:
        pass
    try:
        cur.execute(
            f"SELECT id, phone, menu_notes FROM places WHERE id IN ({fmt})",
            list(place_ids),
        )
        for r in cur.fetchall():
            if r["phone"] or r["menu_notes"]:
                meta[r["id"]] = {"phone": r["phone"], "hours": None, "notes": r["menu_notes"]}
    except Exception:
        pass
    # Phone and free-form menu metadata are not part of the canonical schema.
    return dishes, meta


from services.dish_match import any_dish_matches, dish_matches
from services.place_admin import (
    MAX_PER_REQUEST as DELETE_MAX, build_filter, check_confirm_token, ensure_place_admin_schema, find_places,
    hard_delete, make_confirm_token, soft_delete,
)
from services.contribution import (
    REPORT_KINDS, check_rate_db, describe_edits, ensure_contribution_schema, find_duplicates, log_update,
    place_trust, record_rate_db,
)
from services.walking import CAMPUS_GATES, campus_distances, origin_distances, gate_by_id

# Toạ độ gốc = cổng chính của từng cơ sở (OSM). Khoảng cách thật tính theo cổng gần nhất (services/walking.py).
CAMPUSES = {
    "q5": {"lat": CAMPUS_GATES["q5"][0]["lat"], "lng": CAMPUS_GATES["q5"][0]["lng"], "short": "Quan 5"},
    "lang": {"lat": CAMPUS_GATES["lang"][0]["lat"], "lng": CAMPUS_GATES["lang"][0]["lng"], "short": "Lang DH"},
}


def get_conn():
    try:
        return mysql.connector.connect(**MYSQL)
    except mysql.connector.Error as e:
        raise HTTPException(503, f"MySQL khong ket noi duoc: {e}")


def haversine(a_lat, a_lng, b_lat, b_lng):
    r = 6371000.0
    d_lat = math.radians(b_lat - a_lat)
    d_lng = math.radians(b_lng - a_lng)
    s = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(a_lat))
        * math.cos(math.radians(b_lat))
        * math.sin(d_lng / 2) ** 2
    )
    return 2 * r * math.asin(min(1.0, math.sqrt(s)))


def make_token(user_id: str, email: str, ev: bool = False) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "ev": ev,
        "exp": datetime.utcnow() + timedelta(days=7),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")



class SignUpIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    name: str = Field(min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@app.post("/auth/signup")
def signup(body: SignUpIn):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id FROM users WHERE email = %s", (body.email.lower(),))
        if cur.fetchone():
            raise HTTPException(400, "Email da duoc dung")
        uid = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO users (id, email, name, password_hash) VALUES (%s, %s, %s, %s)",
            (uid, body.email.lower(), body.name.strip(), hash_password(body.password)),
        )
        conn.commit()
        token = make_token(uid, body.email.lower())
        return {
            "token": token,
            "user": {"id": uid, "email": body.email.lower(), "name": body.name.strip(), "avatar_url": None},
        }
    finally:
        cur.close()
        conn.close()


@app.post("/auth/login")
def login(body: LoginIn):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM users WHERE email = %s", (body.email.lower(),))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Chưa có tài khoản")
        if not verify_password(body.password, row["password_hash"] or ""):
            raise HTTPException(401, "Sai tài khoản hoặc mật khẩu")
        token = make_token(row["id"], row["email"], bool(row.get("email_verified")))
        return {
            "token": token,
            "user": {
                **_public_user(row),
                "email_verified": bool(row.get("email_verified")),
            },
        }
    finally:
        cur.close()
        conn.close()
class FirebaseIn(BaseModel):
    id_token: str
GOOGLE_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")


def _find_google_place_id(name: str, address: str, lat: float, lng: float) -> Optional[str]:
    r = httpx.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={"X-Goog-Api-Key": GOOGLE_KEY, "X-Goog-FieldMask": "places.id"},
        json={
            "textQuery": f"{name} {address}",
            "languageCode": "vi",
            "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": 200.0}},
        },
        timeout=8,
    )
    r.raise_for_status()
    places = r.json().get("places") or []
    return places[0]["id"] if places else None


_GREVIEW_CACHE: dict[int, tuple[float, dict]] = {}
GREVIEW_TTL = 12 * 3600  # Places API (có reviews) tính phí theo lượt -> giữ kết quả 12 giờ


@app.get("/places/{place_id}/google-reviews")
def google_reviews(place_id: int):
    hit = _GREVIEW_CACHE.get(place_id)
    if hit and time.time() - hit[0] < GREVIEW_TTL:
        return hit[1]
    try:
        out = _google_reviews_uncached(place_id)
    except httpx.HTTPError as e:
        print("[GOOGLE REVIEWS]", type(e).__name__, e)
        raise HTTPException(502, "Không lấy được đánh giá từ Google Maps lúc này")
    _GREVIEW_CACHE[place_id] = (time.time(), out)
    return out


def _google_reviews_uncached(place_id: int) -> dict:
    if not GOOGLE_KEY:
        raise HTTPException(503, "Chua cau hinh GOOGLE_MAPS_API_KEY")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT name, address, lat, lng, google_place_id FROM places WHERE id=%s", (place_id,))
        p = cur.fetchone()
        if not p:
            raise HTTPException(404, "Khong tim thay quan")
        gid = p["google_place_id"]
        if not gid:
            gid = _find_google_place_id(p["name"], p["address"].split(" | ")[0], float(p["lat"]), float(p["lng"]))
            if not gid:
                return {"found": False, "reviews": []}
            cur.execute("UPDATE places SET google_place_id=%s WHERE id=%s", (gid, place_id))
            conn.commit()
    finally:
        cur.close()
        conn.close()

    r = httpx.get(
        f"https://places.googleapis.com/v1/places/{gid}",
        headers={
            "X-Goog-Api-Key": GOOGLE_KEY,
            "X-Goog-FieldMask": "rating,userRatingCount,googleMapsUri,reviews",
        },
        params={"languageCode": "vi"},
        timeout=8,
    )
    r.raise_for_status()
    d = r.json()
    return {
        "found": True,
        "rating": d.get("rating"),
        "count": d.get("userRatingCount"),
        "url": d.get("googleMapsUri"),
        "reviews": [
            {
                "author": (x.get("authorAttribution") or {}).get("displayName"),
                "rating": x.get("rating"),
                "when": x.get("relativePublishTimeDescription"),
                "text": ((x.get("text") or {}).get("text")),
            }
            for x in d.get("reviews", [])
        ],
    }

@app.post("/auth/firebase")
def firebase_login(body: FirebaseIn):
    if not firebase_admin._apps:
        raise HTTPException(503, "Server chua cau hinh Firebase (FIREBASE_SERVICE_ACCOUNT)")
    try:
        d = fb_auth.verify_id_token(body.id_token, clock_skew_seconds=10)
    except Exception as e:
            print("[FIREBASE VERIFY ERROR]", type(e).__name__, e)
            raise HTTPException(401, "Token Firebase không hợp lệ")
    uid, email = d["uid"], (d.get("email") or "").lower()
    fb_name = d.get("name") or email.split("@")[0]
    ev = bool(d.get("email_verified"))
    conn = get_conn(); cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name, avatar_url FROM users WHERE firebase_uid=%s", (uid,))
        row = cur.fetchone()
        if not row:
            cur.execute("SELECT id, name, avatar_url FROM users WHERE email=%s", (email,))
            legacy = cur.fetchone()
            if legacy:
                if not ev:
                    raise HTTPException(403, "Hay xac minh email truoc khi lien ket tai khoan cu")
                row = legacy
        if row:
            user_id = row["id"]
            name = row["name"] or fb_name          # ưu tiên tên trong DB
            avatar_url = row.get("avatar_url")
            cur.execute("UPDATE users SET firebase_uid=%s, email_verified=%s WHERE id=%s", (uid, ev, user_id))
        else:
            user_id = str(uuid.uuid4())
            name, avatar_url = fb_name, None
            cur.execute("INSERT INTO users (id,email,name,password_hash,firebase_uid,email_verified) "
                        "VALUES (%s,%s,%s,'',%s,%s)", (user_id, email, name, uid, ev))
        conn.commit()
        return {"token": make_token(user_id, email, ev),
                "user": {"id": user_id, "email": email, "name": name,
                         "avatar_url": avatar_url, "email_verified": ev}}
    finally:
        cur.close(); conn.close()
_catalog_names: dict[str, tuple[str, ...]] = {}


@app.get("/places")
def list_places(
   campus: str = "q5",
    budget: Optional[int] = None,
    radius_m: Optional[int] = None,
    food: Optional[str] = None,
    cuisine: Optional[str] = None,

):
    if campus not in CAMPUSES:
        raise HTTPException(400, "campus phai la q5 hoac lang")
    origin = CAMPUSES[campus]
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        sql = (
            "SELECT id, name, campus, lat, lng, alley_entrance_lat, alley_entrance_lng, "
            "price_min, price_max, extra_price_min, extra_price_max, cuisine, address, note, hours_text AS hours, image_url "
            "FROM places WHERE campus = %s AND is_active = 1"
        )
        params: list[Any] = [campus]
        if budget is not None:
            sql += " AND price_min <= %s"
            params.append(budget)

        food_target = food or cuisine
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
        dish_names: dict[int, list[str]] = {}
        if rows:
            fmt = ",".join(["%s"] * len(rows))
            try:
                cur.execute(
                    f"SELECT place_id, name FROM dishes "
                    f"WHERE place_id IN ({fmt}) AND is_available = 1",
                    [r["id"] for r in rows],
                )
                for d in cur.fetchall():
                    dish_names.setdefault(d["place_id"], []).append(d["name"])
            except Exception:
                pass
        if food_target:
            # Khớp theo NGUYÊN TỪ + tôn trọng dấu (services/dish_match.py) trên tên quán, loại hình VÀ thực đơn.
            # "phở" không còn ra "phô mai", "cơm" không ra "cốm", "mì" không ra "bánh mì".
            def _hay(r):
                return [r["name"], r.get("cuisine") or "", *dish_names.get(r["id"], [])]
            exact_phrases, fallback_tokens = extract_search_keywords(food_target)
            phrases = exact_phrases or [food_target.strip()]
            hit = [r for r in rows if any(any_dish_matches(ph, _hay(r)) for ph in phrases)]
            # Cụm đầy đủ ra 0 quán -> nới sang từng từ đơn (VD "bún bò xào" -> "bún", "bò", "xào")
            if not hit and fallback_tokens:
                hit = [r for r in rows if any(any_dish_matches(tk, _hay(r)) for tk in fallback_tokens)]
            rows = hit
    finally:
        cur.close()
        conn.close()

    if budget is None and not food_target:
        _catalog_names[campus] = tuple({row["name"] for row in rows} |
                                       {name for menu in dish_names.values() for name in menu})
        register_food_names(name for menu in dish_names.values() for name in menu)

    # Quãng ĐI BỘ thật từ cổng gần nhất (cache MySQL); OSRM lỗi -> chim bay, kind="straight"
    walk: dict[int, dict] = {}
    if rows:
        conn = get_conn()
        try:
            walk = campus_distances(conn, campus, rows)
        except Exception as exc:  # không để lỗi định tuyến làm hỏng danh sách quán
            print(f"[WALK] {type(exc).__name__}: {exc}")
        finally:
            conn.close()

    out = []
    for p in rows:
        lat, lng = float(p["lat"]), float(p["lng"])
        w = walk.get(p["id"])
        meters = w["meters"] if w else haversine(origin["lat"], origin["lng"], lat, lng)
        if radius_m is not None and meters > radius_m:
            continue
        out.append(
            {
                "id": p["id"],
                "name": p["name"],
                "campus": p["campus"],
                "lat": lat,
                "lng": lng,
                "price_min": int(p["price_min"]),
                "price_max": int(p["price_max"]),
                "extra_price_min": int(p.get("extra_price_min") or 0),
                "extra_price_max": int(p.get("extra_price_max") or 0),
                "cuisine": p["cuisine"],
                **_split_address(p["address"], p.get("note")),
                "hours": p["hours"],
                "meters": round(meters),
                "distance_kind": w["kind"] if w else "straight",
                "gate_id": w["gate"] if w else None,
                "dish_names": dish_names.get(p["id"], []),
                "image_url": p.get("image_url"),
            }
        )
    out.sort(key=lambda x: x["meters"])
    return out

def _split_address(address: Optional[str], note: Optional[str]) -> dict:
    """Dữ liệu cũ lưu "địa chỉ | ghi chú" chung 1 cột -> tách ra khi trả về."""
    addr = address or ""
    if not note and " | " in addr:
        addr, note = addr.split(" | ", 1)
    return {"address": addr.strip(), "note": (note or "").strip() or None}


class DistancesIn(BaseModel):
    campus: Literal["q5", "lang"]
    origin_lat: Optional[float] = Field(default=None, ge=-90, le=90)
    origin_lng: Optional[float] = Field(default=None, ge=-180, le=180)
    place_ids: Optional[list[int]] = Field(default=None, max_length=500)


@app.get("/campuses")
def list_campuses():
    """Cổng trường (OSM) dùng làm điểm xuất phát khi chưa có GPS."""
    return {k: {"gates": v} for k, v in CAMPUS_GATES.items()}


@app.post("/distances")
def walking_distances(body: DistancesIn):
    """Quãng đi bộ thật tới các quán của 1 cơ sở.
    Không gửi origin (hoặc origin là cổng trường) -> tính từ cổng GẦN NHẤT, có cache.
    Gửi origin GPS -> tính từ vị trí đó (cache ngắn hạn trong RAM)."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        sql = ("SELECT id, lat, lng, alley_entrance_lat, alley_entrance_lng FROM places "
               "WHERE campus=%s AND is_active=1")
        params: list[Any] = [body.campus]
        if body.place_ids:
            sql += f" AND id IN ({','.join(['%s'] * len(body.place_ids))})"
            params += body.place_ids
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        gps = body.origin_lat is not None and body.origin_lng is not None
        if gps:
            if haversine(body.origin_lat, body.origin_lng, CAMPUSES[body.campus]["lat"], CAMPUSES[body.campus]["lng"]) > 15000:
                raise HTTPException(400, "Vị trí cách trường hơn 15 km")
            res = origin_distances(conn, body.campus, body.origin_lat, body.origin_lng, rows)
        else:
            res = campus_distances(conn, body.campus, rows)
    finally:
        conn.close()
    return {
        "campus": body.campus,
        "origin": "gps" if gps else "gate",
        "items": [
            {"place_id": pid, "meters": v["meters"], "seconds": v["seconds"], "kind": v["kind"],
             "via_alley": v["via_alley"], "gate": gate_by_id(v["gate"])}
            for pid, v in sorted(res.items(), key=lambda kv: kv[1]["meters"])
        ],
    }

ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}

def is_admin(user: dict) -> bool:
    return bool(user.get("ev")) and str(user.get("email", "")).lower() in ADMIN_EMAILS

def admin_user(user: dict = Depends(verified_user)) -> dict:
    if user["email"].lower() not in ADMIN_EMAILS:
        raise HTTPException(403, "Chi admin moi duoc thao tac")
    return user

class CuratedReviewIn(BaseModel):
    place_id: int
    source: Literal[
        "google_maps", "facebook", "tiktok", "foody",
        "grabfood", "shopeefood", "befood", "threads", "instagram", "youtube", "lemon8",
        "other",
    ] = "other"
    # Tên nguồn tự nhập khi source = "other" (VD: "Voz", "Blog ABC")
    source_name: Optional[str] = Field(default=None, max_length=60)
    author_name: str = Field(default="Ẩn danh", max_length=120)
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    body: str = Field(min_length=2, max_length=1000)
    source_url: Optional[str] = Field(default=None, max_length=500)
    reviewed_at: Optional[date] = None

class ReviewIn(BaseModel):
    place_id: int
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=4, max_length=500)


# Tầng 1 chỉ chặn từ CHẮC CHẮN tục/xúc phạm. Câu chê quán (dở, mặn, đắt, "lừa đảo" tính tiền) để Gemini xét.
_TOXIC_ALWAYS = {
    "đm", "dm", "đkm", "dkm", "đcm", "dcm", "vcl", "vkl", "vl", "cc", "clm", "đéo", "lồn", "cặc", "buồi",
    "địt", "đĩ", "shit", "fuck", "fucking", "wtf",
}
_TOXIC_PHRASES = ("súc vật", "mất dạy", "khốn nạn", "chết tiệt", "óc chó", "đồ chó")
# Viết che: đ**, đ.m, d.m, đ m, f*ck, sh*t
_TOXIC_MASKED = re.compile(r"(?<!\w)(?:đ\W*m(?!\w)|d\.m(?!\w)|đ\*+|f\*+ck|sh\*+t|c\*+c|c\*+t|l\*+n|đ\*+o)", re.I)
# Viết rời từng chữ để lách lọc: "d e o", "f.u.c.k", "đ-m"
_SPACED_LETTERS = re.compile(r"(?<!\w)(?:\w[\s.\-_*]+){1,5}\w(?!\w)")
_SPACED_TOXIC = {"deo", "đeo", "đéo", "fuck", "dm", "đm", "dcm", "đcm", "vcl", "vkl", "clm", "dit", "địt", "lon", "lồn", "cac", "cặc", "shit"}
# "cút" là món ("trứng cút", "chim cút") chứ không phải chửi
_CUT_FOOD = re.compile(r"(?:trứng|chim|cút)\s+cút|cút\s+(?:lộn|chiên|nướng|rô ti|quay|kho|luộc)")
# Từ chỉ tục khi viết CÓ DẤU; bản không dấu trùng từ thường (ngủ/ngu, lớn/lồn, cắt/cút, buổi/buồi, các/cặc, đẹo...)
_TOXIC_IF_ACCENTED_TEXT = {"ngu", "cút"}
_SPAM_PATTERNS = [
    r"(https?://|www\.|\.com\b|\.vn\b|\.net\b|t\.me/|zalo\.me/)",  # link quảng cáo
    r"(0\d{9,10}|\+84\d{9,10})",                                  # số điện thoại
    r"(0\d{2,3}[\s.]?[\dx*]{3}[\s.]?[\dx*]{3,4}\b)",              # SĐT che bớt "0909xxxxxx", "090 123 4567"
    r"\b(?:inbox|ib|zalo|telegram|tele|kết bạn|ket ban)\b.*\b(?:mua|bán|ban|giảm|giam|sale|khuyến mãi|khuyen mai|tặng|tang|order)\b"
    r"|\b(?:mua|bán|giảm|sale|khuyến mãi|tặng|order)\b.*\b(?:inbox|ib|zalo|telegram)\b",
    r"(.)\1{6,}",                                                  # lặp 1 ký tự >= 7 lần (vd: aaaaaaa); "ngonnnn" vẫn ok
    r"^[^a-zA-ZÀ-ỹ0-9]+$",                                         # chỉ toàn ký tự đặc biệt/emoji
]


def _has_vietnamese_marks(text: str) -> bool:
    return any(unicodedata.category(ch) == "Mn" for ch in unicodedata.normalize("NFD", text)) or "đ" in text.lower()


def classify_review_moderation(text: str) -> str:
    """Trả về 'clean' | 'spam' | 'toxic' (Tầng 1: Rule/Regex -> Tầng 2: Gemini Flash)."""
    raw = text.strip()
    low = unicodedata.normalize("NFC", raw.lower())

    # Tầng 1: Lọc nhanh Toxic & Spam rõ ràng
    tokens = set(re.findall(r"\w+", low))
    if tokens & _TOXIC_ALWAYS or any(ph in low for ph in _TOXIC_PHRASES) or _TOXIC_MASKED.search(low):
        return "toxic"
    for m in _SPACED_LETTERS.finditer(low):
        if re.sub(r"[\s.\-_*]", "", m.group(0)) in _SPACED_TOXIC:
            return "toxic"
    # "cút" tự nó đã có dấu -> chửi, trừ khi là món (trứng cút, chim cút)
    if "cút" in tokens and not _CUT_FOOD.search(low):
        return "toxic"
    if "ngu" in tokens and _has_vietnamese_marks(low.replace("ngu", "")):
        return "toxic"

    for pat in _SPAM_PATTERNS:
        if re.search(pat, low):
            return "spam"

    # Chuỗi vô nghĩa toàn phụ âm kiểu "asdfghjkl" hoặc toàn số "123456"
    letters = re.sub(r"[^a-zA-ZÀ-ỹ]", "", low)
    if len(letters) < 2:
        return "spam"

    # Tầng 2: Gọi Gemini phân loại ngữ nghĩa (nếu có GEMINI_API_KEY)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        prompt = (
            "Phân loại bình luận đánh giá quán ăn sau đây thành ĐÚNG 1 nhãn: CLEAN, SPAM hoặc TOXIC.\n"
            "- CLEAN: Nhận xét về món ăn, giá cả, phục vụ, không gian (LƯU Ý: chê quán dở, mặn, mắc, phục vụ chậm, dơ vẫn là CLEAN).\n"
            "- SPAM: Quảng cáo, chứa link/SĐT, ký tự vô nghĩa, nội dung không liên quan đến ăn uống.\n"
            "- TOXIC: Chửi thề, xúc phạm nhân phẩm, thù ghét, đe dọa.\n"
            "Chỉ trả lời đúng 1 từ: CLEAN hoặc SPAM hoặc TOXIC.\n"
            f"Bình luận: {raw}"
        )
        try:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite')}:generateContent?key={api_key}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=5.0,
            )
            if r.status_code == 200:
                ans = (
                    r.json()
                    .get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                    .lower()
                )
                for label in ("toxic", "spam", "clean"):
                    if label in ans:
                        return label
        except Exception:
            pass

    return "clean"


@app.get("/places/{place_id}/curated-reviews")
def list_curated_reviews(place_id: int):
    conn = get_conn(); cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, source, source_name, author_name, rating, body, source_url, reviewed_at "
            "FROM curated_reviews WHERE place_id=%s ORDER BY id DESC LIMIT 50",
            (place_id,),
        )
        return cur.fetchall()
    finally:
        cur.close(); conn.close()


@app.post("/curated-reviews")
def add_curated_review(body: CuratedReviewIn, user: dict = Depends(admin_user)):
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO curated_reviews (place_id, source, source_name, author_name, rating, body, source_url, reviewed_at, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (body.place_id, body.source,
             ((body.source_name or "").strip() or None) if body.source == "other" else None,
             body.author_name.strip() or "Ẩn danh", body.rating,
             body.body.strip(), body.source_url, body.reviewed_at, user["id"]),
        )
        conn.commit()
        return {"ok": True, "id": cur.lastrowid}
    finally:
        cur.close(); conn.close()

@app.delete("/curated-reviews/{review_id}")
def delete_curated_review(review_id: int, user: dict = Depends(admin_user)):
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("DELETE FROM curated_reviews WHERE id=%s", (review_id,))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close(); conn.close()


@app.get("/reviews")
def list_reviews(place_id: Optional[int] = None):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        if place_id:
            cur.execute(
                "SELECT r.id, r.place_id, r.rating, r.body, "
                "COALESCE(r.moderation_status, 'clean') AS moderation_status, "
                "r.created_at, u.name AS author_name "
                "FROM reviews r JOIN users u ON u.id = r.user_id WHERE r.place_id = %s "
                "ORDER BY r.id DESC LIMIT 50",
                (place_id,),
            )
        else:
            cur.execute(
                "SELECT r.id, r.place_id, r.rating, r.body, "
                "COALESCE(r.moderation_status, 'clean') AS moderation_status, "
                "r.created_at, u.name AS author_name "
                "FROM reviews r JOIN users u ON u.id = r.user_id ORDER BY r.id DESC LIMIT 100"
            )
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


# Mỗi tài khoản được gửi tối đa REVIEW_LIMIT_PER_PLACE đánh giá cho cùng 1 quán.
REVIEW_LIMIT_PER_PLACE = 5

# Điểm của quán = trung bình mọi review SẠCH (spam/toxic không tính).
_RATING_SQL = (
    "SELECT ROUND(AVG(r.rating), 2) AS avg, COUNT(*) AS n FROM reviews r "
    "WHERE r.place_id = %s AND COALESCE(r.moderation_status, 'clean') = 'clean'"
)


def _refresh_place_rating(cur, place_id: int) -> None:
    """Cập nhật places.rating_avg / rating_count (dùng cho xếp hạng phía server)."""
    cur.execute(_RATING_SQL, (place_id,))
    row = cur.fetchone()
    avg, n = (row["avg"], row["n"]) if isinstance(row, dict) else row
    cur.execute("UPDATE places SET rating_avg=%s, rating_count=%s WHERE id=%s", (avg or 0, n or 0, place_id))


@app.on_event("startup")
def refresh_all_place_ratings():
    """Đồng bộ điểm cho các review cũ đã có trong DB."""
    try:
        conn = mysql.connector.connect(**MYSQL)
    except mysql.connector.Error:
        return
    cur = conn.cursor()
    try:
        cur.execute("SELECT DISTINCT place_id FROM reviews")
        for (pid,) in cur.fetchall():
            _refresh_place_rating(cur, pid)
        conn.commit()
    except mysql.connector.Error as e:
        print("[RATING REFRESH]", e)
    finally:
        cur.close()
        conn.close()


@app.get("/reviews/summary")
def reviews_summary():
    """{place_id: {avg, count}} — mọi review sạch của quán."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT r.place_id, ROUND(AVG(r.rating), 2) AS avg, COUNT(*) AS n FROM reviews r "
            "WHERE COALESCE(r.moderation_status, 'clean') = 'clean' "
            "GROUP BY r.place_id"
        )
        return {str(r["place_id"]): {"avg": float(r["avg"]), "count": int(r["n"])} for r in cur.fetchall()}
    finally:
        cur.close()
        conn.close()


@app.get("/reviews/mine")
def my_review(place_id: int, user: dict = Depends(current_user)):
    """Các đánh giá của chính mình ở 1 quán (mới nhất trước) + giới hạn số lượt."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, place_id, rating, body, COALESCE(moderation_status, 'clean') AS moderation_status, created_at "
            "FROM reviews WHERE place_id=%s AND user_id=%s ORDER BY id DESC",
            (place_id, user["id"]),
        )
        rows = cur.fetchall()
        for row in rows:
            row["created_at"] = _iso_or_none(row["created_at"])
        return {"count": len(rows), "limit": REVIEW_LIMIT_PER_PLACE, "reviews": rows}
    finally:
        cur.close()
        conn.close()


@app.post("/reviews")
def add_review(body: ReviewIn, user: dict = Depends(verified_user)):
    """Mỗi người tối đa REVIEW_LIMIT_PER_PLACE review / quán; mỗi lần gửi là 1 review mới."""
    clean_body = body.body.strip()
    status = classify_review_moderation(clean_body)
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id FROM places WHERE id=%s", (body.place_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Không tìm thấy quán")
        cur.execute(
            "SELECT COUNT(*) FROM reviews WHERE place_id=%s AND user_id=%s",
            (body.place_id, user["id"]),
        )
        used = cur.fetchone()[0] or 0
        if used >= REVIEW_LIMIT_PER_PLACE:
            raise HTTPException(
                409, f"Bạn đã gửi đủ {REVIEW_LIMIT_PER_PLACE} đánh giá cho quán này."
            )
        cur.execute(
            "INSERT INTO reviews (place_id, user_id, rating, body, moderation_status) "
            "VALUES (%s, %s, %s, %s, %s)",
            (body.place_id, user["id"], body.rating, clean_body, status),
        )
        _refresh_place_rating(cur, body.place_id)
        conn.commit()
        return {"ok": True, "moderation_status": status, "used": used + 1, "limit": REVIEW_LIMIT_PER_PLACE}
    finally:
        cur.close()
        conn.close()


@app.get("/saves")
def list_saves(user: dict = Depends(current_user)):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT place_id FROM saves WHERE user_id = %s", (user["id"],))
        return [r["place_id"] for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


@app.post("/saves/{place_id}")
def toggle_save(place_id: int, user: dict = Depends(current_user)):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT 1 FROM saves WHERE user_id = %s AND place_id = %s",
            (user["id"], place_id),
        )
        if cur.fetchone():
            cur.execute(
                "DELETE FROM saves WHERE user_id = %s AND place_id = %s",
                (user["id"], place_id),
            )
            conn.commit()
            return {"saved": False}
        cur.execute(
            "INSERT INTO saves (user_id, place_id) VALUES (%s, %s)",
            (user["id"], place_id),
        )
        conn.commit()
        return {"saved": True}
    finally:
        cur.close()
        conn.close()

class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@app.get("/collections")
def list_collections(user: dict = Depends(current_user)):
    conn = get_conn(); cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name FROM collections WHERE user_id=%s ORDER BY id", (user["id"],))
        cols = cur.fetchall()
        cur.execute("SELECT collection_id, place_id FROM collection_places WHERE user_id=%s", (user["id"],))
        by_col: dict[int, list[int]] = {}
        for r in cur.fetchall():
            by_col.setdefault(r["collection_id"], []).append(r["place_id"])
        return [{**c, "place_ids": by_col.get(c["id"], [])} for c in cols]
    finally:
        cur.close(); conn.close()


@app.post("/collections")
def create_collection(body: CollectionIn, user: dict = Depends(current_user)):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Ten danh sach khong duoc de trong")
    conn = get_conn(); cur = conn.cursor()
    try:
        try:
            cur.execute("INSERT INTO collections (user_id, name) VALUES (%s,%s)", (user["id"], name))
        except mysql.connector.IntegrityError:
            raise HTTPException(400, "Ten danh sach da ton tai")
        conn.commit()
        return {"id": cur.lastrowid, "name": name, "place_ids": []}
    finally:
        cur.close(); conn.close()


@app.delete("/collections/{collection_id}")
def delete_collection(collection_id: int, user: dict = Depends(current_user)):
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("DELETE FROM collections WHERE id=%s AND user_id=%s", (collection_id, user["id"]))
        conn.commit()
        return {"ok": True}   # quán vẫn còn trong danh sách lớn
    finally:
        cur.close(); conn.close()


@app.post("/collections/{collection_id}/places/{place_id}")
def toggle_in_collection(collection_id: int, place_id: int, user: dict = Depends(current_user)):
    conn = get_conn(); cur = conn.cursor()
    try:
        cur.execute("SELECT 1 FROM collections WHERE id=%s AND user_id=%s", (collection_id, user["id"]))
        if not cur.fetchone():
            raise HTTPException(404, "Khong tim thay danh sach")
        cur.execute("SELECT 1 FROM collection_places WHERE collection_id=%s AND place_id=%s",
                    (collection_id, place_id))
        if cur.fetchone():
            cur.execute("DELETE FROM collection_places WHERE collection_id=%s AND place_id=%s",
                        (collection_id, place_id))
            conn.commit()
            return {"in": False}
        cur.execute("SELECT 1 FROM saves WHERE user_id=%s AND place_id=%s", (user["id"], place_id))
        if not cur.fetchone():
            raise HTTPException(400, "Hay luu quan truoc khi them vao danh sach con")
        cur.execute("INSERT INTO collection_places (collection_id, user_id, place_id) VALUES (%s,%s,%s)",
                    (collection_id, user["id"], place_id))
        conn.commit()
        return {"in": True}
    finally:
        cur.close(); conn.close()

class HistoryIn(BaseModel):
    campus: str
    budget: Optional[int]
    radius_m: Optional[int]
    query: str


@app.get("/history")
def list_history(user: dict = Depends(current_user)):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, campus, budget, radius_m, required_dish, query_text AS query, result_count, created_at FROM search_history "
            "WHERE user_id = %s ORDER BY id DESC LIMIT 10",
            (user["id"],),
        )
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


@app.post("/history")
def add_history(body: HistoryIn, user: dict = Depends(current_user)):
    if body.campus not in CAMPUSES:
        raise HTTPException(400, "campus khong hop le")
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO search_history (user_id, campus, budget, radius_m, query_text) "
            "VALUES (%s, %s, %s, %s, %s)",
            (user["id"], body.campus, body.budget, body.radius_m, body.query[:300]),
        )
        # Chỉ giữ 10 lần tìm mới nhất của user, xóa các lần cũ hơn
        cur.execute(
            "DELETE FROM search_history WHERE user_id = %s AND id NOT IN ("
            "  SELECT id FROM ("
            "    SELECT id FROM search_history WHERE user_id = %s ORDER BY id DESC LIMIT 10"
            "  ) AS keep_rows"
            ")",
            (user["id"], user["id"]),
        )
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


CAMPUS_Q5 = re.compile(r"\bquan\s*5(?!\d)|\bq\.?\s*5(?!\d)|nguyen van cu|\bnvc\b", re.I)
CAMPUS_LANG = re.compile(r"lang|linh trung|thu duc", re.I)
def normalize_text(text: str) -> str:
    text = text.lower().replace("đ", "d")

    text = unicodedata.normalize("NFD", text)

    text = "".join(
        char
        for char in text
        if unicodedata.category(char) != "Mn"
    )

    return text

def parse_radius(text: str):
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|m|met)\b", text, re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    meters = int(n * 1000) if m.group(2).lower() == "km" else int(n)
    return meters if meters > 0 else None



_CHAT_MAX_CHARS = 1000      # tin nhắn dài hơn bị cắt (mỗi lượt Gemini tính theo độ dài)
_MAX_BUDGET = 10_000_000    # > 10 triệu/người coi như gõ nhầm
_MAX_RADIUS_M = 50_000      # > 50 km thì không còn là "quanh trường"


class ChatBody(BaseModel):
    message: str
    campus: Optional[str] = None
    budget: Optional[int] = None  # Upper bound in VND
    budget_min: Optional[int] = None
    budget_unlimited: bool = False
    budget_is_default: Optional[bool] = False
    radius_m: Optional[int] = None
    radius_unlimited: bool = False
    radius_is_default: Optional[bool] = False
    food_name: Optional[str] = None
    place_name: Optional[str] = None
    preference: Optional[str] = None
    cuisine: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)  # <-- THÊM DÒNG NÀY
    suggested_foods: list[str] = Field(default_factory=list)
    distance_mode: Literal["radius", "walking"] = "walking"  # mặc định quãng đi bộ thật; "radius" khi người dùng nói "đường chim bay"
    sort_order: Optional[Literal["near", "price_asc", "price_desc"]] = None
    open_at: Optional[int] = Field(default=None, ge=0, lt=1440)
    pending_action: Optional[Literal["confirm_emotion_search"]] = None
    # Emotion context
    emotion: Optional[dict] = None
    emotion_turn: Optional[int] = None
    turn_count: Optional[int] = None


_IDEA_SKIP_HEAD = re.compile(r"^(?:quán|quan|tiệm|tiem|nhà|nha|bếp|bep|cô|co|chú|chu|bà|ba|ông|ong|dì|di|anh|chị|chi)\b", re.I)
_RESULT_LIMIT = re.compile(
    r"(?:chỉ|còn|còn lại|lấy|gợi ý|hiện|tối đa|top|cho (?:mình|tôi|em|tui))\s+(?:lại\s+)?(\d{1,2})\s*quán"
    r"|(?<![\d.,])(\d{1,2})\s*quán\s+(?:thôi|thui|là đủ|là được|đủ rồi)"
)
_IDEA_ASK = re.compile(r"\b(?:goi y|de xuat|recommend)\b.*\bmon\b|\bmon (?:an )?khac\b|\bnen an (?:mon )?gi\b|\bdoi mon\b")


def _catalog_dish_heads(campus: Optional[str]) -> list[str]:
    """Các 'đầu món' phổ biến nhất trong thực đơn đang có ("phở bò", "cơm tấm"...), nhiều quán bán trước."""
    from collections import Counter
    names = _catalog_names.get(campus or "", ()) or tuple(n for c in _catalog_names.values() for n in c)
    count: Counter[str] = Counter()
    for name in names:
        words = name.strip().lower().split()
        if len(words) >= 2 and not _IDEA_SKIP_HEAD.match(name.strip()):
            count[" ".join(words[:2])] += 1
    return [head for head, _ in count.most_common()]


def _dish_ideas(candidates: list[str], campus: Optional[str], n: int, avoid: list[str]) -> list[str]:
    """Giữ món không dính dị ứng / món vừa tìm và CÓ trong thực đơn; thiếu thì bù bằng món phổ biến trong DB."""
    def blocked(dish: str) -> bool:
        return any(a and (dish_matches(a, dish) or dish_matches(dish, a)) for a in avoid)
    catalog = _catalog_names.get(campus or "", ()) or tuple(x for c in _catalog_names.values() for x in c)
    ideas: list[str] = []
    for dish in candidates:
        dish = dish.strip()
        if not dish or blocked(dish) or any(dish_matches(dish, i) or dish_matches(i, dish) for i in ideas):
            continue
        if catalog and not any_dish_matches(dish, catalog):
            continue  # Gemini gợi ý món không quán nào bán -> bỏ, tránh danh sách rỗng
        ideas.append(dish)
    for head in _catalog_dish_heads(campus):
        if len(ideas) >= n:
            break
        if not blocked(head) and not any(dish_matches(head, i) or dish_matches(i, head) for i in ideas):
            ideas.append(head)
    return ideas[:n]


def _build_emotion_reply(intent: dict) -> tuple[Optional[str], list[str]]:
    """
    Tạo câu trả lời cảm xúc nếu intent là emotion_based_food_suggestion.
    Trả về None nếu không cần trả lời cảm xúc.
    """
    emotion = intent.get("emotion")
    if not emotion or not isinstance(emotion, dict):
        return None, []

    category = emotion.get("category")

    suggestions = {
        "sadness": ("Ngày buồn thế này, một tô phở nóng hay chút súp nghe cũng dễ chịu.", ["phở", "súp"]),
        "stress": ("Chạy deadline căng thật. Bạn có thể thử một tô bún hoặc một phần cơm cho bữa này.", ["bún", "cơm"]),
        "tiredness": ("Mệt rồi thì mình nghĩ tới món dễ ăn như phở hoặc cơm nóng.", ["phở", "cơm"]),
        "happiness": ("Vui vậy thì thử bánh xèo để đổi vị nha!", ["bánh xèo"]),
        "celebration": ("Chúc mừng bạn nhé! Một bữa lẩu nghe hợp với dịp tự thưởng này.", ["lẩu"]),
        "boredom": ("Nếu muốn đổi vị một chút, bạn thử bánh mì hoặc một tô bún nhé.", ["bánh mì", "bún"]),
        "comfort": ("Nếu muốn ăn gì ấm bụng, bạn thử cháo hoặc súp nhé.", ["cháo", "súp"]),
    }
    return suggestions.get(category, (None, []))



def _resolve_search_offer(message: str):
    """Return the decision and any search details following a confirmation."""
    clean = unicodedata.normalize("NFC", message).strip().rstrip(".!? ").strip()
    normalized = normalize_text(clean)
    polite = r"(?:\s+(?:a|nhe|nha|di|luon))*"
    if re.fullmatch(r"(?:khong(?: muon| can)?|ko|k|thoi|khoi|no(?: thanks)?|nope)" + polite, normalized):
        return "decline", ""
    replacement = re.match(r"^(?:khong|ko|k|thoi)\s*[,;:]\s*(?=\S)", normalized)
    if replacement:
        return "replace", clean[replacement.end():]
    yes = r"(?:(?:minh|toi)\s+)?(?:co|muon|yes|yeah|yep|sure|ok(?:ay)?|dong y|duoc|u|uh|vang|da)" + polite
    if re.fullmatch(yes, normalized):
        return "accept", ""
    details = r"(?:find|within|under|over|at|tim|an|o|q5|quan 5|lang|voi|trong|ban kinh|cach|pham vi|duoi|tren|tu|tam|khoang|toi da|toi thieu|it nhat|ngan sach|gia)\b|[<>≤≥\d]"
    prefix = re.match(yes + rf"(?:\s*[,!:]\s*|\s+(?={details}))", normalized)
    if prefix:
        return "accept", clean[prefix.end():]
    return None, clean


# Sở thích gắn với món (khác chế độ ăn chay/mặn của người dùng)
_DISH_ATTR_PREFS = {"cay", "khong_cay", "it_cay", "thanh_dam"}


_chat_events: dict[str, list[float]] = {}
CHAT_PER_MINUTE = 20


@app.post("/chat")
def chat(body: ChatBody, request: Request):
    # /chat không cần đăng nhập nhưng mỗi lượt gọi Gemini -> chặn spam làm cạn quota (theo IP)
    ip = _client_ip(request)
    now = time.time()
    q = [t for t in _chat_events.get(ip, []) if now - t < 60]
    if len(q) >= CHAT_PER_MINUTE:
        raise HTTPException(429, "Bạn nhắn hơi nhanh, đợi vài giây rồi thử lại nhé.")
    q.append(now)
    _chat_events[ip] = q
    updates: dict = {}
    if len(body.message) > _CHAT_MAX_CHARS:
        updates["message"] = body.message[:_CHAT_MAX_CHARS]
    # Trạng thái do client gửi lên: số âm / vô lý thì bỏ (không tin client)
    for key, cap in (("budget", _MAX_BUDGET), ("budget_min", _MAX_BUDGET), ("radius_m", _MAX_RADIUS_M)):
        value = getattr(body, key)
        if value is not None and not (0 < value <= cap):
            updates[key] = None
    if body.campus is not None and body.campus not in CAMPUSES:
        updates["campus"] = None
    if len(body.allergies) > 30 or any(len(a) > 40 for a in body.allergies):
        updates["allergies"] = [a for a in body.allergies if 0 < len(a) <= 40][:30]
    if updates:
        body = body.model_copy(update=updates)
    return _chat_turn(body, regex_only=False)


_ALLERGY_CLAUSES = (
    r"(?:bị\s+)?dị\s*ứng\s+(?:với\s+)?[^,.!?;]+",
    r"(?<!\w)(?:không|ko|k)\s+ăn\s+(?:được\s+|đc\s+)?[^,.!?;]+",
    r"kiêng\s+(?:ăn\s+)?[^,.!?;]+",
    r"tránh\s+(?:món\s+có\s+)?[^,.!?;]+",
)


def _mask_allergy_clauses(text: str) -> str:
    """Che mệnh đề dị ứng để "không ăn được hải sản hoặc trứng" không bị hiểu thành tên món / món thay thế."""
    for pat in _ALLERGY_CLAUSES:
        text = re.sub(pat, ",", text, flags=re.I)
    return text


def _chat_turn(body: ChatBody, *, regex_only: bool):
    if regex_only:
        msg = body.message
        letters = [c for c in msg if c.isalpha()]
        # GÕ TOÀN CHỮ HOA: regex tách tên quán dựa vào chữ hoa đầu từ -> đưa về chữ thường
        if len(letters) >= 6 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
            msg = msg.lower()
        # "1 xị", "2 chục", "nửa cây số", "cs2"... -> dạng chuẩn regex hiểu được
        body = body.model_copy(update={"message": normalize_slang(msg)})

    previous = {
        "campus": body.campus,
        "budget_min": None if body.budget_is_default else body.budget_min,
        "budget": None if body.budget_is_default else body.budget,
        "budget_unlimited": body.budget_unlimited,
        "budget_is_default": body.budget_is_default or False,
        "radius_m": None if body.radius_is_default else body.radius_m,
        "radius_unlimited": body.radius_unlimited,
        "radius_is_default": body.radius_is_default or False,
        "food_name": body.food_name,
        "place_name": body.place_name,
        "preference": body.preference,
        "cuisine": body.cuisine,
        "keywords": body.keywords,
        # Truyền emotion context từ frontend vào ngữ cảnh hội thoại
        "emotion": body.emotion,
        "emotion_turn": body.emotion_turn,
        "turn_count": body.turn_count or 0,
        "allergies": list(body.allergies)
    }

    decision, message = (None, body.message)
    if body.pending_action:
        decision, message = _resolve_search_offer(body.message)
    # A radius refines the offered dishes. Parse it separately so neither the model
    # nor the fallback can mistake "trong vòng" for the name of a replacement dish.
    offer_radius = None
    if body.suggested_foods:
        message = unicodedata.normalize("NFC", message)
        distance = re.search(
            r"(?<!\w)(?:(?:(?:voi|chi|o) )?(?:trong(?: vong| pham vi| khoang cach| ban kinh)?|ban kinh|khoang cach|cach(?: truong)?|pham vi)\s+)?"
            r"(?:(?:duoi|toi da|khoang|tam)\s+)?\d+(?:[.,]\d+)?\s*(?:km|met|m)\b", normalize_text(message),
        )
        if distance:
            offer_radius = parse_radius(distance[0])
            message = (message[:distance.start()] + " " + message[distance.end():]).strip(" ,.!?")
            if normalize_text(message) in ("nhe", "nha", "thoi", "a"):
                message = ""
            if body.pending_action:
                decision = decision or "accept"
    choice = ordinal_choice(message, body.suggested_foods) if body.suggested_foods else None
    if choice == "":
        return {**body.model_dump(exclude={"message"}), "ready": False,
                "reply": "Bạn chọn giúp mình một trong các món: " + ", ".join(body.suggested_foods) + " nhé."}
    # Bộ lọc phụ (cay/chay, sắp xếp, đi bộ, giờ mở, nhóm người) bằng regex CHỈ dùng ở nhánh dự phòng.
    # Có Gemini thì gửi nguyên câu cho Gemini hiểu, regex không chen vào / không cắt bớt câu.
    if regex_only:
        message, modifiers = search_modifiers(message)
    else:
        modifiers = {}
    pref_mentioned = False  # lượt này người dùng có nhắc sở thích (cay/chay/...) không
    if body.pending_action and (choice or CAMPUS_Q5.search(normalize_text(message)) or CAMPUS_LANG.search(normalize_text(message))):
        decision = decision or "accept"
    if decision:
        previous.update(emotion=None, emotion_turn=None)
    distance_mode = modifiers.get("distance_mode", body.distance_mode)
    sort_order = modifiers.get("sort_order", body.sort_order)
    open_at = modifiers.get("open_at", body.open_at)
    food_options = []
    generated_foods = []
    generated_reply = None
    idea_request: Optional[tuple[list[str], int]] = None  # (món Gemini gợi ý, số món muốn)
    result_limit: Optional[int] = None  # "chỉ 5 quán thôi" -> frontend chỉ hiện 5 quán
    pending_action = None
    normalized_message = normalize_text(message)
    any_dish = accepts_any_dish(normalized_message)
    unlimited = {f"{key}_unlimited": True for key, pattern in UNLIMITED_PATTERNS.items()
                 if pattern.search(normalized_message)}
    if not regex_only:
        try:
            extracted = ExtractedIntent() if (decision or modifiers or offer_radius is not None) and not message else extract_intent(message, previous)
            extracted = validate_intent(extracted)
            food_options = extracted.food_options
            pref_mentioned = extracted.preference is not None
            if extracted.distance_mode:
                distance_mode = extracted.distance_mode
            if extracted.group_size and extracted.group_size > 1 and (extracted.budget or extracted.budget_min):
                n = extracted.group_size
                extracted = extracted.model_copy(update={
                    "budget": extracted.budget // n if extracted.budget else None,
                    "budget_min": (extracted.budget_min + n - 1) // n if extracted.budget_min else None,
                })
            if "sort_order" not in modifiers and extracted.sort_order:
                sort_order = extracted.sort_order
            if "open_at" not in modifiers and extracted.open_at is not None:
                open_at = extracted.open_at
            result_limit = extracted.result_limit
            if extracted.wants_dish_ideas and not extracted.food_name and not (
                    extracted.emotion and extracted.intent == "emotion_based_food_suggestion"):
                idea_request = (list(extracted.suggested_foods), extracted.dish_count or 5)
                extracted = extracted.model_copy(update={"suggested_foods": [], "reply": None})
            if extracted.emotion and extracted.reply:
                candidate = extracted.reply.strip()
                if 0 < len(candidate) <= 500 and "?" not in candidate:
                    generated_foods = list(dict.fromkeys(
                        food.strip() for food in extracted.suggested_foods
                        if food.strip() and re.search(
                            r"(?<!\w)" + re.escape(food.strip()) + r"(?!\w)", candidate, re.I
                        )
                    ))[:2]
                    if generated_foods:
                        generated_reply = candidate
            intent = merge_context(previous, extracted.model_copy(update=unlimited))

        except Exception as exc:
            print(f"[INPUT UNDERSTANDING ERROR] {type(exc).__name__}: {exc}")
            names = [body.food_name, body.place_name, *body.suggested_foods]
            for catalog in _catalog_names.values():
                names.extend(catalog)
            translated = translate_for_regex(body.message, names)
            return _chat_turn(body.model_copy(update={"message": translated}), regex_only=True)
    else:
        # Fallback nhận diện dị ứng (khi Gemini offline)
        intent = previous.copy()
        merged_all = list(intent.get("allergies") or [])
        for a in _extract_allergies_fallback(message):
            if a not in merged_all:
                merged_all.append(a)
        intent["allergies"] = merged_all
        # Che các mệnh đề dị ứng để "không ăn được hải sản" không bị hiểu thành tên món
        food_message = _mask_allergy_clauses(message)
        # "cho mình 3 quán cơm tấm" -> bỏ cụm số quán trước khi tách tên món
        food_message = re.sub(_RESULT_LIMIT.pattern, " ", food_message, flags=re.I)
        # Chuyển văn bản về dạng không dấu để Regex dễ nhận diện

        # Giữ lại ngữ cảnh trước đó
        # Nhận diện địa điểm
        if CAMPUS_Q5.search(normalized_message):
            intent["campus"] = "q5"

        if CAMPUS_LANG.search(normalized_message):
            intent["campus"] = "lang"
        if re.search(r"\b(?:an\s+chay|do\s+chay|mon\s+chay|quan\s+chay|thuan\s+chay)\b", normalized_message):
            intent["preference"] = "chay"
        elif re.search(r"\b(?:an\s+man|do\s+man|mon\s+man|khong\s+an\s+chay)\b", normalized_message):
            intent["preference"] = "man"

        # Nhận diện ngân sách – dùng normalizer (hỗ trợ 200000, 200k, v.v.)
        food_res = fallback_extract_food(food_message)
        budget_message = message
        if food_res.place_name:
            budget_message = budget_message.replace(food_res.place_name, "", 1)
        low, high = parse_budget_bounds(normalize_text(budget_message))

        radius = parse_radius(normalized_message)

        # Fallback nhận diện món ăn (Food Understanding - không dùng danh sách cứng)
        budget_only = decision == "accept" and (low is not None or high is not None) and re.match(
            r"^(?:duoi|tren|tu|tam|khoang|toi da|toi thieu|it nhat|ngan sach|gia)\b|^[<>≤≥\d]", normalized_message
        ) and not re.search(r"\b(?:tim|an|mon|quan)\b", normalized_message)
        if food_res.food_name and not budget_only:
            intent["food_name"] = food_res.food_name
        if food_res.place_name:
            intent["place_name"] = food_res.place_name
        if food_res.preference:
            intent["preference"] = food_res.preference

        # Nếu đổi sang ăn chay/mặn mà không nêu món mới -> xóa food_name cũ hoặc từ bẩn
        if intent.get("food_name"):
            fn_clean = normalize_text(intent["food_name"]).strip()
            if fn_clean in {"man", "an man", "mon man", "do man", "thuc an man", "mon an man"}:
                intent["food_name"] = None
                intent.setdefault("preference", "man")
            elif fn_clean in {"chay", "an chay", "mon chay", "do chay", "thuc an chay", "mon an chay"}:
                intent["food_name"] = None
                intent.setdefault("preference", "chay")
            elif fn_clean in {"mon an", "do an", "thuc an"}:
                intent["food_name"] = None
        if not food_res.food_name and intent.get("preference") in ("chay", "man") and re.search(
            r"\b(?:an\s+chay|do\s+chay|mon\s+chay|an\s+man|do\s+man|mon\s+man)\b", normalized_message
        ):
            intent["food_name"] = None
        
        # Fallback nhận diện cảm xúc (khi Gemini offline)
        # So khớp theo TỪ: "duoi 35k" (dưới) không còn bị hiểu là "đuối", "500 met" không là "mệt"
        low_msg = message.lower()
        emo_cat = fallback_emotion(message)

        turn = (previous.get("turn_count") or 0) + 1
        intent["turn_count"] = turn

        if emo_cat and not re.search(r"\btim\b", normalized_message):
            wants_food = bool(re.search(r"(?<!\w)(?:ăn|an|món|mon|quán|quan|gợi ý|goi y)(?!\w)", low_msg))
            intent["intent"] = "emotion_based_food_suggestion"
            intent["emotion"] = {"category": emo_cat, "confidence": 0.85, "wants_food_suggestion": wants_food}
            intent["emotion_turn"] = turn

        merge_limits(intent, {"budget_min": low, "budget": high, "radius_m": radius, **unlimited})

        # Gemini lỗi + câu không chứa gì để tìm quán ("hello", "bạn tên gì", "1+1 bằng mấy")
        # -> trả lời lạc đề thay vì biến cả câu thành tên món / tìm lại kết quả cũ.
        got_something = any([
            food_res.food_name, food_res.place_name, food_res.preference, modifiers, decision, choice,
            any_dish, unlimited, offer_radius is not None, low is not None, high is not None, radius,
            CAMPUS_Q5.search(normalized_message), CAMPUS_LANG.search(normalized_message),
            merged_all != list(body.allergies or []), emo_cat, intent.get("preference") != previous.get("preference"),
            _RESULT_LIMIT.search(unicodedata.normalize("NFC", body.message).lower()), _IDEA_ASK.search(normalized_message),
            extract_allergy_removals(message) != ([], False),
        ])
        waiting_campus = bool(previous.get("food_name") or previous.get("place_name")) and not previous.get("campus")
        if not got_something and not waiting_campus and not body.suggested_foods:
            intent["intent"] = "other"

    # Rút lại dị ứng: "bỏ dị ứng tôm", "hết dị ứng rồi", "mình không dị ứng gì cả"
    removed, clear_all = extract_allergy_removals(body.message)
    if clear_all:
        intent["allergies"] = []
    elif removed:
        gone = set(canonical_allergen_list(removed)) | {r.lower() for r in removed}
        intent["allergies"] = [a for a in intent.get("allergies") or []
                               if str(a).lower() not in gone and (canonical_allergen_list([str(a)]) or [""])[0] not in gone]
    if offer_radius is not None:
        merge_limits(intent, {"radius_m": offer_radius})
    # Số vô lý ("99999999999999k", "99999999 km"): bỏ, để bot hỏi lại thay vì tìm với số đó
    for key, cap in (("budget", _MAX_BUDGET), ("budget_min", _MAX_BUDGET)):
        if intent.get(key) is not None and not (0 < intent[key] <= cap):
            intent[key] = None
    if intent.get("radius_m") is not None and not (0 < intent["radius_m"] <= _MAX_RADIUS_M):
        intent["radius_m"] = None
    if "group_bounds" in modifiers:
        low, high = modifiers["group_bounds"]
        merge_limits(intent, {"budget_min": low, "budget": high})
    if "preference" in modifiers:
        intent["preference"] = modifiers["preference"]
    # Đổi sang món khác mà không nhắc lại cay/không cay/thanh đạm -> bỏ sở thích thuộc về món cũ
    # (vd "mì cay" -> "cơm tấm" không còn lọc "cay"). Chế độ ăn chay/mặn vẫn giữ qua các lượt.
    new_food = normalize_text(intent.get("food_name") or "").strip()
    old_food = normalize_text(previous.get("food_name") or "").strip()
    # Nhánh Gemini: Gemini quyết định lượt này có nhắc sở thích không (extracted.preference != null).
    # Nhánh regex: dò từ khoá.
    if regex_only:
        pref_mentioned = "preference" in modifiers or bool(re.search(
            r"\bcay\b(?! so\b)|\bthanh dam\b|\bit dau mo\b", normalized_message
        ))
    mentions_attr = pref_mentioned
    if (new_food and new_food != old_food and not mentions_attr
            and intent.get("preference") in _DISH_ATTR_PREFS
            and intent.get("preference") == previous.get("preference")):
        intent["preference"] = None
    if re.search(r"\b(?:tim|kiem)\b", normalized_message) and re.search(r"\b(?:khong|ko|chang) (?:con )?(?:buon|met|vui|stress|chan)\b", normalized_message):
        intent.update(intent="search_food", emotion=None)
    if any_dish:
        intent.update(food_name=None, intent="search_food")
        food_options = []
    elif choice:
        intent["food_name"] = choice
    elif modifiers and normalize_text(intent.get("food_name") or "") in ("mon", "quan", "tim mon", "tim quan"):
        intent["food_name"] = previous.get("food_name")

    # "chỉ 5 quán thôi": regex bổ sung khi Gemini bỏ trống / nhánh regex. So trên chữ CÓ DẤU để
    # "quận 5" (bỏ dấu cũng thành "quan 5") không bị hiểu nhầm là số quán.
    if result_limit is None:
        m_limit = _RESULT_LIMIT.search(unicodedata.normalize("NFC", body.message).lower())
        if m_limit:
            n_limit = int(next(g for g in m_limit.groups() if g))
            result_limit = n_limit if 1 <= n_limit <= 20 else None
    if result_limit:
        # câu chỉ để thu gọn danh sách: không phải câu lạc đề, cũng không chứa tên món
        if intent.get("intent") == "other":
            intent["intent"] = "refine_search"
        new_food_name = intent.get("food_name") or ""
        if regex_only and new_food_name != (body.food_name or "") and re.search(r"\d|\bqu[aá]n\b", new_food_name, re.I):
            intent["food_name"] = body.food_name

    # Nhánh regex (Gemini lỗi): "gợi ý 5 món khác", "nên ăn gì" -> lấy món phổ biến trong DB
    if regex_only and idea_request is None and _IDEA_ASK.search(normalized_message):
        count = re.search(r"\b([1-8])\s*mon\b", normalized_message)
        idea_request = ([], int(count[1]) if count else 5)

    # Món đang tìm (thường giữ lại từ lượt trước) trùng với thứ người dùng vừa khai dị ứng
    # ("tìm cơm" -> "mình dị ứng với cơm") thì bỏ món đó, nếu không 2 điều kiện mâu thuẫn -> 0 quán.
    _food = (intent.get("food_name") or "").strip()
    if _food and any(dish_matches(str(a), _food) for a in (intent.get("allergies") or []) if str(a).strip()):
        intent["food_name"] = None
        food_options = [f for f in (food_options or []) if not any(
            dish_matches(str(a), f) for a in intent.get("allergies") or [])]

    idea_foods: list[str] = []
    if idea_request is not None:
        avoid = [str(a) for a in (intent.get("allergies") or [])]
        if body.food_name:
            avoid.append(body.food_name)  # "món khác" = khác món vừa tìm
        idea_foods = _dish_ideas(idea_request[0], intent.get("campus"), idea_request[1], avoid)
        if idea_foods:
            intent["food_name"] = None
            if intent.get("intent") == "other":
                intent["intent"] = "recommendation"

    # --- Guardrail kiểm tra chất vi lượng / phụ gia không thể xác minh ---
    raw_allergies = intent.get("allergies") or []
    unverifiable = find_unverifiable_allergens(raw_allergies)
    if unverifiable:
        bad_list = ", ".join(unverifiable)
        safe_remaining = [a for a in raw_allergies if a not in unverifiable]
        return {
            "ready": False,
            "blocked_by_guardrail": True,
            "campus": intent.get("campus"),
            "budget_min": intent.get("budget_min"),
            "budget": intent.get("budget"),
            "budget_unlimited": intent.get("budget_unlimited", False),
            "budget_is_default": intent.get("budget_is_default", False),
            "radius_m": intent.get("radius_m"),
            "radius_unlimited": intent.get("radius_unlimited", False),
            "radius_is_default": intent.get("radius_is_default", False),
            "food_name": intent.get("food_name"),
            "place_name": intent.get("place_name"),
            "preference": intent.get("preference"),
            "allergies": safe_remaining,
            "reply": (
                f"Vì lý do an toàn sức khỏe, HEANA không thể lọc chính xác các chất vi lượng/phụ gia như "
                f"**{bad_list}** do thực đơn quán ăn bình dân không công bố thành phần hóa học chi tiết. "
                f"Bạn vui lòng hỏi trực tiếp chủ quán trước khi gọi món nhé!"
            ),
            "emotion": intent.get("emotion"),
            "emotion_turn": intent.get("emotion_turn"),
            "turn_count": intent.get("turn_count"),
        }

    normalized_allergies = canonical_allergen_list(raw_allergies)
    
    # --- Xác định reply ---
    detected_intent = intent.get("intent", "search_food")
    food_display = intent.get("food_name") or ""

    # Trường hợp emotion-based: trả lời cảm xúc nếu không đủ thông tin tìm kiếm
    emotion_reply, fallback_foods = _build_emotion_reply(intent)
    suggested_foods = body.suggested_foods
    if any_dish or food_display or decision in ("decline", "replace"):
        suggested_foods = []
    or_message = _mask_allergy_clauses(message)
    raw_food = fallback_extract_food(or_message).food_name if re.search(r"\b(hoặc|hoac|hay)\b", or_message, re.I) else None
    if raw_food and not any_dish:
        alternatives = re.split(r"\s+(?:hoặc|hoac|hay)\s+", raw_food, flags=re.I)
        if len(alternatives) > 1:
            food_options = alternatives
    if food_options and not choice:
        suggested_foods = list(dict.fromkeys(dish.strip() for dish in food_options if dish.strip()))
        intent["food_name"] = None
        food_display = ""
    idea_reply = ""
    if idea_foods:
        suggested_foods = idea_foods
        food_display = ""
        listed = ", ".join(idea_foods[:-1]) + (" hoặc " if len(idea_foods) > 1 else "") + idea_foods[-1]
        avoid_note = f" (đã tránh {', '.join(normalized_allergies)})" if normalized_allergies else ""
        idea_reply = f"Bạn thử {len(idea_foods)} món này nhé{avoid_note}: {listed}."
    search_dishes = "các món trên" if idea_foods else (food_display or " hoặc ".join(suggested_foods))

    if (detected_intent == "other" and not emotion_reply and not modifiers and not decision) or re.search(r"\b(?:thoi tiet|troi co mua|du bao mua)\b", normalized_message):
        reply = "Mình có thể giúp bạn tìm món hoặc quán ăn gần trường. Bạn muốn ăn gì?"
        ready = False
    elif decision == "decline":
        reply = "Ừ, mình dừng tìm quán ở đây nhé."
        ready = False
    elif not decision and detected_intent == "emotion_based_food_suggestion" and emotion_reply and not intent.get("place_name"):
        reply = (generated_reply or emotion_reply) + " Mình tìm quán gần trường cho bạn nhé?"
        suggested_foods = generated_foods if generated_reply else fallback_foods
        if suggested_foods:
            intent["food_name"] = None
        pending_action = "confirm_emotion_search"
        ready = False

    elif not intent.get("campus") and not intent.get("place_name"):
        if search_dishes:
            reply = f"Bạn muốn tìm {search_dishes} ở cơ sở Quận 5 hay Làng Đại học?"
        else:
            reply = "Bạn muốn tìm quán ở cơ sở Quận 5 hay Làng Đại học?"
        ready = False

    elif not intent.get("budget_min") and not intent.get("budget") and not intent.get("budget_unlimited"):
        reply = "Ngân sách tối đa mỗi người của bạn là bao nhiêu?"
        ready = False

    elif not intent.get("radius_m") and not intent.get("radius_unlimited"):
        reply = "Bạn muốn tìm quán trong khoảng cách bao xa?"
        ready = False

    else:
        details = []
        if search_dishes:
            details.append(search_dishes if idea_foods else f"món {search_dishes}")
        if intent.get("place_name"):
            details.append(f"quán {intent['place_name']}")
        if intent.get("campus") in CAMPUSES:
            campus_label = "Quận 5" if intent["campus"] == "q5" else "Làng Đại học"
            details.append(f"khu vực {campus_label}")
        if intent.get("preference"):
            preference_label = {
                "khong_cay": "không cay",
                "it_cay": "ít cay",
                "thanh_dam": "thanh đạm",
                "chay": "ăn chay (loại bỏ thịt, cá, hải sản)",
                "man": "ăn mặn",
            }.get(intent["preference"], intent["preference"])
            details.append(f"chế độ {preference_label}")
        if open_at is not None:
            details.append(f"mở cửa lúc {open_at // 60:02d}:{open_at % 60:02d}")
        if sort_order:
            details.append({"near": "ưu tiên gần nhất", "price_asc": "giá thấp nhất trước", "price_desc": "giá cao nhất trước"}[sort_order])
        radius_label = "quãng đường đi bộ" if distance_mode == "walking" else "bán kính"
        if intent.get("budget_unlimited"):
            details.append("không giới hạn giá")
        else:
            low, high = intent.get("budget_min"), intent.get("budget")
            def vnd(value):
                return f"{value:,}đ".replace(",", ".")
            if low and high:
                details.append(f"ngân sách từ {vnd(low)} đến {vnd(high)}")
            elif low:
                details.append(f"ngân sách tối thiểu {vnd(low)}")
            else:
                details.append(f"ngân sách tối đa {vnd(high)}")
        if intent.get("radius_unlimited"):
            details.append("không giới hạn bán kính")
        else:
            details.append(f"{radius_label} {intent['radius_m']} m")
        if normalized_allergies:
                    details.append(f"tránh dị ứng {', '.join(normalized_allergies)}")
        reply = "Mình đã ghi nhận " + ", ".join(details) + "."
        ready = True
        if "group_bounds" in modifiers:
            reply += " Ngân sách tính theo mỗi người."
    if idea_reply and detected_intent != "emotion_based_food_suggestion" and decision != "decline":
        reply = idea_reply + " " + reply
    if result_limit and ready:
        reply += f" Mình chỉ hiện {result_limit} quán phù hợp nhất."
       
    return {
        "ready": ready,
        "distance_mode": distance_mode,
        "sort_order": sort_order,
        "open_at": open_at,
        "pending_action": pending_action,
        "suggested_foods": suggested_foods,
        "result_limit": result_limit,
        "campus": intent.get("campus"),
        "budget_min": intent.get("budget_min"),
        "budget": intent.get("budget"),
        "budget_unlimited": intent.get("budget_unlimited", False),
        "budget_is_default": intent.get("budget_is_default", False),
        "radius_m": intent.get("radius_m"),
        "radius_unlimited": intent.get("radius_unlimited", False),
        "radius_is_default": intent.get("radius_is_default", False),
        "food_name": intent.get("food_name"),
        "place_name": intent.get("place_name"),
        "preference": intent.get("preference"),
        "reply": reply,
        # Trả về emotion context để frontend lưu và gửi lại lượt sau
        "emotion": intent.get("emotion"),
        "emotion_turn": intent.get("emotion_turn"),
        "turn_count": intent.get("turn_count"),
        "allergies": normalized_allergies,
        "blocked_by_guardrail": False,
    }

class MenuMetaIn(BaseModel):
    phone: Optional[str] = Field(default=None, max_length=60)
    hours: Optional[str] = Field(default=None, max_length=255)
    notes: Optional[str] = None

class ContributeIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    campus: str
    lat: Optional[float] = None  # bo trong -> server tu dinh vi tu dia chi
    lng: Optional[float] = None
    maps_url: Optional[str] = Field(default=None, max_length=2000)  # link Google Maps (tuy chon)
    price_min: Optional[int] = Field(default=None, ge=0)  # bo trong -> AI/server tu tinh
    price_max: Optional[int] = Field(default=None, ge=0)
    cuisine: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=2)
    hours: str = Field(default="", max_length=255)
    note: Optional[str] = Field(default=None, max_length=500)
    menu_meta: Optional[MenuMetaIn] = None
    force: bool = False  # người dùng xác nhận "không phải quán trùng" -> bỏ qua cảnh báo gần trùng


@app.post("/places/contribute")
def contribute_place(
    body: ContributeIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(verified_user),
):
    """Đóng góp quán (không có menu)."""
    return _create_place(body, [], request, background_tasks, user)


def _client_ip(request: Request) -> str:
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return ip or (request.client.host if request.client else "unknown")


def _create_place(body, dishes: list, request: Request, background_tasks: BackgroundTasks, user: dict) -> dict:
    """Tạo quán (+ món): rate limit lưu DB -> định vị -> chống trùng -> INSERT, ghi người đóng góp."""
    if body.campus not in CAMPUSES:
        raise HTTPException(400, "campus phai la q5 hoac lang")
    if body.price_min is not None and body.price_max is not None and body.price_max < body.price_min:
        raise HTTPException(400, "Giá đến phải lớn hơn hoặc bằng giá từ")
    name = body.name.strip()
    ip = _client_ip(request)
    dishes = [d for d in dishes if d.name.strip()][:150]  # bỏ dòng món để trống

    depth = queue_enter()
    try:
        if depth > 50:
            raise HTTPException(503, "Hệ thống đang tải cao. Thử lại sau.")
        conn = get_conn()
        cur = conn.cursor(dictionary=True)
        try:
            msg = None if is_admin(user) else check_rate_db(cur, user["id"], ip)  # admin: không giới hạn
            if msg:
                raise HTTPException(429, msg)

            lat, lng, approx, source = resolve_location(body.address, body.lat, body.lng, body.maps_url, body.campus)
            price_min, price_max, extra_min, extra_max = derive_prices(
                body.price_min, body.price_max, dishes, body.cuisine, name)

            cur.execute("SELECT id, name, address, lat, lng FROM places WHERE campus=%s "
                        "AND (is_active=1 OR review_status='pending')", (body.campus,))
            dupes = find_duplicates(cur.fetchall(), name, lat, lng)
            hard = [x for x in dupes if x["reason"] == "same_name"]
            if hard or (dupes and not body.force):
                raise HTTPException(409, {
                    "code": "duplicate",
                    "message": ("Quán này đã có trên HEANA." if hard
                                else "Có quán rất giống quán bạn đang thêm. Bạn kiểm tra giúp nhé."),
                    "can_force": not hard,
                    "candidates": dupes,
                })

            mm = body.menu_meta
            phone = (mm.phone.strip()[:60] or None) if mm and mm.phone else None
            menu_notes = (mm.notes.strip() or None) if mm and mm.notes else None
            hours = ((body.hours or "").strip() or ((mm.hours or "").strip() if mm else "") or None)
            cur.execute(
                """INSERT INTO places
                (name, campus, lat, lng, price_min, price_max, extra_price_min, extra_price_max, cuisine, address,
                 note, hours_text, phone, menu_notes, contributed_by, is_active, review_status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,'pending')""",
                (name, body.campus, lat, lng, price_min, price_max, extra_min, extra_max, body.cuisine.strip(),
                 body.address.strip()[:255], (body.note or "").strip()[:500] or None,
                 hours[:80] if hours else None, phone, menu_notes, user["id"]),
            )
            place_id = cur.lastrowid

            missing_ingredient_ids = []
            need_role_ai = False
            for d in dishes:
                ingredients = _clean_ings(d.ingredients)
                role = normalize_role(d.role)
                need_role_ai |= role is None
                cur.execute(
                    "INSERT INTO dishes (place_id, name, price, ingredients, description, image_url, dish_role, role_source) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (place_id, d.name.strip()[:180], d.price if d.price is not None else 0,
                     json.dumps(ingredients, ensure_ascii=False),
                     (d.note or d.category or "").strip()[:300] or None, None, role, "user" if role else None),
                )
                if not ingredients:
                    missing_ingredient_ids.append(cur.lastrowid)
            if dishes and body.price_min is None and body.price_max is None:
                pr = recompute_place_prices(cur, place_id)
                if pr.get("main_hi"):
                    price_min, price_max = pr["main_lo"], pr["main_hi"]
            record_rate_db(cur, user["id"], ip)
            conn.commit()
            if missing_ingredient_ids:
                background_tasks.add_task(analyze_dishes_background, missing_ingredient_ids)
            if need_role_ai:  # món người dùng tự nhập (không qua AI đọc menu) -> AI phân loại nền
                background_tasks.add_task(classify_place_background, place_id)
            return {
                "ok": True,
                "id": place_id,
                "lat": lat,
                "lng": lng,
                "approx_location": approx,
                "location_source": source,
                "price_min": price_min,
                "price_max": price_max,
                "dishes_saved": len(dishes),
                "review_status": "pending",  # ẩn tới khi admin duyệt
                "rate_limit": queue_stats(),
            }
        finally:
            cur.close()
            conn.close()
    finally:
        queue_leave()




_scan_events: dict[str, list[float]] = {}
SCAN_PER_HOUR = 20


def _scan_allowed(user_id: str) -> tuple[bool, str]:
    """Đọc menu tốn quota Gemini Vision: tối đa SCAN_PER_HOUR lần / giờ / tài khoản."""
    now = time.time()
    q = [t for t in _scan_events.get(user_id, []) if now - t < 3600]
    if len(q) >= SCAN_PER_HOUR:
        return False, f"Bạn đã đọc menu {SCAN_PER_HOUR} lần trong 1 giờ, thử lại sau nhé."
    q.append(now)
    _scan_events[user_id] = q
    return True, ""


@app.post("/menu/scan")
async def menu_scan(
    request: Request,
    files: list[UploadFile] = File(default=[]),
    file: Optional[UploadFile] = File(default=None),
    user: dict = Depends(verified_user),
):
    """Nhan 1..10 anh (cac trang cua cung 1 menu), Gemini Vision doc -> mon + gia + thong tin quan."""
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if not ip and request.client:
        ip = request.client.host
    ok, msg = (True, "") if is_admin(user) else _scan_allowed(user["id"])  # admin: không giới hạn
    if not ok:
        raise HTTPException(429, msg)

    uploads = list(files) + ([file] if file else [])
    if not uploads:
        raise HTTPException(400, "Chua co anh nao")
    if len(uploads) > 10:
        raise HTTPException(400, "Toi da 10 anh moi lan")

    images: list[tuple[bytes, str]] = []
    total = 0
    for up in uploads:
        mime = (up.content_type or "image/jpeg").lower()
        if not mime.startswith("image/"):
            raise HTTPException(400, "Chi nhan file anh (jpeg/png/webp)")
        raw = await up.read()
        if not raw:
            raise HTTPException(400, "Co file anh rong")
        if len(raw) > 8 * 1024 * 1024:
            raise HTTPException(400, "Moi anh toi da 8MB")
        total += len(raw)
        if total > 25 * 1024 * 1024:
            raise HTTPException(400, "Tong dung luong anh toi da 25MB")
        images.append((raw, mime))

    try:
        # chay trong thread de khong chan cac request khac (Gemini mat vai chuc giay)
        result = await run_in_threadpool(scan_menu_images, images)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Loi Gemini OCR: {e}")

    return {"ok": True, "images": len(images), **result}


class DishIn(BaseModel):
    id: Optional[int] = None  # chỉ dùng khi sửa món đang có (POST /places/{id}/menu)
    name: str = Field(min_length=1, max_length=180)
    price: Optional[int] = Field(default=None, ge=0)
    category: Optional[str] = Field(default=None, max_length=120)
    # main | side | drink | topping — None: để AI / luật tự phân loại
    role: Optional[str] = Field(default=None, max_length=20)
    note: Optional[str] = None
    ingredients: list[str] = Field(default_factory=list)


class ContributeWithMenuIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    campus: str
    lat: Optional[float] = None  # bo trong -> server tu dinh vi tu dia chi
    lng: Optional[float] = None
    maps_url: Optional[str] = Field(default=None, max_length=2000)  # link Google Maps (tuy chon)
    price_min: Optional[int] = Field(default=None, ge=0)  # bo trong -> AI/server tu tinh
    price_max: Optional[int] = Field(default=None, ge=0)
    cuisine: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=2)
    hours: str = Field(default="", max_length=255)
    note: Optional[str] = Field(default=None, max_length=500)
    dishes: list[DishIn] = []
    menu_meta: Optional[MenuMetaIn] = None
    force: bool = False


@app.post("/places/contribute-with-menu")
def contribute_with_menu(
    body: ContributeWithMenuIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(verified_user),
):
    """Tạo quán + lưu danh sách món (sau khi người dùng xác nhận kết quả đọc menu)."""
    return _create_place(body, body.dishes, request, background_tasks, user)


# ---------------------------------------------------------------------------
# Kiểm tra trùng sớm (bước 2 của form) + bổ sung menu cho quán đã có
# ---------------------------------------------------------------------------

class DuplicateCheckIn(BaseModel):
    campus: str
    name: str = Field(min_length=2, max_length=180)
    lat: Optional[float] = None
    lng: Optional[float] = None


@app.post("/places/check-duplicate")
def check_duplicate(body: DuplicateCheckIn):
    """Form đóng góp gọi ngay khi có tên + ghim, trước khi người dùng điền xong (chỉ đọc)."""
    if body.campus not in CAMPUSES:
        raise HTTPException(400, "campus phai la q5 hoac lang")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name, address, lat, lng FROM places WHERE campus=%s "
                    "AND (is_active=1 OR review_status='pending')", (body.campus,))
        dupes = find_duplicates(cur.fetchall(), body.name.strip(), body.lat, body.lng)
        if dupes:
            ids = [d["id"] for d in dupes]
            cur.execute(
                f"SELECT place_id, COUNT(*) AS n FROM dishes WHERE place_id IN ({','.join(['%s'] * len(ids))}) "
                "GROUP BY place_id",
                ids,
            )
            counts = {r["place_id"]: int(r["n"]) for r in cur.fetchall()}
            for d in dupes:
                d["dish_count"] = counts.get(d["id"], 0)
        return {
            "candidates": dupes,
            "can_force": not any(d["reason"] == "same_name" for d in dupes),
        }
    finally:
        cur.close()
        conn.close()


class AddMenuIn(BaseModel):
    # món gửi lên: có id = sửa món đang có (đổi tên / giá / thành phần); không id = thêm mới (trùng tên thì cập nhật)
    dishes: list[DishIn] = Field(default_factory=list, max_length=150)
    # id món muốn xóa khỏi menu (ẩn is_available=0, admin hoàn tác được)
    delete_ids: list[int] = Field(default_factory=list, max_length=150)
    menu_meta: Optional[MenuMetaIn] = None


def _dish_key(name: str) -> str:
    from services.contribution import norm_name
    return norm_name(name)


@app.post("/places/{place_id}/menu")
def add_menu(
    place_id: int,
    body: AddMenuIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(verified_user),
):
    """Bổ sung / chỉnh sửa thực đơn của quán đã có.

    - Món có `id`: sửa tên / giá / thành phần của món đó.
    - Món không `id`: trùng tên (bỏ dấu) -> cập nhật giá / thành phần, khác tên -> thêm mới.
    - `delete_ids`: ẩn món khỏi menu (is_available=0) để admin còn hoàn tác được.
    """
    dishes = [d for d in body.dishes if d.name.strip()]
    delete_ids = list(dict.fromkeys(int(i) for i in body.delete_ids))
    if not dishes and not delete_ids:
        raise HTTPException(400, "Chưa có thay đổi nào")
    ip = _client_ip(request)
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        msg = None if is_admin(user) else check_rate_db(cur, user["id"], ip)  # admin: không giới hạn
        if msg:
            raise HTTPException(429, msg)
        cur.execute("SELECT id, phone, menu_notes, review_status FROM places WHERE id=%s "
                    "AND (is_active=1 OR review_status='pending')", (place_id,))
        place = cur.fetchone()
        if not place:
            raise HTTPException(404, "Không tìm thấy quán")
        cur.execute("SELECT id, name, price, ingredients, is_available, dish_role FROM dishes WHERE place_id=%s", (place_id,))
        rows = cur.fetchall()
        by_id = {r["id"]: r for r in rows}
        existing: dict[str, dict] = {}
        for r in rows:  # trùng tên: ưu tiên món đang hiển thị
            k = _dish_key(r["name"])
            if k not in existing or (r.get("is_available", 1) and not existing[k].get("is_available", 1)):
                existing[k] = r

        added = updated = deleted = 0
        new_ids: list[int] = []
        added_ids: list[int] = []
        updated_items: list[dict] = []  # giá trị cũ để admin hoàn tác (món bị xóa: deleted=True)
        touched: set[int] = set()
        need_role_ai = False

        def apply_update(old: dict, d: DishIn, ings: list[str], rename: bool) -> None:
            nonlocal updated
            sets, vals = [], []
            if d.price is not None and d.price > 0 and d.price != old["price"]:
                sets.append("price=%s"); vals.append(d.price)
            if ings and ings != _parse_ings(old.get("ingredients")):
                sets.append("ingredients=%s"); vals.append(json.dumps(ings, ensure_ascii=False))
            new_name = d.name.strip()[:180]
            if rename and new_name != old["name"]:
                sets.append("name=%s"); vals.append(new_name)
            was_hidden = not old.get("is_available", 1)
            if was_hidden:
                sets.append("is_available=1")
            role = normalize_role(d.role)
            if role and role != old.get("dish_role"):
                sets += ["dish_role=%s", "role_source='user'"]; vals.append(role)
            if not sets:
                return
            if old["id"] not in added_ids and old["id"] not in touched:
                cur.execute("SELECT price, ingredients FROM dishes WHERE id=%s", (old["id"],))
                prev = cur.fetchone() or {}
                item = {
                    "id": old["id"], "name": new_name if rename else old["name"],
                    "old_price": prev.get("price"),
                    "new_price": d.price if d.price else prev.get("price"),
                    "old_ingredients": _parse_ings(prev.get("ingredients")),
                }
                if rename and new_name != old["name"]:
                    item["old_name"] = old["name"]
                if was_hidden:
                    item["old_available"] = 0
                updated_items.append(item)
            cur.execute(f"UPDATE dishes SET {', '.join(sets)} WHERE id=%s AND place_id=%s", (*vals, old["id"], place_id))
            touched.add(old["id"])
            updated += 1

        for d in dishes:
            ings = _clean_ings(d.ingredients)
            # 1) sửa món đang có theo id
            if d.id is not None:
                old = by_id.get(d.id)
                if not old:
                    raise HTTPException(404, f"Món #{d.id} không thuộc quán này")
                if d.id in delete_ids:
                    continue
                key = _dish_key(d.name)
                clash = existing.get(key)
                if clash and clash["id"] != old["id"] and clash.get("is_available", 1) and clash["id"] not in delete_ids:
                    raise HTTPException(409, f"Menu đã có món “{clash['name']}”, không đổi tên “{old['name']}” thành trùng được")
                apply_update(old, d, ings, rename=True)
                existing[key] = old
                continue
            # 2) món không id: trùng tên -> cập nhật, mới -> thêm
            key = _dish_key(d.name)
            old = existing.get(key)
            if old and old["id"] not in delete_ids:
                if old["id"] not in added_ids:
                    apply_update(old, d, ings, rename=False)
                continue
            role = normalize_role(d.role)
            need_role_ai |= role is None
            cur.execute(
                "INSERT INTO dishes (place_id, name, price, ingredients, description, image_url, dish_role, role_source) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (place_id, d.name.strip()[:180], d.price if d.price is not None else 0,
                 json.dumps(ings, ensure_ascii=False), (d.note or d.category or "").strip()[:300] or None, None,
                 role, "user" if role else None),
            )
            existing[key] = {"id": cur.lastrowid, "name": d.name, "price": d.price, "is_available": 1}
            added_ids.append(cur.lastrowid)
            added += 1
            if not ings:
                new_ids.append(cur.lastrowid)

        # 3) xóa món (ẩn) — chỉ món của đúng quán này và đang hiển thị
        for did in delete_ids:
            old = by_id.get(did)
            if not old:
                raise HTTPException(404, f"Món #{did} không thuộc quán này")
            if not old.get("is_available", 1):
                continue
            cur.execute("UPDATE dishes SET is_available=0 WHERE id=%s AND place_id=%s", (did, place_id))
            updated_items.append({
                "id": did, "name": old["name"], "deleted": True,
                "old_price": old.get("price"), "new_price": old.get("price"),
                "old_ingredients": _parse_ings(old.get("ingredients")),
            })
            deleted += 1

        # khoảng giá của quán tính lại theo MÓN CHÍNH đang bán (món phụ / nước / topping để riêng)
        recompute_place_prices(cur, place_id)
        mm = body.menu_meta
        sets = ["updated_at=CURRENT_TIMESTAMP"]
        vals: list = []
        if mm and mm.phone and not place.get("phone"):
            sets.append("phone=%s"); vals.append(mm.phone.strip()[:60])
        if mm and mm.notes and not place.get("menu_notes"):
            sets.append("menu_notes=%s"); vals.append(mm.notes.strip())
        cur.execute(f"UPDATE places SET {', '.join(sets)} WHERE id=%s", (*vals, place_id))
        # quán đang chờ duyệt: admin duyệt cả quán lẫn menu một lượt, không cần log riêng
        if (added_ids or updated_items) and place.get("review_status") != "pending":
            cur.execute(
                "INSERT INTO menu_changes (place_id, user_id, added_ids, updated_items) VALUES (%s,%s,%s,%s)",
                (place_id, user["id"], json.dumps(added_ids), json.dumps(updated_items, ensure_ascii=False, default=str)),
            )
        record_rate_db(cur, user["id"], ip)
        conn.commit()
        if new_ids:
            background_tasks.add_task(analyze_dishes_background, new_ids)
        if need_role_ai:
            background_tasks.add_task(classify_place_background, place_id)
        return {"ok": True, "added": added, "updated": updated, "deleted": deleted,
                "unchanged": len(dishes) - added - updated}
    finally:
        cur.close()
        conn.close()


# ---------------------------------------------------------------------------
# Admin duyệt: quán mới, báo sai, review bị gắn cờ, bổ sung menu
# ---------------------------------------------------------------------------

def _vnd_k(v) -> str:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return "?"
    return f"{n / 1000:g}k" if n >= 1000 else ("?" if n <= 0 else f"{n}đ")


def _recompute_price_range(cur, place_id: int) -> None:
    """Khoảng giá = món chính; món phụ / nước / topping -> extra_price_min/max."""
    recompute_place_prices(cur, place_id)


def _load_json(v, default):
    if v is None:
        return default
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8")
    try:
        return json.loads(v) if isinstance(v, str) else v
    except ValueError:
        return default


@app.get("/admin/queue")
def admin_queue(user: dict = Depends(admin_user)):
    """Mọi thứ đang chờ admin xử lý, gom 1 request cho trang Duyệt."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        # 1) quán mới chờ duyệt (+ thực đơn + quán nghi trùng để admin so)
        cur.execute(
            "SELECT p.id, p.name, p.campus, p.lat, p.lng, p.price_min, p.price_max, p.cuisine, p.address, p.note, "
            "p.hours_text AS hours, p.phone, p.menu_notes, p.created_at, u.name AS contributor, u.email AS contributor_email "
            "FROM places p LEFT JOIN users u ON u.id = p.contributed_by "
            "WHERE p.review_status='pending' ORDER BY p.created_at ASC LIMIT 100"
        )
        pending = cur.fetchall()
        menus, _ = fetch_menu(cur, [p["id"] for p in pending]) if pending else ({}, None)
        by_campus: dict[str, list] = {}
        for p in pending:
            if p["campus"] not in by_campus:
                cur.execute("SELECT id, name, address, lat, lng FROM places WHERE campus=%s AND is_active=1", (p["campus"],))
                by_campus[p["campus"]] = cur.fetchall()
            p["dishes"] = menus.get(p["id"], [])
            p["duplicates"] = find_duplicates(by_campus[p["campus"]], p["name"], p["lat"], p["lng"])
            p["created_at"] = _iso_or_none(p["created_at"])

        # 2) báo sai đang mở
        cur.execute(
            "SELECT r.id, r.kind, r.detail, r.created_at, u.name AS author, p.id AS place_id, p.name AS place_name, "
            "p.address AS place_address, p.hours_text AS place_hours, p.price_min, p.price_max, p.is_active "
            "FROM place_reports r JOIN places p ON p.id = r.place_id LEFT JOIN users u ON u.id = r.user_id "
            "WHERE r.status='open' AND r.kind<>'confirm' ORDER BY r.created_at ASC LIMIT 200"
        )
        reports = cur.fetchall()
        for r in reports:
            r["label"] = REPORT_KINDS.get(r["kind"], r["kind"])
            r["created_at"] = _iso_or_none(r["created_at"])

        # 3) review bị bộ lọc gắn cờ spam / toxic
        cur.execute(
            "SELECT r.id, r.rating, r.body, r.moderation_status, r.created_at, u.name AS author, "
            "p.id AS place_id, p.name AS place_name FROM reviews r "
            "JOIN places p ON p.id = r.place_id LEFT JOIN users u ON u.id = r.user_id "
            "WHERE r.moderation_status IN ('spam','toxic') ORDER BY r.created_at DESC LIMIT 200"
        )
        flagged = cur.fetchall()
        for r in flagged:
            r["created_at"] = _iso_or_none(r["created_at"])

        # 4) bổ sung menu chưa xem
        cur.execute(
            "SELECT m.id, m.place_id, p.name AS place_name, m.added_ids, m.updated_items, m.created_at, u.name AS author "
            "FROM menu_changes m JOIN places p ON p.id = m.place_id LEFT JOIN users u ON u.id = m.user_id "
            "WHERE m.status='open' ORDER BY m.created_at ASC LIMIT 100"
        )
        changes = cur.fetchall()
        all_added = [i for c in changes for i in _load_json(c["added_ids"], [])]
        added_rows: dict[int, dict] = {}
        if all_added:
            cur.execute(
                f"SELECT id, name, price FROM dishes WHERE id IN ({','.join(['%s'] * len(all_added))})", all_added
            )
            added_rows = {r["id"]: r for r in cur.fetchall()}
        for c in changes:
            c["added"] = [added_rows[i] for i in _load_json(c.pop("added_ids"), []) if i in added_rows]
            c["updated"] = _load_json(c.pop("updated_items"), [])
            c["created_at"] = _iso_or_none(c["created_at"])

        # 5) ảnh quán người dùng gửi (trả kèm ảnh dạng data URL: thẻ <img> không gửi được token admin)
        photos: list = []
        try:
            cur.execute(
                "SELECT s.id, s.place_id, s.mime, s.data, s.created_at, u.name AS author, "
                "p.name AS place_name, p.image_url AS current_image_url "
                "FROM place_photo_submissions s JOIN places p ON p.id = s.place_id "
                "LEFT JOIN users u ON u.id = s.user_id "
                "WHERE s.status='pending' ORDER BY s.created_at ASC LIMIT 30"
            )
            for ph in cur.fetchall():
                ph["image"] = f"data:{ph.pop('mime')};base64," + base64.b64encode(bytes(ph.pop("data"))).decode()
                ph["created_at"] = _iso_or_none(ph["created_at"])
                photos.append(ph)
        except mysql.connector.Error as exc:  # bảng chưa tạo (backend cũ) -> không làm hỏng cả trang Duyệt
            print(f"[ADMIN PHOTOS] {exc}")

        return {
            "counts": {"places": len(pending), "reports": len(reports), "reviews": len(flagged), "menus": len(changes),
                       "photos": len(photos)},
            "places": pending,
            "reports": reports,
            "reviews": flagged,
            "menus": changes,
            "photos": photos,
        }
    finally:
        cur.close()
        conn.close()


def _iso_or_none(v):
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v else None)


class ApprovePlaceIn(BaseModel):
    """Admin có thể sửa nhanh thông tin trước khi duyệt (bỏ trống = giữ nguyên)."""
    name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    cuisine: Optional[str] = Field(default=None, min_length=1, max_length=80)
    address: Optional[str] = Field(default=None, min_length=2, max_length=255)
    hours: Optional[str] = Field(default=None, max_length=80)
    price_min: Optional[int] = Field(default=None, ge=0)
    price_max: Optional[int] = Field(default=None, ge=0)
    note: Optional[str] = Field(default=None, max_length=500)


def _edit_values(body) -> dict:
    """Các trường admin muốn sửa (bỏ trống = giữ nguyên) -> {cột: giá trị}."""
    out = {}
    for col, v in (("name", body.name), ("cuisine", body.cuisine), ("address", body.address),
                   ("hours_text", body.hours), ("price_min", body.price_min),
                   ("price_max", body.price_max), ("note", body.note)):
        if v is not None:
            out[col] = v.strip() if isinstance(v, str) else v
    return out


@app.post("/admin/places/{place_id}/approve")
def admin_approve_place(place_id: int, body: ApprovePlaceIn, user: dict = Depends(admin_user)):
    if body.price_min is not None and body.price_max is not None and body.price_max < body.price_min:
        raise HTTPException(400, "Giá đến phải lớn hơn hoặc bằng giá từ")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT p.id, p.review_status, p.name, p.cuisine, p.address, p.hours_text, p.price_min, p.price_max, "
            "p.note, u.name AS contributor FROM places p LEFT JOIN users u ON u.id = p.contributed_by WHERE p.id=%s",
            (place_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy quán")
        edits = _edit_values(body)
        sets = ["is_active=1", "review_status='approved'", "reviewed_by=%s", "reviewed_at=CURRENT_TIMESTAMP",
                "updated_at=CURRENT_TIMESTAMP", "review_note=NULL", *(f"{c}=%s" for c in edits)]
        cur.execute(f"UPDATE places SET {', '.join(sets)} WHERE id=%s", (user["id"], *edits.values(), place_id))
        changes = describe_edits(row, edits)
        if row["review_status"] == "pending":
            log_update(cur, place_id, "approved",
                       "Quán được admin duyệt" + (f" (đã chỉnh: {'; '.join(changes)})" if changes else ""),
                       f"Đóng góp của {row['contributor']}" if row.get("contributor") else "Đóng góp của người dùng",
                       user["id"])
        elif changes:
            log_update(cur, place_id, "edit", "; ".join(changes), "Admin cập nhật", user["id"])
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


class RejectIn(BaseModel):
    reason: str = Field(min_length=2, max_length=300)


@app.post("/admin/places/{place_id}/reject")
def admin_reject_place(place_id: int, body: RejectIn, user: dict = Depends(admin_user)):
    """Từ chối: quán vẫn ẩn, lưu lý do để người đóng góp xem trong 'Quán bạn đã gửi'."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE places SET is_active=0, review_status='rejected', review_note=%s, reviewed_by=%s, "
            "reviewed_at=CURRENT_TIMESTAMP WHERE id=%s",
            (body.reason.strip(), user["id"], place_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Không tìm thấy quán")
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


@app.post("/admin/reviews/{review_id}/restore")
def admin_restore_review(review_id: int, user: dict = Depends(admin_user)):
    """Bộ lọc gắn cờ nhầm -> khôi phục thành review sạch (được tính điểm)."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT place_id FROM reviews WHERE id=%s", (review_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy review")
        cur.execute("UPDATE reviews SET moderation_status='clean' WHERE id=%s", (review_id,))
        _refresh_place_rating(cur, row["place_id"])
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


@app.delete("/admin/reviews/{review_id}")
def admin_delete_review(review_id: int, user: dict = Depends(admin_user)):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT place_id FROM reviews WHERE id=%s", (review_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy review")
        cur.execute("DELETE FROM reviews WHERE id=%s", (review_id,))
        _refresh_place_rating(cur, row["place_id"])
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


@app.post("/admin/menu-changes/{change_id}/{action}")
def admin_menu_change(change_id: int, action: Literal["accept", "revert"], user: dict = Depends(admin_user)):
    """accept: giữ thay đổi. revert: xoá món vừa thêm, trả lại tên / giá / thành phần cũ, hiện lại món bị xóa."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, place_id, added_ids, updated_items, status FROM menu_changes WHERE id=%s", (change_id,))
        ch = cur.fetchone()
        if not ch:
            raise HTTPException(404, "Không tìm thấy thay đổi")
        if ch["status"] != "open":
            raise HTTPException(409, "Thay đổi này đã được xử lý")
        if action == "revert":
            added = [int(i) for i in _load_json(ch["added_ids"], [])]
            if added:
                cur.execute(
                    f"DELETE FROM dishes WHERE place_id=%s AND id IN ({','.join(['%s'] * len(added))})",
                    (ch["place_id"], *added),
                )
            for it in _load_json(ch["updated_items"], []):
                if it.get("deleted"):  # món bị xóa -> hiện lại
                    cur.execute("UPDATE dishes SET is_available=1 WHERE id=%s AND place_id=%s", (it["id"], ch["place_id"]))
                    continue
                extra_sql, extra = "", []
                if it.get("old_name"):
                    extra_sql += ", name=%s"; extra.append(it["old_name"])
                if it.get("old_available") == 0:
                    extra_sql += ", is_available=0"
                cur.execute(
                    "UPDATE dishes SET price=%s, ingredients=%s" + extra_sql + " WHERE id=%s AND place_id=%s",
                    (it.get("old_price") or 0, json.dumps(it.get("old_ingredients") or [], ensure_ascii=False),
                     *extra, it["id"], ch["place_id"]),
                )
            _recompute_price_range(cur, ch["place_id"])
        if action == "accept":
            added = [int(i) for i in _load_json(ch["added_ids"], [])]
            names = []
            if added:
                cur.execute(f"SELECT name FROM dishes WHERE id IN ({','.join(['%s'] * len(added))})", added)
                names = [r["name"] for r in cur.fetchall()]
            parts = []
            if names:
                parts.append(f"Thêm {len(names)} món: " + ", ".join(names[:4]) + ("…" if len(names) > 4 else ""))
            items = _load_json(ch["updated_items"], [])
            dels = [u for u in items if u.get("deleted")]
            renames = [u for u in items if not u.get("deleted") and u.get("old_name")]
            upd = [u for u in items if not u.get("deleted")
                   and not (u.get("old_name") and u.get("old_price") == u.get("new_price"))]
            if upd:
                parts.append("Đổi giá: " + ", ".join(
                    f"{u.get('name')} {_vnd_k(u.get('old_price'))} → {_vnd_k(u.get('new_price'))}" for u in upd[:3]
                ) + ("…" if len(upd) > 3 else ""))
            if renames:
                parts.append("Đổi tên: " + ", ".join(
                    f"{u.get('old_name')} → {u.get('name')}" for u in renames[:3]
                ) + ("…" if len(renames) > 3 else ""))
            if dels:
                parts.append(f"Bỏ {len(dels)} món: " + ", ".join(u.get("name") or "?" for u in dels[:4])
                             + ("…" if len(dels) > 4 else ""))
            if parts:
                cur.execute("SELECT name FROM users WHERE id=(SELECT user_id FROM menu_changes WHERE id=%s)", (change_id,))
                author = (cur.fetchone() or {}).get("name")
                log_update(cur, ch["place_id"], "menu", "; ".join(parts),
                           f"Bổ sung menu của {author}" if author else "Bổ sung menu", user["id"])
                cur.execute("UPDATE places SET updated_at=CURRENT_TIMESTAMP WHERE id=%s", (ch["place_id"],))
        cur.execute(
            "UPDATE menu_changes SET status=%s, reviewed_by=%s, reviewed_at=CURRENT_TIMESTAMP WHERE id=%s",
            ("accepted" if action == "accept" else "reverted", user["id"], change_id),
        )
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


@app.get("/places/mine")
def my_contributions(user: dict = Depends(current_user)):
    """Quán người dùng đã gửi + trạng thái duyệt (chờ duyệt / đã duyệt / bị từ chối kèm lý do)."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, name, campus, review_status, review_note, created_at, reviewed_at FROM places "
            "WHERE contributed_by=%s ORDER BY created_at DESC LIMIT 50",
            (user["id"],),
        )
        rows = cur.fetchall()
        for r in rows:
            r["created_at"] = _iso_or_none(r["created_at"])
            r["reviewed_at"] = _iso_or_none(r["reviewed_at"])
        return rows
    finally:
        cur.close()
        conn.close()


# ---------------------------------------------------------------------------
# Admin xóa quán: xem trước -> mã xác nhận -> xóa mềm (ẩn) / xóa cứng; khôi phục
# Chỉ email trong ADMIN_EMAILS (.env) + đã xác minh mới gọi được (admin_user).
# ---------------------------------------------------------------------------

class DeleteFilterIn(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=500)
    name: Optional[str] = Field(default=None, max_length=180)
    name_mode: Literal["contains", "exact"] = "contains"
    campus: Optional[str] = None
    status: list[Literal["approved", "pending", "rejected", "hidden", "deleted"]] = Field(default_factory=list)
    no_dishes: bool = False
    no_reviews: bool = False
    older_than_days: Optional[int] = Field(default=None, ge=1, le=3650)
    mode: Literal["soft", "hard"] = "soft"


@app.post("/admin/places/delete/preview")
def admin_delete_preview(body: DeleteFilterIn, user: dict = Depends(admin_user)):
    """Bước 1: chỉ ĐỌC. Trả về các quán khớp điều kiện + mã xác nhận (10 phút) cho đúng danh sách đó."""
    if body.campus and body.campus not in CAMPUSES:
        raise HTTPException(400, "campus phai la q5 hoac lang")
    try:
        where, params = build_filter(body.ids, body.name, body.name_mode, body.campus, body.status,
                                     body.no_dishes, body.no_reviews, body.older_than_days)
    except ValueError as e:
        raise HTTPException(400, str(e))
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        places = find_places(cur, where, params, limit=DELETE_MAX + 1)
    finally:
        cur.close()
        conn.close()
    warnings = []
    if len(places) > DELETE_MAX:
        places = places[:DELETE_MAX]
        warnings.append(f"Có hơn {DELETE_MAX} quán khớp, chỉ hiện {DELETE_MAX} quán đầu. Hãy thu hẹp điều kiện.")
    if body.mode == "hard":
        active = [p for p in places if p["is_active"]]
        if active:
            warnings.append(f"{len(active)} quán đang hiển thị sẽ bị bỏ qua: phải ẩn (xóa mềm) trước rồi mới xóa vĩnh viễn.")
            places = [p for p in places if not p["is_active"]]
    if body.ids:
        missing = sorted(set(body.ids) - {p["id"] for p in places})
        if missing:
            warnings.append("Không tìm thấy / không áp dụng được ID: " + ", ".join(map(str, missing[:20])))
    return {
        "mode": body.mode,
        "count": len(places),
        "places": places,
        "warnings": warnings,
        "confirm_token": make_confirm_token(JWT_SECRET, user["id"], [p["id"] for p in places], body.mode)
        if places else None,
        "expires_in": 600,
    }


class DeleteConfirmIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=DELETE_MAX)
    mode: Literal["soft", "hard"] = "soft"
    confirm_token: str = Field(min_length=10)
    reason: Optional[str] = Field(default=None, max_length=300)


@app.post("/admin/places/delete")
def admin_delete_places(body: DeleteConfirmIn, user: dict = Depends(admin_user)):
    """Bước 2: xóa đúng các ID đã xem trước (được bỏ bớt, không được thêm). Tất cả trong 1 transaction."""
    reason_err = check_confirm_token(JWT_SECRET, body.confirm_token, user["id"], body.ids, body.mode)
    if reason_err:
        raise HTTPException(409, reason_err)
    ids = sorted(set(body.ids))
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            f"SELECT id, name, is_active, review_status FROM places WHERE id IN ({','.join(['%s'] * len(ids))}) FOR UPDATE",
            ids,
        )
        places = cur.fetchall()
        if body.mode == "hard":
            still_active = [p["name"] for p in places if p["is_active"]]
            if still_active:
                raise HTTPException(409, "Quán đang hiển thị, phải ẩn trước: " + ", ".join(still_active[:5]))
            n = hard_delete(cur, MYSQL["database"], places, user["id"], body.reason)
        else:
            n = soft_delete(cur, [p for p in places if p["review_status"] != "deleted"], user["id"], body.reason)
        conn.commit()
        return {"ok": True, "mode": body.mode, "deleted": n, "skipped": len(ids) - n}
    except HTTPException:
        conn.rollback()
        raise
    except mysql.connector.Error as e:
        conn.rollback()
        print("[DELETE PLACES]", e)
        raise HTTPException(500, "Xóa thất bại, không có quán nào bị xóa")
    finally:
        cur.close()
        conn.close()


@app.get("/admin/places/deleted")
def admin_deleted_places(user: dict = Depends(admin_user)):
    """Quán đã ẩn (xóa mềm) -> khôi phục hoặc xóa vĩnh viễn."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        places = find_places(cur, "p.review_status = %s", ["deleted"], limit=300)
        cur.execute(
            "SELECT d.place_id, d.reason, d.created_at, u.name AS admin FROM place_deletions d "
            "LEFT JOIN users u ON u.id = d.deleted_by WHERE d.mode='soft' ORDER BY d.id DESC LIMIT 1000"
        )
        last: dict[int, dict] = {}
        for r in cur.fetchall():
            last.setdefault(r["place_id"], r)
        for p in places:
            info = last.get(p["id"], {})
            p["reason"] = info.get("reason")
            p["deleted_by"] = info.get("admin")
            p["deleted_at"] = _iso_or_none(info.get("created_at"))
        return places
    finally:
        cur.close()
        conn.close()


@app.post("/admin/places/{place_id}/restore")
def admin_restore_place(place_id: int, user: dict = Depends(admin_user)):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE places SET is_active=1, review_status='approved', review_note=NULL, reviewed_by=%s, "
            "reviewed_at=CURRENT_TIMESTAMP WHERE id=%s AND review_status='deleted'",
            (user["id"], place_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Không có quán đã xóa mềm với ID này")
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


class RenamePlaceIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)


@app.patch("/admin/places/{place_id}/name")
def admin_rename_place(place_id: int, body: RenamePlaceIn, user: dict = Depends(admin_user)):
    """Admin đổi tên quán (mọi trạng thái). Ghi vào lịch sử cập nhật công khai của quán."""
    name = re.sub(r"\s+", " ", body.name).strip()
    if len(name) < 2:
        raise HTTPException(400, "Tên quán cần ít nhất 2 ký tự")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name, campus FROM places WHERE id=%s", (place_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy quán")
        if row["name"] == name:
            return {"ok": True, "name": name, "changed": False}
        cur.execute(
            "SELECT id FROM places WHERE id<>%s AND campus=%s AND LOWER(name)=LOWER(%s) AND is_active=1 LIMIT 1",
            (place_id, row["campus"], name),
        )
        dup = cur.fetchone()
        cur.execute("UPDATE places SET name=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s", (name, place_id))
        log_update(cur, place_id, "edit", "; ".join(describe_edits(row, {"name": name})), "Admin cập nhật", user["id"])
        conn.commit()
        _GREVIEW_CACHE.pop(place_id, None)
        return {"ok": True, "name": name, "changed": True,
                "warning": f"Cùng cơ sở đã có quán khác tên giống vậy (ID {dup['id']})" if dup else None}
    finally:
        cur.close()
        conn.close()


# ---------------------------------------------------------------------------
# Báo sai / xác nhận thông tin quán + độ tin cậy
# ---------------------------------------------------------------------------

class PlaceReportIn(BaseModel):
    kind: Literal["confirm", "closed", "price", "hours", "location", "menu", "other"]
    detail: Optional[str] = Field(default=None, max_length=500)


@app.post("/places/{place_id}/reports")
def report_place(place_id: int, body: PlaceReportIn, user: dict = Depends(verified_user)):
    """Người dùng báo thông tin sai, hoặc xác nhận "thông tin vẫn đúng"."""
    detail = (body.detail or "").strip() or None
    if body.kind == "other" and not detail:
        raise HTTPException(400, "Bạn mô tả ngắn chỗ sai giúp mình nhé")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id FROM places WHERE id=%s", (place_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Không tìm thấy quán")
        # mỗi người 1 lần / loại / quán / ngày (chống spam, tránh đếm trùng lượt xác nhận)
        cur.execute(
            "SELECT id FROM place_reports WHERE place_id=%s AND user_id=%s AND kind=%s "
            "AND created_at > CURRENT_TIMESTAMP - INTERVAL 1 DAY LIMIT 1",
            (place_id, user["id"], body.kind),
        )
        if cur.fetchone():
            raise HTTPException(429, "Bạn đã gửi nội dung này hôm nay rồi, cảm ơn bạn!")
        cur.execute(
            "INSERT INTO place_reports (place_id, user_id, kind, detail, status) VALUES (%s,%s,%s,%s,%s)",
            (place_id, user["id"], body.kind, detail, "closed" if body.kind == "confirm" else "open"),
        )
        conn.commit()
        is_admin = user["email"].lower() in ADMIN_EMAILS
        return {"ok": True, "trust": place_trust(cur, place_id, include_reports=is_admin)}
    finally:
        cur.close()
        conn.close()


@app.get("/places/{place_id}/trust")
def get_place_trust(place_id: int, request: Request):
    """Ai thêm quán, cập nhật khi nào, bao nhiêu người xác nhận, báo sai đang mở. Admin thấy chi tiết báo sai."""
    is_admin = False
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            payload = jwt.decode(auth[7:], JWT_SECRET, algorithms=["HS256"])
            is_admin = bool(payload.get("ev")) and str(payload.get("email", "")).lower() in ADMIN_EMAILS
        except Exception:
            is_admin = False
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        return place_trust(cur, place_id, include_reports=is_admin)
    finally:
        cur.close()
        conn.close()


class ResolveReportIn(BaseModel):
    action: Literal["dismiss", "fixed", "hide_place"] = "fixed"
    # "fixed" kèm sửa thông tin quán (bỏ trống = giữ nguyên), làm trong cùng 1 lần
    edits: Optional[ApprovePlaceIn] = None


@app.post("/reports/{report_id}/resolve")
def resolve_report(report_id: int, body: ResolveReportIn, user: dict = Depends(admin_user)):
    """Admin xử lý báo sai: đã sửa / bỏ qua / ẩn quán (quán đóng cửa)."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT r.place_id, r.kind, u.name AS author FROM place_reports r "
            "LEFT JOIN users u ON u.id = r.user_id WHERE r.id=%s",
            (report_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy báo cáo")
        source = f"Báo sai “{REPORT_KINDS.get(row['kind'], row['kind'])}”" + (f" của {row['author']}" if row.get("author") else "")
        if body.action == "fixed":
            edits = _edit_values(body.edits) if body.edits else {}
            if edits.get("price_min") is not None and edits.get("price_max") is not None \
                    and edits["price_max"] < edits["price_min"]:
                raise HTTPException(400, "Giá đến phải lớn hơn hoặc bằng giá từ")
            cur.execute(
                "SELECT name, cuisine, address, hours_text, price_min, price_max, note FROM places WHERE id=%s",
                (row["place_id"],),
            )
            before = cur.fetchone() or {}
            if edits:
                cur.execute(f"UPDATE places SET {', '.join(f'{c}=%s' for c in edits)} WHERE id=%s",
                            (*edits.values(), row["place_id"]))
            changes = describe_edits(before, edits)
            log_update(cur, row["place_id"], "report",
                       "; ".join(changes) if changes else f"Đã kiểm tra và cập nhật: {REPORT_KINDS.get(row['kind'], row['kind']).lower()}",
                       source, user["id"])
            # báo sai cùng loại của quán này coi như đã xử lý luôn
            cur.execute(
                "UPDATE place_reports SET status='resolved', resolved_by=%s, resolved_at=CURRENT_TIMESTAMP "
                "WHERE place_id=%s AND kind=%s AND status='open' AND id<>%s",
                (user["id"], row["place_id"], row["kind"], report_id),
            )
        status = "dismissed" if body.action == "dismiss" else "resolved"
        cur.execute(
            "UPDATE place_reports SET status=%s, resolved_by=%s, resolved_at=CURRENT_TIMESTAMP WHERE id=%s",
            (status, user["id"], report_id),
        )
        if body.action == "hide_place":
            cur.execute("UPDATE places SET is_active=0, review_status='hidden' WHERE id=%s", (row["place_id"],))
        else:
            # thông tin đã được kiểm tra lại -> tính là vừa cập nhật
            cur.execute("UPDATE places SET updated_at=CURRENT_TIMESTAMP WHERE id=%s", (row["place_id"],))
        conn.commit()
        return {"ok": True, "trust": place_trust(cur, row["place_id"], include_reports=True)}
    finally:
        cur.close()
        conn.close()


@app.get("/places/saved")
def list_saved_places(user: dict = Depends(current_user)):
    """Quan user da luu: day du thong tin + menu, khong loc theo ban kinh."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT p.id, p.name, p.campus, p.lat, p.lng, p.price_min, p.price_max, "
            "p.extra_price_min, p.extra_price_max, p.cuisine, p.address, p.hours_text AS hours "
            "FROM saves s JOIN places p ON p.id = s.place_id "
            "WHERE s.user_id = %s ORDER BY p.id DESC",
            (user["id"],),
        )
        rows = cur.fetchall()
        dishes, meta = fetch_menu(cur, [r["id"] for r in rows])
        return [
            {
                "id": r["id"],
                "name": r["name"],
                "campus": r["campus"],
                "lat": float(r["lat"]),
                "lng": float(r["lng"]),
                "price_min": int(r["price_min"]),
                "price_max": int(r["price_max"]),
                "extra_price_min": int(r.get("extra_price_min") or 0),
                "extra_price_max": int(r.get("extra_price_max") or 0),
                "cuisine": r["cuisine"],
                "address": r["address"],
                "hours": r["hours"],
                "dishes": dishes.get(r["id"], []),
                "menu_meta": meta.get(r["id"]),
            }
            for r in rows
        ]
    finally:
        cur.close()
        conn.close()


@app.get("/places/menus")
def places_menus(campus: str = "q5"):
    """Thực đơn của mọi quán trong 1 cơ sở, 1 request (thay vì gọi /info cho từng quán)."""
    if campus not in CAMPUSES:
        raise HTTPException(400, "campus phai la q5 hoac lang")
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id FROM places WHERE campus=%s AND is_active=1", (campus,))
        ids = [r["id"] for r in cur.fetchall()]
        dishes, _ = fetch_menu(cur, ids)
        return {str(pid): dishes.get(pid, []) for pid in ids}
    finally:
        cur.close()
        conn.close()


@app.get("/places/{place_id}/info")
def place_info(place_id: int):
    """Menu (mon, gia, nhom) + thong tin AI doc duoc tu anh menu cua 1 quan."""
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        dishes, meta = fetch_menu(cur, [place_id])
        return {"dishes": dishes.get(place_id, []), "menu_meta": meta.get(place_id)}
    finally:
        cur.close()
        conn.close()


# ---------------------------------------------------------------- ảnh quán
def _encode_place_photo(raw: bytes) -> bytes:
    """Mở lại bằng Pillow (chặn file giả ảnh), cạnh dài tối đa 900px, nén JPEG."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((900, 900), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True)
    return buf.getvalue()


@app.get("/places/{place_id}/photo")
def get_place_photo(place_id: int):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT mime, data FROM place_photos WHERE place_id=%s", (place_id,))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if not row:
        raise HTTPException(404, "Quan chua co anh")
    # URL có ?v=<thời điểm> nên cache lâu được, đổi ảnh thì URL đổi theo
    return Response(content=bytes(row["data"]), media_type=row["mime"],
                    headers={"Cache-Control": "public, max-age=604800"})


@app.post("/places/{place_id}/image")
async def upload_place_image(place_id: int, file: UploadFile = File(...), user: dict = Depends(admin_user)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Chi nhan file anh")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "File anh rong")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(400, "Anh toi da 8MB")
    try:
        data = await run_in_threadpool(_encode_place_photo, raw)
    except Exception:
        raise HTTPException(400, "Khong doc duoc file anh (jpeg/png/webp)")

    new_url = f"/places/{place_id}/photo?v={int(time.time())}"
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id FROM places WHERE id=%s", (place_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Khong tim thay quan")
        cur.execute(
            "INSERT INTO place_photos (place_id, mime, data, uploaded_by) VALUES (%s, 'image/jpeg', %s, %s) "
            "ON DUPLICATE KEY UPDATE mime=VALUES(mime), data=VALUES(data), uploaded_by=VALUES(uploaded_by)",
            (place_id, data, user.get("id")),
        )
        cur.execute("UPDATE places SET image_url=%s WHERE id=%s", (new_url, place_id))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    return {"ok": True, "image_url": new_url}


PHOTO_PENDING_MAX = 5  # mỗi tài khoản tối đa 5 ảnh đang chờ duyệt (chống spam)


@app.post("/places/{place_id}/photo-submissions")
async def submit_place_photo(place_id: int, file: UploadFile = File(...), user: dict = Depends(verified_user)):
    """Người dùng gửi ảnh quán -> chờ admin duyệt. Gửi lại cho cùng quán thì thay ảnh đang chờ của mình."""
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Chỉ nhận file ảnh")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "File ảnh rỗng")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(400, "Ảnh tối đa 8MB")
    try:
        data = await run_in_threadpool(_encode_place_photo, raw)
    except Exception:
        raise HTTPException(400, "Không đọc được file ảnh (jpeg/png/webp)")

    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id FROM places WHERE id=%s AND is_active=1", (place_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Không tìm thấy quán")
        cur.execute(
            "SELECT id FROM place_photo_submissions WHERE place_id=%s AND user_id=%s AND status='pending' LIMIT 1",
            (place_id, user["id"]),
        )
        old = cur.fetchone()
        if old:
            cur.execute(
                "UPDATE place_photo_submissions SET data=%s, created_at=CURRENT_TIMESTAMP WHERE id=%s",
                (data, old["id"]),
            )
        else:
            cur.execute(
                "SELECT COUNT(*) AS n FROM place_photo_submissions WHERE user_id=%s AND status='pending'",
                (user["id"],),
            )
            if int(cur.fetchone()["n"]) >= PHOTO_PENDING_MAX and not is_admin(user):
                raise HTTPException(429, f"Bạn đang có {PHOTO_PENDING_MAX} ảnh chờ duyệt, đợi admin xử lý rồi gửi tiếp nhé.")
            cur.execute(
                "INSERT INTO place_photo_submissions (place_id, user_id, data) VALUES (%s, %s, %s)",
                (place_id, user["id"], data),
            )
        conn.commit()
        return {"ok": True, "replaced": bool(old)}
    finally:
        cur.close()
        conn.close()


@app.post("/admin/photo-submissions/{sub_id}/approve")
def admin_approve_photo(sub_id: int, user: dict = Depends(admin_user)):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT s.place_id, s.user_id, s.mime, s.data, s.status, u.name AS author "
            "FROM place_photo_submissions s LEFT JOIN users u ON u.id = s.user_id WHERE s.id=%s",
            (sub_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy ảnh")
        if row["status"] != "pending":
            raise HTTPException(409, "Ảnh này đã được xử lý")
        place_id = row["place_id"]
        cur.execute(
            "INSERT INTO place_photos (place_id, mime, data, uploaded_by) VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE mime=VALUES(mime), data=VALUES(data), uploaded_by=VALUES(uploaded_by)",
            (place_id, row["mime"], row["data"], row["user_id"]),
        )
        cur.execute("UPDATE places SET image_url=%s WHERE id=%s",
                    (f"/places/{place_id}/photo?v={int(time.time())}", place_id))
        # đã chép sang place_photos -> bỏ dữ liệu ảnh ở hàng chờ cho nhẹ DB
        cur.execute(
            "UPDATE place_photo_submissions SET status='approved', data='', reviewed_by=%s, "
            "reviewed_at=CURRENT_TIMESTAMP WHERE id=%s",
            (user["id"], sub_id),
        )
        log_update(cur, place_id, "photo", "Cập nhật ảnh quán",
                   f"Ảnh của {row['author']}" if row.get("author") else "Ảnh do người dùng gửi", user["id"])
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


class PhotoRejectIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)


@app.post("/admin/photo-submissions/{sub_id}/reject")
def admin_reject_photo(sub_id: int, body: PhotoRejectIn, user: dict = Depends(admin_user)):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE place_photo_submissions SET status='rejected', data='', review_note=%s, reviewed_by=%s, "
            "reviewed_at=CURRENT_TIMESTAMP WHERE id=%s AND status='pending'",
            ((body.reason or "").strip() or None, user["id"], sub_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Không tìm thấy ảnh đang chờ")
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
        conn.close()


@app.delete("/places/{place_id}/image")
def reset_place_image(place_id: int, user: dict = Depends(admin_user)):
    """Bỏ ảnh quán -> giao diện quay về icon mặc định."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM place_photos WHERE place_id=%s", (place_id,))
        cur.execute("UPDATE places SET image_url=NULL WHERE id=%s", (place_id,))
        conn.commit()
    finally:
        cur.close()
        conn.close()
    return {"ok": True, "image_url": None}


@app.get("/places/{place_id}/dishes")
def list_dishes(place_id: int):
    conn = get_conn()
    cur = conn.cursor(dictionary=True)
    try:
        try:
            cur.execute(
                "SELECT id, name, NULL AS category, price, description AS note FROM dishes WHERE place_id = %s AND is_available = 1 ORDER BY id",
                (place_id,),
            )
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()
        conn.close()


@app.get("/health")
def health():
    try:
        conn = get_conn()
        conn.close()
        mysql_ok = True
    except Exception:
        mysql_ok = False
    return {"status": "ok", "mysql": mysql_ok, "rate_limit": queue_stats()}
