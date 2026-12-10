def pytest_configure(config):
    config.addinivalue_line("markers", "gemini: gọi Gemini thật (tốn quota); bỏ qua bằng -m \"not gemini\"")


import pytest


@pytest.fixture(autouse=True)
def _no_chat_rate_limit(monkeypatch):
    """Test gọi /chat rất nhiều lần từ cùng 1 'IP' -> tắt giới hạn 20 lượt/phút trong test."""
    import sys
    mod = sys.modules.get("app")
    if mod is not None and hasattr(mod, "CHAT_PER_MINUTE"):
        monkeypatch.setattr(mod, "CHAT_PER_MINUTE", 10**9)
    yield
