import mysql.connector

from db_config import MYSQL

conn = mysql.connector.connect(**MYSQL)
cur = conn.cursor()
print("Database:", MYSQL["host"], MYSQL["port"], MYSQL["database"])


def columns():
    cur.execute("SHOW COLUMNS FROM users")
    return {r[0]: r for r in cur.fetchall()}


if "firebase_uid" not in columns():
    cur.execute("ALTER TABLE users ADD COLUMN firebase_uid VARCHAR(128) NULL")
if "email_verified" not in columns():
    cur.execute("ALTER TABLE users ADD COLUMN email_verified TINYINT(1) NOT NULL DEFAULT 0")
if not columns()["firebase_uid"][3]:  # chưa có index
    cur.execute("ALTER TABLE users ADD UNIQUE INDEX uq_users_firebase_uid (firebase_uid)")

conn.commit()
print("OK, cot trong users:", ", ".join(columns()))
cur.close()
conn.close()
