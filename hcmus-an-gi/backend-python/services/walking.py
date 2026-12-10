"""Khoảng cách ĐI BỘ thật (không phải đường chim bay) từ cổng trường / vị trí người dùng tới quán.

- Cổng trường lấy từ OpenStreetMap (node barrier=gate nằm trên ranh giới khuôn viên HCMUS).
  Khoảng cách tới 1 quán = quãng đi bộ ngắn nhất từ CỔNG GẦN NHẤT.
- Dùng OSRM table service (profile foot) của FOSSGIS: 1 request cho cả danh sách quán.
- Cộng thêm đoạn "snap": từ điểm thật tới đường đi bộ gần nhất mà OSRM bám vào
  (quán nằm sâu trong hẻm chưa có trên bản đồ vẫn được tính phần đi bộ cuối).
- Quán có dữ liệu hẻm: đích chặng 1 là từng cổng hẻm, cộng quãng Dijkstra trong hẻm, lấy min.
- Kết quả theo cổng trường được lưu vào bảng place_walk_distance; tự tính lại khi tọa độ quán đổi.
- Không gọi được OSRM -> trả đường chim bay và đánh dấu kind="straight" (không giả làm số đi bộ).
"""
from __future__ import annotations

import logging
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional

import requests

logger = logging.getLogger(__name__)

OSRM_FOOT_URL = os.getenv("OSRM_FOOT_URL", "https://routing.openstreetmap.de/routed-foot").rstrip("/")
WALK_M_PER_SEC = 80 / 60  # ~4.8 km/h, khớp WALK_M_PER_MIN của frontend
_CHUNK = 80  # số đích tối đa trong 1 request table (giới hạn độ dài URL)
_TIMEOUT = 12
_UA = {"User-Agent": "hcmus-an-gi/1.0 (student project)"}

# Nguồn: OpenStreetMap (node id ghi kèm để kiểm tra lại khi cần)
CAMPUS_GATES: dict[str, list[dict]] = {
    "q5": [
        {"id": "q5-nvc-chinh", "name": "Cổng chính Nguyễn Văn Cừ", "lat": 10.762831, "lng": 106.682499},  # node 2469698496
        {"id": "q5-nvc-phu", "name": "Cổng phụ Nguyễn Văn Cừ", "lat": 10.763066, "lng": 106.682404},  # node 11075386955
    ],
    "lang": [
        {"id": "lang-nam", "name": "Cổng phía Nam (Quảng trường Sáng tạo)", "lat": 10.875324, "lng": 106.798900},  # node 3069793578
        {"id": "lang-duong-6", "name": "Cổng đường số 6", "lat": 10.877250, "lng": 106.794718},  # node 11025317078
        {"id": "lang-duong-4", "name": "Cổng đường số 4", "lat": 10.877261, "lng": 106.799613},  # node 12525388813
    ],
}
# Đổi khi sửa danh sách cổng -> cache cũ tự bị bỏ
GATES_VERSION = "osm-2026-12-v1"


def haversine(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    r = 6371000.0
    d_lat = math.radians(b_lat - a_lat)
    d_lng = math.radians(b_lng - a_lng)
    s = (math.sin(d_lat / 2) ** 2
         + math.cos(math.radians(a_lat)) * math.cos(math.radians(b_lat)) * math.sin(d_lng / 2) ** 2)
    return 2 * r * math.asin(min(1.0, math.sqrt(s)))


def gate_by_id(gate_id: Optional[str]) -> Optional[dict]:
    for gates in CAMPUS_GATES.values():
        for g in gates:
            if g["id"] == gate_id:
                return g
    return None


def is_campus_origin(campus: str, lat: float, lng: float, tol_m: float = 40.0) -> bool:
    """Toạ độ gửi lên là cổng trường (không phải GPS người dùng)?"""
    return any(haversine(lat, lng, g["lat"], g["lng"]) <= tol_m for g in CAMPUS_GATES.get(campus, []))


# ---------------------------------------------------------------- OSRM
def _table(sources: list[tuple[float, float]], dests: list[tuple[float, float]]):
    """Trả về (distances[s][d] | None, src_snap[s], dst_snap[d]) hoặc None nếu lỗi mạng."""
    coords = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in [*sources, *dests])
    n = len(sources)
    params = {
        "sources": ";".join(str(i) for i in range(n)),
        "destinations": ";".join(str(n + j) for j in range(len(dests))),
        "annotations": "distance",
    }
    url = f"{OSRM_FOOT_URL}/table/v1/driving/{coords}"
    for attempt in range(2):
        try:
            r = requests.get(url, params=params, headers=_UA, timeout=_TIMEOUT)
            data = r.json()
            if data.get("code") == "Ok":
                return (
                    data["distances"],
                    [w.get("distance") or 0.0 for w in data["sources"]],
                    [w.get("distance") or 0.0 for w in data["destinations"]],
                )
            logger.warning("OSRM table code=%s", data.get("code"))
            return None
        except (requests.RequestException, ValueError) as exc:
            logger.warning("OSRM table lỗi (lần %d): %s", attempt + 1, exc)
            time.sleep(0.5)
    return None


def walk_matrix(sources: list[tuple[float, float]], dests: list[tuple[float, float]]):
    """(ma trận quãng đi bộ mét đã cộng snap 2 đầu, snap của từng đích). Ô None = không có đường.
    Trả None nếu OSRM lỗi."""
    out: list[list[Optional[float]]] = [[None] * len(dests) for _ in sources]
    snaps: list[float] = [0.0] * len(dests)
    for start in range(0, len(dests), _CHUNK):
        part = dests[start:start + _CHUNK]
        res = _table(sources, part)
        if res is None:
            return None
        dist, s_snap, d_snap = res
        for j in range(len(part)):
            snaps[start + j] = d_snap[j]
        for i in range(len(sources)):
            for j in range(len(part)):
                v = dist[i][j]
                if v is not None:
                    out[i][start + j] = v + s_snap[i] + d_snap[j]
    return out, snaps


def walking_route(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> Optional[dict]:
    """Đường đi bộ chi tiết (polyline GeoJSON [lng,lat]) cho trang chỉ đường."""
    url = (f"{OSRM_FOOT_URL}/route/v1/driving/{a_lng:.6f},{a_lat:.6f};{b_lng:.6f},{b_lat:.6f}"
           "?overview=full&geometries=geojson")
    try:
        data = requests.get(url, headers=_UA, timeout=_TIMEOUT).json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("OSRM route lỗi: %s", exc)
        return None
    route = (data.get("routes") or [None])[0]
    if not route:
        return None
    wps = data.get("waypoints") or []
    snap = sum((w.get("distance") or 0.0) for w in wps)
    coords = route["geometry"]["coordinates"]
    # nối 2 đầu về điểm thật để đường vẽ chạm tới quán/cổng
    coords = [[a_lng, a_lat], *coords, [b_lng, b_lat]]
    meters = route["distance"] + snap
    return {"coordinates": coords, "distance_m": meters, "duration_sec": meters / WALK_M_PER_SEC}


# ---------------------------------------------------------------- targets
@dataclass
class _Target:
    place_id: int
    lat: float
    lng: float
    extra_m: float = 0.0  # quãng trong hẻm (Dijkstra) sau khi tới cổng hẻm
    via_alley: bool = False  # False = đích là chính quán (luôn có, làm phương án dự phòng)
    entrance_lat: Optional[float] = None
    entrance_lng: Optional[float] = None


def _targets_for_places(places: list[dict], alley_lookup) -> dict[int, list[_Target]]:
    """Mỗi quán -> các điểm đích chặng 1 (quán, hoặc từng cổng hẻm + quãng trong hẻm)."""
    out: dict[int, list[_Target]] = {}
    for p in places:
        pid = int(p["id"])
        lat, lng = float(p["lat"]), float(p["lng"])
        targets = [_Target(pid, lat, lng)]
        alley = alley_lookup(pid) if alley_lookup else []
        if alley:
            targets += [_Target(pid, e_lat, e_lng, extra, True, e_lat, e_lng) for e_lat, e_lng, extra in alley]
        elif p.get("alley_entrance_lat") is not None and p.get("alley_entrance_lng") is not None:
            e_lat, e_lng = float(p["alley_entrance_lat"]), float(p["alley_entrance_lng"])
            extra = haversine(e_lat, e_lng, lat, lng)
            if extra > 3:  # cổng hẻm trùng toạ độ quán = không có thông tin hẻm
                targets.append(_Target(pid, e_lat, e_lng, extra, True, e_lat, e_lng))
        out[pid] = targets
    return out


# Cổng hẻm phải nằm sát đường đi bộ trên bản đồ; xa hơn ngưỡng này -> toạ độ cổng hẻm đáng ngờ
MAX_ENTRANCE_SNAP_M = 25.0


def _best(origins: list[dict], targets: dict[int, list[_Target]], places: dict[int, dict]) -> dict[int, dict]:
    flat = [t for ts in targets.values() for t in ts]
    result: dict[int, dict] = {}
    res = walk_matrix([(o["lat"], o["lng"]) for o in origins], [(t.lat, t.lng) for t in flat]) if flat else ([], [])
    if res is None:  # OSRM lỗi -> đường chim bay, đánh dấu rõ
        for pid, p in places.items():
            best = min(((haversine(o["lat"], o["lng"], float(p["lat"]), float(p["lng"])), o) for o in origins),
                       key=lambda x: x[0])
            result[pid] = {"meters": round(best[0]), "seconds": round(best[0] / WALK_M_PER_SEC),
                           "kind": "straight", "gate": best[1].get("id"), "via_alley": False}
        return result
    matrix, snaps = res
    valid_alley: set[int] = set()
    for j, t in enumerate(flat):
        if t.via_alley:
            if snaps[j] > MAX_ENTRANCE_SNAP_M:
                logger.warning("Quán %s: cổng hẻm (%.6f,%.6f) cách đường đi bộ %.0f m -> bỏ qua, kiểm tra lại dữ liệu hẻm",
                               t.place_id, t.lat, t.lng, snaps[j])
                continue
            valid_alley.add(t.place_id)
    for j, t in enumerate(flat):
        if t.via_alley and snaps[j] > MAX_ENTRANCE_SNAP_M:
            continue
        if not t.via_alley and t.place_id in valid_alley:
            continue  # có tuyến qua cổng hẻm hợp lệ -> không đi tắt thẳng tới quán
        for i, o in enumerate(origins):
            v = matrix[i][j]
            if v is None:
                continue
            total = v + t.extra_m
            cur = result.get(t.place_id)
            if cur is None or total < cur["meters"]:
                result[t.place_id] = {"meters": total, "kind": "walking", "gate": o.get("id"),
                                      "via_alley": t.via_alley}
    for pid, p in places.items():
        if pid not in result:  # OSRM không tìm được đường (điểm ngoài mạng lưới)
            best = min(((haversine(o["lat"], o["lng"], float(p["lat"]), float(p["lng"])), o) for o in origins),
                       key=lambda x: x[0])
            result[pid] = {"meters": best[0], "kind": "straight", "gate": best[1].get("id"), "via_alley": False}
    for v in result.values():
        v["meters"] = round(v["meters"])
        v["seconds"] = round(v["meters"] / WALK_M_PER_SEC)
    return result


# ---------------------------------------------------------------- alley graph
def _alley_lookup_factory(conn, campus: str):
    """Đọc toàn bộ đồ thị hẻm của cơ sở 1 lần; trả hàm place_id -> [(entrance_lat, entrance_lng, quãng_trong_hẻm)]."""
    from services.alley_routing import load_graph_from_rows

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM alley_nodes WHERE campus=%s OR place_id IN "
                    "(SELECT id FROM places WHERE campus=%s)", (campus, campus))
        nodes = cur.fetchall()
        ids = [n["id"] for n in nodes]
        edges = []
        if ids:
            ph = ",".join(["%s"] * len(ids))
            cur.execute(f"SELECT * FROM alley_edges WHERE from_node_id IN ({ph}) OR to_node_id IN ({ph})", ids + ids)
            edges = cur.fetchall()
    finally:
        cur.close()
    if not nodes:
        return None
    graph = load_graph_from_rows(nodes, edges)
    entrances = [n for n in graph.nodes.values() if n.node_type == "entrance"]
    eateries = {n.place_id: n for n in graph.nodes.values() if n.node_type == "eatery" and n.place_id}

    def lookup(place_id: int):
        eatery = eateries.get(place_id)
        if not eatery:
            return []
        out = []
        for ent in entrances:
            res = graph.dijkstra(ent.id, eatery.id)
            if res.found:
                out.append((ent.lat, ent.lng, res.total_distance_m))
        return out

    return lookup


# ---------------------------------------------------------------- cache (theo cổng trường)
_table_ready = False
_lock = threading.Lock()


def ensure_cache_table(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    cur = conn.cursor()
    try:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS place_walk_distance ("
            " place_id INT PRIMARY KEY,"
            " campus ENUM('q5','lang') NOT NULL,"
            " meters INT NOT NULL,"
            " seconds INT NOT NULL,"
            " kind ENUM('walking','straight') NOT NULL,"
            " gate_id VARCHAR(40) NULL,"
            " via_alley TINYINT(1) NOT NULL DEFAULT 0,"
            " fingerprint VARCHAR(160) NOT NULL COMMENT 'toạ độ quán + cổng hẻm + version cổng',"
            " computed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
            " CONSTRAINT fk_walk_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        conn.commit()
        _table_ready = True
    finally:
        cur.close()


def _alley_version(conn, campus: str) -> str:
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM alley_nodes WHERE campus=%s", (campus,))
        n_nodes, max_node = cur.fetchone()
        cur.execute("SELECT COUNT(*), COALESCE(SUM(distance_m),0) FROM alley_edges e JOIN alley_nodes n "
                    "ON n.id=e.from_node_id WHERE n.campus=%s", (campus,))
        n_edges, sum_edges = cur.fetchone()
        return f"{n_nodes}.{max_node}.{n_edges}.{int(sum_edges or 0)}"
    finally:
        cur.close()


def _fingerprint(p: dict, alley_ver: str) -> str:
    def f(v):
        return "-" if v is None else f"{float(v):.6f}"
    return f"{f(p['lat'])},{f(p['lng'])},{f(p.get('alley_entrance_lat'))},{f(p.get('alley_entrance_lng'))}|{alley_ver}|{GATES_VERSION}"


def campus_distances(conn, campus: str, places: Iterable[dict]) -> dict[int, dict]:
    """Quãng đi bộ từ cổng gần nhất của cơ sở tới từng quán (có cache trong MySQL)."""
    places = {int(p["id"]): p for p in places if p.get("lat") is not None}
    if not places or campus not in CAMPUS_GATES:
        return {}
    ensure_cache_table(conn)
    alley_ver = _alley_version(conn, campus)
    fps = {pid: _fingerprint(p, alley_ver) for pid, p in places.items()}

    cur = conn.cursor(dictionary=True)
    try:
        ph = ",".join(["%s"] * len(places))
        cur.execute(f"SELECT * FROM place_walk_distance WHERE place_id IN ({ph})", list(places))
        cached = {r["place_id"]: r for r in cur.fetchall()}
    finally:
        cur.close()

    result: dict[int, dict] = {}
    missing: dict[int, dict] = {}
    for pid, p in places.items():
        row = cached.get(pid)
        if row and row["fingerprint"] == fps[pid] and row["kind"] == "walking":
            result[pid] = {"meters": row["meters"], "seconds": row["seconds"], "kind": row["kind"],
                           "gate": row["gate_id"], "via_alley": bool(row["via_alley"])}
        else:
            missing[pid] = p

    if missing:
        with _lock:
            lookup = _alley_lookup_factory(conn, campus)
            computed = _best(CAMPUS_GATES[campus], _targets_for_places(list(missing.values()), lookup), missing)
            cur = conn.cursor()
            try:
                for pid, v in computed.items():
                    if v["kind"] != "walking":
                        continue  # không cache số chim bay, lần sau thử lại OSRM
                    cur.execute(
                        "INSERT INTO place_walk_distance (place_id,campus,meters,seconds,kind,gate_id,via_alley,fingerprint)"
                        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE campus=VALUES(campus),"
                        " meters=VALUES(meters), seconds=VALUES(seconds), kind=VALUES(kind), gate_id=VALUES(gate_id),"
                        " via_alley=VALUES(via_alley), fingerprint=VALUES(fingerprint)",
                        (pid, campus, v["meters"], v["seconds"], v["kind"], v["gate"], int(v["via_alley"]), fps[pid]),
                    )
                conn.commit()
            finally:
                cur.close()
        result.update(computed)
    return result


_origin_cache: dict[tuple, tuple[float, dict]] = {}


def origin_distances(conn, campus: str, lat: float, lng: float, places: Iterable[dict]) -> dict[int, dict]:
    """Quãng đi bộ từ 1 vị trí bất kỳ (GPS). Toạ độ là cổng trường -> dùng cache theo cổng."""
    places = [p for p in places if p.get("lat") is not None]
    if is_campus_origin(campus, lat, lng):
        return campus_distances(conn, campus, places)
    key = (round(lat, 5), round(lng, 5), tuple(sorted(int(p["id"]) for p in places)))
    hit = _origin_cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    lookup = _alley_lookup_factory(conn, campus) if campus in CAMPUS_GATES else None
    origin = [{"id": None, "lat": lat, "lng": lng}]
    res = _best(origin, _targets_for_places(places, lookup), {int(p["id"]): p for p in places})
    if all(v["kind"] == "walking" for v in res.values()):
        if len(_origin_cache) > 500:
            _origin_cache.clear()
        _origin_cache[key] = (time.time(), res)
    return res


def nearest_gate_for(conn, campus: str, place: dict) -> Optional[dict]:
    d = campus_distances(conn, campus, [place]).get(int(place["id"]))
    return gate_by_id(d["gate"]) if d else None
