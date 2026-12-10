"""
HEANA API Router - Các endpoint chính theo Spec
Tích hợp vào app FastAPI hiện có bằng: app.include_router(heana.router, prefix="/api")
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Optional
from services.alley_routing import build_alley_route
from fastapi import APIRouter, Depends, HTTPException, Header
from jose import JWTError, jwt

from models.schemas import (
    ChatRequest,
    ChatResponse,
    DirectionsRequest,
    DirectionsResponse,
    OnboardingSurvey,
    PreferenceOut,
    PreferenceUpdate,
    RouteStepOut,
    SearchRequest,
    SearchResponse,
    ExtractedIntent,
    SurveyAnswers
)
from services.ranking import UserPreference
from services.search_service import (
    candidate_to_dict,
    preference_from_survey,
    run_search,
    preference_from_choices
)
from services.alley_routing import (
    AlleyGraph,
    build_alley_route,
    load_graph_from_rows,
)
from services.ingredient_names import canonical_allergen_list
from services.walking import (
    campus_distances,
    gate_by_id,
    haversine as _haversine,
    is_campus_origin,
    origin_distances,
    walking_route,
)
router = APIRouter(tags=["HEANA"])

# ------------------------------------------------------------
# Giả lập DB access (thay bằng mysql.connector thật trong production)
# ------------------------------------------------------------

# Trong code thật, bạn sẽ inject connection hoặc dùng dependency.
# Ở đây để demo logic, ta giả định có các hàm fetch_*.

def get_db_connection():
    import mysql.connector
    from db_config import MYSQL

    return mysql.connector.connect(**MYSQL)


def fetch_places(campus: Optional[str] = None) -> list[dict]:
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    if campus:
        cur.execute("SELECT * FROM places WHERE is_active=1 AND campus=%s", (campus,))
    else:
        cur.execute("SELECT * FROM places WHERE is_active=1")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def fetch_dishes(place_ids: list[int]) -> list[dict]:
    if not place_ids:
        return []
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    placeholders = ",".join(["%s"] * len(place_ids))
    cur.execute(f"SELECT * FROM dishes WHERE place_id IN ({placeholders}) AND is_available=1", place_ids)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    # Parse JSON ingredients
    for r in rows:
        if isinstance(r.get("ingredients"), str):
            try:
                r["ingredients"] = json.loads(r["ingredients"])
            except Exception:
                r["ingredients"] = []
    return rows

def fetch_survey_done(user_id: str) -> bool:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT survey_done FROM user_preferences WHERE user_id=%s", (user_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return bool(row and row[0])

def fetch_user_preference(user_id: str) -> UserPreference:
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM user_preferences WHERE user_id=%s", (user_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        return UserPreference()
    allergies = row.get("allergies") or []
    if isinstance(allergies, str):
        try:
            allergies = json.loads(allergies)
        except Exception:
            allergies = []
    return UserPreference(
        w_price=float(row["w_price"]),
        w_distance=float(row["w_distance"]),
        w_quality=float(row["w_quality"]),
        w_freshness=float(row["w_freshness"]),
        allergies=list(allergies),
    )


def save_user_preference(user_id: str, pref: UserPreference, survey_done: bool = True):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO user_preferences (user_id, w_price, w_distance, w_quality, w_freshness, allergies, survey_done)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
          w_price=VALUES(w_price),
          w_distance=VALUES(w_distance),
          w_quality=VALUES(w_quality),
          w_freshness=VALUES(w_freshness),
          allergies=VALUES(allergies),
          survey_done=VALUES(survey_done)
        """,
        (
            user_id,
            pref.w_price,
            pref.w_distance,
            pref.w_quality,
            pref.w_freshness,
            json.dumps(pref.allergies, ensure_ascii=False),
            1 if survey_done else 0,
        ),
    )
    conn.commit()
    cur.close()
    conn.close()


def fetch_alley_graph_for_place(place_id: int) -> AlleyGraph:
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    # Lấy tất cả node liên quan (đơn giản: theo campus của quán)
    cur.execute("SELECT campus FROM places WHERE id=%s", (place_id,))
    prow = cur.fetchone()
    campus = prow["campus"] if prow else None

    if campus:
        cur.execute("SELECT * FROM alley_nodes WHERE campus=%s OR place_id=%s", (campus, place_id))
    else:
        cur.execute("SELECT * FROM alley_nodes WHERE place_id=%s", (place_id,))
    nodes = cur.fetchall()

    node_ids = [n["id"] for n in nodes]
    edges = []
    if node_ids:
        ph = ",".join(["%s"] * len(node_ids))
        cur.execute(
            f"SELECT * FROM alley_edges WHERE from_node_id IN ({ph}) OR to_node_id IN ({ph})",
            node_ids + node_ids,
        )
        edges = cur.fetchall()
    cur.close()
    conn.close()
    return load_graph_from_rows(nodes, edges)


# Auth helper (giả định dùng JWT giống app.py hiện tại)
from auth_deps import decode_token

def get_current_user_id(authorization: Optional[str] = Header(None)) -> Optional[str]:
    user = decode_token(authorization)
    return user["id"] if user else None


# ------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------

@router.post("/onboarding", response_model=PreferenceOut)
def submit_onboarding(
    body: SurveyAnswers,
    user_id: Optional[str] = Depends(get_current_user_id),
):
    if not user_id:
        raise HTTPException(401, "Cần đăng nhập để lưu preference.")
    pref = preference_from_choices(body.q1, body.q2, body.allergies_text)
    save_user_preference(user_id, pref, survey_done=True)
    return PreferenceOut(
        w_price=pref.w_price,
        w_distance=pref.w_distance,
        w_quality=pref.w_quality,
        w_freshness=pref.w_freshness,
        allergies=pref.allergies,
        survey_done=True,
    )


@router.get("/preferences", response_model=PreferenceOut)
def get_preferences(user_id: Optional[str] = Depends(get_current_user_id)):
    if not user_id:
        raise HTTPException(401, "Cần đăng nhập.")
    pref = fetch_user_preference(user_id)
    return PreferenceOut(
        w_price=pref.w_price,
        w_distance=pref.w_distance,
        w_quality=pref.w_quality,
        w_freshness=pref.w_freshness,
        allergies=pref.allergies,
        survey_done=fetch_survey_done(user_id),
    )


@router.put("/preferences", response_model=PreferenceOut)
def update_preferences(
    body: PreferenceUpdate,
    user_id: Optional[str] = Depends(get_current_user_id),
):
    if not user_id:
        raise HTTPException(401, "Cần đăng nhập.")
    pref = UserPreference(
        w_price=body.w_price,
        w_distance=body.w_distance,
        w_quality=body.w_quality,
        w_freshness=body.w_freshness,
        allergies=body.allergies,
    )
    save_user_preference(user_id, pref, survey_done=True)
    return PreferenceOut(
        w_price=pref.w_price,
        w_distance=pref.w_distance,
        w_quality=pref.w_quality,
        w_freshness=pref.w_freshness,
        allergies=pref.allergies,
        survey_done=True,
    )


@router.post("/search", response_model=SearchResponse)
def search_places(
    body: SearchRequest,
    user_id: Optional[str] = Depends(get_current_user_id),
):
    """
    Full search pipeline:
    Hard Filter (Allergy + Dietary Preference + Hours + Dish) → Soft Ranking → Top K
    """
    if user_id:
        pref = fetch_user_preference(user_id)
        pref.allergies = canonical_allergen_list(
            list(pref.allergies) + list(body.allergies or [])
        )
    else:
        pref = UserPreference(allergies=canonical_allergen_list(body.allergies or []))

    place_rows = fetch_places(body.campus)
    place_ids = [p["id"] for p in place_rows]
    dish_rows = fetch_dishes(place_ids)

    # Quãng ĐI BỘ thật (cổng gần nhất hoặc GPS). Lỗi định tuyến -> ranking tự dùng đường chim bay.
    distance_lookup: dict[int, float] = {}
    if body.campus and place_rows:
        conn = get_db_connection()
        try:
            walk = origin_distances(conn, body.campus, body.user_lat, body.user_lng, place_rows)
            distance_lookup = {pid: v["meters"] for pid, v in walk.items()}
        except Exception as exc:
            print(f"[WALK] {type(exc).__name__}: {exc}")
        finally:
            conn.close()

    ranked, relaxation = run_search(
        place_rows=place_rows,
        dish_rows=dish_rows,
        preference=pref,
        user_lat=body.user_lat,
        user_lng=body.user_lng,
        required_dish=body.required_dish,
        place_name=body.place_name,
        min_price=body.budget_min,
        max_price=body.budget,
        max_radius_m=float(body.radius_m) if body.radius_m is not None else None,
        top_k=len(place_rows) if body.all_candidates else 50,
        diet_preference=body.preference,
        distance_lookup=distance_lookup or None,
    )

    return SearchResponse(
        places=[candidate_to_dict(p) for p in ranked],  # type: ignore
        total=len(ranked),
        relaxation=relaxation if not ranked else None,
    )


def fetch_place_by_id(place_id: int) -> Optional[dict]:
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM places WHERE id=%s AND is_active=1", (place_id,))
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()


@router.post("/directions", response_model=DirectionsResponse)
def get_directions(body: DirectionsRequest):
    """
    Dẫn đường 2 chặng:
    - Stage 1: GPS → Alley Entrance (OSRM)
    - Stage 2: Landmark steps trong hẻm (Dijkstra trên alley graph)
    """
    place = fetch_place_by_id(body.place_id)
    if not place:
        raise HTTPException(404, "Không tìm thấy quán.")

    graph = fetch_alley_graph_for_place(body.place_id)
    alley_result = build_alley_route(graph, body.place_id)

    has_alley = alley_result.found
    stage2_steps: list[RouteStepOut] = []
    stage2_total = 0.0
    if has_alley:
        stage2_total = alley_result.total_distance_m
        stage2_steps = [
            RouteStepOut(
                node_id=s.node_id,
                node_name=s.node_name,
                instruction=s.instruction,
                distance_m=s.distance_m,
                lat=s.lat,
                lng=s.lng,
                image_url=s.image_url,
                node_type=s.node_type,
            )
            for s in alley_result.steps
        ]

    # Điểm xuất phát: toạ độ gửi lên là cổng trường -> chọn cổng GẦN NHẤT theo quãng đi bộ
    campus = place.get("campus")
    start_lat, start_lng, start_label = body.user_lat, body.user_lng, "Vị trí của bạn"
    walk_info: Optional[dict] = None
    conn = get_db_connection()
    try:
        if campus and is_campus_origin(campus, body.user_lat, body.user_lng):
            walk_info = campus_distances(conn, campus, [place]).get(body.place_id)
            gate = gate_by_id(walk_info["gate"]) if walk_info else None
            if gate:
                start_lat, start_lng, start_label = gate["lat"], gate["lng"], gate["name"]
        elif campus:
            walk_info = origin_distances(conn, campus, body.user_lat, body.user_lng, [place]).get(body.place_id)
    except Exception as exc:
        print(f"[WALK] {type(exc).__name__}: {exc}")
    finally:
        conn.close()

    # Cổng hẻm bị services/walking loại (cách đường đi bộ > 25 m) -> đi thẳng tới quán
    alley_ok = has_alley and (walk_info is None or walk_info.get("via_alley") or walk_info.get("kind") != "walking")

    # Đích chặng 1: cổng hẻm của tuyến tốt nhất; không có thì cổng lưu trong places; không có nữa thì quán
    if alley_ok and alley_result.entrance_node:
        target_lat = alley_result.entrance_node.lat
        target_lng = alley_result.entrance_node.lng
    elif has_alley:
        target_lat, target_lng = float(place["lat"]), float(place["lng"])
    else:
        target_lat = float(place.get("alley_entrance_lat") or place["lat"])
        target_lng = float(place.get("alley_entrance_lng") or place["lng"])

    # Profile đi bộ (FOSSGIS). Server router.project-osrm.org cũ chỉ có profile ô tô.
    stage1_poly: list = []
    stage1_dist = 0.0
    stage1_dur = 0.0
    route = walking_route(start_lat, start_lng, target_lat, target_lng)
    kind = "walking"
    if route:
        stage1_poly = route["coordinates"]
        stage1_dist = route["distance_m"]
        stage1_dur = route["duration_sec"]
    else:
        kind = "straight"
        stage1_poly = [[start_lng, start_lat], [target_lng, target_lat]]
        stage1_dist = _haversine(start_lat, start_lng, target_lat, target_lng)
        stage1_dur = stage1_dist / 1.33

    msg = ""
    if not has_alley:
        msg = alley_result.message or "Quán chưa có dữ liệu dẫn đường trong hẻm."
        msg += " Chỉ hiển thị đường đến vị trí quán."
    elif not alley_ok:
        msg = "Toạ độ cổng hẻm của quán có vẻ bị lệch so với bản đồ, đang chỉ đường thẳng tới quán."
    if kind == "straight":
        msg = (msg + " " if msg else "") + "Không lấy được đường đi bộ, đang hiện đường chim bay."
    if not alley_ok:
        stage2_steps, stage2_total = [], 0.0
    # Đích chặng 1 là cổng hẻm lưu trong places (không có đồ thị hẻm): đi nốt đoạn cổng hẻm -> quán
    tail_m = 0.0
    if not (alley_ok and has_alley):
        p_lat, p_lng = float(place["lat"]), float(place["lng"])
        tail_m = _haversine(target_lat, target_lng, p_lat, p_lng)
        if tail_m > 3:
            stage1_poly = [*stage1_poly, [p_lng, p_lat]]
        else:
            tail_m = 0.0

    return DirectionsResponse(
        place_id=body.place_id,
        place_name=place["name"],
        stage1_distance_m=round(stage1_dist + tail_m),
        stage1_duration_sec=round(stage1_dur + tail_m / 1.33),
        stage1_polyline=stage1_poly,
        stage2=stage2_steps,
        stage2_total_m=round(stage2_total),
        has_alley_data=has_alley and alley_ok,
        message=msg,
        start_label=start_label,
        start_lat=start_lat,
        start_lng=start_lng,
        total_distance_m=round(stage1_dist + tail_m + stage2_total),
        distance_kind=kind,
    )
