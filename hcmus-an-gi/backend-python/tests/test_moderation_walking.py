"""
tests/test_moderation_walking.py

- Kiểm duyệt review tầng 1: từ tục vs từ thường na ná (không dấu), viết che, spam.
- Tính quãng đi bộ (_best) với OSRM giả lập: chọn cổng gần nhất, cổng hẻm sai bị loại,
  OSRM lỗi -> đường chim bay, quãng trong hẻm được cộng thêm.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch

import pytest

from app import classify_review_moderation  # noqa: E402
from services import walking  # noqa: E402

os.environ.pop("GEMINI_API_KEY", None)  # chỉ test tầng 1 (sau khi app nạp .env)


# ================================================================ moderation
@pytest.mark.parametrize("text", [
    "quán này ngon lắm",
    "ngủ ngon sau khi ăn",            # ngủ ≠ ngu
    "ngu ngon qua",                   # không dấu: 'ngu' có thể là 'ngủ' -> để Gemini
    "phần ăn lớn, đáng tiền",          # lớn ≠ lồn
    "phan an lon, re",                # lon (không dấu) = lớn
    "nhân viên cắt thịt nhanh",
    "cut thit gon",
    "buổi trưa đông khách",            # buổi ≠ buồi
    "buoi trua dong",
    "các món đều ổn",                  # các ≠ cặc
    "cac mon deu on",
    "dở, mặn, đắt quá",                # chê quán vẫn clean
    "phục vụ chậm, hơi dơ",
    "ngonnnn quá",                     # lặp < 7 vẫn ok
    "cơm 35k, ổn áp",
    "dmx gần quán",                    # dmx không phải dm
    "vlog review quán",                # vlog không phải vl
    "ccc",                             # không đủ dấu hiệu
])
def test_moderation_clean(text):
    assert classify_review_moderation(text) == "clean"


@pytest.mark.parametrize("text", [
    "đm quán dở",
    "DM quán dở",
    "vcl đắt",
    "đồ ngu, quán như hạch",           # có dấu -> ngu là tục
    "cút đi",
    "đ.m quán",
    "đ** phục vụ",
    "f*ck this",
    "chủ quán mất dạy",
    "đồ súc vật",
    "fuck",
    "quán như lồn",
])
def test_moderation_toxic(text):
    assert classify_review_moderation(text) == "toxic"


@pytest.mark.parametrize("text", [
    "liên hệ 0912345678 để mua",
    "vào https://abc.xyz nhận quà",
    "zalo.me/123 giá rẻ",
    "aaaaaaaa",
    "!!!!!!",
    "😀😀😀😀",
    "1234567",
])
def test_moderation_spam(text):
    assert classify_review_moderation(text) == "spam"


# ================================================================ walking
GATES = [{"id": "g1", "lat": 10.0, "lng": 106.0}, {"id": "g2", "lat": 10.01, "lng": 106.0}]


def _place(pid, lat=10.005, lng=106.0, alley=None):
    p = {"id": pid, "lat": lat, "lng": lng}
    if alley:
        p["alley_entrance_lat"], p["alley_entrance_lng"] = alley
    return p


def _run(places, matrix, snaps):
    targets = walking._targets_for_places(places, None)
    with patch.object(walking, "walk_matrix", return_value=(matrix, snaps)):
        return walking._best(GATES, targets, {p["id"]: p for p in places})


def test_picks_nearest_gate():
    res = _run([_place(1)], [[800.0], [300.0]], [2.0])
    assert res[1]["gate"] == "g2" and res[1]["meters"] == 300 and res[1]["kind"] == "walking"


def test_tie_keeps_first_gate():
    res = _run([_place(1)], [[300.0], [300.0]], [2.0])
    assert res[1]["gate"] == "g1"


def test_alley_route_adds_inside_distance():
    # quán cách cổng hẻm ~ 55 m (0.0005 độ vĩ)
    p = _place(1, lat=10.0055, alley=(10.005, 106.0))
    # đích 0 = quán (bị bỏ vì có cổng hẻm hợp lệ), đích 1 = cổng hẻm
    res = _run([p], [[100.0, 400.0], [100.0, 500.0]], [3.0, 5.0])
    assert res[1]["via_alley"] is True
    assert 450 <= res[1]["meters"] <= 460      # 400 + ~55 m trong hẻm


def test_alley_entrance_too_far_from_road_is_ignored():
    p = _place(1, lat=10.0055, alley=(10.005, 106.0))
    snap = walking.MAX_ENTRANCE_SNAP_M + 1
    res = _run([p], [[700.0, 400.0], [650.0, 500.0]], [3.0, snap])
    assert res[1]["via_alley"] is False and res[1]["meters"] == 650


def test_alley_entrance_snap_exactly_limit_is_kept():
    p = _place(1, lat=10.0055, alley=(10.005, 106.0))
    res = _run([p], [[700.0, 400.0], [650.0, 500.0]], [3.0, walking.MAX_ENTRANCE_SNAP_M])
    assert res[1]["via_alley"] is True


def test_alley_same_point_as_place_ignored():
    p = _place(1, alley=(10.005, 106.0))      # trùng toạ độ quán
    targets = walking._targets_for_places([p], None)
    assert len(targets[1]) == 1


def test_osrm_failure_falls_back_to_straight():
    places = [_place(1)]
    targets = walking._targets_for_places(places, None)
    with patch.object(walking, "walk_matrix", return_value=None):
        res = walking._best(GATES, targets, {1: places[0]})
    assert res[1]["kind"] == "straight"
    assert 540 <= res[1]["meters"] <= 570      # ~0.005 độ vĩ ≈ 556 m


def test_unreachable_place_marked_straight():
    res = _run([_place(1)], [[None], [None]], [2.0])
    assert res[1]["kind"] == "straight"


def test_seconds_match_walking_speed():
    res = _run([_place(1)], [[800.0], [400.0]], [2.0])
    assert res[1]["seconds"] == round(400 / walking.WALK_M_PER_SEC)


def test_is_campus_origin_tolerance():
    g = walking.CAMPUS_GATES["q5"][0]
    assert walking.is_campus_origin("q5", g["lat"], g["lng"])
    assert walking.is_campus_origin("q5", g["lat"] + 0.0003, g["lng"])       # ~33 m
    assert not walking.is_campus_origin("q5", g["lat"] - 0.0005, g["lng"])   # ~55 m (phía xa cổng phụ)


def test_haversine_known_distance():
    assert walking.haversine(10.0, 106.0, 10.0, 106.0) == 0
    assert 1110 <= walking.haversine(10.0, 106.0, 10.01, 106.0) <= 1113
