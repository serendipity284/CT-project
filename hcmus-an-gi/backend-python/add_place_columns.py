import mysql.connector
from db_config import MYSQL

conn = mysql.connector.connect(**MYSQL)
cur = conn.cursor()
print("Database:", MYSQL["host"], MYSQL["port"], MYSQL["database"])

cur.execute(
    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
    "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='places'",
    (MYSQL["database"],),
)
have = {r[0].lower() for r in cur.fetchall()}

if "phone" not in have:
    cur.execute("ALTER TABLE places ADD COLUMN phone VARCHAR(60) NULL")
if "menu_notes" not in have:
    cur.execute("ALTER TABLE places ADD COLUMN menu_notes TEXT NULL")

conn.commit()
print("OK")
cur.close()
conn.close()