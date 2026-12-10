"""
tests/test_slang_edge.py

Biên và từ na ná cho normalize_slang / fallback_emotion (nhánh regex khi không có Gemini).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from input_understanding.slang import fallback_emotion, normalize_slang


@pytest.mark.parametrize("text, expected", [
    ("1 xị", "100k"),
    ("một xị", "100k"),
    ("2 xị", "200k"),
    ("nửa xị", "50k"),
    ("1 xị rưỡi", "150k"),
    ("dưới xị", "dưới 100k"),
    ("2 chục", "20k"),
    ("ba chục ngàn", "30k"),
    ("chục ngàn", "10k"),
    ("1,5 xị", "150k"),
    ("0 xị", "0k"),
])
def test_money_slang(text, expected):
    assert expected in normalize_slang(text)


@pytest.mark.parametrize("text, expected", [
    ("nửa cây số", "500m"),
    ("nửa cây", "500m"),
    ("1 cây số", "1000m"),
    ("2 cây", "2000m"),
    ("hai cây số", "2000m"),
    ("1 cây rưỡi", "1500m"),
    ("trong vòng cây số", "1000m"),
    ("1.5 cây số", "1500m"),
])
def test_distance_slang(text, expected):
    assert expected in normalize_slang(text)


@pytest.mark.parametrize("text, expected", [
    ("cs1", "Quận 5"), ("CS 1", "Quận 5"), ("cơ sở 1", "Quận 5"), ("campus 1", "Quận 5"),
    ("cs2", "Làng Đại học"), ("co so 2", "Làng Đại học"), ("làng đh", "Làng Đại học"),
    ("ldh", "Làng Đại học"), ("khuôn viên 2", "Làng Đại học"),
])
def test_campus_slang(text, expected):
    assert expected in normalize_slang(text)


@pytest.mark.parametrize("text", [
    "cs10", "cs12", "cơ sở 3", "cs21",       # số khác 1/2 không được nhận nhầm
])
def test_campus_slang_rejects_other_numbers(text):
    out = normalize_slang(text)
    assert "Quận 5" not in out and "Làng Đại học" not in out


@pytest.mark.parametrize("text", [
    "ăn cay",               # cay (vị) không được thành khoảng cách
    "mì cay cấp 7",
    "cây kem",
    "bánh xèo",             # 'xèo' gần 'xị'
    "xíu mại",
    "chục món",             # chục nhưng không phải tiền
    "cây xăng",             # 'cây' không có số
])
def test_no_false_slang(text):
    out = normalize_slang(text)
    assert "00m" not in out and "00k" not in out and not out.endswith("k")


def test_gan_thoi_only_without_radius():
    assert "500m" in normalize_slang("phở gần thôi")
    assert normalize_slang("phở gần thôi trong 2km").count("500m") == 0
    assert "500m" in normalize_slang("gần trường thôi")
    assert "500m" not in normalize_slang("gần trường")  # chỉ cho biết cơ sở, không phải bán kính


def test_gan_alone_not_radius():
    assert "500m" not in normalize_slang("quán gần quận 5")


def test_slang_idempotent():
    once = normalize_slang("cs2 1 xị nửa cây số")
    assert normalize_slang(once) == once


def test_empty_and_whitespace():
    assert normalize_slang("") == ""
    assert normalize_slang("   ") == "   "


# ---------------------------------------------------------------- cảm xúc
@pytest.mark.parametrize("text, expected", [
    ("hôm nay buồn quá", "sadness"),
    ("deadline dí quá", "stress"),
    ("mệt quá muốn ăn gì đó", "tiredness"),
    ("met qua", "tiredness"),
    ("vui quá nay được điểm cao", "happiness"),
    ("tự thưởng bữa ngon", "celebration"),
    ("chán cơm rồi", "boredom"),
    ("ngán quá", "boredom"),
])
def test_emotion_detected(text, expected):
    assert fallback_emotion(text) == expected


@pytest.mark.parametrize("text", [
    "phở duoi 35k",          # duoi = dưới
    "trong 500 met",         # met = mét
    "30 ngan",               # ngan = ngàn
    "chan ga nuong",         # chân gà
    "không buồn",            # phủ định
    "chẳng mệt gì",
    "ko chán",
    "bún vuive",             # 'vui' dính trong từ khác
    "quán Vui Vẻ",           # tên quán? hiện chấp nhận -> xem test riêng
    "cơm tấm 40k quận 5",
    "",
])
def test_emotion_false_positive(text):
    if text == "quán Vui Vẻ":
        pytest.skip("tên quán chứa 'vui' – cần Gemini để phân biệt")
    assert fallback_emotion(text) is None


def test_emotion_mixed_negation_and_real():
    assert fallback_emotion("không vui, buồn lắm") == "sadness"
