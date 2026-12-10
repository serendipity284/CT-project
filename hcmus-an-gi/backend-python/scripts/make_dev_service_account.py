"""Tạo serviceAccount.json GIẢ để chạy backend ở máy local khi chưa có file Firebase thật.

    .venv/Scripts/python scripts/make_dev_service_account.py

- Backend bắt buộc có file này mới khởi động (app.py khởi tạo firebase_admin lúc import).
- File giả: mọi thứ chạy bình thường (tìm quán, chat, MySQL...), CHỈ đăng nhập bằng Google/Firebase là không dùng được.
  Cần đăng nhập Firebase thật -> xin file serviceAccount.json thật của nhóm (không commit, đã có trong .gitignore).
- Không ghi đè nếu file đã tồn tại.
"""
import json
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

out = Path(__file__).resolve().parent.parent / "serviceAccount.json"
if out.exists():
    sys.exit(f"Đã có {out}, không ghi đè.")

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption()).decode()
out.write_text(json.dumps({
    "type": "service_account",
    "project_id": "local-fake",
    "private_key_id": secrets.token_hex(20),
    "private_key": pem,
    "client_email": "fake@local-fake.iam.gserviceaccount.com",
    "client_id": str(secrets.randbelow(10**20)),
    "token_uri": "https://oauth2.googleapis.com/token",
}, indent=2), encoding="utf-8")
print(f"Đã tạo {out} (GIẢ, chỉ để chạy local).")
