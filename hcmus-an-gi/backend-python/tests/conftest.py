def pytest_configure(config):
    config.addinivalue_line("markers", "gemini: gọi Gemini thật (tốn quota); bỏ qua bằng -m \"not gemini\"")
