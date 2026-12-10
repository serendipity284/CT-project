"""Xuất TOÀN BỘ database ra database/hcmus_an_gi_full.sql (để commit, người khác clone về là có đủ dữ liệu).

    python database/export_db.py                      # XAMPP / MySQL cài trên máy (đọc backend-python/.env)
    python database/export_db.py --docker <container> # MySQL chạy trong Docker (vd: hcmus-an-gi-mysql-1)

Sau khi xuất, file được chuẩn hoá để import được cả MySQL 8 lẫn MariaDB (XAMPP):
  - DEFAULT (_utf8mb4'[]')  -> DEFAULT ('[]')
  - bỏ /*!80016 DEFAULT ENCRYPTION='N' */, đổi collation utf8mb4_0900_* -> utf8mb4_unicode_ci
CẢNH BÁO: dump gồm cả bảng users/reviews/saves... Nếu DB có tài khoản/review thật, cân nhắc trước khi commit.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "database" / "hcmus_an_gi_full.sql"
FLAGS = ["--single-transaction", "--routines", "--triggers", "--no-tablespaces", "--skip-dump-date",
         "--default-character-set=utf8mb4"]


def env() -> dict[str, str]:
    vals = {}
    f = ROOT / "backend-python" / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def dump_local() -> bytes:
    e = env()
    exe = shutil.which("mysqldump") or next((p for p in (r"C:\xampp\mysql\bin\mysqldump.exe",) if Path(p).exists()), None)
    if not exe:
        sys.exit("Không tìm thấy mysqldump (PATH hoặc C:\\xampp\\mysql\\bin).")
    cmd = [exe, "-h", e.get("MYSQL_HOST", "127.0.0.1"), "-P", e.get("MYSQL_PORT", "3306"),
           "-u", e.get("MYSQL_USER", "root"), *FLAGS, e.get("MYSQL_DATABASE", "hcmus_an_gi")]
    pw = e.get("MYSQL_PASSWORD", "")
    return subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, "MYSQL_PWD": pw}).stdout


def dump_docker(container: str) -> bytes:
    sh = ('mysqldump -uroot ${MYSQL_ROOT_PASSWORD:+-p$MYSQL_ROOT_PASSWORD} --set-gtid-purged=OFF '
          + " ".join(FLAGS) + " ${MYSQL_DATABASE:-hcmus_an_gi}")
    return subprocess.run(["docker", "exec", container, "sh", "-c", sh], check=True, capture_output=True).stdout


def normalize(sql: str) -> str:
    sql = re.sub(r"DEFAULT \(_utf8mb4'(.*?)'\)", r"DEFAULT ('\1')", sql)
    sql = re.sub(r"\s*/\*!80016 DEFAULT ENCRYPTION='N' \*/", "", sql)
    return re.sub(r"utf8mb4_0900_[a-z_]+", "utf8mb4_unicode_ci", sql)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--docker", metavar="CONTAINER")
    a = ap.parse_args()
    raw = dump_docker(a.docker) if a.docker else dump_local()
    sql = normalize(raw.decode("utf-8"))
    if "CREATE TABLE `places`" not in sql:
        sys.exit("Dump không có bảng places, có thể sai database. Không ghi file.")
    OUT.write_text(sql, encoding="utf-8", newline="\n")
    print(f"Đã xuất {OUT} ({len(sql) // 1024} KB, {sql.count('INSERT INTO')} lệnh INSERT)")
