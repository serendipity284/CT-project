# Cài HCMUS Ăn Gì từ đầu (máy mới, clone từ GitHub)

Làm xong: web chạy ở `http://localhost:8080`, backend ở `http://localhost:8000`, database có đủ
**142 quán** (137 quán thật trong hẻm quanh 2 cơ sở) + thực đơn + cache quãng đi bộ.

Cần cài: **XAMPP** (MySQL/MariaDB), **Python 3.11+**, **Node.js 20+**, Git.

---

## Bước 1: Lấy code

```bat
git clone https://github.com/serendipity284/CT-project.git
cd CT-project\hcmus-an-gi
```

## Bước 2: Database (XAMPP)

1. Mở **XAMPP Control Panel**, Start **Apache** và **MySQL**.
2. Mở `http://localhost/phpmyadmin`:
   - Tab **Databases**: tạo database tên **`hcmus_an_gi`**, collation **`utf8mb4_unicode_ci`**.
   - Chọn `hcmus_an_gi`, tab **Import**, chọn file **`database/hcmus_an_gi_full.sql`**, bấm **Import**.

   > Dùng `database/hcmus_an_gi_full.sql` (cấu trúc **và** toàn bộ dữ liệu), **không** dùng `heana_schema.sql` (chỉ có cấu trúc, DB rỗng).

   Cách khác bằng dòng lệnh (mở **cmd**, không phải PowerShell, vì PowerShell không hỗ trợ dấu `<`):
   ```bat
   C:\xampp\mysql\bin\mysql -uroot -e "CREATE DATABASE hcmus_an_gi CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
   C:\xampp\mysql\bin\mysql -uroot --default-character-set=utf8mb4 hcmus_an_gi < database\hcmus_an_gi_full.sql
   ```
3. Kiểm tra: trong phpMyAdmin, bảng `places` phải có **142** dòng, `dishes` có **396** dòng.

<details>
<summary>Dùng Docker thay cho XAMPP (tuỳ chọn)</summary>

```bat
docker compose up -d
```
Lần đầu tự tạo DB và nạp `database/hcmus_an_gi_full.sql`. Đừng chạy cùng lúc với MySQL của XAMPP (cùng cổng 3306),
hoặc đổi cổng: `set MYSQL_PORT=3307 && docker compose up -d`, rồi sửa `MYSQL_PORT=3307` trong `backend-python/.env`.
</details>

## Bước 3: Backend (FastAPI)

```bat
cd backend-python
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Mở `backend-python/.env` và điền:

| Biến | Cần không | Ghi chú |
|---|---|---|
| `MYSQL_*` | có | XAMPP mặc định: user `root`, mật khẩu **để trống**, DB `hcmus_an_gi` (giữ nguyên như file mẫu) |
| `GEMINI_API_KEY` | **có** (cho chat) | mỗi người tự lấy key miễn phí tại Google AI Studio (aistudio.google.com) → *Get API key*. Không có key: chat vẫn chạy bằng luật regex dự phòng nhưng kém hơn |
| `JWT_SECRET` | có | chuỗi bất kỳ, dài |
| `FIREBASE_SERVICE_ACCOUNT` | có | giữ `serviceAccount.json`, xem dưới |
| `GOOGLE_MAPS_API_KEY`, `GOOGLE_TRANSLATE_API_KEY` | không | để trống được |

**File `serviceAccount.json`** (backend bắt buộc có mới chạy; file này **không** nằm trên GitHub):
- Cần đăng nhập Google/Firebase thật: xin file `serviceAccount.json` của nhóm, chép vào `backend-python/`.
- Chỉ cần chạy thử (mọi thứ trừ đăng nhập Firebase): tạo file giả
  ```bat
  python scripts\make_dev_service_account.py
  ```

Chạy backend:
```bat
python -m uvicorn app:app --reload --port 8000
```
Kiểm tra: `http://localhost:8000/health` ra `"mysql": true`. `http://localhost:8000/places?campus=q5` ra danh sách quán.

## Bước 4: Frontend (React + Vite)

Mở terminal khác, ở thư mục `hcmus-an-gi`:
```bat
copy .env.example .env
npm install
npm run dev
```
Mở `http://localhost:8080`.

Từ lần sau: chạy `start.bat` ở thư mục `hcmus-an-gi` (mở cả backend lẫn frontend; cần venv tên `venv` như bước 3 và MySQL của XAMPP đã Start).

---

## Dữ liệu quán: sửa, thêm, chia sẻ cho team

| Việc | Làm thế nào |
|---|---|
| Xem quán nào còn thực đơn **giả lập** | `backend-python/test_data/MENU_GIA_LAP.md` |
| Nhập thực đơn thật | ghi vào `backend-python/test_data/real_menus.json` (hướng dẫn trong MENU_GIA_LAP.md), rồi chạy `python test_data\sync_places.py` trong `backend-python`. Không xoá quán nào, giữ nguyên ID |
| **Chia sẻ DB mới cho team** sau khi sửa dữ liệu | `python database\export_db.py` (đọc `backend-python/.env`, dùng mysqldump của XAMPP), rồi commit `database/hcmus_an_gi_full.sql` |
| Xuất từ Docker | `python database\export_db.py --docker <tên container>` |
| Nguồn gốc 137 quán | `backend-python/test_data/osm_alley_places.json` (OpenStreetMap, đã đối chiếu Google Maps), `google_alley_places.json` (Google Maps) |

`export_db.py` tự chuẩn hoá file để import được cả MySQL 8 lẫn MariaDB của XAMPP.
**Lưu ý:** file dump gồm cả bảng `users`, `reviews`... Hiện các bảng đó rỗng. Khi đã có tài khoản/review thật, cân nhắc trước khi commit.

## Chạy test

```bat
cd backend-python
venv\Scripts\activate
set PYTHONUTF8=1
python -m pytest -m "not gemini" tests                       :: ~470 test, không gọi Gemini
python -m pytest -m gemini tests\test_chat_gemini_live.py    :: gọi Gemini thật (~5 phút)
python test_data\check_dataset.py --gemini                   :: kiểm tra trên dữ liệu thật (backend phải đang chạy)
```
Chi tiết: `backend-python/NOTES_GEMINI_VA_TEST.md`.

## Lỗi hay gặp

| Lỗi | Cách sửa |
|---|---|
| `Khong thay file Firebase JSON` | thiếu `backend-python/serviceAccount.json`, xem bước 3 |
| `/health` ra `"mysql": false` | MySQL trong XAMPP chưa Start, hoặc sai `MYSQL_*` trong `.env` |
| Import báo `Unknown collation` / lỗi cú pháp | XAMPP quá cũ (MariaDB < 10.2): cài XAMPP 8.x |
| Cổng 3306 đã bị dùng | đang chạy cả XAMPP lẫn Docker MySQL: tắt một bên |
| Chat trả lời kém, không hiểu tiếng lóng | chưa có `GEMINI_API_KEY` trong `.env` (đang chạy luật dự phòng) |
| Khoảng cách có dấu "≈" | server tính đường đi bộ (OSRM) tạm lỗi, đang hiện đường chim bay; tự thử lại |
