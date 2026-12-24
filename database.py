
import os
import atexit
from pathlib import Path
from threading import Lock

import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

_connector = None
_connector_lock = Lock()


class DatabaseError(Exception):
    pass


# 本機 Proxy 連線
def get_proxy_connection():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        sslmode=os.environ["DB_SSLMODE"],
        connect_timeout=10,
        options=(
            "-c default_transaction_read_only=on "
            "-c TimeZone=Asia/Taipei"
        ),
    )


# Cloud Run IAM 連線
def get_cloud_connection():
    global _connector

    from google.cloud.sql.connector import Connector

    with _connector_lock:
        if _connector is None:
            _connector = Connector(
                refresh_strategy="LAZY",
                timeout=10,
            )
            atexit.register(_connector.close)

    return _connector.connect(
        os.environ["INSTANCE_CONNECTION_NAME"],
        "pg8000",
        user=os.environ["DB_USER"],
        db=os.environ["DB_NAME"],
        enable_iam_auth=True,
        ip_type="public",
    )


# 根據環境選擇連線方式
def get_connection():
    mode = os.getenv("DB_CONNECTION_MODE", "proxy")

    if mode == "proxy":
        return get_proxy_connection()

    if mode == "connector":
        return get_cloud_connection()

    raise ValueError(f"不支援的資料庫連線模式：{mode}")


# 執行查詢並回傳字典清單
def fetch_all(query, params=None):
    conn = None
    cursor = None

    try:
        mode = os.getenv("DB_CONNECTION_MODE", "proxy")
        conn = get_connection()

        if mode == "proxy":
            cursor = conn.cursor(
                cursor_factory=RealDictCursor
            )

        else:
            cursor = conn.cursor()

            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(
                "SET LOCAL TIME ZONE 'Asia/Taipei'"
            )

        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)

        rows = cursor.fetchall()

        if mode == "proxy":
            return [dict(row) for row in rows]

        columns = [
            column[0] for column in cursor.description
        ]

        return [
            dict(zip(columns, row))
            for row in rows
        ]

    except Exception as error:
        raise DatabaseError(
            "PostgreSQL 連線或查詢失敗"
        ) from error

    finally:
        if cursor is not None:
            cursor.close()

        if conn is not None:
            conn.close()
